"""Run the pinned Kissat control to the same Lean evidence endpoint."""

import argparse
import json
from pathlib import Path
import resource
import subprocess
import time

from mlcs.cnf import digest, dump_json, load, remap_lrat
from mlcs.solve import ROOT


KISSAT = ROOT / ".deps/kissat/build/kissat"
TRIM = ROOT / ".deps/drat-trim/drat-trim"


def run(source, folder, limit, seed):
    started = time.perf_counter()
    folder.mkdir(parents=True)
    original = folder / "original.cnf"
    original.write_bytes(source.read_bytes())
    formula = load(original)
    drat = folder / "solver.drat"
    certificate = dict(status="UNKNOWN", lane=None, input_sha256=digest(original), evidence_sha256={})
    replay_time = None
    timeout = False
    errors = []

    def call(args, check=False):
        budget = started + limit - time.perf_counter()
        if budget <= 0:
            raise subprocess.TimeoutExpired(args, limit)
        return subprocess.run(args, check=check, timeout=budget, capture_output=True, text=True)

    try:
        result = call([KISSAT, f"--seed={seed}", "--no-binary", original, drat])
        (folder / "kissat.log").write_text(result.stdout + result.stderr)
        if result.returncode == 10:
            model = {}
            for line in result.stdout.splitlines():
                if line.startswith("v "):
                    for token in line.split()[1:]:
                        literal = int(token)
                        if literal:
                            model[abs(literal)] = literal
            witness = folder / "model.txt"
            witness.write_text(" ".join(str(model.get(i, -i)) for i in range(1, formula.variables + 1)) + "\n")
            before_replay = time.perf_counter()
            call([ROOT / "build/replay", "sat", original, witness], check=True)
            replay_time = time.perf_counter() - before_replay
            certificate.update(status="SAT", lane="kissat", mode="sat", artifact=witness.name,
                               evidence_sha256={witness.name: digest(witness)})
        elif result.returncode == 20:
            intermediate = folder / "trim.lrat"
            proof = folder / "complete.lrat"
            call([TRIM, original, drat, "-L", intermediate], check=True)
            remap_lrat(intermediate, proof, len(formula.clauses), [])
            before_replay = time.perf_counter()
            call([ROOT / "build/replay", "unsat", original, "-", proof], check=True)
            replay_time = time.perf_counter() - before_replay
            certificate.update(status="UNSAT", lane="kissat", mode="unsat", artifact="-",
                               lrat=proof.name, evidence_sha256={proof.name: digest(proof)})
        else:
            errors.append(f"Kissat exited {result.returncode}")
    except subprocess.TimeoutExpired:
        timeout = True
    except (KeyError, ValueError, subprocess.CalledProcessError) as exc:
        errors.append(f"proof conversion or replay: {exc}")
    elapsed = time.perf_counter() - started
    dump_json(folder / "certificate.json", certificate)
    usage = [resource.getrusage(who) for who in (resource.RUSAGE_SELF, resource.RUSAGE_CHILDREN)]
    metrics = dict(
        status=certificate["status"], lane=certificate["lane"], timeout=timeout,
        wall_seconds=elapsed, total_wall_seconds=time.perf_counter() - started,
        cpu_core_seconds=sum(x.ru_utime + x.ru_stime for x in usage),
        max_process_rss_kib=max(x.ru_maxrss for x in usage), verification_seconds=replay_time,
        evidence_bytes=sum((folder / p).stat().st_size for p in certificate["evidence_sha256"]),
        submitted_clauses=0, imports_used=0, worker={}, device_requested="cpu",
        mode="kissat", seed=seed, native={}, errors=errors,
    )
    dump_json(folder / "result.json", metrics)
    return metrics


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--input", type=Path, required=True)
    p.add_argument("--evidence", type=Path, required=True)
    p.add_argument("--timeout", type=float, required=True)
    p.add_argument("--seed", type=int, required=True)
    args = p.parse_args()
    print(json.dumps(run(args.input, args.evidence, args.timeout, args.seed)))
