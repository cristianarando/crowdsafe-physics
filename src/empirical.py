"""HERMES open-data analysis and held-out local trajectory prediction.

Run python -m src.empirical. Raw files are preserved in their downloaded ZIP.
Evaluation conditions on measured neighbors; it is not free-running validation.
"""
import hashlib
import io
import json
from pathlib import Path
import re
import sys
import zipfile
import numpy as np
from src.config import Room, Exit, MeasurementLine, Physics, SimulationConfig
from src.physics.forces import total_forces
from src.physics.integrator import semi_implicit_euler
from src.simulation import Simulation

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT/'data/experimental/hermes'
DOI = 'https://doi.org/10.34735/ped.2009.6'
LICENSE_URL = 'https://creativecommons.org/licenses/by/4.0/'


def load_runs():
    metadata = json.loads((DATA/'metadata.json').read_text(encoding='utf-8'))
    with zipfile.ZipFile(DATA/'trajectories.zip') as archive:
        for run in metadata['experiment']['run']:
            name = run['run_name']
            rows = np.loadtxt(io.BytesIO(archive.read(name+'.txt')))
            rows[:,2:5] /= 100  # archive coordinates are cm; model SI is m
            yield run, rows


def observed_crossings(rows, line_y=0., fps=16.):
    """First downstream crossing of y=0 for each observed track; interpolate."""
    times=[]
    for identity in np.unique(rows[:,0]):
        track=rows[rows[:,0]==identity]
        track=track[np.argsort(track[:,1])]
        for a,b in zip(track[:-1],track[1:]):
            if b[1]-a[1]==1 and a[3]>line_y>=b[3]:
                fraction=(a[3]-line_y)/(a[3]-b[3])
                times.append(float((a[1]+fraction)/fps))
                break
    return sorted(times)


def samples(rows, count=8, fps=16.):
    """Velocity ±4 frames, forecast +8 frames; require continuous IDs."""
    frames={int(f):{int(r[0]):r[2:4] for r in rows[rows[:,1]==f]} for f in np.unique(rows[:,1])}
    chosen=np.linspace(min(frames)+4,max(frames)-8,count,dtype=int)
    for frame in chosen:
        if any(frame+k not in frames for k in (-4,0,4,8)):
            continue
        ids=sorted(set(frames[frame-4])&set(frames[frame])&set(frames[frame+4])&set(frames[frame+8]))
        if len(ids)<3:
            continue
        pos=np.array([frames[frame][i] for i in ids])
        velocity=np.array([(frames[frame+4][i]-frames[frame-4][i])/(8/fps) for i in ids])
        future=np.array([frames[frame+8][i] for i in ids])
        # Only upstream approach, not image edges or downstream departures.
        valid=(pos[:,1]>.7)&(pos[:,1]<5)&(np.abs(pos[:,0])<2.5)
        if valid.any():
            yield pos,velocity,future,valid


def evaluate_run(run, rows, speed, tau, preloaded_samples=None):
    width=float(run['parameter']['b_Exit [m]'])
    # Left jamb is defined by metadata's second obstacle; use geometry, not filename.
    import re
    pairs=[tuple(map(float,p)) for p in re.findall(r'(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)',run['wkt_geometry'])]
    # Metadata has a rectangular outer ring then two rectangular obstacles.
    left=max(x for x,y in pairs[10:15])
    right=left+width
    walls=[]
    for ring in (pairs[5:10],pairs[10:15]):
        shifted=[(x+6,y+8) for x,y in ring]
        walls.extend(zip(shifted[:-1],shifted[1:]))
    room=Room(width=12,height=18,exit_width=2,exits=(Exit('bottom',6,12),),interior_segments=tuple(walls))
    errors=[];baseline=[];stationary=[];clamped=0
    physics=Physics(tau=tau,radius=.2,radius_spread=0)
    sample_iter = preloaded_samples if preloaded_samples is not None else samples(rows)
    for positions,velocities,future,valid in sample_iter:
        target=np.column_stack((np.clip(positions[:,0],left+.22,right-.22),np.full(len(positions),-1.5)))
        prediction=positions+[6,8]
        predicted_velocity=velocities.copy()
        for _ in range(167):
            delta=target+[6,8]-prediction
            directions=delta/np.maximum(np.linalg.norm(delta,axis=1)[:,None],1e-12)
            force=total_forces(prediction,predicted_velocity,np.full(len(positions),.2),room,physics,speed,directions)
            prediction,predicted_velocity,caps=semi_implicit_euler(prediction,predicted_velocity,force.total,physics.mass,.5/167,physics.max_speed)
            clamped+=caps
        prediction=prediction-[6,8]
        errors.extend(np.sum((prediction[valid]-future[valid])**2,axis=1).tolist())
        baseline.extend(np.sum((positions[valid]+.5*velocities[valid]-future[valid])**2,axis=1).tolist())
        stationary.extend(np.sum((positions[valid]-future[valid])**2,axis=1).tolist())
    return dict(n_predictions=len(errors),clamped_updates=clamped,rmse_m=float(np.sqrt(np.mean(errors))) if errors else None,
                constant_velocity_rmse_m=float(np.sqrt(np.mean(baseline))) if baseline else None,
                stationary_rmse_m=float(np.sqrt(np.mean(stationary))) if stationary else None)


def _hermes_room(run):
    """Build shifted SI geometry matching a HERMES run's WKT metadata."""
    width = float(run['parameter']['b_Exit [m]'])
    pairs = [tuple(map(float, p)) for p in re.findall(r'(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)', run['wkt_geometry'])]
    left = max(x for x, y in pairs[10:15])
    right = left + width
    walls = []
    for ring in (pairs[5:10], pairs[10:15]):
        shifted = [(x + 6, y + 8) for x, y in ring]
        walls.extend(zip(shifted[:-1], shifted[1:]))
    room = Room(width=12, height=18, exit_width=2, exits=(Exit('bottom', 6, 12),), interior_segments=tuple(walls))
    return room, left, right


def causal_samples(rows, count=10, fps=16., opening_center=None, opening_width=None):
    """Strictly causal samples: backward velocity [t-4, t], forecast [t, t+8].

    Zero future frames are accessed when constructing the simulated state
    (positions and past-only backward velocities). Neighbors present at
    ``[t-4, t]`` remain in the simulated crowd even if they leave the camera
    window before ``t+8``; only scored ``valid`` targets require ``t+8``.
    Frame selection uses the post-hoc active discharge window (``q10-q90``
    crossings) as regime filtering, never as a model input feature.
    """
    crossings = observed_crossings(rows, line_y=0.0, fps=fps)
    frames = {int(f): {int(r[0]): r[2:4] for r in rows[rows[:, 1] == f]} for f in np.unique(rows[:, 1])}
    sorted_frames = sorted(frames)
    lo = min(sorted_frames) + 4
    hi = max(sorted_frames) - 8
    if len(crossings) >= 10:
        f_lo = int(np.floor(np.quantile(crossings, 0.10) * fps))
        f_hi = int(np.ceil(np.quantile(crossings, 0.90) * fps))
        lo = max(lo, f_lo)
        hi = min(hi, f_hi)
    if lo >= hi:
        return
    chosen = np.unique(np.linspace(lo, hi, count, dtype=int))
    for frame in chosen:
        if any(frame + k not in frames for k in (-4, 0, 8)):
            continue
        # Strictly past-only simulated crowd membership: [t-4, t].
        ids = sorted(set(frames[frame - 4]) & set(frames[frame]))
        if len(ids) < 3:
            continue
        pos = np.array([frames[frame][i] for i in ids], dtype=float)
        # Strictly past-only backward velocity estimate over 0.25 s (4 frames).
        velocity = np.array([(frames[frame][i] - frames[frame - 4][i]) / (4.0 / fps) for i in ids], dtype=float)
        has_future = np.array([i in frames[frame + 8] for i in ids], dtype=bool)
        future = np.full_like(pos, np.nan)
        for idx, ident in enumerate(ids):
            if has_future[idx]:
                future[idx] = frames[frame + 8][ident]
        if opening_center is not None and opening_width is not None:
            x_mask = np.abs(pos[:, 0] - opening_center) < (opening_width / 2.0 + 1.5)
        else:
            x_mask = np.abs(pos[:, 0]) < 2.5
        valid = has_future & (pos[:, 1] > 0.6) & (pos[:, 1] < 4.5) & x_mask
        if valid.any():
            # Optional intermediate ground truth frames for ADE computation on valid IDs.
            intermediates = {}
            for offset in (2, 4, 6):
                if frame + offset in frames:
                    arr = np.full_like(pos, np.nan)
                    ok = True
                    for idx, ident in enumerate(ids):
                        if valid[idx]:
                            if ident in frames[frame + offset]:
                                arr[idx] = frames[frame + offset][ident]
                            else:
                                ok = False
                                break
                    if ok:
                        intermediates[offset] = arr
            yield pos, velocity, future, valid, intermediates


def evaluate_causal_run(run, rows, speed, tau, A=2000.0, anisotropy_lambda=1.0, radius=0.18, B=0.08, preloaded_samples=None):
    """Evaluate causal 0.5 s forecasts using past-only initial velocities and states."""
    room, left, right = _hermes_room(run)
    opening_center = 0.5 * (left + right)
    opening_width = right - left
    physics = Physics(tau=tau, A=A, B=B, radius=radius, radius_spread=0.0, anisotropy_lambda=anisotropy_lambda)
    sq_errors, fde_list, ade_list = [], [], []
    baseline_sq, baseline_fde_list, baseline_ade_list = [], [], []
    stationary_sq, stationary_fde_list, stationary_ade_list = [], [], []
    clamped = 0
    clamped_valid = 0
    # 128 steps * (0.5/128 s) gives exact 16 Hz intermediate timestamps at s=32, 64, 96, 128.
    steps = 128
    dt = 0.5 / steps
    sample_iter = (
        preloaded_samples
        if preloaded_samples is not None
        else causal_samples(rows, count=8, opening_center=opening_center, opening_width=opening_width)
    )
    for positions, velocities, future, valid, intermediates in sample_iter:
        # Keep downstream agents moving downstream instead of pulling them back to y=-1.5.
        target_y = np.minimum(positions[:, 1] - 2.0, -1.5)
        target = np.column_stack((np.clip(positions[:, 0], left + radius + 0.02, right - radius - 0.02), target_y))
        prediction = positions + [6, 8]
        predicted_velocity = velocities.copy()
        snapshots = {}
        for s in range(1, steps + 1):
            delta = target + [6, 8] - prediction
            directions = delta / np.maximum(np.linalg.norm(delta, axis=1)[:, None], 1e-12)
            force = total_forces(prediction, predicted_velocity, np.full(len(positions), radius),
                                 room, physics, speed, directions)
            raw_v = predicted_velocity + dt * force.total / physics.mass
            valid_caps = int(np.count_nonzero(np.linalg.norm(raw_v[valid], axis=1) > physics.max_speed))
            clamped_valid += valid_caps
            prediction, predicted_velocity, caps = semi_implicit_euler(
                prediction, predicted_velocity, force.total, physics.mass, dt, physics.max_speed)
            clamped += caps
            if s == 32:
                snapshots[2] = prediction - [6, 8]
            elif s == 64:
                snapshots[4] = prediction - [6, 8]
            elif s == 96:
                snapshots[6] = prediction - [6, 8]
        end_pred = prediction - [6, 8]
        err = end_pred[valid] - future[valid]
        sq_errors.extend(np.sum(err * err, axis=1).tolist())
        fde_list.extend(np.linalg.norm(err, axis=1).tolist())
        step_dists = [np.linalg.norm(err, axis=1)]

        b_err = positions[valid] + 0.5 * velocities[valid] - future[valid]
        s_err = positions[valid] - future[valid]
        baseline_sq.extend(np.sum(b_err * b_err, axis=1).tolist())
        baseline_fde_list.extend(np.linalg.norm(b_err, axis=1).tolist())
        stationary_sq.extend(np.sum(s_err * s_err, axis=1).tolist())
        stationary_fde_list.extend(np.linalg.norm(s_err, axis=1).tolist())
        b_dists = [np.linalg.norm(b_err, axis=1)]
        s_dists = [np.linalg.norm(s_err, axis=1)]

        for offset in (2, 4, 6):
            if offset in intermediates and offset in snapshots:
                dt_off = offset / 16.0
                inter_v = intermediates[offset][valid]
                step_dists.append(np.linalg.norm(snapshots[offset][valid] - inter_v, axis=1))
                b_dists.append(np.linalg.norm(positions[valid] + dt_off * velocities[valid] - inter_v, axis=1))
                s_dists.append(np.linalg.norm(positions[valid] - inter_v, axis=1))
        ade_list.extend(np.mean(np.vstack(step_dists), axis=0).tolist())
        baseline_ade_list.extend(np.mean(np.vstack(b_dists), axis=0).tolist())
        stationary_ade_list.extend(np.mean(np.vstack(s_dists), axis=0).tolist())
    return dict(
        n_predictions=len(sq_errors),
        clamped_updates=int(clamped),
        clamped_valid_updates=int(clamped_valid),
        rmse_m=float(np.sqrt(np.mean(sq_errors))) if sq_errors else None,
        ade_m=float(np.mean(ade_list)) if ade_list else None,
        fde_m=float(np.mean(fde_list)) if fde_list else None,
        constant_velocity_rmse_m=float(np.sqrt(np.mean(baseline_sq))) if baseline_sq else None,
        constant_velocity_ade_m=float(np.mean(baseline_ade_list)) if baseline_ade_list else None,
        constant_velocity_fde_m=float(np.mean(baseline_fde_list)) if baseline_fde_list else None,
        stationary_rmse_m=float(np.sqrt(np.mean(stationary_sq))) if stationary_sq else None,
        stationary_ade_m=float(np.mean(stationary_ade_list)) if stationary_ade_list else None,
        stationary_fde_m=float(np.mean(stationary_fde_list)) if stationary_fde_list else None,
    )


def _steady_state_flow(crossing_times):
    """Unbiased fencepost middle-60% (q20-q80) flow rate: (n_mid - 1) / dt."""
    arr = np.sort(np.asarray(crossing_times, dtype=float))
    if len(arr) < 5:
        return None
    q20, q80 = np.quantile(arr, [0.20, 0.80])
    n_mid = int(np.count_nonzero((arr >= q20) & (arr <= q80)))
    span = float(q80 - q20)
    if n_mid < 2 or span <= 1e-9:
        return None
    return float((n_mid - 1) / span)


def macroscopic_flow_benchmark(runs, speed=1.35, tau=0.45, A=350.0, B=0.10,
                               anisotropy_lambda=0.25, radius=0.20, n_agents=60,
                               duration=30.0, seeds=(7, 11, 19)):
    """Compare observed HERMES steady-state throat flow Q(b) vs multi-seed simulation.

    Measures simulated discharge directly at the bottleneck plane (y = 6.2 m)
    using a virtual MeasurementLine and the unbiased ``(n_mid - 1) / (q80 - q20)``
    estimator consistently for both observed HERMES and synthetic runs.
    """
    from scipy.stats import t as student_t
    records = []
    physics = Physics(mass=75.0, tau=tau, A=A, B=B, k=120000.0, kappa=120000.0,
                      radius=radius, radius_spread=0.02, anisotropy_lambda=anisotropy_lambda)
    for run, rows in runs:
        width = float(run['parameter']['b_Exit [m]'])
        obs_times = observed_crossings(rows)
        q_obs = _steady_state_flow(obs_times)
        js_obs = float(q_obs / width)
        half_w = width / 2.0
        room = Room(
            width=12.0,
            height=14.0,
            exit_width=width,
            interior_segments=(
                ((0.0, 6.2), (6.0 - half_w, 6.2)),
                ((6.0 + half_w, 6.2), (12.0, 6.2)),
            ),
            exits=(Exit('bottom', 6.0, 10.0),),
            spawn=(1.0, 6.8, 10.0, 5.2),
            measurement_lines=(MeasurementLine(x1=6.0 - half_w, y1=6.2, x2=6.0 + half_w, y2=6.2, label='Throat'),),
        )
        seed_flows = []
        evac_counts = []
        censored_count = 0
        for seed in seeds:
            cfg = SimulationConfig(
                n_agents=n_agents,
                desired_speed=speed,
                dt=0.003,
                duration=duration,
                sample_interval=0.5,
                seed=int(seed),
                method='euler',
                speed_spread=0.12,
                physics=physics,
                room=room,
            )
            engine = Simulation(cfg, record=False)
            while not engine.done:
                engine.step()
            throat_times = engine.gate_crossings[0]
            q_s = _steady_state_flow(throat_times)
            if q_s is None:
                res = engine.result()
                q_s = float(res.metrics['mean_flow_rate'])
                evac_counts.append(int(res.metrics['evacuated']))
                censored_count += int(res.metrics['censored'])
            else:
                res = engine.result()
                evac_counts.append(int(res.metrics['evacuated']))
                censored_count += int(res.metrics['censored'])
            seed_flows.append(float(q_s))
        q_sim = float(np.mean(seed_flows))
        q_sd = float(np.std(seed_flows, ddof=1)) if len(seed_flows) > 1 else 0.0
        half_ci = float(student_t.ppf(0.975, len(seed_flows) - 1) * q_sd / np.sqrt(len(seed_flows))) if len(seed_flows) > 1 else 0.0
        js_sim = float(q_sim / width)
        rel_err = float(100.0 * (q_sim - q_obs) / max(q_obs, 1e-9))
        split = 'train' if run['run_name'] in ('ao-240-400', 'ao-360-400', 'ao-500-400') else 'validation'
        records.append(dict(
            run=run['run_name'],
            width_m=width,
            split=split,
            observed_flow_ped_s=q_obs,
            observed_specific_flow=js_obs,
            simulated_flow_ped_s=q_sim,
            simulated_flow_sd=q_sd,
            simulated_flow_ci95=[q_sim - half_ci, q_sim + half_ci],
            seed_flows=seed_flows,
            simulated_specific_flow=js_sim,
            relative_error_pct=rel_err,
            sim_evacuated_mean=float(np.mean(evac_counts)),
            sim_agents=int(n_agents),
            sim_censored_runs=int(censored_count),
        ))
    mape = float(np.mean([abs(r['relative_error_pct']) for r in records])) if records else None
    train_errs = [abs(r['relative_error_pct']) for r in records if r['split'] == 'train']
    val_errs = [abs(r['relative_error_pct']) for r in records if r['split'] == 'validation']
    train_mape = float(np.mean(train_errs)) if train_errs else None
    val_mape = float(np.mean(val_errs)) if val_errs else None
    return dict(
        parameters=dict(speed=speed, tau=tau, A=A, B=B, anisotropy_lambda=anisotropy_lambda,
                        radius=radius, n_agents=n_agents, duration=duration, seeds=list(seeds)),
        measurement_plane='bottleneck throat (y = 6.2 m)',
        estimator='unbiased middle 60% steady-state discharge (n_mid - 1) / (q80 - q20)',
        method='Middle 60% steady-state throat discharge (q20–q80) of real HERMES runs vs 3-seed synthetic bottleneck hall.',
        runs=records,
        mean_abs_pct_error=mape,
        train_mape_pct=train_mape,
        validation_mape_pct=val_mape,
    )


def main():
    runs=list(load_runs())
    train_names = ('ao-240-400', 'ao-360-400', 'ao-500-400')
    val_names = ('ao-300-400', 'ao-440-400')
    summaries=[]
    for run,rows in runs:
        times=observed_crossings(rows)
        summaries.append(dict(run=run['run_name'],width_m=float(run['parameter']['b_Exit [m]']),
            observed_tracks=len(np.unique(rows[:,0])),samples=len(rows),observed_crossings=len(times),
            crossing_span_s=times[-1]-times[0] if len(times)>1 else None,
            observed_span_flow_per_s=(len(times)-1)/(times[-1]-times[0]) if len(times)>1 else None,
            split='train' if run['run_name'] in train_names else 'validation'))
    # Legacy retrospective centered-velocity protocol (preserved for continuity)
    print('[HERMES] Caching legacy retrospective samples...', file=sys.stderr, flush=True)
    cached_legacy = {r['run_name']: list(samples(rows)) for r, rows in runs}
    history=[]
    for speed in (1.,1.3,1.6):
        for tau in (.3,.5,.8):
            scores=[evaluate_run(r,rows,speed,tau,preloaded_samples=cached_legacy[r['run_name']])
                    for r,rows in runs if r['run_name'] in train_names]
            history.append(dict(speed=speed,tau=tau,training_rmse_m=float(np.mean([s['rmse_m'] for s in scores]))))
    best=min(history,key=lambda r:r['training_rmse_m'])
    validation=[dict(run=r['run_name'],**evaluate_run(r,rows,best['speed'],best['tau'],preloaded_samples=cached_legacy[r['run_name']]))
                for r,rows in runs if r['run_name'] in val_names]
    print(f'[HERMES] Legacy complete: selected={best}', file=sys.stderr, flush=True)

    # Protocol A: Causal past-only local forecast & anisotropic calibration (pre-cached samples)
    print('[HERMES] Running Protocol A (causal past-only local forecast)...', file=sys.stderr, flush=True)
    cached_causal = {}
    for r, rows in runs:
        _, left, right = _hermes_room(r)
        cached_causal[r['run_name']] = list(
            causal_samples(rows, count=8, opening_center=0.5 * (left + right), opening_width=right - left)
        )
    causal_history = []
    grid = [
        (1.0, 0.35, 100.0, 0.25),
        (1.0, 0.50, 100.0, 0.25),
        (1.0, 0.50, 300.0, 0.25),
        (1.35, 0.45, 150.0, 0.25),
        (1.35, 0.45, 350.0, 0.25),
        (1.35, 0.50, 300.0, 0.60),
    ]
    for speed, tau, A, lam in grid:
        scores = [evaluate_causal_run(r, rows, speed, tau, A=A, anisotropy_lambda=lam, radius=0.18, B=0.10,
                                      preloaded_samples=cached_causal[r['run_name']])
                  for r, rows in runs if r['run_name'] in train_names]
        causal_history.append(dict(
            speed=speed, tau=tau, A=A, anisotropy_lambda=lam,
            training_rmse_m=float(np.mean([s['rmse_m'] for s in scores])),
            training_ade_m=float(np.mean([s['ade_m'] for s in scores])),
        ))
    causal_best = min(causal_history, key=lambda r: r['training_rmse_m'])
    causal_validation = []
    for r, rows in runs:
        if r['run_name'] not in val_names:
            continue
        cal = evaluate_causal_run(
            r, rows, causal_best['speed'], causal_best['tau'],
            A=causal_best['A'], anisotropy_lambda=causal_best['anisotropy_lambda'], radius=0.18, B=0.10,
            preloaded_samples=cached_causal[r['run_name']],
        )
        same_radius_iso = evaluate_causal_run(
            r, rows, 1.0, 0.3, A=2000.0, anisotropy_lambda=1.0, radius=0.18, B=0.10,
            preloaded_samples=cached_causal[r['run_name']],
        )
        panic = evaluate_causal_run(
            r, rows, 1.0, 0.3, A=2000.0, anisotropy_lambda=1.0, radius=0.20, B=0.08,
            preloaded_samples=cached_causal[r['run_name']],
        )
        causal_validation.append(dict(
            run=r['run_name'],
            width_m=float(r['parameter']['b_Exit [m]']),
            n_predictions=cal['n_predictions'],
            rmse_m=cal['rmse_m'],
            ade_m=cal['ade_m'],
            fde_m=cal['fde_m'],
            clamped_updates=cal['clamped_updates'],
            clamped_valid_updates=cal['clamped_valid_updates'],
            uncalibrated_same_radius_rmse_m=same_radius_iso['rmse_m'],
            uncalibrated_same_radius_clamped=same_radius_iso['clamped_updates'],
            uncalibrated_panic_rmse_m=panic['rmse_m'],
            uncalibrated_panic_clamped=panic['clamped_updates'],
            constant_velocity_rmse_m=cal['constant_velocity_rmse_m'],
            constant_velocity_ade_m=cal['constant_velocity_ade_m'],
            constant_velocity_fde_m=cal['constant_velocity_fde_m'],
            stationary_rmse_m=cal['stationary_rmse_m'],
            stationary_ade_m=cal['stationary_ade_m'],
            stationary_fde_m=cal['stationary_fde_m'],
        ))

    # Protocol B: Macroscopic bottleneck specific-flow scaling
    print('[HERMES] Protocol A complete. Running Protocol B (3-seed throat flow)...', file=sys.stderr, flush=True)
    macro = macroscopic_flow_benchmark(runs)
    print(f"[HERMES] Protocol B complete: MAPE={macro['mean_abs_pct_error']:.2f}%", file=sys.stderr, flush=True)

    report=dict(
        source=DOI,license='CC BY 4.0',license_url=LICENSE_URL,fps=16,coordinate_conversion='cm to m',
        zip_sha256=hashlib.sha256((DATA/'trajectories.zip').read_bytes()).hexdigest(),
        summaries=summaries,
        parameter_search=history,
        selected=best,
        validation=validation,
        causal_search=causal_history,
        causal_calibration=causal_best,
        causal_validation=causal_validation,
        macroscopic_flow=macro,
        method='Dual protocol: (A) strictly causal past-only 0.5 s local forecast (0.25 s backward velocity, past-only crowd membership, exact 16 Hz 128-step snapshots, post-hoc q10–q90 active-discharge filtering) and (B) 3-seed macroscopic throat-plane Q(b) scaling (unbiased q20–q80 estimator). Legacy centered-velocity results retained for audit.',
        limitations=[
            'Local forecasts condition on measured initial neighbors inside the camera window, not full free-running trajectories.',
            'Over a 0.5 s window, human momentum makes constant-velocity extrapolation a very strong short-horizon baseline.',
            'Repeated observations draw from overlapping participants across time windows, so predictions are not statistically independent.',
            'Active-discharge frame selection (q10–q90) is post-hoc regime filtering applied after the trial; it never supplies prediction features.',
            'Protocol A calibration hits the lower boundary of the compact 6-point search grid; Protocol B evaluates a separate prescribed parameter set without train/validation refitting.',
            'Assumed shoulder radius (0.18 m causal / 0.20 m legacy); head-tracked coordinates omit exact shoulder orientation.',
            'Macroscopic comparison pairs real ~350-tracked-participant trials against smaller 60-agent synthetic rooms over the middle 60% discharge.',
            'No physical contact force sensors were deployed in HERMES; these data cannot validate injury or crushing thresholds.',
            'Held-out widths belong to the same experimental campaign, not an independent site or population.',
        ],
    )
    output=ROOT/'outputs/empirical';output.mkdir(parents=True,exist_ok=True)
    (output/'hermes_report.json').write_text(json.dumps(report,indent=2,allow_nan=False),encoding='utf-8')
    plot_report(report)
    print(json.dumps(dict(
        legacy_selected=best,
        causal_calibration=causal_best,
        causal_validation=causal_validation,
        macroscopic_mape_pct=macro['mean_abs_pct_error'],
    ),indent=2))


def plot_report(report):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    cv = report.get('causal_validation') or report['validation']
    mf = report.get('macroscopic_flow', {}).get('runs', [])
    fig, axes = plt.subplots(1, 2 if mf else 1, figsize=(11.5 if mf else 8, 4.6))
    ax1 = axes[0] if mf else axes
    x = np.arange(len(cv))
    w = 0.20
    series = (
        ('rmse_m', 'Calibrated causal SFM', '#007e73'),
        ('uncalibrated_panic_rmse_m', 'Uncalibrated HFV (panic)', '#c4423e'),
        ('constant_velocity_rmse_m', 'Constant velocity', '#2369a4'),
        ('stationary_rmse_m', 'Stationary', '#8493a2'),
    )
    present = [(k, lbl, col) for k, lbl, col in series if k in cv[0]]
    offsets = np.linspace(-(len(present)-1)/2, (len(present)-1)/2, len(present)) * w
    max_y = 0.0
    for offset, (key, label, color) in zip(offsets, present):
        vals = [r[key] for r in cv]
        max_y = max(max_y, max(vals))
        ax1.bar(x + offset, vals, w, label=label, color=color)
    ax1.set_ylim(0.0, max(0.3, max_y * 1.28))
    ax1.set_xticks(x, [r['run'] for r in cv])
    ax1.set_ylabel('Position RMSE at 0.5 s (m)')
    ax1.set_title('A. Causal past-only local forecast (held-out widths)')
    ax1.spines[['top', 'right']].set_visible(False)
    ax1.legend(frameon=False, fontsize=8, loc='upper center', ncol=2)
    ax1.grid(axis='y', alpha=0.2)
    ax1.set_axisbelow(True)

    if mf:
        ax2 = axes[1]
        widths = [r['width_m'] for r in mf]
        ax2.plot(widths, [r['observed_flow_ped_s'] for r in mf], 'o-', color='#2369a4', linewidth=2, label='HERMES observed (q20–q80)')
        sim_means = [r['simulated_flow_ped_s'] for r in mf]
        sim_sds = [r.get('simulated_flow_sd', 0.0) for r in mf]
        ax2.errorbar(widths, sim_means, yerr=sim_sds, fmt='s--', color='#007e73', linewidth=2, capsize=3,
                     label='Simulated SFM throat (mean ± SD)')
        ax2.set_xlabel('Bottleneck exit width b (m)')
        ax2.set_ylabel('Steady-state flow Q (ped/s)')
        ax2.set_title(f"B. Macroscopic flow scaling (MAPE {report['macroscopic_flow']['mean_abs_pct_error']:.1f}%)")
        ax2.spines[['top', 'right']].set_visible(False)
        ax2.legend(frameon=False, fontsize=8)
        ax2.grid(alpha=0.2)
        ax2.set_axisbelow(True)

    fig.text(0.02, 0.01, 'Source: Forschungszentrum Jülich HERMES · doi:10.34735/ped.2009.6 · 16 Hz · CC BY 4.0 · no contact-force measurements', fontsize=7.5, color='#546e7a')
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    fig.savefig(ROOT/'outputs/empirical/hermes_validation.png', dpi=200)
    plt.close(fig)


if __name__=='__main__':
    main()
