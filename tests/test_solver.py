import json
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess
import sys
import unittest

from experiments.cases import incidence
from mlcs.cnf import CNF, dump_json
from mlcs.parity import RowStore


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


if __name__ == "__main__":
    unittest.main()
