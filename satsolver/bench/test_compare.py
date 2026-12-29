"""Regression tests for the SAT comparison harness."""

import importlib.util
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import compare


class Compare(unittest.TestCase):
    def test_optional_header_and_variables_beyond_the_declared_count(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "input.cnf"
            for header, size in (("", 3), ("  p cnf 1 2\n", 3), ("p cnf 4 2\n", 4)):
                path.write_text(header + "  c comment\n1 -3\n0 2 0\n  %\n0\n")
                self.assertEqual(compare.read_cnf(path), (size, [[1, -3], [2]]))

    def test_only_matching_settings_can_reuse_a_result(self):
        settings = dict(ortools="9.15", workers=1, limit_s=60, repeat=1)
        row = dict(file="a.cnf", sha256="digest", cpsat="SAT", cpsat_s=0.25, **settings)
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "baseline.json"
            path.write_text(json.dumps([row, {"file": "legacy.cnf", "cpsat": "UNSAT"}]))
            self.assertEqual(compare.baseline_results(path, settings), {"digest": ("SAT", 0.25)})
            for key in settings:
                self.assertEqual(compare.baseline_results(path, settings | {key: "different"}), {})

    @unittest.skipUnless(importlib.util.find_spec("ortools") and Path("build/satsolver").is_file(),
                         "needs ortools and the solver binary")
    def test_changed_file_with_the_same_name_gets_a_fresh_result(self):
        with tempfile.TemporaryDirectory() as d, redirect_stdout(io.StringIO()):
            path, baseline = Path(d) / "a.cnf", Path(d) / "baseline.json"
            path.write_text("p cnf 1 1\n3 0\n")
            compare.main([str(path), "--json", str(baseline)])
            args = [str(path), "--baseline", str(baseline)]
            with patch.object(compare, "run_cpsat", wraps=compare.run_cpsat) as run:
                compare.main(args)
                run.assert_not_called()
                path.write_text("3 0\n-3 0\n")
                compare.main(args)
                run.assert_called_once()
