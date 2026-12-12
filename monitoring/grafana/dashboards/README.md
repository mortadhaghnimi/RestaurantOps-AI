# Grafana dashboards

Import a simple Prometheus dashboard manually after `docker compose up`:

1. Open http://localhost:3000 (admin / admin by default — change it).
2. Add Prometheus datasource `http://prometheus:9090`.
3. Panel ideas:
   - `restaurantops_pipeline_fps`
   - `restaurantops_inference_latency_ms`
   - `restaurantops_occupancy_pct`
   - `restaurantops_http_requests_total`

JSON exports can be dropped in this folder later; Compose already mounts the directory.
