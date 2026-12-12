#!/usr/bin/env bash
# Inspect GVSU Clipper before selecting partitions/GPUs. Do NOT invent resources.
set -euo pipefail

echo "=== hostname / date ==="
hostname
date

echo "=== modules (if available) ==="
command -v module >/dev/null 2>&1 && module avail 2>&1 | head -n 80 || echo "module system not found"

echo "=== nvidia-smi ==="
nvidia-smi || echo "nvidia-smi unavailable on this node"

echo "=== SLURM info (if available) ==="
command -v sinfo >/dev/null 2>&1 && sinfo -o "%P %G %l %D %c %m" || echo "sinfo unavailable"
command -v squeue >/dev/null 2>&1 && squeue -u "$USER" || true

echo "=== python ==="
python3 --version || true
which python3 || true

echo "=== disk ==="
df -h . | head -n 5

echo "Write observed partition/GPU names into hpc/clipper/observed_env.txt before editing job scripts."
