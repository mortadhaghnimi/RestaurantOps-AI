# Windows setup (RTX 3050 Ti)

## Prerequisites

- Python 3.11+ (3.12 tested)
- Node.js 20+
- Git
- Optional: Docker Desktop, CUDA-enabled PyTorch

## 1. Python environment

```powershell
cd <repo-root>
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e ".[dev]"
copy .env.example .env
```

### Optional CUDA PyTorch

Install a CUDA build from https://pytorch.org that matches your driver, **then** reinstall project deps if needed. The app falls back to CPU automatically.

```powershell
# Example only — verify the exact index URL on pytorch.org for your CUDA version
pip install torch torchvision --index-url https://download.pytorch.org/whl/cu124
```

## 2. Run synthetic MVP (no CCTV required)

```powershell
# Terminal A — API (auto-starts synthetic pipeline when SYNTHETIC_DEMO=true)
.\.venv\Scripts\Activate.ps1
restaurantops-api
# or: uvicorn restaurantops.api.main:app --reload --port 8000

# Terminal B — dashboard
cd dashboard
npm install
npm run dev
```

Open http://localhost:5173

## 3. Offline inference CLI

```powershell
restaurantops-infer --max-frames 60 -v
python scripts/benchmark_inference.py --max-frames 100
```

## 4. Docker Compose (optional)

```powershell
docker compose up --build api db prometheus grafana
```

MLflow:

```powershell
docker compose --profile mlops up mlflow
```

## 5. Tests

```powershell
pytest -q
```
