from restaurantops.cv.pipeline import InferencePipeline
from restaurantops.synthetic.demo_generator import SyntheticVideoSource


def test_synthetic_pipeline_produces_insights():
    src = SyntheticVideoSource(fps=20, max_frames=40)
    # Disable sleep for faster test by overriding frames consumption via max_frames
    # Patch sleep away by setting high fps and running process_frame directly
    pipe = InferencePipeline(
        source=src,
        use_synthetic_detections=True,
    )
    # Avoid real-time sleep: manually iterate rendered frames
    pipe.setup()
    insights = []
    for i in range(30):
        # Re-render without sleeping
        t = i / 20.0
        image, xyxy, conf = src._render(t)
        import time

        from restaurantops.cv.video_source import FramePacket

        packet = FramePacket(
            frame_id=i,
            timestamp=time.time() + t,
            image_bgr=image,
            source="synthetic",
            width=src.width,
            height=src.height,
        )
        # Cache GT for pipeline
        src._gt_boxes = [xyxy, conf]
        insight = pipe.process_frame(packet)
        if insight:
            insights.append(insight)

    assert len(insights) > 5
    assert insights[-1].person_count >= 1
    assert len(insights[-1].tables) >= 5
    assert insights[-1].table_count == 5
    metrics = pipe.metrics.summary()
    assert metrics["frames_processed"] > 0
