import argparse
from pathlib import Path
import json
import os
import platform
import statistics
import subprocess
import sys
import time

from mlcs.cnf import digest, dump_json
from .cases import guarded_incidence, incidence, mols_pair, random_cnf, ramsey_33


SOLVER_SEEDS = (17, 61, 193)
RECIPES = (
    ("tseitin-104", "tseitin", 104, True),
    ("tseitin-144", "tseitin", 144, False),
    ("mixed-120", "mixed", 120, True),
    ("mixed-160", "mixed", 160, False),
    ("random-115", "random", 115, False),
    ("ramsey-5", "ramsey", 5, False),
    ("ramsey-6", "ramsey", 6, True),
    ("mols2", "mols-pair", 2, True),
    ("mols3", "mols-pair", 3, False),
)


GUARDED_RECIPES = (
    ("guarded-76", "guarded", 76, True),
    ("guarded-104", "guarded", 104, True),
    ("guarded-128", "guarded", 128, False),
    ("guarded-166", "guarded", 166, True),
    ("guarded-182", "guarded", 182, False),
)


def seal(root, reveal, recipes=RECIPES, classical_modes=("baseline", "gauss")):
    root.mkdir(parents=True)
    entries = []
    for i, (name, family, size, unsat) in enumerate(recipes):
        seed = reveal + i * 104729
        if family in ("tseitin", "mixed"):
            cnf = incidence(size, seed, unsat, family == "mixed")
        elif family == "guarded":
            cnf = guarded_incidence(size, seed, unsat)
        elif family == "random":
            cnf = random_cnf(size, seed)
        elif family == "ramsey":
            cnf = ramsey_33(size)
        else:
            cnf = mols_pair(size)
        filename = f"{name}.cnf"
        file = root / filename
        file.write_text(cnf.text())
        entries.append(dict(id=name, family=family, variables=cnf.variables,
                            clauses=len(cnf.clauses), file=filename, sha256=digest(file),
                            generator_seed=seed, expected=None if family=="random" else
                            ("UNSAT" if unsat else "SAT")))
    dump_json(root / "manifest.json", dict(format=1, reveal=reveal, cases=entries,
                                          seeds=SOLVER_SEEDS, classical_modes=classical_modes))


def run_one(case, source, folder, mode, device, weights, timeout, seed, recover_parity=False):
    args = [sys.executable, "-m", "mlcs"]
    began = time.perf_counter()
    common = ["--input", str(source), "--evidence", str(folder), "--timeout", str(timeout), "--seed", str(seed)]
    if mode == "kissat":
        command = [sys.executable, "-m", "experiments.kissat_control", *common]
    else:
        command = [*args, "solve", "--mode", mode, "--device", device, "--weights", str(weights), *common]
    if recover_parity and mode != "kissat":
        command.append("--recover-parity")
    call = subprocess.run(command, capture_output=True, text=True)
    if call.returncode:
        raise RuntimeError(f"{case['id']} seed {seed} mode {mode}: {call.stderr.strip()}")
    elapsed = time.perf_counter() - began
    m = json.loads(call.stdout)
    confirmed = None
    if m["status"] in ("SAT", "UNSAT"):
        if case.get("expected") and m["status"] != case["expected"]:
            raise RuntimeError(f"outcome disagrees with the labelled construction of {case['id']}")
        verified = time.perf_counter()
        subprocess.run([*args, "verify", "--input", str(source), "--evidence", str(folder)],
                       capture_output=True, text=True, check=True)
        confirmed = time.perf_counter() - verified
    return dict(case=case["id"], family=case["family"], seed=seed, mode=mode, **{
        k:v for k,v in m.items() if k not in ("mode","seed")}, cold_total_seconds=elapsed,
        independent_replay_seconds=confirmed, certificate=str(folder / "certificate.json"))


def discard_partial_proofs(folder):
    certificate = json.loads((folder / "certificate.json").read_text())
    retained = certificate["evidence_sha256"]
    for name in ("solver.drat", "solver.lrat", "trim.lrat", "complete.lrat"):
        for proof in folder.rglob(name):
            if str(proof.relative_to(folder)) not in retained:
                proof.unlink()


def summarize(result, seeds):
    indexed = {(x["case"], x["seed"], x["mode"]): x for x in result}
    controls = ["baseline", "gauss"]
    if any(row["mode"] == "kissat" for row in result):
        controls.append("kissat")
    cases = {}
    for name in dict.fromkeys(x["case"] for x in result):
        lower, measured, comparisons = [], [], []
        for seed in seeds:
            row = [indexed.get((name, seed, x)) for x in controls]
            learned = indexed.get((name, seed, "learned"))
            if not learned or any(r is None for r in row):
                continue
            strong_upper = min((x["cold_total_seconds"] for x in row if x["status"] != "UNKNOWN"), default=None)
            # A timeout gives a lower bound, while an error or early UNKNOWN does not.
            B = min(x["cold_total_seconds"] if x["status"]!="UNKNOWN"
                    else x["wall_seconds"] if x["timeout"] else 0 for x in row)
            A = learned["cold_total_seconds"]
            if learned["status"] == "UNKNOWN":
                lo = 0
                hi = strong_upper / learned["wall_seconds"] if strong_upper and learned["timeout"] else None
            else:
                lo = B / A
                hi = strong_upper / A if strong_upper is not None else None
                if hi == lo:
                    measured.append(lo)
            lower.append(lo)
            comparisons.append(dict(seed=seed, lower=lo, upper=hi, baseline_lower_s=B, learned_cold_s=A))
        if len(lower) == len(seeds):
            cases[name] = dict(median_lower=statistics.median(lower),
                               median_measured=statistics.median(measured) if len(measured)==len(seeds) else None,
                               pairs=comparisons)
    modes = {}
    for mode in sorted({x["mode"] for x in result}):
        rows = [x for x in result if x["mode"]==mode]
        counts = {x: sum(r["status"]==x for r in rows) for x in ("SAT","UNSAT","UNKNOWN")}
        modes[mode] = dict(outcomes=counts, timeout=sum(r["timeout"] for r in rows),
                           cpu_core_seconds=sum(r["cpu_core_seconds"] for r in rows),
                           cold_wall_seconds=sum(r["cold_total_seconds"] for r in rows),
                           gpu_worker_wall_seconds=sum(r["worker"].get("gpu_worker_wall_seconds",0) for r in rows),
                           gpu_kernel_seconds=sum(r["worker"].get("gpu_kernel_seconds",0) for r in rows),
                           largest_process_rss_kib=max(r["max_process_rss_kib"] for r in rows),
                           evidence_bytes=sum(r["evidence_bytes"] for r in rows))
    best = max(cases, key=lambda k: cases[k]["median_lower"], default=None)
    return {"per_instance":cases, "by_mode":modes, "best_instance":best, "controls": controls,
            "best_median_lower":cases[best]["median_lower"] if best else None}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--inputs", type=Path, required=True)
    p.add_argument("--reveal", type=int)
    p.add_argument("--out", type=Path)
    p.add_argument("--weights", type=Path)
    p.add_argument("--device", choices=["cpu","cuda"], default="cpu")
    p.add_argument("--recover-parity", action="store_true")
    p.add_argument("--compact", action="store_true", help="discard large intermediate proofs after each timed run")
    p.add_argument("--suite", choices=["reference", "guarded"], default="reference")
    p.add_argument("--timeout", type=float, default=6)
    p.add_argument("--modes", nargs="+", choices=["baseline","gauss","rule","learned","frozen","kissat"],
                   default=["baseline","gauss","rule","learned"])
    args = p.parse_args()
    if args.reveal is not None:
        if args.suite == "guarded":
            seal(args.inputs, args.reveal, GUARDED_RECIPES, ("baseline", "gauss", "kissat"))
        else:
            seal(args.inputs, args.reveal)
    if args.out is None:
        return
    if args.weights is None:
        p.error("--weights is required for a run")
    commitments = ["build/cadical-lane", "build/replay"]
    if "kissat" in args.modes:
        from .kissat_control import KISSAT, TRIM

        if not KISSAT.is_file() or not TRIM.is_file():
            p.error("run scripts/build-kissat-control.sh to build the optional Kissat control")
        commitments.extend(str(p.relative_to(Path.cwd())) for p in (KISSAT, TRIM))
    args.out.mkdir(parents=True)
    manifest = json.loads((args.inputs / "manifest.json").read_text())
    if "learned" in args.modes and not set(manifest["classical_modes"]) <= set(args.modes):
        p.error("a learned comparison requires every classical control named in the manifest")
    metadata = dict(device=args.device, timeout_s=args.timeout, modes=args.modes,
                    recover_parity=args.recover_parity,
                    manifest_sha256=digest(args.inputs / "manifest.json"),
                    weights_sha256=digest(args.weights), python=platform.python_version(),
                    hostname=platform.node(), cpu_count=os.cpu_count(), platform=platform.platform(),
                    commitments={p:digest(p) for p in commitments},
                    git_commit=subprocess.check_output(["git","rev-parse","HEAD"], text=True).strip())
    dump_json(args.out / "environment.json", metadata)
    results = []
    for c in manifest["cases"]:
        source = args.inputs / c["file"]
        if digest(source) != c["sha256"]:
            raise ValueError(f"input digest mismatch for {source}")
        for seed in manifest["seeds"]:
            for mode in args.modes:
                target = args.out / c["id"] / str(seed) / mode
                row = run_one(c, source, target, mode, args.device if mode=="learned" else "cpu",
                              args.weights, args.timeout, seed, args.recover_parity)
                row["certificate"] = str(Path(row["certificate"]).relative_to(args.out))
                results.append(row)
                if args.compact:
                    discard_partial_proofs(target)
                print(c["id"], seed, mode, row["status"], row["lane"], round(row["cold_total_seconds"], 4),
                      flush=True)
                dump_json(args.out / "per-instance.json", results)
    summary = summarize(results, manifest["seeds"])
    dump_json(args.out / "summary.json", summary)
    print(json.dumps(summary, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
