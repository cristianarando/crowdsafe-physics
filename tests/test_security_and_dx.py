"""CLI, packaging, web security, XSS escaping, and plot-generation tests."""
import json
import subprocess
import sys
from pathlib import Path
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
import pytest

from src import __version__
from src.cli import main as cli_main
from src.config import SimulationConfig
from src.simulation import simulate
from src.visualization.web_app import app


def test_cli_version_presets_and_equals_overrides(capsys, tmp_path):
    with pytest.raises(SystemExit) as exc:
        cli_main(["--version"])
    assert exc.value.code == 0
    assert __version__ in capsys.readouterr().out

    cli_main(["presets"])
    presets = json.loads(capsys.readouterr().out)
    assert "scenarios" in presets and "physics" in presets and "buildings" in presets

    out_dir = tmp_path / "preset-run"
    cli_main([
        "simulate", "--preset", "hfv_canonical_room",
        "--agents=6", "--speed=1.5", "--duration=0.03", "--method", "verlet",
        "--output", str(out_dir),
    ])
    metrics = json.loads(capsys.readouterr().out)
    assert metrics["n_agents"] == 6
    saved = json.loads((out_dir / "data" / "simulation.json").read_text(encoding="utf-8"))
    assert saved["config"]["method"] == "verlet"
    assert saved["config"]["desired_speed"] == 1.5


def test_security_headers_and_websocket_origin_enforcement():
    with TestClient(app) as client:
        res = client.get("/")
        assert res.status_code == 200
        assert res.headers.get("x-content-type-options") == "nosniff"
        assert res.headers.get("x-frame-options") == "SAMEORIGIN"
        assert res.headers.get("referrer-policy") == "no-referrer"

        health = client.get("/health").json()
        assert health["version"] == __version__

        # Cross-site WebSocket origin must be rejected with code 1008.
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect("/ws", headers={"origin": "https://evil.example"}):
                pass

        # Same-host localhost origin must succeed.
        with client.websocket_connect("/ws", headers={"origin": "http://127.0.0.1:8000"}) as ws:
            init = ws.receive_json()
            assert "positions" in init


def test_export_cad_bounds_and_study_strict_int_validation():
    with TestClient(app) as client:
        huge = client.post("/api/export-cad", json={"format": "svg", "room": {"width": 1_000_000, "height": 1_000_000}})
        assert huge.status_code == 422

        bad_state = client.post("/api/export-cad", json={"format": "svg", "state": {"positions": [[1, 1]] * 600}})
        assert bad_state.status_code == 422

        bad_samples = client.post("/api/studies", json={
            "mode": "sensitivity", "controls": {"crowd": 4, "duration": 1.0, "dt": 0.003},
            "bounds": {"speed": [1, 2]}, "seeds": [7], "samples": 8.5,
        })
        assert bad_samples.status_code == 422

        bad_bool = client.post("/api/studies", json={
            "mode": "monte_carlo", "controls": {"crowd": 4, "duration": 1.0, "dt": 0.003},
            "seeds": [7, 11, 19, 23], "minimum": True, "half_width": 0.5,
        })
        assert bad_bool.status_code == 422

        corrupt = client.get("/api/studies/" + "a" * 32)
        assert corrupt.status_code in (404, 422)


def test_scientific_plots_smoke(tmp_path):
    from src.visualization.scientific_plots import generate_plots
    data = tmp_path / "data"
    data.mkdir(parents=True)
    run = simulate(SimulationConfig(n_agents=4, duration=0.3, dt=0.003, seed=7))
    run.save(data, "baseline")
    run.save(data, "optimized")
    run.save(data, "speed_5_seed_7")
    run.save(data, "optimized_seed_7")
    stat = {
        "t90": {"mean": None, "sd": 0.0},
        "peak_pressure": {"mean": run.metrics["peak_pressure"], "sd": 0.0},
    }
    summary = {
        "evaluation_seeds": [7],
        "speed_experiment": {"1.0": stat, "5.0": stat},
    }
    (data / "benchmark_summary.json").write_text(json.dumps(summary), encoding="utf-8")
    paths = generate_plots(tmp_path)
    assert len(paths) == 4
    for p in paths:
        assert Path(p).is_file() and Path(p).stat().st_size > 1000


def test_quick_reproducibility_script_determinism(tmp_path):
    out_dir = tmp_path / "quick"
    script = Path(__file__).resolve().parents[1] / "examples" / "reproduce_quick.py"
    cfg = tmp_path / "cfg.json"
    cfg.write_text(json.dumps({
        "room": {"width": 8.0, "height": 8.0, "exit_width": 1.2, "pillars": []},
        "pillar": {"x": 6.1, "y": 4.45, "radius": 0.4},
        "n_agents": 8,
        "desired_speed": 2.5,
        "dt": 0.003,
        "duration": 2.0,
        "method": "euler",
        "seeds": [7],
    }), encoding="utf-8")
    proc = subprocess.run(
        [sys.executable, str(script), "--config", str(cfg), "--output", str(out_dir)],
        capture_output=True, text=True, check=True,
    )
    payload = json.loads((out_dir / "quick_experiment.json").read_text(encoding="utf-8"))
    assert payload["deterministic_replay_match"] is True
    assert payload["software_version"] == __version__
    assert "deterministic_replay_match" in proc.stdout
