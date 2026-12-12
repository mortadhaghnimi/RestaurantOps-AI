#!/usr/bin/env python3
"""Generate comparison charts from comparison_master.csv / multistream_master.csv."""

from __future__ import annotations

import argparse
from pathlib import Path

from restaurantops.config import project_root


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", default="benchmarks/results/charts")
    args = parser.parse_args()
    root = project_root()
    out = Path(args.out_dir)
    if not out.is_absolute():
        out = root / out
    out.mkdir(parents=True, exist_ok=True)

    try:
        import matplotlib.pyplot as plt
        import pandas as pd
    except ImportError as exc:
        raise SystemExit(f"matplotlib/pandas required: {exc}") from exc

    master = root / "benchmarks" / "results" / "comparison_master.csv"
    if master.exists():
        df = pd.read_csv(master)
        if not df.empty and "throughput_fps_wall" in df.columns:
            fig, ax = plt.subplots(figsize=(8, 4))
            labels = [
                f"{r.backend}|{'fp16' if r.fp16 in (True, 'True', 1) else 'fp32'}"
                for r in df.itertuples()
            ]
            ax.bar(labels, df["throughput_fps_wall"].astype(float))
            ax.set_ylabel("Throughput FPS (wall)")
            ax.set_title("Detector throughput by backend/precision")
            ax.tick_params(axis="x", rotation=30)
            fig.tight_layout()
            fig.savefig(out / "throughput_comparison.png", dpi=140)
            plt.close(fig)

            fig, ax = plt.subplots(figsize=(8, 4))
            ax.bar(labels, df["inference_ms_p95"].astype(float))
            ax.set_ylabel("Inference p95 (ms)")
            ax.set_title("Inference latency p95")
            ax.tick_params(axis="x", rotation=30)
            fig.tight_layout()
            fig.savefig(out / "latency_p95_comparison.png", dpi=140)
            plt.close(fig)
            print(f"Wrote charts to {out}")
        else:
            print("comparison_master.csv empty or missing columns")
    else:
        print(f"Missing {master}")

    ms = root / "benchmarks" / "results" / "multistream_master.csv"
    if ms.exists():
        df = pd.read_csv(ms)
        if not df.empty:
            fig, ax = plt.subplots(figsize=(7, 4))
            ax.plot(df["num_streams"], df["aggregate_fps"], marker="o", label="aggregate FPS")
            ax.plot(df["num_streams"], df["per_stream_fps"], marker="s", label="per-stream FPS")
            ax.set_xlabel("Concurrent streams (simulated)")
            ax.set_ylabel("FPS")
            ax.set_title("Multi-stream scalability")
            ax.legend()
            fig.tight_layout()
            fig.savefig(out / "multistream_scalability.png", dpi=140)
            plt.close(fig)
            print(f"Wrote {out / 'multistream_scalability.png'}")


if __name__ == "__main__":
    main()
