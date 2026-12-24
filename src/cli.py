r"""Command-line entry points for simulation, experiments, figures and the server.

All numerical arguments use SI units. JSON room files expose geometric inputs;
strict validation turns unsupported states into readable parser errors. Artifact
paths are explicit so every benchmark can be archived independently.
"""
import argparse
import json
from pathlib import Path
from src import __version__
from src.config import SimulationConfig, Physics, room_from_dict
from src.presets import SCENARIO_PRESETS, PHYSICS_PRESETS, BUILDING_PRESETS
from src.simulation import simulate


def parser():
    r"""Build self-documenting subcommands without importing plotting/server code.

    Shared run arguments mirror SimulationConfig exactly. Optimization budgets
    count differential-evolution generations and population multiplier (3*pop).
    """
    root = argparse.ArgumentParser(description="CrowdSafe-Physics: reproducible SI crowd dynamics")
    root.add_argument("-V", "--version", action="version", version=f"crowdsafe-physics {__version__}")
    commands = root.add_subparsers(dest="command", required=True)
    for name in ("simulate", "benchmark", "optimize"):
        item = commands.add_parser(name, help=f"Run the {name} workflow")
        default_agents = None if name == "simulate" else 60
        default_speed = None if name == "simulate" else 5.0
        default_dt = None if name == "simulate" else 0.0015
        default_duration = None if name == "simulate" else 90.0
        default_seed = None if name == "simulate" else 7
        default_method = None if name == "simulate" else "euler"
        item.add_argument("--agents", type=int, default=default_agents, help="Initial pedestrian count (default: 60)")
        item.add_argument("--speed", type=float, default=default_speed, help="Desired speed in m/s (default: 5.0); benchmark sweeps prescribed speeds")
        item.add_argument("--dt", type=float, default=default_dt, help="Physics timestep in s (default: 0.0015)")
        item.add_argument("--duration", type=float, default=default_duration, help="Observation horizon in s (default: 90.0)")
        item.add_argument("--seed", type=int, default=default_seed, help="RNG seed (default: 7)")
        item.add_argument("--method", choices=("euler", "verlet"), default=default_method, help="Integrator (default: euler)")
        item.add_argument("--room", type=Path, help="Custom room JSON")
        item.add_argument("--output", type=Path, default=Path("outputs"))
        if name == "simulate":
            item.add_argument("--preset", choices=sorted(SCENARIO_PRESETS), help="Load curated scenario preset")
        if name != "simulate":
            item.add_argument("--iterations", type=int, default=3)
            item.add_argument("--population", type=int, default=4)
            item.add_argument("--train-seeds", type=int, nargs="+", default=[7, 11])
        if name == "benchmark":
            item.add_argument("--seeds", type=int, nargs="+", default=[19, 23, 31])
    commands.add_parser("presets", help="List curated scenario, physics and building presets as JSON")
    commands.add_parser("empirical", help="Recompute the dual-protocol HERMES empirical validation report")
    plots = commands.add_parser("plots", help="Render four 300-DPI benchmark figures")
    plots.add_argument("--output", type=Path, default=Path("outputs"))
    serve = commands.add_parser("serve", help="Launch the interactive local Canvas laboratory")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    return root


def main(argv=None):
    r"""Dispatch a reproducible command and print actual metrics as strict JSON.

    Simulation and optimization save measurements before printing success.
    Benchmark also produces plots; the independent plots command regenerates
    them solely from stored artifacts without rerunning expensive physics.
    """
    command_parser = parser()
    args = command_parser.parse_args(argv)
    try:
        if args.command == "serve":
            import uvicorn
            uvicorn.run("src.visualization.web_app:app", host=args.host, port=args.port)
            return
        if args.command == "presets":
            summary = {
                "scenarios": {k: {"title": v["title"], "category": v["category"], "description": v["description"]}
                              for k, v in SCENARIO_PRESETS.items()},
                "physics": {k: {"title": v["title"], "reference": v["reference"]}
                            for k, v in PHYSICS_PRESETS.items()},
                "buildings": {k: {"title": v["title"], "description": v["description"]}
                              for k, v in BUILDING_PRESETS.items()},
            }
            print(json.dumps(summary, indent=2))
            return
        if args.command == "empirical":
            from src.empirical import main as empirical_main
            empirical_main()
            return
        if args.command == "plots":
            from src.visualization.scientific_plots import generate_plots
            print("\n".join(generate_plots(args.output)))
            return
        if args.command == "simulate" and args.preset:
            preset = SCENARIO_PRESETS[args.preset]["controls"]
            phys = Physics(
                mass=preset["mass"], tau=preset["tau"], A=preset["A"], B=preset["B"],
                k=preset["k"], kappa=preset["kappa"], radius=preset["radius"],
                radius_spread=preset["radius_spread"], risk_threshold=preset["risk_threshold"],
                anisotropy_lambda=preset["anisotropy_lambda"],
            )
            parameters = dict(
                n_agents=preset["crowd"], desired_speed=preset["speed"], dt=preset["dt"],
                duration=preset["duration"], seed=preset["seed"], method=preset["method"],
                speed_spread=preset["speed_spread"], pre_movement_max=preset["pre_movement_max"],
                movement_model=preset["movement_model"], group_size=preset["group_size"],
                cohesion=preset["cohesion"], congestion_weight=preset["congestion_weight"],
                physics=phys,
            )
            if preset.get("room") is not None:
                parameters["room"] = room_from_dict(preset["room"])
            if args.agents is not None:
                parameters["n_agents"] = args.agents
            if args.speed is not None:
                parameters["desired_speed"] = args.speed
            if args.dt is not None:
                parameters["dt"] = args.dt
            if args.duration is not None:
                parameters["duration"] = args.duration
            if args.seed is not None:
                parameters["seed"] = args.seed
            if args.method is not None:
                parameters["method"] = args.method
        else:
            parameters = dict(
                n_agents=60 if args.agents is None else args.agents,
                desired_speed=5.0 if args.speed is None else args.speed,
                dt=0.0015 if args.dt is None else args.dt,
                duration=90.0 if args.duration is None else args.duration,
                seed=7 if args.seed is None else args.seed,
                method="euler" if args.method is None else args.method,
            )
        if args.room:
            parameters["room"] = room_from_dict(json.loads(args.room.read_text(encoding="utf-8")))
        config = SimulationConfig(**parameters)
        if args.command == "simulate":
            result = simulate(config)
            result.save(args.output / "data", "simulation")
            print(json.dumps(result.metrics, indent=2, allow_nan=False))
        elif args.command == "optimize":
            from src.optimization.pillar_evolver import optimize_pillar
            result = optimize_pillar(config, args.train_seeds, args.iterations, args.population)
            directory = args.output / "data"
            directory.mkdir(parents=True, exist_ok=True)
            (directory / "optimization.json").write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
            print(json.dumps({key: value for key, value in result.items() if key not in ("history", "baseline_metrics")}, indent=2))
        else:
            from src.experiments import run_benchmark
            from src.visualization.scientific_plots import generate_plots
            run_benchmark(config, args.output, args.seeds, args.train_seeds, args.iterations, args.population)
            print("\n".join(generate_plots(args.output)))
    except (ValueError, OSError) as error:
        command_parser.error(str(error))


if __name__ == "__main__":
    main()
