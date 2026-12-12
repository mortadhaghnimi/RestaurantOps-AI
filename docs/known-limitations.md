# Known limitations

1. **Detector license:** Ultralytics YOLOv8 is AGPL-3.0; commercial shipping needs Enterprise licensing or a permissive replacement.
2. **Cleaning / dirty tables:** Only `cleaning_candidate` (inferred). No visual “dirty table” classifier.
3. **Service / wait times:** MVP measures seated dwell / turnover, not waiter response or order readiness.
4. **Tracking:** Anonymous ByteTrack IDs; occlusions and re-entries can remint IDs.
5. **ROI association:** Footpoint + AABB IoU; overlapping tables or standing guests in aisles can mis-assign.
6. **Synthetic demo:** GT boxes test the event engine; they are not detector accuracy.
7. **Auth:** Dev defaults are intentionally weak; rotate secrets before any network exposure.
8. **Forecasting / staffing:** Documented as future work; not implemented in the hot path.
9. **RTSP:** Supported via OpenCV with reconnect, but not soak-tested against production NVRs.
10. **No facial recognition / biometrics / employee scoring** by design.
