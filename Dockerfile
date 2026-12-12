# CPU-oriented API image for Compose / Azure / Kind.
# Local CUDA stays on the host (.venv-cuda) — do not bake GPU torch into this image.
FROM python:3.12-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 \
    libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml README.md ./
COPY src ./src
COPY configs ./configs

# Pin CPU torch before ultralytics can pull CUDA wheels; keep numpy in project range.
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir torch torchvision --index-url https://download.pytorch.org/whl/cpu \
    && pip install --no-cache-dir "numpy>=1.26.0,<2.2.0" \
    && pip install --no-cache-dir -e .

ENV APP_ENV=production \
    SYNTHETIC_DEMO=true \
    INFERENCE_DEVICE=cpu \
    DATABASE_URL=sqlite:///./data/restaurantops.db

EXPOSE 8000
CMD ["uvicorn", "restaurantops.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
