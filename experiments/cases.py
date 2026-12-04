from itertools import combinations, product
import random
from collections import defaultdict

from mlcs.cnf import CNF
from mlcs.parity import clauses_for


def incidence(size, seed, contradiction, mixed=False):
    """Degree-three parity constraints on a randomly relabelled connected graph."""
    if size < 6 or size % 2:
        raise ValueError("size must be even and at least six")
    randomizer = random.Random(seed)
    ring = [(i, (i + 1) % size) for i in range(size)]
    avoid = {frozenset(e) for e in ring}
    while True:
        vertices = list(range(size))
        randomizer.shuffle(vertices)
        matching = list(zip(vertices[::2], vertices[1::2]))
        if all(frozenset(e) not in avoid for e in matching):
            break
    edges = ring + matching
    labels = list(range(1, 1 + len(edges)))
    randomizer.shuffle(labels)
    scope = [[] for _ in range(size)]
    witness = [bool(randomizer.getrandbits(1)) for _ in edges]
    for (u, v), lit in zip(edges, labels, strict=True):
        scope[u].append(lit)
        scope[v].append(lit)
    charges = [sum(witness[v - 1] for v in vs) % 2 for vs in scope]
    if contradiction:
        charges[randomizer.randrange(size)] ^= 1
    clauses = [c for vs, rhs in zip(scope, charges, strict=True)
               for c in clauses_for(tuple(sorted(vs)), bool(rhs))]
    if mixed:
        for _ in range(size * 2):
            vs = randomizer.sample(labels, 3)
            clause = [v if randomizer.getrandbits(1) else -v for v in vs]
            if not any(witness[abs(v)-1] == (v > 0) for v in clause):
                clause[0] *= -1
            clauses.append(tuple(clause))
    randomizer.shuffle(clauses)
    return CNF(len(edges), tuple(clauses))


def guarded_incidence(size, seed, contradiction):
    """Replace missing parity blockers with two clauses sharing a hidden gate."""
    source = incidence(size, seed, contradiction)
    rng = random.Random(seed + 43)
    scopes = defaultdict(list)
    for clause in source.clauses:
        scopes[tuple(map(abs, clause))].append(clause)
    result = []
    for i, clauses in enumerate(scopes.values()):
        rng.shuffle(clauses)
        for j, clause in enumerate(clauses):
            if j < 1 + (i % 2):
                gate = source.variables + rng.randrange(1, 6)
                result.extend([(*clause, gate), (*clause, -gate)])
            else:
                result.append(clause)
    rng.shuffle(result)
    return CNF(source.variables + 5, tuple(result))


def random_cnf(size, seed):
    rng = random.Random(seed)
    return CNF(size, tuple(tuple(v if rng.getrandbits(1) else -v
                                for v in rng.sample(range(1, size + 1), 3))
                           for _ in range(round(size * 4.25))))


def ramsey_33(size):
    ids = {e: i for i, e in enumerate(combinations(range(size), 2), 1)}
    cs = []
    for vertices in combinations(range(size), 3):
        edges = tuple(ids[e] for e in combinations(vertices, 2))
        cs.extend((edges, tuple(-e for e in edges)))
    return CNF(len(ids), tuple(cs))


def mols_pair(n):
    # Pair-of-symbol indicators indexed by (row, column, symbol A, symbol B).
    coords = list(product(range(n), repeat=4))
    cs = []
    for a, b in ((0,1), (0,2), (1,2), (0,3), (1,3), (2,3)):
        for x, y in product(range(n), repeat=2):
            clause = tuple(i for i, t in enumerate(coords, 1) if t[a] == x and t[b] == y)
            cs.append(clause)
            cs.extend((-u, -v) for u, v in combinations(clause, 2))
    return CNF(len(coords), tuple(cs))
