from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from itertools import combinations, product
from math import log1p


def clauses_for(variables, rhs):
    for bits in product((False, True), repeat=len(variables)):
        if sum(bits) % 2 != rhs:
            yield tuple(-v if b else v for v, b in zip(variables, bits, strict=True))


@dataclass(frozen=True)
class Equation:
    variables: tuple[int, ...]
    rhs: bool

    def add(self, other):
        # Match Lean's fold over the left row, toggling the right row.
        variables = list(other.variables)
        for v in self.variables:
            if v in variables:
                variables.remove(v)
            else:
                variables.insert(0, v)
        return Equation(tuple(variables), self.rhs ^ other.rhs)

    def key(self):
        return frozenset(self.variables), self.rhs


@dataclass(frozen=True)
class Step:
    row: Equation
    source: tuple[int, ...] = ()
    parents: tuple[int, int] | None = None
    resolutions: tuple[tuple[int, int, int], ...] = ()


class RowStore:
    def __init__(self, formula, recover=False):
        self.formula = formula
        self.recover = recover
        self.steps = []
        self.keys = {}
        footprints = defaultdict(dict)
        self.occurrences = Counter()
        self.original = {}
        self.projections = None
        for i, c in enumerate(formula.clauses):
            key = frozenset(c)
            self.original.setdefault(key, i)
            self.occurrences.update(abs(x) for x in key)
            if 2 <= len(key) <= 5 and len({abs(x) for x in key}) == len(key):
                scope = tuple(sorted(map(abs, key)))
                forbidden_parity = sum(l < 0 for l in key) % 2
                footprints[scope].setdefault(forbidden_parity, {})[key] = i
        self.guesses = []
        for vs, groups in footprints.items():
            for bad, found in groups.items():
                required = 1 << (len(vs) - 1)
                if len(found) >= max(2, required - (2 if recover else 1)):
                    self.guesses.append(Step(Equation(vs, not bad), tuple(found.values())))

    def supports(self, step):
        """The cheap, independent premise check mirrors the certified rule."""
        c = [frozenset(self.formula.clauses[i]) for i in step.source]
        for pivot, pos, neg in step.resolutions:
            resolved = (frozenset(self.formula.clauses[pos]) - {pivot}) | (
                frozenset(self.formula.clauses[neg]) - {-pivot}
            )
            c.append(resolved)
        return all(any(d <= set(block) for d in c)
                   for block in clauses_for(step.row.variables, step.row.rhs))

    def complete(self, step):
        """Try to reconstruct the missing parity blockers with short resolution proofs."""
        if self.supports(step):
            return step
        if not self.recover:
            return None
        if self.projections is None:
            self.projections = defaultdict(dict)
            for clause, index in self.original.items():
                if len(clause) > 6:
                    continue
                for lit in sorted(clause):
                    self.projections[clause - {lit}][lit] = index
        source = list(step.source)
        known = {frozenset(self.formula.clauses[i]) for i in source}
        resolutions = list(step.resolutions)
        for block in clauses_for(step.row.variables, step.row.rhs):
            target = frozenset(block)
            if any(clause <= target for clause in known):
                continue
            subsets = [frozenset(items) for size in range(len(block), -1, -1)
                       for items in combinations(block, size)]
            if (direct := next((c for c in subsets if c in self.original), None)) is not None:
                source.append(self.original[direct])
                known.add(direct)
                continue
            if (resolution := self.resolution(subsets)) is None:
                return None
            resolutions.append(resolution)
        return replace(step, source=tuple(source), resolutions=tuple(resolutions))

    def resolution(self, subsets):
        seen = {}
        for c in subsets:
            for lit, index in self.projections.get(c, {}).items():
                if -lit in seen:
                    opposite = seen[-lit]
                    return (lit, index, opposite) if lit > 0 else (-lit, opposite, index)
                seen.setdefault(lit, index)
        return None

    def insert(self, step):
        key = step.row.key()
        if key in self.keys or (not step.row.variables and not step.row.rhs):
            return None
        self.keys[key] = len(self.steps)
        self.steps.append(step)
        return len(self.steps) - 1

    def bundle(self, outputs):
        needed = set(outputs)
        todo = list(needed)
        while todo:
            step = self.steps[todo.pop()]
            for parent in step.parents or ():
                if parent not in needed:
                    needed.add(parent)
                    todo.append(parent)
        mapping, proof, clauses = {}, [], []
        for idx in sorted(needed):
            item = self.steps[idx]
            mapping[idx] = len(proof)
            if item.parents is None:
                entry = dict(kind="given", vars=[v - 1 for v in item.row.variables],
                             rhs=item.row.rhs, support=item.source)
                if item.resolutions:
                    entry["resolutions"] = [[pivot - 1, pos, neg] for pivot, pos, neg in item.resolutions]
                proof.append(entry)
            else:
                i, j = item.parents
                proof.append(dict(kind="add", left=mapping[i], right=mapping[j]))
        for idx in outputs:
            r = self.steps[idx].row
            clauses.extend(dict(row=mapping[idx], lits=c) for c in clauses_for(r.variables, r.rhs)
                           if frozenset(c) not in self.original or not c)
        return dict(steps=proof, clauses=clauses)

    def eliminate(self, order):
        """Sparse classical Gaussian elimination independent of traces and weights."""
        pivots = {}
        outputs = []
        for idx in order:
            while self.steps[idx].row.variables:
                row = self.steps[idx].row
                v = min(row.variables)
                if v not in pivots:
                    pivots[v] = idx
                    if self.steps[idx].parents is not None and len(row.variables) <= 3:
                        outputs.append(idx)
                    break
                other = pivots[v]
                result = row.add(self.steps[other].row)
                new = self.insert(Step(result, parents=(idx, other)))
                if new is None:
                    # A previously proved row still has to be reduced against the current basis.
                    if not result.variables:
                        break
                    new = self.keys[result.key()]
                idx = new
            else:
                if self.steps[idx].row.rhs:
                    return [idx], None
        model = [False] * self.formula.variables
        for pivot, idx in sorted(pivots.items(), reverse=True):
            row = self.steps[idx].row
            model[pivot - 1] = row.rhs ^ bool(sum(model[v - 1] for v in row.variables if v != pivot) % 2)
        return outputs, model


def row_features(row, occurrences, activity, *, left=0, right=0, overlap=0, completeness=1.0):
    size = len(row.variables)
    counts = [occurrences[v] for v in row.variables]
    pressure = [activity[v] for v in row.variables]
    return [
        size, float(row.rhs), left, right, overlap, completeness,
        log1p(sum(counts)), log1p(max(counts, default=0)),
        log1p(sum(pressure)), log1p(max(pressure, default=0)), float(size == 0),
        float(size <= 2), log1p(sum(activity.values())),
    ]
