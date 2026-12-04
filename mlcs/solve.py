import argparse
import json
import os
from pathlib import Path
import resource
import signal
import subprocess
import sys
import time

from .cnf import digest, dump_json, join_imports, load, remap_lrat
ROOT = Path(__file__).resolve().parent.parent


class Race:
    def __init__(self, root, timeout, seed):
        self.root, self.timeout, self.seed = root, timeout, seed
        self.started = time.perf_counter()
        self.deadline = self.started + timeout
        self.children = []
        self.metrics = {}
        self.errors = []

    def process(self, args, **kwargs):
        p = subprocess.Popen(args, start_new_session=True, **kwargs)
        self.children.append(p)
        return p

    def expire(self):
        for p in self.children:
            if p.poll() is None:
                try:
                    os.killpg(p.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
        limit = time.perf_counter() + 0.2
        while any(p.poll() is None for p in self.children) and time.perf_counter() < limit:
            time.sleep(0.003)
        for p in self.children:
            if p.poll() is None:
                try:
                    os.killpg(p.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            p.wait()


def start_lane(race, mode, is_trace=False, command=None):
    path = race.root / mode
    path.mkdir()
    with (path / "stderr.log").open("wb") as err:
        args = command or [ROOT / "build/cadical-lane", race.root / "normalized.cnf",
                           path, str(race.seed), "trace" if is_trace else "classic"]
        p = race.process(args, stdout=subprocess.PIPE if is_trace else subprocess.DEVNULL,
                         stderr=err, stdin=subprocess.PIPE if is_trace else subprocess.DEVNULL)
    if is_trace:
        os.set_blocking(p.stdout.fileno(), False)
        os.set_blocking(p.stdin.fileno(), False)
    return p


def prepare_native(lane, path, cnf, sent):
    fields = (path / "answer.txt").read_text().splitlines()
    status = int(fields[0])
    if status == 10:
        model = path / "model.txt"
        model.write_text(fields[1].strip() + "\n")
        return {"status": "SAT", "lane": lane, "mode": "sat", "artifact": str(model)}
    if status == 20:
        initial_count = len(cnf.clauses)
        proof = path / "solver.lrat"
        if () in cnf.clauses:
            proof = path / "input-empty.lrat"
            proof.write_text(f"{initial_count + 1} 0 {cnf.clauses.index(()) + 1} 0\n")
            return {"status": "UNSAT", "lane": lane, "mode": "unsat", "artifact": "-",
                    "lrat": str(proof), "imports_used": 0}
        imports = "-"
        origins = []
        if (path / "origins.txt").is_file():
            for line in (path / "origins.txt").read_text().splitlines():
                old, *lits = map(int, line.split())
                if not lits or lits.pop() != 0:
                    raise ValueError("external origin has no terminator")
                origins.append((old, tuple(lits)))
        if origins:
            clauses = [c for _, c in origins]
            bundle = join_imports(dict.fromkeys(sent[c] for c in clauses), clauses)
            imports = path / "imports.json"
            dump_json(imports, bundle)
            merged = path / "complete.lrat"
            if () in clauses:
                # A solver may treat an imported empty clause as its final input
                # and emit no derived empty clause. Justify one explicitly.
                empty_id = initial_count + clauses.index(()) + 1
                merged.write_text(f"{initial_count + len(clauses) + 1} 0 {empty_id} 0\n")
            else:
                remap_lrat(proof, merged, initial_count, origins)
            proof = merged
        return {"status": "UNSAT", "lane": lane, "mode": "unsat", "artifact": str(imports),
                "lrat": str(proof), "imports_used": len(origins)}
    raise ValueError(f"native solver returned status {status}")


def start_replay(race, result, original, checks):
    command = [ROOT / "build/replay", result["mode"], original, result["artifact"]]
    if "lrat" in result:
        command.append(result["lrat"])
    path = race.root / result["lane"] / "replay.log"
    with path.open("wb") as log:
        p = race.process(command, stdout=log, stderr=log)
    checks.append((p, result, time.perf_counter(), path))


def collect_trace(p, output, partial):
    if p.stdout.closed:
        return partial
    try:
        chunk = os.read(p.stdout.fileno(), 64 * 1024)
    except BlockingIOError:
        return partial
    if not chunk:
        p.stdout.close()
        return partial
    partial += chunk
    end = partial.rfind(b"\n")
    if end >= 0:
        output.write(partial[:end + 1])
        return partial[end + 1:]
    return partial


def race_cnf(input_path, output, *, mode, weights, device, timeout, seed, started=None,
             native_backend=None, source=None, frontends=None, recover_parity=False):
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    cpu_before = tuple(resource.getrusage(who) for who in (resource.RUSAGE_SELF, resource.RUSAGE_CHILDREN))
    race = Race(output, timeout, seed)
    if started is not None:
        race.started = started
        race.deadline = started + timeout
    original = output / "original.cnf"
    original.write_bytes(Path(input_path).read_bytes())
    cnf = load(original)
    normalized = output / "normalized.cnf"
    normalized.write_text(cnf.text())
    checks, completed, considered, sent = [], set(), set(), {}
    result = None
    worker_folder = output / "discovery"
    worker_folder.mkdir()
    trace = worker_folder / "trace.txt"
    partial = b""
    inbox = []
    native_mode = mode != "baseline" and mode != "gauss"
    native_extra = []
    if native_backend and frontends and source:
        lane_names = [native_backend]
        if native_mode:
            lane_names.append(native_backend + "-boost")
        for name in lane_names:
            command = [
                sys.executable, "-m", "mlcs.frontends", "native", native_backend,
                str(source), str(output / name / "native.json"),
                str(max(0.01, race.deadline - time.perf_counter())), str(seed)]
            if name.endswith("-boost"):
                command.append(str(worker_folder))
            native_extra.append((name, start_lane(race, name, command=command)))
    native_extra += [("baseline", start_lane(race, "baseline"))]
    if native_mode:
        augmented = start_lane(race, "augmented", is_trace=True)
        native_extra.append(("augmented", augmented))
    else:
        augmented = None
    worker = None
    if mode != "baseline":
        with (worker_folder / "stderr.log").open("wb") as err:
            command = [sys.executable, "-m", "mlcs.discovery", str(normalized), str(worker_folder),
                       mode, str(weights), device, str(timeout)]
            if recover_parity:
                command.append("--recover-parity")
            worker = race.process(command, stdout=subprocess.DEVNULL, stderr=err)
    try:
        with trace.open("wb", buffering=0) as stream:
            while time.perf_counter() < race.deadline:
                if augmented:
                    partial = collect_trace(augmented, stream, partial)
                for path in sorted(worker_folder.glob("ready-*.json")):
                    if path in considered:
                        continue
                    considered.add(path)
                    event = json.loads(path.read_text())
                    cert = worker_folder / event["file"]
                    if event["kind"] == "inject":
                        inbox.extend((tuple(item["lits"]), cert)
                                     for item in json.loads(cert.read_text())["clauses"])
                    else:
                        candidate = dict(status="SAT" if event["kind"] == "sat" else "UNSAT",
                                         lane="discovery", mode=event["kind"], artifact=str(cert))
                        start_replay(race, candidate, original, checks)
                if inbox and augmented and augmented.poll() is None and not augmented.stdin.closed:
                    while inbox:
                        lits, src = inbox[-1]
                        if lits not in sent:
                            data = (" ".join(map(str, (*lits, 0))) + "\n").encode()
                            try:
                                if os.write(augmented.stdin.fileno(), data) != len(data):
                                    raise RuntimeError("non-atomic clause pipe write")
                            except (BlockingIOError, BrokenPipeError):
                                break
                            sent[lits] = src
                        inbox.pop()
                for name, proc in native_extra:
                    if name in completed or proc.poll() is None:
                        continue
                    completed.add(name)
                    if proc.returncode:
                        race.errors.append(f"{name} process exited {proc.returncode}")
                        continue
                    if native_backend and name.startswith(native_backend):
                        record = json.loads((output / name / "native.json").read_text())
                        race.metrics[name] = record
                        if record["status"] != "SAT":
                            # Native UNSAT is useful telemetry. The CNF/Lean lane supplies the proof.
                            continue
                        try:
                            frontends.check_projection(record["model"])
                            model = frontends.model_to_cnf(record["model"])
                        except (ValueError, KeyError) as exc:
                            race.errors.append(f"native model bridge: {exc}")
                            continue
                        path = output / name / "model.txt"
                        path.write_text(" ".join(str(i + 1 if b else -i - 1) for i, b in enumerate(model)) + "\n")
                        start_replay(race, dict(status="SAT", lane=name, mode="sat", artifact=str(path)),
                                     original, checks)
                        continue
                    try:
                        candidate = prepare_native(name, output / name, cnf, sent)
                        start_replay(race, candidate, original, checks)
                    except (ValueError, KeyError, OSError) as exc:
                        race.errors.append(f"{name} certificate: {exc}")
                for p, candidate, check_started, log in checks.copy():
                    code = p.poll()
                    if code is None:
                        continue
                    checks.remove((p, candidate, check_started, log))
                    if code:
                        race.errors.append(f"{candidate['lane']} Lean rejected evidence: {log.read_text().strip()[-380:]}")
                    else:
                        result = candidate
                        result["verification_seconds"] = time.perf_counter() - check_started
                        break
                if result:
                    break
                if len(completed) == len(native_extra) and not checks and (worker is None or worker.poll() is not None):
                    if all(path in considered for path in worker_folder.glob("ready-*.json")):
                        break
                time.sleep(0.002)
    finally:
        verified_time = time.perf_counter()
        race.expire()

    if augmented:
        if not augmented.stdout.closed:
            augmented.stdout.close()
        augmented.stdin.close()
        answer = output / "augmented" / "answer.txt"
        if answer.exists():
            info = answer.read_text().splitlines()
            if info and len(info[-1].split()) == 3 and len(info) >= 2:
                race.metrics["callback"] = dict(zip(("received", "trace_sent", "trace_dropped"),
                                                    map(int, info[-1].split())))
    cpu_after = tuple(resource.getrusage(who) for who in (resource.RUSAGE_SELF, resource.RUSAGE_CHILDREN))
    cpu = sum(e.ru_utime + e.ru_stime - b.ru_utime - b.ru_stime for e, b in zip(cpu_after, cpu_before))
    worker_report = worker_folder / "worker.json"
    worker_metrics = json.loads(worker_report.read_text()) if worker_report.exists() else {}
    if worker and worker.returncode and result is None:
        race.errors.append(f"proposal worker exited {worker.returncode}")
    cert = dict(result) if result else {"status": "UNKNOWN", "lane": None}
    for field in ("artifact", "lrat"):
        if cert.get(field) not in (None, "-"):
            cert[field] = str(Path(cert[field]).relative_to(output))
    cert["input_sha256"] = digest(original)
    paths = [output / cert[p] for p in ("artifact", "lrat") if cert.get(p) not in (None, "-")]
    cert["evidence_sha256"] = {str(p.relative_to(output)): digest(p) for p in paths}
    dump_json(output / "certificate.json", cert)
    metrics = dict(
        status=cert["status"], lane=cert["lane"], timeout=(result is None and verified_time >= race.deadline),
        wall_seconds=verified_time - race.started, total_wall_seconds=time.perf_counter() - race.started,
        cpu_core_seconds=cpu, max_process_rss_kib=max(x.ru_maxrss for x in cpu_after),
        evidence_bytes=sum(p.stat().st_size for p in paths),
        verification_seconds=cert.get("verification_seconds"),
        submitted_clauses=len(sent), imports_used=cert.get("imports_used", 0), worker=worker_metrics,
        device_requested=device, seed=seed, mode=mode, native=race.metrics, errors=race.errors,
    )
    dump_json(output / "result.json", metrics)
    return cert, metrics


def verify(input_path, output):
    output = Path(output).resolve()
    cert = json.loads((output / "certificate.json").read_text())
    if cert["status"] == "UNKNOWN" or digest(input_path) != cert["input_sha256"]:
        raise ValueError("missing certificate or input digest mismatch")
    if {"sat": "SAT", "unsat": "UNSAT", "parity": "UNSAT"}.get(cert.get("mode")) != cert["status"]:
        raise ValueError("certificate status does not match its proof mode")
    for name, sha in cert["evidence_sha256"].items():
        if digest(output / name) != sha:
            raise ValueError("certificate digest mismatch")
    artifact = "-" if cert["artifact"] == "-" else output / cert["artifact"]
    command = [ROOT / "build/replay", cert["mode"], input_path, artifact]
    if cert.get("lrat"):
        command.append(output / cert["lrat"])
    subprocess.run(command, check=True)
    return cert["status"]


def main():
    p = argparse.ArgumentParser(prog="mlcs")
    verbs = p.add_subparsers(dest="command", required=True)
    solve = verbs.add_parser("solve")
    solve.add_argument("--mode", choices=["baseline", "learned", "rule", "frozen", "gauss"], default="baseline")
    solve.add_argument("--weights", type=Path, default=ROOT / "models/parity.json")
    solve.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    solve.add_argument("--timeout", type=float, default=60)
    solve.add_argument("--seed", type=int, default=0)
    solve.add_argument("--recover-parity", action="store_true")
    for verb in (solve, verbs.add_parser("verify")):
        verb.add_argument("--backend", choices=["cadical", "z3", "cpsat"], default="cadical")
        verb.add_argument("--input", type=Path, required=True)
        verb.add_argument("--evidence", type=Path, required=True)
    args = p.parse_args()
    if args.backend != "cadical":
        from . import frontends
        if args.command == "verify":
            print(frontends.verify_frontend(args.backend, args.input, args.evidence))
            return
        stats = frontends.solve_frontend(args)
    elif args.command == "verify":
        print(verify(args.input, args.evidence))
        return
    else:
        _, stats = race_cnf(args.input, args.evidence, mode=args.mode, weights=args.weights,
                            device=args.device, timeout=args.timeout, seed=args.seed,
                            recover_parity=args.recover_parity)
    print(json.dumps(stats, sort_keys=True))
