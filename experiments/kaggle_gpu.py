"""Reproduce the frozen CPU/CUDA comparison in a Kaggle GPU notebook."""

import os
from pathlib import Path
import subprocess
import sys


SOURCE = "https://github.com/davidlueng986-alt/ml-combinatorial-search"
COMMIT = "e25669f6f556dcaeb8ff59dd43590bb867b36711"
LEAN = "https://github.com/leanprover/lean4/releases/download/v4.19.0/lean-4.19.0-linux.tar.zst"


def main():
    import torch

    if not torch.cuda.is_available():
        raise RuntimeError("This notebook requires an assigned CUDA accelerator")
    print(torch.__version__, torch.cuda.get_device_name(), flush=True)
    workspace = Path("/kaggle/working")
    repo, toolchain = workspace / "mlcs-source", workspace / "mlcs-lean"
    toolchain.mkdir()
    archive = toolchain / "lean.tar.zst"
    subprocess.run(["git", "clone", SOURCE, str(repo)], check=True)
    subprocess.run(["git", "checkout", "--detach", COMMIT], cwd=repo, check=True)
    subprocess.run(
        ["curl", "-fLsS", "--retry", "2", LEAN, "-o", str(archive)], check=True
    )
    subprocess.run(
        ["tar", "--zstd", "-xf", str(archive), "-C", str(toolchain)], check=True
    )
    archive.unlink()
    env = dict(
        os.environ,
        PATH=f"{toolchain / 'lean-4.19.0-linux/bin'}:{os.environ['PATH']}",
        OPENBLAS_NUM_THREADS="1",
        BUILD_JOBS="4",
    )

    def run(*command):
        subprocess.run(command, cwd=repo, env=env, check=True)

    run("bash", "scripts/build.sh")
    for device in ("cpu", "cuda"):
        folder = repo / f"runs/kaggle-{device}"
        run(
            sys.executable,
            "-m",
            "experiments.benchmark",
            "--inputs",
            "experiments/blind",
            "--out",
            str(folder),
            "--weights",
            "models/parity.json",
            "--device",
            device,
            "--timeout",
            "12",
            "--modes",
            "baseline",
            "gauss",
            "rule",
            "learned",
            "frozen",
        )
        run(
            sys.executable,
            "-m",
            "experiments.export_evidence",
            "--run",
            str(folder),
            "--out",
            str(workspace / f"mlcs-{device}-evidence"),
        )


if __name__ == "__main__":
    main()
