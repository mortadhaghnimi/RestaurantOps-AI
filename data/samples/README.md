# Sample media

Place licensed or consent-based video files here for offline evaluation.

- Do **not** commit real restaurant CCTV without explicit written consent.
- Prefer synthetic demo mode (`video.source: synthetic`) for development.
- Supported locally: `.mp4`, `.avi`, `.mkv` via OpenCV.

Example:

```bash
restaurantops-infer --source file --path data/samples/your_clip.mp4 --max-frames 300
```
