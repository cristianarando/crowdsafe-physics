r"""FastAPI/WebSocket visualization using the production Python force engine.

Each socket owns an isolated Simulation. Browser messages control play, pause,
reset and parameters; snapshots report meters, seconds, N/m and pedestrians/s.
Physics work runs in a worker thread so the event loop remains responsive.
This local research service deliberately has no external CDN dependency.
"""
import asyncio
from contextlib import asynccontextmanager
from dataclasses import replace
import os
from pathlib import Path
import json
import threading
import uuid
import math
import platform
import hashlib
from urllib.parse import urlparse
import numpy as np
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException, Request
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from src import __version__
from src.config import SimulationConfig, Room, Pillar, Physics, room_from_dict
from src.simulation import Simulation, compute_initial_capacity
from src.analytics.telemetry import radial_pressure, rolling_flow, local_crowd_densities
from src.analytics.voronoi import compute_voronoi_cells, export_room_dxf, export_room_svg
from src.physics.geometry import wall_segments, desired_directions
from src.presets import PHYSICS_PRESETS, SCENARIO_PRESETS, BUILDING_PRESETS

jobs = {}
job_lock = threading.Lock()


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    yield
    with job_lock:
        for job in jobs.values():
            job["cancel"] = True


app = FastAPI(title="CrowdSafe-Physics", version=__version__, lifespan=_lifespan)


@app.middleware("http")
async def _security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    return response


def _is_strict_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _allowed_ws_origin(websocket: WebSocket) -> bool:
    origin = websocket.headers.get("origin")
    if not origin:
        return True
    parsed = urlparse(origin)
    host_header = websocket.headers.get("host", "")
    if parsed.scheme not in ("http", "https"):
        return False
    origin_host = (parsed.hostname or "").lower()
    if origin_host in ("127.0.0.1", "localhost", "::1"):
        return True
    if host_header and parsed.netloc.lower() == host_header.lower():
        return True
    return False


class Controls(BaseModel):
    r"""Validated UI settings in SI units; crowd size fits the common lattice."""
    model_config = ConfigDict(extra="forbid")
    speed: float = Field(default=5, ge=0.5, le=7, allow_inf_nan=False)
    crowd: int = Field(default=40, ge=1, le=300)
    exit_width: float = Field(default=1.2, ge=0.4, le=25.0, allow_inf_nan=False)
    pillar: bool = False
    seed: int = Field(default=7, ge=0, le=2147483647)
    duration: float = Field(default=120, ge=1, le=600, allow_inf_nan=False)
    dt: float = Field(default=0.0015, ge=0.0002, le=0.003, allow_inf_nan=False)
    method: str = "euler"
    room: dict | None = None
    speed_spread: float = Field(default=0, ge=0, lt=1, allow_inf_nan=False)
    pre_movement_max: float = Field(default=0, ge=0, le=300, allow_inf_nan=False)
    radius: float = Field(default=.30, ge=.15, le=.5, allow_inf_nan=False)
    radius_spread: float = Field(default=.02, ge=0, le=.1, allow_inf_nan=False)
    mass: float = Field(default=80.0, ge=30.0, le=150.0, allow_inf_nan=False)
    tau: float = Field(default=0.5, ge=0.1, le=3.0, allow_inf_nan=False)
    A: float = Field(default=2000.0, ge=0.0, le=10000.0, allow_inf_nan=False)
    B: float = Field(default=0.08, ge=0.02, le=1.0, allow_inf_nan=False)
    k: float = Field(default=120000.0, ge=0.0, le=500000.0, allow_inf_nan=False)
    kappa: float = Field(default=240000.0, ge=0.0, le=500000.0, allow_inf_nan=False)
    anisotropy_lambda: float = Field(default=1.0, ge=0.0, le=1.0, allow_inf_nan=False)
    risk_threshold: float = Field(default=1600.0, ge=100.0, le=10000.0, allow_inf_nan=False)
    movement_model: str = 'hfv'
    group_size: int = Field(default=1,ge=1,le=20)
    cohesion: float = Field(default=0,ge=0,le=160,allow_inf_nan=False)
    congestion_weight: float = Field(default=0,ge=0,le=10,allow_inf_nan=False)


def _physics_from_controls(controls: Controls) -> Physics:
    return Physics(
        mass=controls.mass,
        tau=controls.tau,
        A=controls.A,
        B=controls.B,
        k=controls.k,
        kappa=controls.kappa,
        radius=controls.radius,
        radius_spread=controls.radius_spread,
        risk_threshold=controls.risk_threshold,
        anisotropy_lambda=controls.anisotropy_lambda,
    )


def configured_engine(controls):
    r"""Build a seeded engine and use the measured design if available locally.

    A missing benchmark uses a named demonstration geometry, not a claimed
    optimized solution. Both selections are exposed in the initial UI packet.
    """
    report = Path("outputs/data/benchmark_summary.json")
    design = json.loads(report.read_text(encoding="utf-8"))["selected_pillar"] if report.exists() else dict(x=6.0, y=4.45, radius=0.45)
    pillars = (Pillar(**design),) if controls.pillar else ()
    room = room_from_dict(controls.room) if controls.room is not None else Room(exit_width=controls.exit_width, pillars=pillars)
    if room.width > 50 or room.height > 50 or len(room.pillars) > 30 or len(room.interior_segments) > 60:
        raise ValueError("Interactive geometry limit: 50 m dimensions, 30 pillars and 60 wall segments.")
    config = SimulationConfig(n_agents=controls.crowd, desired_speed=controls.speed, dt=controls.dt,
                              duration=controls.duration, seed=controls.seed, method=controls.method, room=room,
                              speed_spread=controls.speed_spread, pre_movement_max=controls.pre_movement_max,
                              movement_model=controls.movement_model,group_size=controls.group_size,cohesion=controls.cohesion,congestion_weight=controls.congestion_weight,
                              physics=_physics_from_controls(controls))
    if controls.room is not None:
        return Simulation(config, record=False), "Custom geometry · global grid routing" if room.exits or room.interior_segments else "Custom geometry · local steering"
    return Simulation(config, record=False), ("Measured benchmark design" if report.exists() else "Demonstration design")


def advance(engine, steps=20):
    r"""Run a bounded physics batch; simulation time grows by steps*dt seconds.

    Batching reduces WebSocket overhead while preserving the small integration
    timestep. No variable browser frame interval enters the force equations.
    """
    for _ in range(steps):
        engine.step()
        if engine.done:
            break


def packet(engine, playing, design_label, include_voronoi=True):
    r"""Export the current positions plus a live SI telemetry snapshot.

    Pressure colors use pair normal force divided by circumference; the browser
    receives actual engine arrays, not a second approximate physics model.
    """
    forces = engine.forces(engine.positions, engine.velocities)
    pressure = radial_pressure(forces.pair_normal, engine.radii)
    densities = local_crowd_densities(engine.positions, engine.config.room.width, engine.config.room.height)
    want_polys = include_voronoi and len(engine.positions) <= 160
    vor_dens, _, vor_cells = compute_voronoi_cells(
        engine.positions, engine.config.room.width, engine.config.room.height,
        max_radius=1.2, include_polygons=want_polys,
    )
    frame = engine.frame(pressure)
    if engine.route_directions is not None and len(engine.route_directions) == len(engine.positions):
        headings = engine.route_directions
    else:
        headings = desired_directions(engine.positions, engine.radii, engine.config.room) if len(engine.positions) else np.zeros((0, 2))
    contact_pairs = np.argwhere(np.triu(forces.compression > 0, 1))
    frame['contacts'] = [[int(i), int(j), float(forces.compression[i, j])] for i, j in contact_pairs]
    frame.update(playing=playing, done=engine.done, room=engine.config.to_dict()["room"],
                 config=engine.config.to_dict(), metrics=engine.result().metrics,
                 wall_segments=wall_segments(engine.config.room).tolist(),
                 arch_supported=True,
                 arch_active=bool(engine.last_arch_active),
                 arch_members=list(engine.last_arch_members),
                 exit_counts=list(engine.exit_counts),
                 gates=engine.gate_metrics(),
                 areas=list(engine.last_area_stats),
                 fd_samples=list(engine.fd_samples[-200:]),
                 headings=headings.tolist(),
                 local_density=densities.tolist(),
                 voronoi_density=vor_dens.tolist(),
                 voronoi_cells=vor_cells,
                 exit_assignments=engine.exit_assignments.tolist(),
                 velocities=engine.velocities.tolist(),
                 desired_speeds=(engine.config.desired_speed*engine.speed_factors).tolist(),
                 start_times=engine.start_times.tolist(),
                 waiting=int((engine.time < engine.start_times).sum()),
                 completion_reason=("evacuated" if not len(engine.ids) else "horizon") if engine.done else None,
                 design_label=design_label, evacuated=len(engine.telemetry.exit_times),
                 flow=rolling_flow(engine.telemetry.exit_times, engine.time),
                 peak_pressure=float(pressure.max()) if len(pressure) else 0,
                 exposure=engine.telemetry.exposure_agent_seconds)
    return frame


@app.get("/", response_class=HTMLResponse)
def index():
    r"""Serve the packaged, self-contained Canvas dashboard document."""
    return (Path(__file__).with_name("dashboard.html")).read_text(encoding="utf-8")


@app.get("/health")
def health():
    r"""Expose a lightweight readiness check without creating a simulation."""
    return {"status": "ok", "model": "HFV", "version": __version__}


@app.post("/api/preview-spawn")
def preview_spawn(request: dict):
    r"""Return exact seeded initial agent positions for CAD editor preview."""
    try:
        raw_controls = request.get("controls", request)
        controls = Controls(**raw_controls)
        engine, _ = configured_engine(controls)
        headings = engine.route_directions if engine.route_directions is not None else desired_directions(engine.positions, engine.radii, engine.config.room)
        return {
            "count": int(len(engine.positions)),
            "capacity": int(compute_initial_capacity(engine.config.room, engine.config.physics)),
            "spawn_distribution": engine.config.room.spawn_distribution,
            "positions": engine.positions.tolist(),
            "radii": engine.radii.tolist(),
            "headings": headings.tolist(),
            "gate_count": len(engine.config.room.measurement_lines),
            "area_count": len(engine.config.room.measurement_areas),
        }
    except (ValueError, TypeError, KeyError, ValidationError) as error:
        raise HTTPException(422, str(error)) from error


@app.post("/api/export-cad")
def export_cad(request: dict):
    r"""Export scenario geometry as AutoCAD R12 DXF or vector SVG."""
    try:
        fmt = str(request.get("format", "dxf")).lower()
        room_data = request.get("room")
        room = room_from_dict(room_data) if room_data is not None else Room()
        if room.width > 50 or room.height > 50 or len(room.pillars) > 30 or len(room.interior_segments) > 60:
            raise ValueError("Export geometry limit: 50 m dimensions, 30 pillars and 60 wall segments.")
        state = request.get("state")
        if state is not None:
            if not isinstance(state, dict):
                raise ValueError("Optional state must be a JSON object.")
            positions = state.get("positions", [])
            if not isinstance(positions, list) or len(positions) > 500:
                raise ValueError("Export state supports at most 500 positions.")
        if fmt == "dxf":
            return {"filename": "crowdsafe-scenario.dxf", "mime": "application/dxf", "content": export_room_dxf(room)}
        if fmt == "svg":
            return {"filename": "crowdsafe-scenario.svg", "mime": "image/svg+xml", "content": export_room_svg(room, state)}
        raise ValueError("Format must be 'dxf' or 'svg'.")
    except (ValueError, TypeError, KeyError) as error:
        raise HTTPException(422, str(error)) from error


@app.get("/api/presets")
def list_presets():
    r"""Expose curated scenario, physics-regime, and building-network templates."""
    return {
        "scenarios": list(SCENARIO_PRESETS.values()),
        "physics": list(PHYSICS_PRESETS.values()),
        "buildings": list(BUILDING_PRESETS.values()),
    }


@app.post("/api/validate-scenario")
def validate_scenario(request: dict):
    r"""Pre-flight geometry validator with capacity, routing field and SFPE estimate."""
    from src.physics.routing import Router
    try:
        raw_controls = request.get("controls", request)
        controls = Controls(**raw_controls)
        physics = _physics_from_controls(controls)
        if controls.pillar and controls.room is None:
            report = Path("outputs/data/benchmark_summary.json")
            design = (
                json.loads(report.read_text(encoding="utf-8"))["selected_pillar"]
                if report.exists()
                else dict(x=6.0, y=4.45, radius=0.45)
            )
            pillars = (Pillar(**design),)
        else:
            pillars = ()
        room = room_from_dict(controls.room) if controls.room is not None else Room(exit_width=controls.exit_width, pillars=pillars)
        if room.width > 50 or room.height > 50 or len(room.pillars) > 30 or len(room.interior_segments) > 60:
            raise ValueError("Interactive geometry limit: 50 m dimensions, 30 pillars and 60 wall segments.")
        capacity = compute_initial_capacity(room, physics)
        total_exit_width = sum(e.width for e in room.openings)
        clearance = physics.radius + physics.radius_spread + 0.02
        spacing = max(0.25, max(room.width, room.height) / 36.0)
        router = Router(room, clearance, spacing=spacing)
        finite_mask = np.isfinite(router.distance)
        max_route_dist = float(np.max(router.distance[finite_mask])) if np.any(finite_mask) else 0.0
        # Subsample display vector field to keep payload compact (~18x18 max).
        stride = max(1, int(math.ceil(max(router.nx, router.ny) / 18)))
        field_vectors = []
        for ix in range(0, router.nx, stride):
            for iy in range(0, router.ny, stride):
                idx = ix * router.ny + iy
                if not router.free[idx] or not math.isfinite(router.distance[idx]):
                    continue
                nxt = int(router.next[idx])
                if nxt >= 0:
                    vec = router.points[nxt] - router.points[idx]
                else:
                    vec = router.targets[idx] - router.points[idx]
                norm = float(np.linalg.norm(vec))
                if norm > 1e-9:
                    field_vectors.append({
                        "x": round(float(router.points[idx, 0]), 3),
                        "y": round(float(router.points[idx, 1]), 3),
                        "dx": round(float(vec[0] / norm), 4),
                        "dy": round(float(vec[1] / norm), 4),
                        "cost": round(float(router.distance[idx]), 2),
                    })
        unreachable_count = int(np.count_nonzero(router.free & ~finite_mask))
        warnings = []
        if controls.crowd > capacity:
            warnings.append(f"Configured crowd ({controls.crowd}) exceeds initial lattice capacity ({capacity}).")
        if unreachable_count > 0:
            warnings.append(f"{unreachable_count} free routing nodes cannot reach any exit at clearance {clearance:.2f} m.")
        if total_exit_width < 0.8:
            warnings.append("Total exit width is below 0.8 m; narrow doorways elevate arching and congestion.")
        # Analytical SFPE first-order egress time estimate (s): pre-movement + travel + queue
        sfpe_ref = 0.5 * controls.pre_movement_max + max_route_dist / max(controls.speed, 0.1) + controls.crowd / max(1.3 * total_exit_width, 1e-6)
        feasible = (controls.crowd <= capacity) and np.any(finite_mask)
        return {
            "valid": bool(feasible),
            "max_capacity": int(capacity),
            "crowd": int(controls.crowd),
            "total_exit_width": round(float(total_exit_width), 3),
            "num_exits": len(room.openings),
            "clearance_m": round(float(clearance), 3),
            "grid_spacing_m": round(float(spacing), 3),
            "reachable_nodes": int(np.count_nonzero(finite_mask)),
            "unreachable_nodes": unreachable_count,
            "max_route_distance_m": round(max_route_dist, 2),
            "sfpe_reference_s": round(float(sfpe_ref), 2),
            "warnings": warnings,
            "routing_field": field_vectors,
        }
    except (ValueError, TypeError, KeyError, ValidationError) as error:
        raise HTTPException(422, str(error)) from error


@app.get("/workspace.js")
def workspace_script():
    return Response(Path(__file__).with_name("workspace.js").read_text(encoding="utf-8"), media_type="text/javascript")

@app.get("/editor.js")
def editor_script():
    return Response(Path(__file__).with_name("editor.js").read_text(encoding="utf-8"), media_type="text/javascript")


@app.get('/exit-geometry.js')
def exit_geometry_script():
    return Response(Path(__file__).with_name('exit-geometry.js').read_text(encoding='utf-8'), media_type='text/javascript')


@app.get('/analysis.js')
def analysis_script():
    return Response(Path(__file__).with_name('analysis.js').read_text(encoding='utf-8'), media_type='text/javascript')

@app.get('/advanced.js')
def advanced_script():
    return Response(Path(__file__).with_name('advanced.js').read_text(encoding='utf-8'), media_type='text/javascript')

@app.get('/extensions.js')
def extensions_script():
    return Response(Path(__file__).with_name('extensions.js').read_text(encoding='utf-8'), media_type='text/javascript')


@app.get('/studio.js')
def studio_script():
    return Response(Path(__file__).with_name('studio.js').read_text(encoding='utf-8'), media_type='text/javascript')


@app.get('/studio.css')
def studio_styles():
    return Response(Path(__file__).with_name('studio.css').read_text(encoding='utf-8'), media_type='text/css')

@app.get('/api/empirical')
def empirical_report():
    candidates = []
    env_dir = os.environ.get("CROWDSAFE_DATA_DIR")
    if env_dir:
        candidates.append(Path(env_dir) / 'outputs/empirical/hermes_report.json')
    candidates.append(Path('outputs/empirical/hermes_report.json'))
    candidates.append(Path(__file__).resolve().parents[2] / 'outputs/empirical/hermes_report.json')
    report = next((p for p in candidates if p.is_file()), None)
    if report is None:
        raise HTTPException(404, 'Run crowdsafe empirical (or python -m src.empirical) to generate the experimental comparison.')
    return json.loads(report.read_text(encoding='utf-8'))

@app.post('/api/building')
async def building_job(request: dict):
    from src.building import run_building
    try:
        if len(request.get('nodes',[]))>100 or len(request.get('links',[]))>300:
            raise ValueError('Network limit: 100 nodes, 300 links.')
        return await asyncio.to_thread(run_building,request)
    except (ValueError,KeyError,TypeError) as error:
        raise HTTPException(422,str(error)) from error


@app.post('/api/studies')
def start_study(request: dict):
    from src.analytics.studies import run_study, calibrate, validate_horizons
    from src.analytics.research import sensitivity, design_search, monte_carlo, evolutionary_search
    try:
        mode = request.get('mode', 'study')
        if mode=='monte_carlo':
            Controls(**request['controls'])
            seeds=request['seeds']
            minimum = request.get('minimum', 4)
            if not _is_strict_int(minimum) or not 4<=len(seeds)<=12 or len(set(seeds))!=len(seeds) or not 4<=minimum<=len(seeds) or not math.isfinite(request.get('half_width',.5)) or request.get('half_width',.5)<=0:
                raise ValueError('Use 4–12 distinct seeds, integer minimum >=4 and positive finite RMET half-width.')
            for seed in seeds:Controls(**dict(request['controls'],seed=seed))
        elif mode in ('sensitivity','geometry_search','differential_evolution'):
            Controls(**request['controls'])
            seeds=request['seeds']
            if not 1<=len(seeds)<=3 or len(set(seeds))!=len(seeds):
                raise ValueError('Research jobs need 1–3 distinct training seeds.')
            for seed in seeds:
                Controls(**dict(request['controls'],seed=seed))
            if mode=='sensitivity':
                fields={'speed','pre_movement_max','speed_spread','radius','tau','A','B','anisotropy_lambda','congestion_weight','cohesion'}
                samples = request.get('samples', 8)
                if not _is_strict_int(samples) or not 1<=len(request['bounds'])<=4 or set(request['bounds'])-fields or not 4<=samples<=16:
                    raise ValueError('Use 1–4 supported parameters and 4–16 integer base samples.')
                for field,bounds in request['bounds'].items():
                    if len(bounds)!=2 or not bounds[0]<bounds[1]:
                        raise ValueError('Bounds must be [minimum, maximum].')
                    for value in bounds:
                        Controls(**dict(request['controls'],**{field:value}))
            elif mode=='differential_evolution':
                holdout=request['validation_seeds']
                maxiter = request.get('maxiter', 2)
                popsize = request.get('popsize', 3)
                if not 1<=len(holdout)<=3 or len(set(holdout))!=len(holdout) or set(seeds)&set(holdout):
                    raise ValueError('Use 1–3 distinct held-out seeds, disjoint from training.')
                if not _is_strict_int(maxiter) or not _is_strict_int(popsize) or not 1<=maxiter<=5 or not 2<=popsize<=6:
                    raise ValueError('Differential evolution requires integer maxiter 1–5 and popsize 2–6.')
                for seed in holdout:
                    Controls(**dict(request['controls'],seed=seed))
            else:
                holdout=request['validation_seeds']
                budget = request.get('budget', 6)
                if not _is_strict_int(budget) or not 1<=len(holdout)<=3 or len(set(holdout))!=len(holdout) or set(seeds)&set(holdout) or not 2<=budget<=12:
                    raise ValueError('Use 1–3 distinct held-out seeds, disjoint from training, and integer budget 2–12.')
                for seed in holdout:
                    Controls(**dict(request['controls'],seed=seed))
        elif mode == 'calibration':
            Controls(**request['controls'])
            speeds, records = request['speeds'], request['observations']
            if not 1 <= len(speeds) <= 8 or not 2 <= len(records) <= 12:
                raise ValueError('Use 1–8 speed candidates and 2–12 observations.')
            for speed in speeds:
                Controls(**dict(request['controls'], speed=speed))
            for row in records:
                Controls(**dict(request['controls'], seed=row['seed']))
                if row['split'] not in ('train', 'validation') or not math.isfinite(row['rmet']) or row['rmet'] < 0:
                    raise ValueError('Observations require seed, split (train/validation) and nonnegative finite rmet in seconds.')
                if row['rmet'] > request['controls'].get('duration', 120):
                    raise ValueError('Observed RMET cannot exceed the configured observation horizon.')
            if len(set(row['seed'] for row in records)) != len(records):
                raise ValueError('Each observation must have a distinct seed.')
        elif mode == 'study':
            seeds, candidates = request['seeds'], request['candidates']
            if not 1 <= len(candidates) <= 6 or not 1 <= len(seeds) <= 12 or len(set(seeds)) != len(seeds):
                raise ValueError('Use 1–6 candidates and 1–12 distinct seeds.')
            for candidate in candidates:
                for seed in seeds:
                    Controls(**dict(candidate, seed=seed))
            validate_horizons([Controls(**candidate).duration for candidate in candidates])
        else:
            raise ValueError('Unknown study mode.')
    except (ValueError, TypeError, KeyError) as error:
        raise HTTPException(422, str(error)) from error
    with job_lock:
        if any(job['status'] == 'running' for job in jobs.values()):
            raise HTTPException(409, 'A study is already running. Cancel it or wait for completion.')
        while len(jobs) >= 8:
            jobs.pop(next(iter(jobs)))
        identity = uuid.uuid4().hex
        job = dict(status='running', completed=0, total=0, cancel=False, result=None, error=None)
        jobs[identity] = job
    def work():
        def progress(completed,total):
            with job_lock:
                job.update(completed=completed,total=total)
        def is_cancelled():
            with job_lock:
                return bool(job['cancel'])
        try:
            worker={'calibration':calibrate,'study':run_study,'sensitivity':sensitivity,'geometry_search':design_search,'monte_carlo':monte_carlo,'differential_evolution':evolutionary_search}[mode]
            result = worker(request,
                lambda data: configured_engine(Controls(**data)), progress, is_cancelled)
            cancelled_flag = is_cancelled() or (isinstance(result, dict) and bool(result.get('cancelled')))
            if result is not None and not cancelled_flag:
                result['request'] = request
                result['provenance'] = dict(python=platform.python_version(), platform=platform.platform(),
                    request_sha256=hashlib.sha256(json.dumps(request,sort_keys=True).encode()).hexdigest())
                directory = Path('outputs/studies')
                directory.mkdir(parents=True, exist_ok=True)
                (directory / f'{identity}.json').write_text(json.dumps(result,allow_nan=False,indent=2),encoding='utf-8')
            with job_lock:
                job['result'] = result
                job['status'] = 'cancelled' if cancelled_flag else 'complete'
        except Exception as error:
            with job_lock:
                job.update(status='cancelled' if job['cancel'] else 'failed', error=str(error))
    threading.Thread(target=work,daemon=True).start()
    return {'id':identity}


@app.get('/api/studies/{identity}')
def study_status(identity: str):
    with job_lock:
        if identity in jobs:
            return dict(jobs[identity])
    if len(identity)!=32 or any(c not in '0123456789abcdef' for c in identity):
        raise HTTPException(404, 'Study not found.')
    file = Path('outputs/studies') / f'{identity}.json'
    if file.is_file():
        try:
            return dict(status='archived',result=json.loads(file.read_text(encoding='utf-8')),completed=0,total=0,error=None)
        except (json.JSONDecodeError, OSError) as error:
            raise HTTPException(422, f'Corrupted archived study: {error}') from error
    raise HTTPException(404, 'Study not found.')


@app.get('/api/study-archive')
def study_archive():
    directory = Path('outputs/studies')
    return [{'id':file.stem,'bytes':file.stat().st_size} for file in sorted(directory.glob('*.json'),key=lambda p:p.stat().st_mtime,reverse=True)[:50]]


@app.post('/api/studies/{identity}/cancel')
def cancel_study(identity: str):
    with job_lock:
        if identity not in jobs:
            raise HTTPException(404, 'Study not found.')
        jobs[identity]['cancel'] = True
    return {'requested':True}


@app.websocket("/ws")
async def websocket_simulation(websocket: WebSocket):
    r"""Own one client simulation and process bounded, validated commands.

    A 30 ms receive timeout schedules updates during play. Reset and geometry
    changes rebuild initial conditions; desired-speed changes are applied live.
    Validation errors become readable packets and do not kill the connection.
    """
    if not _allowed_ws_origin(websocket):
        await websocket.close(code=1008)
        return
    await websocket.accept()
    controls = Controls()
    engine, label = await asyncio.to_thread(configured_engine, controls)
    playing = False
    steps_per_tick = 20
    include_voronoi = True
    first = await asyncio.to_thread(packet, engine, playing, label, include_voronoi)
    first['controls'] = controls.model_dump()
    first['steps_per_tick'] = steps_per_tick
    await websocket.send_json(first)
    try:
        while True:
            try:
                message = await asyncio.wait_for(websocket.receive_json(), timeout=0.03 if playing else 60)
            except asyncio.TimeoutError:
                if not playing:
                    continue
                message = {"action": "tick"}
            except json.JSONDecodeError:
                await websocket.send_json({"error": "Commands must contain valid JSON."})
                continue
            try:
                if not isinstance(message, dict):
                    raise ValueError("Commands must be JSON objects.")
                action = message.get("action")
                if action in ("reset", "configure"):
                    new_controls = Controls(**message.get("controls", {}))
                    geometry_changed = new_controls.model_dump(exclude={"speed"}) != controls.model_dump(exclude={"speed"})
                    if action == "reset" or geometry_changed:
                        engine, label = await asyncio.to_thread(configured_engine, new_controls)
                        playing = False
                    else:
                        engine.config = replace(engine.config, desired_speed=new_controls.speed)
                    controls = new_controls
                elif action == "speed":
                    raw_steps = message.get("steps_per_tick", steps_per_tick)
                    if isinstance(raw_steps, bool) or not isinstance(raw_steps, int):
                        raise ValueError("steps_per_tick must be an integer between 1 and 100.")
                    steps_per_tick = max(1, min(100, raw_steps))
                elif action == "view_options":
                    if "voronoi" in message:
                        include_voronoi = bool(message["voronoi"])
                elif action == "play":
                    playing = not engine.done
                elif action == "pause":
                    playing = False
                elif action not in ("tick", "step"):
                    raise ValueError("Unknown action; use play, pause, reset, configure, step, speed or view_options.")
                if playing or action == "step":
                    await asyncio.to_thread(advance, engine, steps_per_tick if playing else 20)
                if engine.done:
                    playing = False
                out = await asyncio.to_thread(packet, engine, playing, label, include_voronoi)
                out['steps_per_tick'] = steps_per_tick
                await websocket.send_json(out)
            except (ValidationError, ValueError, TypeError) as error:
                await websocket.send_json({"error": str(error)})
    except WebSocketDisconnect:
        return
