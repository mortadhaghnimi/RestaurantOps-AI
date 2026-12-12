import numpy as np

from restaurantops.cv.rois import bbox_roi_iou, person_associated_with_table, point_in_polygon


def test_point_in_polygon_center():
    poly = np.array([[0, 0], [100, 0], [100, 100], [0, 100]], dtype=np.float32)
    assert point_in_polygon(50, 50, poly) is True
    assert point_in_polygon(150, 50, poly) is False


def test_bbox_roi_iou_overlap():
    poly = np.array([[0, 0], [100, 0], [100, 100], [0, 100]], dtype=np.float32)
    iou = bbox_roi_iou(np.array([50, 50, 150, 150], dtype=np.float32), poly)
    assert 0.1 < iou < 0.5


def test_person_associated_footpoint():
    poly = np.array([[0, 0], [200, 0], [200, 200], [0, 200]], dtype=np.float32)
    # footpoint at bottom-center (100, 180) inside
    box = np.array([80, 100, 120, 180], dtype=np.float32)
    assert person_associated_with_table(box, poly) is True
