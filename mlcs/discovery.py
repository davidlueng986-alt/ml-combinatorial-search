import argparse
from collections import Counter, defaultdict
from pathlib import Path
import signal
import subprocess
import time

import numpy as np

from .cnf import dump_json, load
from .parity import RowStore, Step, row_features
from .policy import Predictor

ROOT = Path(__file__).resolve().parent.parent


def proposals(store, indices, activity, model, tried, limit=384):
    ranked = sorted(indices, key=lambda i: (
        -sum(activity[v] for v in store.steps[i].row.variables),
        len(store.steps[i].row.variables), i,
    ))[:limit]
    scopes = [store.steps[i].row.variables for i in ranked]
    vs = {v: t for t, v in enumerate(sorted({v for row in scopes for v in row}))}
    incidence = np.zeros((len(ranked), len(vs)), dtype=np.float32)
    for i, row in enumerate(scopes):
        incidence[i, [vs[v] for v in row]] = 1
    overlap = model.overlaps(incidence) if model else incidence @ incidence.T
    widths = np.array([len(row) for row in scopes])
    remaining = widths[:, None] + widths[None, :] - 2 * overlap
    ii, jj = np.nonzero(np.triu((overlap > 0) & (remaining <= 4), k=1))
    candidates, features = [], []
    for i, j in zip(ii, jj, strict=True):
        left, right = ranked[i], ranked[j]
        key = (min(left, right), max(left, right))
        if key in tried:
            continue
        s, t = store.steps[left].row, store.steps[right].row
        r = s.add(t)
        if r.key() in store.keys or (not r.variables and not r.rhs):
            continue
        candidates.append((key, Step(r, parents=(left, right))))
        features.append(row_features(r, store.occurrences, activity, left=len(s.variables),
                                     right=len(t.variables), overlap=int(overlap[i, j])))
    return candidates, features


def run(args):
    folder = Path(args.folder)
    started = time.perf_counter()
    stopped = False

    def stop(*_):
        nonlocal stopped
        stopped = True

    signal.signal(signal.SIGTERM, stop)
    policy = None
    metadata = dict(mode=args.mode, device=args.device, proposals=0, rejected=0,
                    verified_batches=0, trace_clauses=0, recovered_rows=0, gpu_kernel_seconds=0.0,
                    gpu_worker_wall_seconds=0.0, device_ready=False)
    dump_json(folder / "worker.json", metadata)
    sequence = 0
    formula = load(args.cnf)
    bank = RowStore(formula, recover=args.recover_parity)

    def publish(outputs, model=None):
        nonlocal sequence
        cert = bank.bundle(outputs)
        path = folder / f"proof-{sequence:04d}.json"
        if cert["clauses"]:
            dump_json(path, cert)
            result = subprocess.run([ROOT / "build/replay", "lemmas", args.cnf, path],
                                    capture_output=True, text=True, timeout=3)
            if result.returncode != 0:
                metadata["rejected"] += len(cert["clauses"])
                return False
            metadata["verified_batches"] += 1
        if model is not None and formula.accepts(model):
            (folder / "model.txt").write_text(" ".join(str(i + 1 if x else -i - 1)
                                                      for i, x in enumerate(model)) + "\n")
            dump_json(folder / f"ready-{sequence:04d}.json", {"kind": "sat", "file": "model.txt"})
        elif cert["clauses"]:
            contradiction = len(cert["clauses"]) == 1 and not cert["clauses"][0]["lits"]
            kind = "parity" if contradiction else "inject"
            dump_json(folder / f"ready-{sequence:04d}.json", {"kind": kind, "file": path.name})
        else:
            return False
        sequence += 1
        return True

    def metrics():
        if policy and policy.torch is not None:
            metadata["gpu_kernel_seconds"] = policy.gpu_seconds
            metadata["gpu_worker_wall_seconds"] = time.perf_counter() - policy.started
            metadata["gpu_name"] = policy.torch.cuda.get_device_name()
        metadata["worker_wall_seconds"] = time.perf_counter() - started
        dump_json(folder / "worker.json", metadata)

    try:
        if args.mode in ("learned", "frozen"):
            policy = Predictor(args.weights, args.device)
        metadata["device_ready"] = True
        metrics()
        if args.mode == "gauss":
            indices = [bank.insert(proved) for s in sorted(
                bank.guesses, key=lambda s: (len(s.row.variables), s.row.variables, s.row.rhs))
                if (proved := bank.complete(s)) is not None]
            metadata["recovered_rows"] = sum(bool(s.resolutions) for s in bank.steps)
            outputs, model = bank.eliminate([i for i in indices if i is not None])
            publish(outputs[:128], model)
            return

        trace = folder / "trace.txt"
        activity, position, tried = Counter(), 0, set()
        pending = list(bank.guesses)
        active = []
        # Probability updates use this instance's premise-check outcomes only.
        outcomes = defaultdict(lambda: [0, 0])
        deadline = started + args.budget
        idle_rounds, iteration = 0, 0
        while not stopped and time.perf_counter() < deadline and idle_rounds < 18:
            restored = []
            fresh = 0
            if trace.exists():
                with trace.open() as src:
                    src.seek(position)
                    for line in src:
                        activity.update(abs(int(v)) for v in line.split() if v != "0")
                        fresh += 1
                    position = src.tell()
            metadata["trace_clauses"] += fresh
            if not active and not pending:
                break
            # A short head start allows actual learned clauses to guide the first batch.
            if fresh == 0 and iteration == 0 and time.perf_counter() < started + 0.04:
                time.sleep(0.004)
                continue
            if pending:
                features = [row_features(s.row, bank.occurrences, activity,
                                         completeness=len(s.source) / (1 << (len(s.row.variables) - 1)))
                            for s in pending]
                if policy:
                    success, cost, utility = policy.predict(np.asarray(features, dtype=np.float32))
                    scores = success * utility - cost
                    if args.mode == "learned":
                        # Shrink the online correction towards the offline success prediction.
                        seen = [outcomes[len(s.row.variables)] for s in pending]
                        adjusted = np.array([(up + 6 * p) / (n + 6) for p, (up, n) in zip(success, seen)])
                        scores = adjusted * utility - cost + 0.002 * np.log1p([sum(activity[v] for v in s.row.variables) for s in pending])
                    order = sorted(range(len(pending)), key=lambda k: (-scores[k], k))
                else:
                    order = sorted(range(len(pending)), key=lambda k: (
                        -sum(activity[v] for v in pending[k].row.variables), len(pending[k].row.variables), k))
                batch = order[:128]
                for k in batch:
                    step = pending[k]
                    metadata["proposals"] += 1
                    proved = bank.complete(step)
                    width = len(step.row.variables)
                    outcomes[width][0] += int(proved is not None)
                    outcomes[width][1] += 1
                    if proved is not None:
                        metadata["recovered_rows"] += bool(proved.resolutions)
                        idx = bank.insert(proved)
                        if idx is not None:
                            active.append(idx)
                            if proved.resolutions:
                                restored.append(idx)
                    else:
                        metadata["rejected"] += 1
                consumed = set(batch)
                pending = [s for i, s in enumerate(pending) if i not in consumed]
            pairs, features = proposals(bank, active, activity, policy, tried)
            if pairs:
                if policy:
                    prob, cost, utility = policy.predict(np.asarray(features, dtype=np.float32))
                    scores = prob * utility - cost
                    if args.mode == "learned":
                        scores += 0.002 * np.asarray([x[8] for x in features])
                else:
                    scores = [-len(s.row.variables) + 0.01 * f[8] for (_, s), f in zip(pairs, features)]
                queue = sorted(range(len(pairs)), key=lambda k: (
                    bool(pairs[k][1].row.variables), -scores[k], k))[:24]
                output = restored
                for k in queue:
                    key, step = pairs[k]
                    tried.add(key)
                    metadata["proposals"] += 1
                    idx = bank.insert(step)
                    if idx is not None:
                        active.append(idx)
                        # First publish contradiction alone for direct Lean replay.
                        if not step.row.variables:
                            publish([idx])
                            return
                        output.append(idx)
                publish(output)
                idle_rounds = 0
            else:
                if restored:
                    publish(restored)
                idle_rounds = 0 if pending or fresh else idle_rounds + 1
            # Seek multi-row consequences on the graph selected from this trace.
            if iteration in (2, 6, 14) and len(active) > 1:
                order = sorted(active, key=lambda i: (
                    -sum(activity[v] for v in bank.steps[i].row.variables)
                    if args.mode != "frozen" else 0, len(bank.steps[i].row.variables), i))
                outputs, model = bank.eliminate(order)
                if outputs and not bank.steps[outputs[0]].row.variables:
                    publish(outputs)
                    return
                if model is not None and formula.accepts(model):
                    publish([], model)
                    return
                publish(outputs[:64])
            iteration += 1
            metrics()
            time.sleep(0.012 if pairs or pending else 0.035)
    except (ImportError, OSError, RuntimeError, subprocess.TimeoutExpired, ValueError) as exc:
        metadata["error"] = str(exc)
        raise
    finally:
        metrics()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("cnf")
    p.add_argument("folder")
    p.add_argument("mode", choices=["learned", "frozen", "rule", "gauss"])
    p.add_argument("weights")
    p.add_argument("device", choices=["cpu", "cuda"])
    p.add_argument("budget", type=float)
    p.add_argument("--recover-parity", action="store_true")
    run(p.parse_args())
