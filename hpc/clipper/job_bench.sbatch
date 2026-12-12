#!/usr/bin/env bash
#SBATCH --job-name=resto-bench
#SBATCH --output=logs/resto_bench_%j.out
#SBATCH --error=logs/resto_bench_%j.err
#SBATCH --time=01:50:00
# IMPORTANT: set --partition / --gres AFTER running inspect_cluster.sh on Clipper.
# Example placeholders (REPLACE with observed values):
#SBATCH --partition=REPLACE_PARTITION
#SBATCH --gres=gpu:REPLACE_GPU_TYPE:1
#SBATCH --cpus-per-task=8
#SBATCH --mem=32G

set -euo pipefail
mkdir -p logs benchmarks/results

echo "Job start $(date) on $(hostname)"
nvidia-smi || true

# Load modules discovered via inspect_cluster.sh — examples only:
# module load python/3.11 cuda/12.1

python3 -m venv .venv-hpc
source .venv-hpc/bin/activate
python -m pip install -U pip
# Install CUDA torch matching the node CUDA module (adjust index URL):
pip install torch torchvision --index-url https://download.pytorch.org/whl/cu124
pip install -e ".[dev,onnx,mlops]"

python -c "import torch; print('cuda', torch.cuda.is_available(), torch.cuda.get_device_name(0) if torch.cuda.is_available() else None)"

# Fair local-protocol benches
python scripts/bench_harness.py --frames 200 --imgsz 416 --device cuda --tag clipper_fp32
python scripts/bench_harness.py --frames 200 --imgsz 416 --device cuda --fp16 --tag clipper_fp16
python scripts/export_onnx.py --imgsz 416 || true
python scripts/bench_harness.py --frames 120 --imgsz 416 --device cuda --backend onnx --tag clipper_onnx || true
python scripts/bench_multistream.py --streams 1,2,4,8 --seconds 30 --yolo --device cuda --fp16 --tag clipper_ms

# Leave ~10+ minutes margin under 2h allocation for soak
python scripts/gpu_soak.py --minutes 100 --device cuda --fp16 --out benchmarks/results/clipper_gpu_soak.json

echo "Job end $(date)"
