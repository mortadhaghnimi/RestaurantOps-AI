import numpy as np

from restaurantops.cv.tracker import AnonymousTracker


def test_tracker_assigns_stable_ids():
    tr = AnonymousTracker(min_hits=1, track_activation_threshold=0.1)
    box = np.array([[10, 10, 50, 80]], dtype=np.float32)
    conf = np.array([0.9], dtype=np.float32)
    cls = np.array([0], dtype=np.int32)

    a = tr.update(box, conf, cls)
    assert len(a.tracker_id) == 1
    tid = int(a.tracker_id[0])

    box2 = box + np.array([[2, 1, 2, 1]], dtype=np.float32)
    b = tr.update(box2, conf, cls)
    assert int(b.tracker_id[0]) == tid


def test_tracker_handles_empty():
    tr = AnonymousTracker()
    out = tr.update(
        np.zeros((0, 4), dtype=np.float32),
        np.zeros((0,), dtype=np.float32),
        np.zeros((0,), dtype=np.int32),
    )
    assert len(out.xyxy) == 0
