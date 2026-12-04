import argparse
import json
from pathlib import Path
import shutil


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--run", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    args.out.mkdir(parents=True)
    for name in ("per-instance.json", "summary.json", "environment.json"):
        shutil.copyfile(args.run / name, args.out / name)
    rows = json.loads((args.run / "per-instance.json").read_text())
    for row in rows:
        src = args.run / row["certificate"]
        base = src.parent
        out = args.out / src.relative_to(args.run).parent
        out.mkdir(parents=True, exist_ok=True)
        cert = json.loads(src.read_text())
        for name in ["certificate.json", "result.json", "original.cnf", *cert["evidence_sha256"]]:
            target = out / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(base / name, target)
        for name in ("discovery/worker.json", "discovery/trace.txt", "augmented/origins.txt"):
            if (base / name).exists():
                target = out / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(base / name, target)


if __name__ == "__main__":
    main()
