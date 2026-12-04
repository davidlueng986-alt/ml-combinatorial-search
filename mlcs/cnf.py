from dataclasses import dataclass
from pathlib import Path
import hashlib
import json


@dataclass(frozen=True)
class CNF:
    variables: int
    clauses: tuple[tuple[int, ...], ...]

    def text(self):
        chunks = [f"p cnf {self.variables} {len(self.clauses)}\n"]
        chunks.extend(" ".join(map(str, (*c, 0))) + "\n" for c in self.clauses)
        return "".join(chunks)

    def accepts(self, model):
        return len(model) == self.variables and all(
            any(model[abs(lit) - 1] == (lit > 0) for lit in clause) for clause in self.clauses
        )


def load(path):
    lines = (line.split() for line in Path(path).read_text().splitlines())
    lines = (parts for parts in lines if parts and parts[0] != "c")
    header = next(lines, [])
    if len(header) != 4 or header[:2] != ["p", "cnf"]:
        raise ValueError("invalid DIMACS header")
    variables, count = map(int, header[2:])
    if not 0 <= variables < 2**31 - 1 or count < 0:
        raise ValueError("invalid DIMACS size")
    clauses, clause = [], []
    for line in lines:
        for word in line:
            literal = int(word)
            if literal == 0:
                clauses.append(tuple(clause))
                clause.clear()
            elif abs(literal) <= variables:
                clause.append(literal)
            else:
                raise ValueError("literal outside DIMACS variable range")
    if clause or len(clauses) != count:
        raise ValueError("DIMACS clause count mismatch")
    return CNF(variables, tuple(clauses))


def dump_json(path, value):
    path = Path(path)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n")
    temp.replace(path)


def digest(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def join_imports(bundles, requests):
    """Copy the proof DAGs and place only clauses consumed by the solver in ID order."""
    steps, seen = [], {}
    for path in bundles:
        batch = json.loads(Path(path).read_text())
        offset = len(steps)
        for item in batch["steps"]:
            if item["kind"] == "add":
                item = dict(item, left=item["left"] + offset, right=item["right"] + offset)
            steps.append(item)
        for entry in batch["clauses"]:
            seen.setdefault(tuple(entry["lits"]), entry["row"] + offset)
    return {"steps": steps, "clauses": [{"row": seen[c], "lits": c} for c in requests]}


def remap_lrat(source, target, initial_count, origins):
    """Densify proof IDs and, for all-RUP traces, hoist certified external inputs."""
    external = {old: initial_count + i + 1 for i, (old, _) in enumerate(origins)}
    n = initial_count + len(external)
    if len(external) != len(origins) or any(i <= initial_count for i in external):
        raise ValueError("invalid external IDs")
    derived = {}

    def map_id(old):
        if 0 < old <= initial_count:
            return old
        if old in external:
            return external[old]
        return derived[old]

    with Path(source).open() as proof, Path(target).open("w") as out:
        for line in proof:
            words = line.split()
            if not words:
                continue
            if words[1] == "d":
                ids = [map_id(int(x)) for x in words[2:-1]]
                out.write(f"{n} d {' '.join(map(str, ids))} 0\n")
                continue
            old = int(words[0])
            boundary = words.index("0", 1)
            hints = list(map(int, words[boundary + 1:-1]))
            if old in external or old <= initial_count or old in derived or words[-1] != "0":
                raise ValueError("ambiguous LRAT ID")
            if origins and any(h <= 0 for h in hints):
                raise ValueError("external-clause hoisting requires a RUP-only trace")
            new_hints = [map_id(h) if h > 0 else -map_id(-h) for h in hints]
            n += 1
            derived[old] = n
            lits = " ".join(words[1:boundary + 1])
            out.write(f"{n} {lits} {' '.join(map(str, new_hints))} 0\n")
