"""HERMES open-data analysis and held-out local trajectory prediction.

Run python -m src.empirical. Raw files are preserved in their downloaded ZIP.
Evaluation conditions on measured neighbors; it is not free-running validation.
"""
import hashlib
import io
import json
from pathlib import Path
import re
import zipfile
import numpy as np
from src.config import Room, Exit, Physics, SimulationConfig
from src.physics.forces import total_forces
from src.physics.integrator import semi_implicit_euler
from src.simulation import simulate

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT/'data/experimental/hermes'
DOI = 'https://doi.org/10.34735/ped.2009.6'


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


def evaluate_run(run, rows, speed, tau):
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
    for positions,velocities,future,valid in samples(rows):
        target=np.column_stack((np.clip(positions[:,0],left+.22,right-.22),np.full(len(positions),-1.5)))
        direction=target-positions
        direction/=np.maximum(np.linalg.norm(direction,axis=1)[:,None],1e-12)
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


def causal_samples(rows, count=10, fps=16.):
    """Strictly causal samples: backward velocity [t-4, t], forecast [t, t+8].

    Zero future frames are accessed when estimating initial velocity. Window
    selection restricts to active discharge frames between the 10th and 90th
    percentile crossings so pre-signal waiting does not bias approach metrics.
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
        ids = sorted(set(frames[frame - 4]) & set(frames[frame]) & set(frames[frame + 8]))
        if len(ids) < 3:
            continue
        pos = np.array([frames[frame][i] for i in ids])
        # Strictly past-only backward velocity estimate over 0.25 s (4 frames).
        velocity = np.array([(frames[frame][i] - frames[frame - 4][i]) / (4.0 / fps) for i in ids])
        future = np.array([frames[frame + 8][i] for i in ids])
        valid = (pos[:, 1] > 0.6) & (pos[:, 1] < 4.5) & (np.abs(pos[:, 0]) < 2.5)
        if valid.any():
            # Optional intermediate ground truth frames for ADE computation.
            intermediates = {}
            for offset in (2, 4, 6):
                if frame + offset in frames and all(i in frames[frame + offset] for i in ids):
                    intermediates[offset] = np.array([frames[frame + offset][i] for i in ids])
            yield pos, velocity, future, valid, intermediates


def evaluate_causal_run(run, rows, speed, tau, A=2000.0, anisotropy_lambda=1.0, radius=0.18, B=0.08, preloaded_samples=None):
    """Evaluate causal 0.5 s forecasts using past-only initial velocities."""
    room, left, right = _hermes_room(run)
    physics = Physics(tau=tau, A=A, B=B, radius=radius, radius_spread=0.0, anisotropy_lambda=anisotropy_lambda)
    sq_errors, fde_list, ade_list = [], [], []
    baseline_sq, stationary_sq = [], []
    clamped = 0
    steps = 125
    dt = 0.5 / steps
    sample_iter = preloaded_samples if preloaded_samples is not None else causal_samples(rows, count=8)
    for positions, velocities, future, valid, intermediates in sample_iter:
        target = np.column_stack((np.clip(positions[:, 0], left + radius + 0.02, right - radius - 0.02),
                                  np.full(len(positions), -1.5)))
        prediction = positions + [6, 8]
        predicted_velocity = velocities.copy()
        snapshots = {}
        for s in range(1, steps + 1):
            delta = target + [6, 8] - prediction
            directions = delta / np.maximum(np.linalg.norm(delta, axis=1)[:, None], 1e-12)
            force = total_forces(prediction, predicted_velocity, np.full(len(positions), radius),
                                 room, physics, speed, directions)
            prediction, predicted_velocity, caps = semi_implicit_euler(
                prediction, predicted_velocity, force.total, physics.mass, dt, physics.max_speed)
            clamped += caps
            if s == 31:
                snapshots[2] = prediction - [6, 8]
            elif s == 62:
                snapshots[4] = prediction - [6, 8]
            elif s == 94:
                snapshots[6] = prediction - [6, 8]
        end_pred = prediction - [6, 8]
        err = end_pred[valid] - future[valid]
        sq_errors.extend(np.sum(err * err, axis=1).tolist())
        fde_list.extend(np.linalg.norm(err, axis=1).tolist())
        step_dists = [np.linalg.norm(err, axis=1)]
        for offset in (2, 4, 6):
            if offset in intermediates and offset in snapshots:
                step_dists.append(np.linalg.norm(snapshots[offset][valid] - intermediates[offset][valid], axis=1))
        ade_list.extend(np.mean(np.vstack(step_dists), axis=0).tolist())
        b_err = positions[valid] + 0.5 * velocities[valid] - future[valid]
        s_err = positions[valid] - future[valid]
        baseline_sq.extend(np.sum(b_err * b_err, axis=1).tolist())
        stationary_sq.extend(np.sum(s_err * s_err, axis=1).tolist())
    return dict(
        n_predictions=len(sq_errors),
        clamped_updates=int(clamped),
        rmse_m=float(np.sqrt(np.mean(sq_errors))) if sq_errors else None,
        ade_m=float(np.mean(ade_list)) if ade_list else None,
        fde_m=float(np.mean(fde_list)) if fde_list else None,
        constant_velocity_rmse_m=float(np.sqrt(np.mean(baseline_sq))) if baseline_sq else None,
        stationary_rmse_m=float(np.sqrt(np.mean(stationary_sq))) if stationary_sq else None,
    )


def macroscopic_flow_benchmark(runs, speed=1.35, tau=0.45, A=350.0, B=0.10,
                               anisotropy_lambda=0.25, radius=0.20, n_agents=60, duration=30.0):
    """Compare observed HERMES steady-state bottleneck flow Q(b) vs simulated flow.

    Uses the middle 60% of crossing times (q20 to q80) to avoid start/end
    transients on both real and synthetic bottleneck discharges.
    """
    records = []
    physics = Physics(mass=75.0, tau=tau, A=A, B=B, k=120000.0, kappa=120000.0,
                      radius=radius, radius_spread=0.02, anisotropy_lambda=anisotropy_lambda)
    for run, rows in runs:
        width = float(run['parameter']['b_Exit [m]'])
        obs_times = observed_crossings(rows)
        q20, q80 = np.quantile(obs_times, [0.20, 0.80])
        n_obs_mid = int(np.count_nonzero((np.asarray(obs_times) >= q20) & (np.asarray(obs_times) <= q80)))
        q_obs = float(n_obs_mid / max(q80 - q20, 1e-9))
        js_obs = float(q_obs / width)
        # Paired synthetic bottleneck hall matching HERMES opening width.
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
        )
        cfg = SimulationConfig(
            n_agents=n_agents,
            desired_speed=speed,
            dt=0.003,
            duration=duration,
            sample_interval=0.5,
            seed=7,
            method='euler',
            speed_spread=0.12,
            physics=physics,
            room=room,
        )
        res = simulate(cfg, record=False)
        sim_times = res.exit_times
        if len(sim_times) >= 15:
            sq20, sq80 = np.quantile(sim_times, [0.20, 0.80])
            n_sim_mid = int(np.count_nonzero((np.asarray(sim_times) >= sq20) & (np.asarray(sim_times) <= sq80)))
            q_sim = float(n_sim_mid / max(sq80 - sq20, 1e-9))
        else:
            q_sim = float(res.metrics['mean_flow_rate'])
        js_sim = float(q_sim / width)
        rel_err = float(100.0 * (q_sim - q_obs) / max(q_obs, 1e-9))
        records.append(dict(
            run=run['run_name'],
            width_m=width,
            split='train' if run['run_name'] in ('ao-240-400', 'ao-360-400', 'ao-500-400') else 'validation',
            observed_flow_ped_s=q_obs,
            observed_specific_flow=js_obs,
            simulated_flow_ped_s=q_sim,
            simulated_specific_flow=js_sim,
            relative_error_pct=rel_err,
            sim_evacuated=int(res.metrics['evacuated']),
            sim_agents=int(n_agents),
            sim_censored=bool(res.metrics['censored']),
        ))
    mape = float(np.mean([abs(r['relative_error_pct']) for r in records]))
    return dict(
        parameters=dict(speed=speed, tau=tau, A=A, B=B, anisotropy_lambda=anisotropy_lambda, radius=radius, n_agents=n_agents, duration=duration),
        method='Middle 60% steady-state discharge (q20–q80) of real HERMES runs vs paired synthetic bottleneck hall.',
        runs=records,
        mean_abs_pct_error=mape,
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
    history=[]
    for speed in (1.,1.3,1.6):
        for tau in (.3,.5,.8):
            scores=[evaluate_run(r,rows,speed,tau) for r,rows in runs if r['run_name'] in train_names]
            history.append(dict(speed=speed,tau=tau,training_rmse_m=float(np.mean([s['rmse_m'] for s in scores]))))
    best=min(history,key=lambda r:r['training_rmse_m'])
    validation=[dict(run=r['run_name'],**evaluate_run(r,rows,best['speed'],best['tau'])) for r,rows in runs if r['run_name'] in val_names]

    # Protocol A: Causal past-only local forecast & anisotropic calibration (pre-cached samples)
    cached_causal = {r['run_name']: list(causal_samples(rows, count=8)) for r, rows in runs}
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
            uncalibrated_panic_rmse_m=panic['rmse_m'],
            uncalibrated_panic_clamped=panic['clamped_updates'],
            constant_velocity_rmse_m=cal['constant_velocity_rmse_m'],
            stationary_rmse_m=cal['stationary_rmse_m'],
        ))

    # Protocol B: Macroscopic bottleneck specific-flow scaling
    macro = macroscopic_flow_benchmark(runs)

    report=dict(
        source=DOI,license='CC BY 4.0',fps=16,coordinate_conversion='cm to m',
        zip_sha256=hashlib.sha256((DATA/'trajectories.zip').read_bytes()).hexdigest(),
        summaries=summaries,
        parameter_search=history,
        selected=best,
        validation=validation,
        causal_search=causal_history,
        causal_calibration=causal_best,
        causal_validation=causal_validation,
        macroscopic_flow=macro,
        method='Dual protocol: (A) causal past-only 0.5 s local forecast (0.25 s backward velocity, active discharge q10–q90) and (B) macroscopic steady-state Q(b) scaling (q20–q80). Legacy centered-velocity results retained for audit.',
        limitations=[
            'Local forecasts condition on measured initial neighbors inside the camera window, not full free-running trajectories.',
            'Over a 0.5 s window, human momentum makes constant-velocity extrapolation a very strong short-horizon baseline.',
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
    for offset, (key, label, color) in zip(offsets, present):
        ax1.bar(x + offset, [r[key] for r in cv], w, label=label, color=color)
    ax1.set_xticks(x, [r['run'] for r in cv])
    ax1.set_ylabel('Position RMSE at 0.5 s (m)')
    ax1.set_title('A. Causal past-only local forecast (held-out widths)')
    ax1.spines[['top', 'right']].set_visible(False)
    ax1.legend(frameon=False, fontsize=8)
    ax1.grid(axis='y', alpha=0.2)
    ax1.set_axisbelow(True)

    if mf:
        ax2 = axes[1]
        widths = [r['width_m'] for r in mf]
        ax2.plot(widths, [r['observed_flow_ped_s'] for r in mf], 'o-', color='#2369a4', linewidth=2, label='HERMES observed (q20–q80)')
        ax2.plot(widths, [r['simulated_flow_ped_s'] for r in mf], 's--', color='#007e73', linewidth=2, label='Simulated SFM (anisotropic)')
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
