import pytest

from restaurantops.cv.device import probe_torch, resolve_device


def test_resolve_device_cpu_forced():
    assert resolve_device("cpu") == "cpu"


def test_torch_probe_structure():
    info = probe_torch()
    assert "cuda_available" in info
    assert "torch_version" in info


@pytest.mark.skipif(
    not probe_torch().get("cuda_available"),
    reason="CUDA PyTorch not available in this environment",
)
def test_cuda_detector_smoke():
    import numpy as np

    from restaurantops.cv.detector import PersonDetector

    det = PersonDetector(device="cuda", imgsz=320, half=True)
    det.warmup(1)
    frame = np.zeros((320, 320, 3), dtype=np.uint8)
    out = det.predict(frame)
    assert out.inference_ms >= 0
    assert det.device == "cuda"
