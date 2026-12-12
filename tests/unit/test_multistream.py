from restaurantops.cv.multistream import MultiStreamEngine


def test_multistream_gt_scales_without_yolo():
    engine = MultiStreamEngine(
        num_streams=2,
        queue_size=4,
        workers=1,
        use_yolo=False,
        simulated_sources=True,
    )
    summary = engine.run_for_seconds(1.5, frames_per_stream=30)
    assert summary["num_streams"] == 2
    assert summary["frames_processed_total"] > 0
    assert summary["errors_total"] == 0
    assert summary["simulated_sources"] is True


def test_evaluation_gate_logic():
    import importlib.util
    from pathlib import Path

    path = Path(__file__).resolve().parents[2] / "mlops" / "evaluation_gate.py"
    spec = importlib.util.spec_from_file_location("evaluation_gate", path)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    ok = mod.evaluate(
        {
            "detector": "yolo",
            "metrics": {"inference_ms_p95": 40.0, "processed_fps": 10.0},
            "throughput_fps_wall": 10.0,
        },
        {"max_inference_ms_p95": 250.0, "min_processed_fps": 5.0},
    )
    assert ok == []
