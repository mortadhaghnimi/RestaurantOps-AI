# CUDA environment (isolated)

The default `.venv` may be CPU-only. Use a separate `.venv-cuda` so the CPU environment stays intact.

## Windows (RTX 3050 Ti)

```powershell
cd <repo-root>
python -m venv .venv-cuda
.\.venv-cuda\Scripts\Activate.ps1
python -m pip install -U pip
pip install torch torchvision --index-url https://download.pytorch.org/whl/cu124
pip install -e ".[dev,onnx,mlops]"
python -c "import torch; print(torch.__version__, torch.cuda.is_available(), torch.cuda.get_device_name(0))"
```

Verified locally: `torch 2.6.0+cu124` with `cuda True` on RTX 3050 Ti (driver 610.91).

## Run GPU benches

```powershell
.\.venv-cuda\Scripts\Activate.ps1
python scripts/bench_harness.py --frames 100 --device cuda --tag local3050_fp32
python scripts/bench_harness.py --frames 100 --device cuda --fp16 --tag local3050_fp16
python scripts/export_onnx.py --imgsz 416
python scripts/bench_harness.py --frames 80 --device cuda --backend onnx --tag local3050_onnx
python scripts/bench_multistream.py --streams 1,2,4,8 --seconds 15 --yolo --device cuda --fp16
python scripts/plot_benchmarks.py
```

## Clipper

1. Upload/sync repo  
2. `bash hpc/clipper/inspect_cluster.sh` → record partition/GPU names  
3. Edit `#SBATCH` lines in `hpc/clipper/job_bench.sbatch`  
4. `sbatch hpc/clipper/job_bench.sbatch`  
Respect the **2-hour** job limit (soak leaves margin).

## Colab

Open `notebooks/RestaurantOps_Colab_Bench.ipynb` with a GPU runtime.

## TensorRT

Optional Linux export: `python scripts/export_onnx.py --tensorrt`  
On Windows laptops TensorRT is often unavailable — record `tensorrt_error` rather than fabricating engines.
