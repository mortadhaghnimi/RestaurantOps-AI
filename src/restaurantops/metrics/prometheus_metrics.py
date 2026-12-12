"""Prometheus metrics exposition for inference and API."""

from __future__ import annotations

from prometheus_client import Counter, Gauge, Histogram, make_asgi_app

REQUESTS = Counter(
    "restaurantops_http_requests_total",
    "HTTP requests",
    ["method", "endpoint", "status"],
)
INFERENCE_LATENCY = Histogram(
    "restaurantops_inference_latency_ms",
    "Detector inference latency in milliseconds",
    buckets=(5, 10, 20, 50, 100, 200, 500, 1000, 2000),
)
E2E_LATENCY = Histogram(
    "restaurantops_e2e_latency_ms",
    "End-to-end detect+track+events latency in milliseconds",
    buckets=(5, 10, 20, 50, 100, 200, 500, 1000, 2000),
)
PIPELINE_FPS = Gauge("restaurantops_processed_fps", "Processed frames per second")
CAMERA_FPS = Gauge("restaurantops_camera_fps", "Camera frames received per second")
OCCUPANCY_PCT = Gauge(
    "restaurantops_occupancy_pct",
    "Current dining-table occupancy percent (excludes entrance/non-table zones)",
)


def setup_metrics() -> None:
    return None


metrics_app = make_asgi_app()
