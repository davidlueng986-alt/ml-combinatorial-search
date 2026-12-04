import json
from itertools import combinations
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess
import sys
import unittest

from experiments.cases import guarded_incidence, incidence
from mlcs.cnf import CNF, dump_json
from mlcs.parity import RowStore, Step
from mlcs.solve import prepare_native


class SolverTests(unittest.TestCase):
    def command(self, *args):
        return subprocess.run([sys.executable, "-m", "mlcs", *map(str,args)],
                              capture_output=True, text=True, check=True)

    def test_plain_sat_unsat_and_empty_clause(self):
        cases = [(CNF(2, ((1, -2),)), "SAT"), (CNF(1, ((1,), (-1,))), "UNSAT"),
                 (CNF(0, ((),)), "UNSAT"), (CNF(0, ()), "SAT")]
        with TemporaryDirectory() as folder:
            root = Path(folder)
            for i, (f, expected) in enumerate(cases):
                fpath = root / f"{i}.cnf"
                fpath.write_text(f.text())
                result = root / str(i)
                row = json.loads(self.command("solve", "--input", fpath, "--evidence", result).stdout)
                self.assertEqual(row["status"], expected)
                checked = self.command("verify", "--input", fpath, "--evidence", result)
                self.assertEqual(checked.stdout.splitlines()[-1], expected)

    def test_corrupted_parity_source_rejected(self):
        cnf = incidence(10, 2026, True)
        rows = RowStore(cnf)
        idx = rows.insert(rows.guesses[0])
        bundle = rows.bundle([idx])
        bundle["steps"][0]["support"] = []
        with TemporaryDirectory() as folder:
            root = Path(folder)
            source, evidence = root / "original.cnf", root / "bad.json"
            source.write_text(cnf.text())
            dump_json(evidence, bundle)
            result = subprocess.run(["build/replay", "lemmas", source, evidence], capture_output=True)
            self.assertNotEqual(result.returncode, 0)

    def test_gaussian_contradiction_lean(self):
        cnf = incidence(14, 120311, True, True)
        rows = RowStore(cnf)
        indices = [rows.insert(x) for x in rows.guesses if rows.supports(x)]
        out, model = rows.eliminate([i for i in indices if i is not None])
        self.assertIsNone(model)
        with TemporaryDirectory() as folder:
            root = Path(folder)
            source, evidence = root / "original.cnf", root / "proof.json"
            source.write_text(cnf.text())
            dump_json(evidence, rows.bundle(out))
            subprocess.run(["build/replay", "parity", source, evidence], capture_output=True, check=True)

    def test_nonempty_external_clauses_stitch_to_original(self):
        cnf = incidence(18, 120311, True)
        bank = RowStore(cnf)
        rows = [bank.insert(step) for step in bank.guesses if bank.supports(step)]
        derived = []
        for i, j in combinations(rows, 2):
            left, right = bank.steps[i].row, bank.steps[j].row
            if len(set(left.variables) & set(right.variables)) == 1:
                index = bank.insert(Step(left.add(right), parents=(i, j)))
                if index is not None:
                    derived.append(index)
        with TemporaryDirectory() as folder:
            root = Path(folder)
            source, evidence = root / "original.cnf", root / "proposals.json"
            source.write_text(cnf.text())
            bundle = bank.bundle(derived)
            dump_json(evidence, bundle)
            subprocess.run(["build/replay", "lemmas", source, evidence], check=True, capture_output=True)
            sent = {tuple(item["lits"]): evidence for item in bundle["clauses"]}
            self.assertTrue(sent and all(sent))
            messages = "".join(" ".join(map(str, (*lits, 0))) + "\n" for lits in sent)
            subprocess.run(["build/cadical-lane", source, root, "17", "trace"], input=messages,
                           text=True, stdout=subprocess.DEVNULL, check=True, timeout=10)
            result = prepare_native("augmented", root, cnf, sent)
            self.assertGreater(result["imports_used"], 0)
            subprocess.run(["build/replay", "unsat", source, result["artifact"], result["lrat"]],
                           check=True, capture_output=True)

    def test_recover_hidden_parity_and_reject_wrong_pivot(self):
        cnf = guarded_incidence(24, 540111, True)
        bank = RowStore(cnf, recover=True)
        proved_rows = [resolved for step in bank.guesses if (resolved := bank.complete(step)) is not None]
        self.assertEqual(len(proved_rows), 24)
        self.assertTrue(all(row.resolutions and bank.supports(row) for row in proved_rows))
        rows = [bank.insert(row) for row in proved_rows]
        outputs, model = bank.eliminate(rows)
        self.assertIsNone(model)
        with TemporaryDirectory() as folder:
            root = Path(folder)
            source, evidence = root / "original.cnf", root / "proof.json"
            source.write_text(cnf.text())
            bundle = bank.bundle(outputs)
            dump_json(evidence, bundle)
            command = ["build/replay", "parity", source, evidence]
            subprocess.run(command, capture_output=True, check=True)
            premise = next(s for s in bundle["steps"] if s.get("resolutions"))
            premise["resolutions"][0][0] = cnf.variables + 1
            dump_json(evidence, bundle)
            self.assertNotEqual(subprocess.run(command, capture_output=True).returncode, 0)

    def test_z3_bitvector_witness_and_refutation(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            for label, extra in (("SAT", ""), ("UNSAT", "(assert (= x #b0000))")):
                source = root / f"{label}.smt2"
                source.write_text(
                    "(set-logic QF_BV) (declare-const x (_ BitVec 4)) "
                    "(assert (= (bvadd x #b0001) #b0000)) "
                    "(assert (bvslt x #b0000)) "
                    "(assert (= ((_ extract 3 2) x) #b11)) "
                    + extra + " (check-sat)"
                )
                args = ("--backend", "z3", "--input", source, "--evidence", root / label)
                self.assertEqual(json.loads(self.command("solve", *args).stdout)["status"], label)
                self.assertEqual(self.command("verify", *args).stdout.splitlines()[-1], label)

    def test_cp_sat_reified_bound_and_optimization(self):
        from ortools.sat.python import cp_model

        native = cp_model.CpModel()
        x = native.new_int_var(-2, 4, "x")
        y = native.new_int_var(0, 5, "y")
        a, b, c = (native.new_bool_var(name) for name in "abc")
        native.add_bool_xor([a, b, c])
        native.add_exactly_one([a, b, c])
        native.add(a == 1)
        native.add(x + y >= 3).only_enforce_if(a)
        native.add(y <= 1).only_enforce_if(~a)
        native.minimize(2 * x + y)
        with TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / "native.pb"
            source.write_bytes(native.proto.SerializeToString())
            args = ("--backend", "cpsat", "--input", source, "--evidence", root / "cp")
            result = json.loads(self.command("solve", *args, "--timeout", 12).stdout)
            self.assertEqual((result["status"], result["raw_objective"]), ("OPTIMAL", 1))
            self.assertEqual(self.command("verify", *args).stdout.splitlines()[-1], "OPTIMAL")
            native.add(x + y < 3)
            source.write_bytes(native.proto.SerializeToString())
            args = ("--backend", "cpsat", "--input", source, "--evidence", root / "contradiction")
            self.assertEqual(json.loads(self.command("solve", *args).stdout)["status"], "UNSAT")
            self.assertEqual(self.command("verify", *args).stdout.splitlines()[-1], "UNSAT")

    def test_unimplemented_theory_fails_before_solving(self):
        from mlcs.frontends import SMTInput

        with TemporaryDirectory() as folder:
            source = Path(folder) / "int.smt2"
            source.write_text("(declare-const x Int) (assert (> x 0))")
            with self.assertRaisesRegex(ValueError, "unsupported SMT theory"):
                SMTInput(source)


if __name__ == "__main__":
    unittest.main()
