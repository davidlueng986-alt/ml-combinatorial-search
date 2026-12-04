"""Typed native lanes with a reproducible finite Boolean proof boundary."""

import argparse
from functools import lru_cache
from itertools import combinations
from pathlib import Path
import json
import re
import resource
import subprocess
import sys
import tempfile
import time

from .cnf import digest, dump_json
from .encoding import Encoder


def static_smt_script(text):
    words = re.findall(r';[^\n]*|"(?:[^"]|"")*"|\|[^|]*\||[()]|[^\s();]+', text)
    allowed = {
        "set-logic",
        "set-info",
        "set-option",
        "declare-fun",
        "declare-const",
        "define-fun",
        "assert",
        "check-sat",
        "get-model",
        "exit",
    }
    depth = 0
    commands = []
    expect = False
    for w in words:
        if w.startswith(";"):
            continue
        if expect:
            commands.append(w)
            expect = False
        if w == "(":
            expect = depth == 0
            depth += 1
        elif w == ")":
            depth -= 1
        elif depth == 0:
            raise ValueError("expected SMT-LIB commands")
        if depth < 0:
            raise ValueError("unmatched SMT-LIB parentheses")
    if depth or any(c not in allowed for c in commands):
        raise ValueError(
            "supported SMT-LIB fragment is a single static QF Bool/BV query"
        )
    if commands.count("check-sat") > 1:
        raise ValueError("multiple SMT-LIB checks are not supported")
    if "check-sat" in commands:
        suffix = commands[commands.index("check-sat") + 1 :]
        if any(c not in ("get-model", "exit") for c in suffix):
            raise ValueError("mutating commands after check-sat")


class SMTInput:
    def __init__(self, source):
        import z3

        self.z3 = z3
        data = Path(source).read_text()
        static_smt_script(data)
        self.assertions = list(z3.parse_smt2_string(data))
        self.encoder = Encoder()
        self.symbols = {}
        self.memo = {}
        for expr in self.assertions:
            self.encoder.require(self.encode(expr))

    def add_bits(self, a, b, carry=False):
        gate = self.encoder.gate
        result = []
        for x, y in zip(a, b, strict=True):
            result.append(gate((x, y, carry), lambda p, q, r: p ^ q ^ r))
            carry = gate((x, y, carry), lambda p, q, r: sum((p, q, r)) >= 2)
        return tuple(result)

    def less(self, a, b, signed):
        gate = self.encoder.gate
        result = False
        for i, (x, y) in enumerate(zip(a, b, strict=True)):
            if signed and i == len(a) - 1:
                x, y = self.encoder.neg(x), self.encoder.neg(y)
            result = gate((x, y, result), lambda p, q, r: q if p != q else r)
        return result

    def encode(self, node):
        key = node.get_id()
        if key not in self.memo:
            self.memo[key] = self._encode(node)
        return self.memo[key]

    def _encode(self, node):
        z, e = self.z3, self.encoder
        if not z.is_app(node) or not (z.is_bool(node) or z.is_bv(node)):
            raise ValueError(f"unsupported SMT theory for {node.sexpr()[:120]}")
        if z.is_true(node) or z.is_false(node):
            return z.is_true(node)
        if z.is_bv_value(node):
            return tuple(bool(node.as_long() >> i & 1) for i in range(node.size()))
        kind = node.decl().kind()
        if kind == z.Z3_OP_UNINTERPRETED:
            if node.num_args():
                raise ValueError("uninterpreted functions are unsupported")
            symbol = node.sexpr()
            self.symbols[symbol] = node
            if z.is_bool(node):
                return e.new((symbol, None))
            return tuple(e.new((symbol, i)) for i in range(node.size()))
        args = [self.encode(a) for a in node.children()]
        if kind == z.Z3_OP_NOT:
            return e.neg(args[0])
        if kind == z.Z3_OP_AND:
            return e.conjunction(args)
        if kind == z.Z3_OP_OR:
            return e.disjunction(args)
        if kind == z.Z3_OP_XOR:
            result = False
            for a in args:
                result = e.gate((result, a), lambda p, q: p ^ q)
            return result
        if kind == z.Z3_OP_IMPLIES:
            return e.disjunction((e.neg(args[0]), args[1]))
        if kind in (z.Z3_OP_EQ, z.Z3_OP_IFF, z.Z3_OP_DISTINCT):
            pairs = (
                (args[i], args[j])
                for i in range(len(args))
                for j in range(i + 1, len(args))
                if kind == z.Z3_OP_DISTINCT or j == i + 1
            )
            eqs = []
            for a, b in pairs:
                bounds = zip(a, b, strict=True) if isinstance(a, tuple) else [(a, b)]
                one = e.conjunction(
                    e.gate((x, y), lambda p, q: p == q) for x, y in bounds
                )
                eqs.append(e.neg(one) if kind == z.Z3_OP_DISTINCT else one)
            return e.conjunction(eqs)
        if kind == z.Z3_OP_ITE:
            guard, a, b = args
            select = lambda x, y: e.gate((guard, x, y), lambda p, q, r: q if p else r)
            return (
                tuple(select(x, y) for x, y in zip(a, b, strict=True))
                if isinstance(a, tuple)
                else select(a, b)
            )
        if kind == z.Z3_OP_BNOT:
            return tuple(e.neg(x) for x in args[0])
        gates = {
            z.Z3_OP_BAND: lambda p, q: p and q,
            z.Z3_OP_BOR: lambda p, q: p or q,
            z.Z3_OP_BXOR: lambda p, q: p ^ q,
        }
        if kind in gates:
            result = args[0]
            for b in args[1:]:
                result = tuple(
                    e.gate((x, y), gates[kind]) for x, y in zip(result, b, strict=True)
                )
            return result
        if kind == z.Z3_OP_BADD:
            result = args[0]
            for b in args[1:]:
                result = self.add_bits(result, b)
            return result
        if kind in (z.Z3_OP_BSUB, z.Z3_OP_BNEG):
            a, b = args if len(args) == 2 else ((False,) * len(args[0]), args[0])
            return self.add_bits(a, tuple(e.neg(v) for v in b), True)
        if kind == z.Z3_OP_BMUL:
            result = args[0]
            for b in args[1:]:
                n = len(result)
                terms = []
                for i, y in enumerate(b):
                    terms.append(
                        (False,) * i
                        + tuple(
                            e.gate((x, y), lambda p, q: p and q)
                            for x in result[: n - i]
                        )
                    )
                result = (False,) * n
                for row in terms:
                    result = self.add_bits(result, row)
            return result
        if kind == z.Z3_OP_CONCAT:
            return tuple(v for a in reversed(args) for v in a)
        if kind == z.Z3_OP_EXTRACT:
            hi, lo = node.params()
            return args[0][lo : hi + 1]
        if kind in (z.Z3_OP_ZERO_EXT, z.Z3_OP_SIGN_EXT):
            return (
                args[0]
                + (args[0][-1] if kind == z.Z3_OP_SIGN_EXT else False,)
                * node.params()[0]
            )
        order = {
            z.Z3_OP_ULT: (False, False, False),
            z.Z3_OP_ULEQ: (True, True, False),
            z.Z3_OP_UGT: (True, False, False),
            z.Z3_OP_UGEQ: (False, True, False),
            z.Z3_OP_SLT: (False, False, True),
            z.Z3_OP_SLEQ: (True, True, True),
            z.Z3_OP_SGT: (True, False, True),
            z.Z3_OP_SGEQ: (False, True, True),
        }
        if kind in order:
            swap, invert, signed = order[kind]
            a, b = reversed(args) if swap else args
            result = self.less(a, b, signed)
            return e.neg(result) if invert else result
        if kind in (z.Z3_OP_BSHL, z.Z3_OP_BLSHR, z.Z3_OP_BASHR):
            a, b = args
            for i, bit in enumerate(b):
                distance = min(len(a), 1 << i)
                if kind == z.Z3_OP_BSHL:
                    target = (False,) * distance + a[: len(a) - distance]
                else:
                    fill = a[-1] if kind == z.Z3_OP_BASHR else False
                    target = a[distance:] + (fill,) * distance
                a = tuple(
                    e.gate((bit, x, y), lambda p, q, r: r if p else q)
                    for x, y in zip(a, target, strict=True)
                )
            return a
        raise ValueError(f"unsupported SMT operator {node.decl()}")

    def model_to_cnf(self, model):
        return self.encoder.from_model(
            lambda t: model[t[0]] if t[1] is None else (model[t[0]] >> t[1]) & 1
        )

    def projection(self, bits):
        result = {
            name: False if self.z3.is_bool(node) else 0
            for name, node in self.symbols.items()
        }
        for i, t in enumerate(self.encoder.terms):
            if t is not None:
                name, bit = t
                if bit is None:
                    result[name] = bits[i]
                elif bits[i]:
                    result[name] |= 1 << bit
        return result

    def check_projection(self, model):
        z = self.z3
        for name, node in self.symbols.items():
            value = model[name]
            if z.is_bool(node):
                if type(value) is not bool:
                    raise ValueError("Boolean witness must contain a Boolean value")
            elif type(value) is not int or not 0 <= value < 1 << node.size():
                raise ValueError("bit-vector witness outside the source width")
        pairs = [
            (
                node,
                (
                    z.BoolVal(model[name])
                    if z.is_bool(node)
                    else z.BitVecVal(model[name], node.size())
                ),
            )
            for name, node in self.symbols.items()
        ]
        if not all(
            z.is_true(z.simplify(z.substitute(c, *pairs))) for c in self.assertions
        ):
            raise ValueError("assignment falsifies original SMT assertion")

    def native_factory(self, seed, augmented):
        z = self.z3
        solver = z.Solver()
        solver.set(random_seed=seed)
        solver.add(*self.assertions)
        terms = None
        if augmented:
            terms = self.encoder.native_terms(
                lambda t: (
                    self.symbols[t[0]]
                    if t[1] is None
                    else z.Extract(t[1], t[1], self.symbols[t[0]]) == 1
                ),
                z,
            )

        def attempt(seconds, clauses):
            if clauses:
                solver.add(
                    *(
                        z.Or(
                            *[
                                terms[abs(l) - 1] if l > 0 else z.Not(terms[-l - 1])
                                for l in row
                            ]
                        )
                        for row in clauses
                    )
                )
            solver.set(timeout=max(1, round(1000 * seconds)))
            status = solver.check()
            if status == z.sat:
                m = solver.model()
                model = {
                    name: (
                        z.is_true(m.eval(a, model_completion=True))
                        if z.is_bool(a)
                        else m.eval(a, model_completion=True).as_long()
                    )
                    for name, a in self.symbols.items()
                }
                return {"status": "SAT", "model": model}
            return {"status": "UNSAT" if status == z.unsat else "UNKNOWN"}

        return attempt


def in_domain(value, interval):
    return any(
        a <= value <= b for a, b in zip(interval[::2], interval[1::2], strict=True)
    )


class CPInput:
    def __init__(self, source, maximum=None):
        from ortools.sat.python import cp_model

        self.cp = cp_model
        self.native = cp_model.CpModel()
        pp = self.native.Proto()
        pp.ParseFromString(Path(source).read_bytes())
        if pp.HasField("floating_point_objective"):
            raise ValueError("floating-point objectives are unsupported")
        if pp.assumptions or pp.solution_hint.vars:
            raise ValueError(
                "assumptions and solution hints are unsupported in the finite bridge"
            )
        error = self.native.validate()
        if error:
            raise ValueError(error)
        self.has_objective = pp.HasField("objective")
        self.objective = {}
        if self.has_objective:
            self.objective = self.linear_terms(pp.objective)
        self.encoder = Encoder()
        self.domains = []
        self.cells = {}
        for i, var in enumerate(pp.variables):
            count = sum(
                b - a + 1
                for a, b in zip(var.domain[::2], var.domain[1::2], strict=True)
            )
            if not 1 <= count <= 32:
                raise ValueError("CP domains must contain 1 to 32 integers")
            values = tuple(
                sorted(
                    {
                        v
                        for a, b in zip(var.domain[::2], var.domain[1::2], strict=True)
                        for v in range(a, b + 1)
                    }
                )
            )
            self.domains.append(values)
            if values == (0, 1):
                v = self.encoder.new((i, 1))
                self.cells[i, 0] = -v
                self.cells[i, 1] = v
            else:
                atoms = [self.encoder.new((i, v)) for v in values]
                self.cells.update(
                    {(i, value): a for value, a in zip(values, atoms, strict=True)}
                )
                self.encoder.clause(atoms)
                for a, b in combinations(atoms, 2):
                    self.encoder.clause([-a, -b])
        for c in pp.constraints:
            self.lower(c)
        if pp.objective.domain:
            raise ValueError("CP objective domains are unsupported")
        if maximum is not None:
            self.encoder.require(
                self.sum_constraint(self.objective, ((None, maximum),))
            )

    def lit(self, literal, assignment):
        ref = literal if literal >= 0 else -literal - 1
        if not set(self.domains[ref]) <= {0, 1}:
            raise ValueError("non-Boolean enforcement or logical literal")
        return assignment[ref] == int(literal >= 0)

    def raw_objective(self, assignment):
        return sum(weight * assignment[i] for i, weight in self.objective.items())

    @staticmethod
    def linear_terms(linear):
        terms = {}
        for i, w in zip(linear.vars, linear.coeffs, strict=True):
            ref = i if i >= 0 else -i - 1
            terms[ref] = terms.get(ref, 0) + (w if i >= 0 else -w)
        return {i: weight for i, weight in terms.items() if weight}

    def atom(self, literal):
        var = literal if literal >= 0 else -literal - 1
        domain = self.domains[var]
        if domain == (0, 1):
            return self.cells[var, int(literal >= 0)]
        if domain in ((0,), (1,)):
            return domain[0] == int(literal >= 0)
        raise ValueError("non-Boolean enforcement or logical literal")

    def lower(self, constraint):
        kind = constraint.WhichOneof("constraint")
        e = self.encoder
        disabled = [e.neg(self.atom(lit)) for lit in constraint.enforcement_literal]
        if kind == "linear":
            linear = constraint.linear
            intervals = tuple(zip(linear.domain[::2], linear.domain[1::2], strict=True))
            e.clause(
                [*disabled, self.sum_constraint(self.linear_terms(linear), intervals)]
            )
            return
        if kind not in (
            "bool_or",
            "bool_and",
            "bool_xor",
            "at_most_one",
            "exactly_one",
        ):
            raise ValueError(f"unsupported CP-SAT constraint {kind}")
        literals = [self.atom(lit) for lit in getattr(constraint, kind).literals]
        if kind == "bool_or":
            e.clause([*disabled, *literals])
        elif kind == "bool_and":
            for lit in literals:
                e.clause([*disabled, lit])
        elif kind == "bool_xor":
            rhs = False
            for lit in literals:
                rhs = e.gate((rhs, lit), lambda a, b: a ^ b)
            e.clause([*disabled, rhs])
        else:
            seen = False
            for lit in literals:
                e.clause([*disabled, e.neg(seen), e.neg(lit)])
                seen = e.disjunction((seen, lit))
            if kind == "exactly_one":
                e.clause([*disabled, seen])

    def sum_constraint(self, coefficients, intervals):
        """Exact decision diagram on remaining attainable sums."""
        e = self.encoder
        terms = tuple(
            sorted(coefficients.items(), key=lambda pair: (-abs(pair[1]), pair[0]))
        )
        bounds = [(0, 0)] * (len(terms) + 1)
        for i in range(len(terms) - 1, -1, -1):
            var, weight = terms[i]
            values = [weight * x for x in self.domains[var]]
            lo, hi = bounds[i + 1]
            bounds[i] = lo + min(values), hi + max(values)
        expanded = 0

        @lru_cache(None)
        def decide(i, prefix):
            nonlocal expanded
            lo, hi = (prefix + bound for bound in bounds[i])
            if any((a is None or a <= lo) and hi <= b for a, b in intervals):
                return True
            if all(b < lo or (a is not None and hi < a) for a, b in intervals):
                return False
            expanded += 1
            if expanded > 65536:
                raise ValueError("CP linear decision diagram exceeds 65536 states")
            var, weight = terms[i]
            return e.disjunction(
                e.conjunction((self.cells[var, x], decide(i + 1, prefix + weight * x)))
                for x in self.domains[var]
            )

        try:
            return decide(0, 0)
        except RecursionError as exc:
            raise ValueError(
                "CP linear decision diagram exceeds interpreter depth"
            ) from exc

    def model_to_cnf(self, model):
        return self.encoder.from_model(lambda t: model[t[0]] == t[1])

    def projection(self, bits):
        values = []
        for i, domain in enumerate(self.domains):
            selected = [
                x
                for x in domain
                if bits[abs(self.cells[i, x]) - 1] == (self.cells[i, x] > 0)
            ]
            if len(selected) != 1:
                raise ValueError("CP variable lacks a unique domain value")
            values.append(selected[0])
        return values

    def check_projection(self, model):
        # Decode and re-evaluate the original finite relations without a solver.
        pp = self.native.Proto()
        if len(model) != len(self.domains) or any(
            type(x) is not int or x not in vs
            for x, vs in zip(model, self.domains, strict=True)
        ):
            raise ValueError("CP assignment outside source domain")
        for c in pp.constraints:
            if not all(self.lit(x, model) for x in c.enforcement_literal):
                continue
            k = c.WhichOneof("constraint")
            if k == "linear":
                ok = in_domain(
                    sum(w * model[i] for i, w in self.linear_terms(c.linear).items()),
                    c.linear.domain,
                )
            else:
                values = [self.lit(x, model) for x in getattr(c, k).literals]
                ok = {
                    "bool_and": all(values),
                    "bool_or": any(values),
                    "bool_xor": sum(values) % 2 == 1,
                    "at_most_one": sum(values) <= 1,
                    "exactly_one": sum(values) == 1,
                }[k]
            if not ok:
                raise ValueError("assignment falsifies original CP-SAT constraint")

    def native_factory(self, seed, augmented):
        cp = self.cp
        m = self.native
        n = len(self.domains)
        terms = []

        def add_clauses(clauses):
            for clause in clauses:
                m.add_bool_or(
                    [terms[l - 1] if l > 0 else ~terms[-l - 1] for l in clause]
                )

        if augmented:
            for index, term in enumerate(self.encoder.terms):
                if term is None:
                    terms.append(m.new_bool_var(f"mlcs_gate_{index}"))
                    continue
                i, x = term
                v = m.get_int_var_from_proto_index(i)
                if self.domains[i] == (0, 1):
                    terms.append(m.get_bool_var_from_proto_index(i))
                else:
                    b = m.new_bool_var(f"mlcs_eq_{i}_{x}")
                    m.add(v == x).only_enforce_if(b)
                    m.add(v != x).only_enforce_if(~b)
                    terms.append(b)
            for definition in self.encoder.definitions:
                add_clauses(self.encoder.definition_clauses(*definition))

        def attempt(seconds, clauses):
            add_clauses(clauses)
            s = cp.CpSolver()
            s.parameters.num_search_workers = 1
            s.parameters.random_seed = seed
            s.parameters.max_time_in_seconds = seconds
            status = s.solve(m)
            if status in (cp.OPTIMAL, cp.FEASIBLE):
                model = list(s.ResponseProto().solution[:n])
                result = {
                    "status": "SAT",
                    "native_status": s.status_name(status),
                    "model": model,
                    "applied": len(clauses),
                }
                if self.has_objective:
                    result["raw_objective"] = self.raw_objective(model)
                return result
            return {
                "status": "UNSAT" if status == cp.INFEASIBLE else "UNKNOWN",
                "native_status": s.status_name(status),
                "applied": len(clauses),
            }

        return attempt


def frontend(backend, source, cutoff=None):
    return SMTInput(source) if backend == "z3" else CPInput(source, cutoff)


def native(backend, source, out, seconds, seed, discovery=None):
    parsed = frontend(backend, source)
    attempt = parsed.native_factory(seed, bool(discovery))
    if discovery is None:
        dump_json(out, attempt(max(seconds, 0.001), []))
        return
    deadline = time.perf_counter() + seconds
    seen = set()
    applied = 0
    while time.perf_counter() < deadline:
        clauses = []
        for event in sorted(Path(discovery).glob("ready-*.json")):
            if event in seen:
                continue
            seen.add(event)
            r = json.loads(event.read_text())
            if r["kind"] == "inject":
                bundle = json.loads((Path(discovery) / r["file"]).read_text())
                clauses.extend(c["lits"] for c in bundle["clauses"])
        result = attempt(min(0.12, max(0.001, deadline - time.perf_counter())), clauses)
        applied += result.get("applied", len(clauses))
        if result["status"] != "UNKNOWN":
            result["applied"] = applied
            dump_json(out, result)
            return
    dump_json(out, {"status": "UNKNOWN", "applied": applied})


def model_bits(root):
    cert = json.loads((root / "certificate.json").read_text())
    return [int(v) > 0 for v in (root / cert["artifact"]).read_text().split()]


def solve_frontend(args):
    from .solve import ROOT, race_cnf

    started = time.perf_counter()
    cpu_start = [
        resource.getrusage(x) for x in (resource.RUSAGE_SELF, resource.RUSAGE_CHILDREN)
    ]
    f = frontend(args.backend, args.input)
    root = args.evidence.resolve()
    kwargs = dict(
        mode=args.mode,
        weights=args.weights,
        device=args.device,
        recover_parity=args.recover_parity,
        timeout=args.timeout,
        seed=args.seed,
        started=started,
    )
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "lowered.cnf"
        path.write_text(f.encoder.cnf().text())
        outcome, stats = race_cnf(
            path,
            root,
            native_backend=args.backend,
            source=args.input,
            frontends=f,
            **kwargs,
        )
    binding = {
        "backend": args.backend,
        "source_sha256": digest(args.input),
        "lowered_sha256": digest(root / "original.cnf"),
        "scope": "trusted finite source-to-CNF encoding",
    }
    if outcome["status"] == "SAT":
        model = f.projection(model_bits(root))
        f.check_projection(model)
        dump_json(root / "source-model.json", model)
    if args.backend == "cpsat" and f.has_objective and outcome["status"] == "SAT":
        remaining = started + args.timeout - time.perf_counter()
        state = root / "opt-native.json"
        if remaining > 0.2:
            try:
                subprocess.run(
                    [
                        sys.executable,
                        "-m",
                        "mlcs.frontends",
                        "native",
                        "cpsat",
                        str(args.input),
                        str(state),
                        str(remaining * 0.45),
                        str(args.seed),
                    ],
                    timeout=remaining * 0.6,
                    check=True,
                )
            except (subprocess.TimeoutExpired, subprocess.CalledProcessError):
                pass
        incumbent = root / outcome["artifact"]
        value = f.raw_objective(model)
        if state.exists() and (o := json.loads(state.read_text()))["status"] == "SAT":
            candidate = o["model"]
            f.check_projection(candidate)
            if f.raw_objective(candidate) < value:
                new_incumbent = root / "incumbent.txt"
                bits = f.model_to_cnf(candidate)
                new_incumbent.write_text(
                    " ".join(str(i + 1 if b else -i - 1) for i, b in enumerate(bits))
                    + "\n"
                )
                remaining = started + args.timeout - time.perf_counter()
                if remaining > 0:
                    try:
                        subprocess.run(
                            [
                                ROOT / "build/replay",
                                "sat",
                                root / "original.cnf",
                                new_incumbent,
                            ],
                            capture_output=True,
                            timeout=remaining,
                            check=True,
                        )
                    except (subprocess.TimeoutExpired, subprocess.CalledProcessError):
                        pass
                    else:
                        model, incumbent, value = (
                            candidate,
                            new_incumbent,
                            f.raw_objective(candidate),
                        )
        binding["incumbent"] = str(incumbent.relative_to(root))
        binding["incumbent_sha256"] = digest(incumbent)
        binding["raw_objective"] = value
        stats["status"] = "FEASIBLE"
        stats["raw_objective"] = value
        dump_json(root / "source-model.json", model)
        remaining = started + args.timeout - time.perf_counter()
        if remaining > 0:
            with tempfile.TemporaryDirectory() as d:
                lower = Path(d) / "better.cnf"
                try:
                    lower.write_text(
                        frontend("cpsat", args.input, value - 1).encoder.cnf().text()
                    )
                    remaining = started + args.timeout - time.perf_counter()
                    if remaining > 0:
                        result, bound_stats = race_cnf(
                            lower,
                            root / "optimality",
                            **dict(kwargs, started=None, timeout=remaining),
                        )
                        if result["status"] == "UNSAT":
                            stats["status"] = "OPTIMAL"
                            binding["optimality"] = "optimality"
                        stats["optimality_stats"] = bound_stats
                except ValueError as exc:
                    stats["errors"].append(f"strict objective cutoff: {exc}")
    dump_json(root / "source-binding.json", binding)
    stats["backend"] = args.backend
    stats["source_scope"] = binding["scope"]
    stats["total_wall_seconds"] = time.perf_counter() - started
    end = [
        resource.getrusage(x) for x in (resource.RUSAGE_SELF, resource.RUSAGE_CHILDREN)
    ]
    stats["cpu_core_seconds"] = sum(
        a.ru_utime + a.ru_stime - b.ru_utime - b.ru_stime
        for a, b in zip(end, cpu_start, strict=True)
    )
    stats["max_process_rss_kib"] = max(u.ru_maxrss for u in end)
    stats["evidence_bytes"] += sum(
        p.stat().st_size
        for p in (
            root / "source-binding.json",
            root / "source-model.json",
            root / "incumbent.txt",
        )
        if p.exists()
    ) + stats.get("optimality_stats", {}).get("evidence_bytes", 0)
    dump_json(root / "result.json", stats)
    return stats


def verify_frontend(backend, source, root):
    from .solve import verify

    root = Path(root)
    binding = json.loads((root / "source-binding.json").read_text())
    if binding["backend"] != backend or binding["source_sha256"] != digest(source):
        raise ValueError("native input digest or backend mismatch")
    f = frontend(backend, source)
    path = root / "original.cnf"
    if f.encoder.cnf().text() != path.read_text() or binding[
        "lowered_sha256"
    ] != digest(path):
        raise ValueError("lowering differs from the certificate")
    status = verify(path, root)
    if status == "SAT":
        model = json.loads((root / "source-model.json").read_text())
        f.check_projection(model)
        f.model_to_cnf(model)
        if backend == "cpsat" and f.has_objective:
            from .solve import ROOT

            incumbent = root / binding["incumbent"]
            if digest(incumbent) != binding["incumbent_sha256"]:
                raise ValueError("incumbent digest mismatch")
            if [int(v) > 0 for v in incumbent.read_text().split()] != f.model_to_cnf(
                model
            ):
                raise ValueError("objective model and certified incumbent differ")
            subprocess.run([ROOT / "build/replay", "sat", path, incumbent], check=True)
            value = f.raw_objective(model)
            if value != binding["raw_objective"]:
                raise ValueError("incumbent objective mismatch")
            if "optimality" not in binding:
                return "FEASIBLE"
            bound = root / "optimality"
            strict = frontend(backend, source, value - 1).encoder.cnf().text()
            if (
                strict != (bound / "original.cnf").read_text()
                or verify(bound / "original.cnf", bound) != "UNSAT"
            ):
                raise ValueError("lower bound is not certified")
            return "OPTIMAL"
        if model != f.projection(model_bits(root)):
            raise ValueError("typed witness differs from the certified assignment")
    return status


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("command", choices=["native"])
    p.add_argument("backend", choices=["z3", "cpsat"])
    p.add_argument("source", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("seconds", type=float)
    p.add_argument("seed", type=int)
    p.add_argument("discovery", type=Path, nargs="?")
    a = p.parse_args()
    native(a.backend, a.source, a.out, a.seconds, a.seed, a.discovery)
