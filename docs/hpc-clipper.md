# GVSU Clipper — how to run RestaurantOps benches

Clipper is for **authorized academic experiments only**, not commercial hosting. Respect the **2-hour** job limit.

## 1. Inspect first (required)

```bash
bash hpc/clipper/inspect_cluster.sh | tee hpc/clipper/observed_env.txt
```

Record from the output:

- Available partitions (`sinfo`)
- GPU type strings for `--gres`
- Module names for Python / CUDA

**Do not submit `job_bench.sbatch` until `#SBATCH --partition` and `--gres` match observed values.**

## 2. Edit and submit

```bash
# edit placeholders in hpc/clipper/job_bench.sbatch
mkdir -p logs
sbatch hpc/clipper/job_bench.sbatch
squeue -u $USER
```

The job runs FP32/FP16/ONNX harnesses, multi-stream YOLO stress, and a ~100-minute YOLO soak, leaving margin under 2 hours.

## 3. Collect artifacts

```bash
ls benchmarks/results/
# scp/rsync JSON+CSV+charts back to your laptop
```

## 4. RTX 8000 expectations

On RTX 8000 (48 GB) you can raise `--streams` (e.g. 16,32) and `--imgsz 640` **after** a short calibration job. Start conservatively; measure drops/errors before scaling.
