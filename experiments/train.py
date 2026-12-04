import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
import json
from pathlib import Path
import random
import resource
import subprocess
import time

import numpy as np

from mlcs.cnf import CNF, digest, dump_json
from mlcs.discovery import proposals, ROOT
from mlcs.parity import RowStore, row_features
from mlcs.policy import Predictor, fit

from .cases import guarded_incidence, incidence


def native_measure(root, formula, seed, timeout, verify_base=None, bundle=None, trace=False):
    root.mkdir(parents=True)
    inp = root / "input.cnf"
    inp.write_text(formula.text())
    trace_path = root / "trace.txt"
    start = time.perf_counter()
    try:
        with trace_path.open("wb") as log:
            subprocess.run([ROOT / "build/cadical-lane", inp, root, str(seed), "trace" if trace else "classic"],
                           timeout=timeout, check=True, stdout=log, stdin=subprocess.DEVNULL)
        fields = (root / "answer.txt").read_text().splitlines()
        if fields[0] == "10":
            (root / "model.txt").write_text(fields[1] + "\n")
            args = ["sat", verify_base or inp, root / "model.txt"]
        else:
            args = ["unsat", verify_base or inp, bundle or "-", root / "solver.lrat"]
        subprocess.run([ROOT / "build/replay", *args], capture_output=True, check=True,
                       timeout=max(0.01, timeout - (time.perf_counter() - start)))
        elapsed = time.perf_counter() - start
    except (subprocess.TimeoutExpired, subprocess.CalledProcessError):
        elapsed = None
    return elapsed, trace_path.read_text()


def collect_case(args):
    i, directory, timeout, recover = args
    root = Path(directory) / f"train-{i:02d}"
    seed = 100_001 + i
    n = 16 + 2 * (i % 14)
    f = (guarded_incidence(n, seed, bool(i % 2)) if recover and i % 3
         else incidence(n, seed, bool(i % 2), bool(i % 3 == 1)))
    baseline, trace = native_measure(root / "baseline", f, seed, timeout, trace=True)
    activity = Counter(abs(int(lit)) for lit in trace.split() if lit != "0")
    bank = RowStore(f, recover=recover)
    valid = [j for g in bank.guesses if (s := bank.complete(g)) is not None if (j := bank.insert(s)) is not None]
    # Positive candidates come from the current trace-supported incidence graph.
    pairs, features = proposals(bank, valid, activity, None, set())
    g = random.Random(seed)
    trials = g.sample(list(zip(pairs, features, strict=True)), min(len(pairs), 5))
    # Hard negatives and input candidates with and without complete support.
    for step in g.sample(bank.guesses, min(len(bank.guesses), 6)):
        s = bank.complete(step) or step
        drop = g.random() < .6
        if drop and s.resolutions:
            s = replace(s, resolutions=s.resolutions[1:])
        elif drop and len(step.source)>1:
            s = replace(s, source=s.source[1:])
        idx = bank.insert(s)
        # A corrupted input needs its own proof entry with the intended support.
        if idx is None:
            idx = len(bank.steps)
            bank.steps.append(s)
        x = row_features(s.row, bank.occurrences, activity,
                         completeness=len(s.source) / (1 << (len(s.row.variables) - 1)))
        trials.append(((None, idx), x))
    data = []
    for k, ((key, step), x) in enumerate(trials):
        if key is None:
            idx = step
        else:
            idx = bank.insert(step)
            if idx is None:
                continue
        bundle = bank.bundle([idx])
        # Input candidates duplicate existing parity clauses. Recheck the row via
        # its generated clauses even when no export would be beneficial in search.
        repeated_input = not bundle["clauses"] or (key is None and not bank.steps[idx].resolutions)
        if repeated_input:
            from mlcs.parity import clauses_for
            target = len(bundle["steps"]) - 1
            row = bank.steps[idx].row
            bundle["clauses"] = [dict(row=target, lits=c) for c in clauses_for(row.variables, row.rhs)]
        path = root / f"proposal-{k:02d}.json"
        dump_json(path, bundle)
        original = root / "baseline/input.cnf"
        start = time.perf_counter()
        try:
            check = subprocess.run([ROOT / "build/replay", "lemmas", original, path],
                                   capture_output=True, timeout=timeout)
            success = check.returncode == 0
            censored = False
        except subprocess.TimeoutExpired:
            success = False
            censored = True
        cost = time.perf_counter() - start
        utility = None
        if success and not repeated_input and baseline is not None:
            extension = CNF(f.variables, f.clauses + tuple(tuple(x["lits"]) for x in bundle["clauses"]))
            # Same input, seed and instrumentation on both sides. In the second
            # lane the certified clause is preloaded at time zero.
            measure, _ = native_measure(root / f"paired-{k:02d}", extension, seed, timeout,
                                        verify_base=original, bundle=path, trace=True)
            if measure is not None:
                utility = baseline - measure
        data.append(dict(case=i, x=x, success=int(success), cost_s=cost, utility_s=utility,
                         censored=censored, trace_clauses=len(trace.splitlines())))
    return data


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--cases", type=int, default=36)
    p.add_argument("--jobs", type=int, default=4)
    p.add_argument("--timeout", type=float, default=2)
    p.add_argument("--device", choices=["cpu","cuda"], default="cpu")
    p.add_argument("--recover-parity", action="store_true")
    args = p.parse_args()
    args.out.mkdir(parents=True)
    start = time.perf_counter()
    with ProcessPoolExecutor(max_workers=args.jobs) as pool:
        rows = [x for found in pool.map(collect_case, ((i, str(args.out), args.timeout, args.recover_parity)
                                                       for i in range(args.cases))) for x in found]
    data_s = time.perf_counter() - start
    train = [r for r in rows if r["case"] % 5 != 0]
    val = [r for r in rows if r["case"] % 5 == 0]
    start_fit = time.perf_counter()
    weights = fit(train, device=args.device)
    fit_s = time.perf_counter() - start_fit
    weights["training_cases"] = args.cases
    if args.recover_parity:
        weights["resolution_training"] = True
    path = args.out / "parity.json"
    dump_json(path, weights)
    predictor = Predictor(path, "cpu")
    prob, cost, gain = predictor.predict(np.array([r["x"] for r in val], dtype=np.float32))
    labels = np.array([r["success"] for r in val])
    util = [(g, r["utility_s"]) for g, r in zip(gain, val, strict=True) if r["utility_s"] is not None]
    with (args.out / "samples.jsonl").open("w") as output:
        for r in rows:
            output.write(json.dumps(r, separators=(",", ":")) + "\n")
    usage = [resource.getrusage(who) for who in (resource.RUSAGE_SELF, resource.RUSAGE_CHILDREN)]
    report = dict(
        cases=args.cases, training_samples=len(train), validation_samples=len(val),
        verified_samples=sum(r["success"] for r in rows),
        paired_utility_samples=sum(r["utility_s"] is not None for r in rows),
        timeout_censored=sum(r["censored"] for r in rows),
        validation_brier=float(np.mean((prob-labels)**2)),
        validation_cost_mae_s=float(np.mean(np.abs(cost-[r["cost_s"] for r in val]))),
        validation_utility_mae_s=float(np.mean([abs(a-b) for a,b in util])) if util else None,
        data_wall_seconds=data_s, fit_wall_seconds=fit_s, training_device=args.device,
        training_gpu_phase_wall_seconds=fit_s if args.device=="cuda" else 0,
        training_cpu_core_seconds=sum(r.ru_utime+r.ru_stime for r in usage),
        weights_sha256=digest(path), samples_sha256=digest(args.out / "samples.jsonl"),
    )
    if args.device == "cuda":
        import torch
        report["gpu_name"] = torch.cuda.get_device_name()
    dump_json(args.out / "training.json", report)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
