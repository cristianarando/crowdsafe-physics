"""Lightweight reproducible experiment runnable in seconds on a standard laptop.

Compares a baseline 8x8 m bottleneck (1.0 m exit) against an asymmetric relief
pillar across two paired seeds, verifies bitwise determinism across repeated
runs of the same seed, computes bounded Voronoi personal-space density, and
writes machine-readable JSON results.

Usage:
    python examples/reproduce_quick.py --output outputs/reproduce-quick
"""
from __future__ import annotations

import argparse
import hashlib
import json
import platform
import time
from dataclasses import replace
from pathlib import Path

import numpy as np

from src import __version__
from src.analytics.voronoi import compute_voronoi_cells
from src.config import Pillar, SimulationConfig, room_from_dict
from src.simulation import Simulation, simulate


def _run_digest(metrics: dict, exit_times: list[float]) -> str:
    payload = json.dumps({"metrics": metrics, "exit_times": exit_times}, sort_keys=True, allow_nan=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def run_quick_experiment(config_path: Path, output_dir: Path) -> dict:
    t0 = time.perf_counter()
    spec = json.loads(config_path.read_text(encoding="utf-8"))
    base_room = room_from_dict(spec["room"])
    pillar = Pillar(**spec["pillar"])
    pillar_room = replace(base_room, pillars=(pillar,))

    base_cfg = SimulationConfig(
        n_agents=int(spec["n_agents"]),
        desired_speed=float(spec["desired_speed"]),
        dt=float(spec["dt"]),
        duration=float(spec["duration"]),
        method=str(spec.get("method", "euler")),
        seed=int(spec["seeds"][0]),
        room=base_room,
    )

    # Check initial bounded Voronoi density stats for seed 0.
    init_engine = Simulation(base_cfg, record=False)
    vor_dens, vor_areas, _ = compute_voronoi_cells(
        init_engine.positions, base_room.width, base_room.height, max_radius=1.2
    )

    results = {"baseline": [], "asymmetric_pillar": []}
    for label, room in (("baseline", base_room), ("asymmetric_pillar", pillar_room)):
        for seed in spec["seeds"]:
            cfg = replace(base_cfg, room=room, seed=int(seed))
            res = simulate(cfg, record=False)
            results[label].append({
                "seed": int(seed),
                "digest": _run_digest(res.metrics, res.exit_times),
                "evacuated": res.metrics["evacuated"],
                "censored": res.metrics["censored"],
                "t50": res.metrics["t50"],
                "t90": res.metrics["t90"],
                "rmet_s": res.metrics["restricted_mean_evacuation_time"],
                "peak_pressure_n_m": res.metrics["peak_pressure"],
                "mean_pressure_n_m": res.metrics["mean_pressure"],
                "specific_flow_ped_m_s": res.metrics["specific_flow_rate"],
                "fruin_los": res.metrics["fruin_los"],
                "velocity_clamp_count": res.metrics["velocity_clamp_count"],
                "max_pair_overlap_m": res.metrics["max_pair_overlap"],
            })

    # Verify strict determinism on seed 0 of baseline.
    repeat_res = simulate(base_cfg, record=False)
    repeat_digest = _run_digest(repeat_res.metrics, repeat_res.exit_times)
    deterministic = repeat_digest == results["baseline"][0]["digest"]

    base_peak = float(np.mean([r["peak_pressure_n_m"] for r in results["baseline"]]))
    opt_peak = float(np.mean([r["peak_pressure_n_m"] for r in results["asymmetric_pillar"]]))
    base_rmet = float(np.mean([r["rmet_s"] for r in results["baseline"]]))
    opt_rmet = float(np.mean([r["rmet_s"] for r in results["asymmetric_pillar"]]))

    summary = {
        "schema_version": 1,
        "software_version": __version__,
        "python": platform.python_version(),
        "platform": platform.platform(),
        "config": spec,
        "elapsed_s": round(time.perf_counter() - t0, 3),
        "deterministic_replay_match": bool(deterministic),
        "initial_voronoi": {
            "mean_density_ped_m2": float(np.mean(vor_dens)),
            "max_density_ped_m2": float(np.max(vor_dens)),
            "mean_cell_area_m2": float(np.mean(vor_areas)),
        },
        "runs": results,
        "comparison_means": {
            "baseline_peak_pressure_n_m": base_peak,
            "pillar_peak_pressure_n_m": opt_peak,
            "peak_pressure_change_pct": float(100.0 * (opt_peak - base_peak) / max(base_peak, 1e-12)),
            "baseline_rmet_s": base_rmet,
            "pillar_rmet_s": opt_rmet,
            "rmet_change_pct": float(100.0 * (opt_rmet - base_rmet) / max(base_rmet, 1e-12)),
        },
        "disclaimer": (
            "Exploratory research demonstration using soft-disk HFV mechanics. "
            "Not a certified life-safety evaluation or injury predictor."
        ),
    }

    output_dir.mkdir(parents=True, exist_ok=True)
    out_file = output_dir / "quick_experiment.json"
    out_file.write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Run lightweight CrowdSafe-Physics reproducibility experiment")
    parser.add_argument(
        "--config",
        type=Path,
        default=Path(__file__).resolve().parent / "configs" / "quick_bottleneck.json",
    )
    parser.add_argument("--output", type=Path, default=Path("outputs/reproduce-quick"))
    args = parser.parse_args()
    summary = run_quick_experiment(args.config, args.output)
    print(json.dumps(summary, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
