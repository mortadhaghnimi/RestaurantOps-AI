# Known limitations

1. **License:** The combined RestaurantOps AI project is AGPL-3.0 (see `LICENSE` / `NOTICE`). Network use and distribution require AGPL compliance, including source availability.
2. **Cleaning / dirty tables:** Only `cleaning_candidate` (inferred). No visual “dirty table” classifier.
3. **Service / wait times:** MVP measures seated dwell / turnover, not waiter response or order readiness.
4. **Tracking:** Anonymous ByteTrack IDs; occlusions and re-entries can remint IDs.
5. **ROI association:** Footpoint + AABB IoU; overlapping tables or standing guests in aisles can mis-assign.
6. **Synthetic demo:** GT boxes test the event engine; they are not detector accuracy.
7. **Auth:** Dev defaults are intentionally weak; rotate secrets before any network exposure.
8. **Forecasting / staffing:** Documented as future work; not implemented in the hot path.
9. **RTSP:** Supported via OpenCV with reconnect, but not soak-tested against production NVRs.
10. **No facial recognition / biometrics / employee scoring** by design.
