"""Compares the roster program with CP-SAT on yes/no questions about rosters, one process at a time.

Usage: roster_compare.py FILE... [--time-limit S] [--workers N] [--repeat R] [--questions Q ...]
                         [--json OUT]

The questions for each roster, from easy to hard:

  rules     Is there a roster that obeys the rules?
  highest   ... where nobody has more broken preferences than the optimum?
  highest-  ... than the optimum less one? (no)
  total     ... and the total is at most the optimum?
  total-    ... and the total is at most the optimum less one? (no)

The optimum comes from a CP-SAT run with the objective and all cores. Times are the median, and
leave out process start, parsing and the time to build the model. Each roster is checked.
When an optimum is zero, the question below it is skipped and has no timing row.
"""

import argparse
import json
import re
import statistics
import subprocess
from pathlib import Path

from ortools.sat.python import cp_model

import roster
import roster_cpsat


QUESTIONS = ["rules", "highest", "highest-", "total", "total-"]


def check(inst, plan, limits):
    errors = roster.check(inst, plan)
    for value, limit in zip(roster.score(inst, plan), limits):
        if limit is not None and value > limit:
            errors.append(f"{value} broken preferences, limit {limit}")
    if errors:
        raise SystemExit("invalid roster:\n" + "\n".join(errors[:20]))


def run_cpsat(inst, limits, a, seed):
    model, x, _ = roster_cpsat.build(inst, limits)
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = a.time_limit
    solver.parameters.random_seed = seed
    if a.workers:
        solver.parameters.num_workers = a.workers
    status = solver.solve(model)
    if status == cp_model.INFEASIBLE:
        return "no", solver.wall_time
    if status == cp_model.UNKNOWN:
        return "?", a.time_limit
    check(inst, roster_cpsat.plan_of(solver, x), limits)
    return "yes", solver.wall_time


def run_ours(path, inst, limits, a):
    args = [a.binary, str(path)]
    for name, limit in zip(("--worst", "--total"), limits):
        args += [] if limit is None else [name, str(limit)]
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=a.time_limit + 1)
    except subprocess.TimeoutExpired:
        return "?", a.time_limit
    if p.returncode not in (10, 20):
        raise SystemExit(f"{path}: exit {p.returncode}: {p.stdout[-500:]}{p.stderr}")
    if p.returncode == 10:
        rows = [line.split()[1:] for line in p.stdout.splitlines() if line.startswith("v ")]
        check(inst, [[None if c == "-" else int(c) for c in row] for row in rows], limits)
    return "yes" if p.returncode == 10 else "no", int(re.search(r"solve_us (\d+)", p.stdout)[1]) / 1e6


def optimum(inst):
    r = roster_cpsat.run(inst, 300, 0, 0)
    if r["status"] != "OPTIMAL":
        raise SystemExit("CP-SAT did not prove the optimum in 300 s")
    return r["worst"], r["total"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="+", type=Path)
    ap.add_argument("--time-limit", type=float, default=60)
    ap.add_argument("--workers", type=int, default=1, help="0 uses all cores")
    ap.add_argument("--repeat", type=int, default=3)
    ap.add_argument("--binary", default="build/roster")
    ap.add_argument("--questions", nargs="+", default=QUESTIONS, choices=QUESTIONS)
    ap.add_argument("--json", type=Path)
    a = ap.parse_args()
    rows = []
    print(f"{'file':22} {'question':>9} {'ours':>5} {'s':>8} {'cp-sat':>6} {'s':>8}", flush=True)
    for path in a.files:
        inst = roster.read(path)
        # Only the limits need the optimum, and it takes minutes for a long roster.
        high, total = optimum(inst) if a.questions != ["rules"] else (0, 0)
        limits_of = {"rules": (None, None), "highest": (high, None), "highest-": (high - 1, None),
                     "total": (high, total), "total-": (high, total - 1)}
        for name in a.questions:
            limits = limits_of[name]
            if any(n is not None and n < 0 for n in limits):
                print(f"{path.stem:22} {name:>9} skipped (optimum is zero)", flush=True)
                continue
            ours = [run_ours(path, inst, limits, a)]
            # Our solver is deterministic, so more runs only reduce the noise in the time.
            ours += [run_ours(path, inst, limits, a) for _ in range(a.repeat - 1) if ours[0][0] != "?"]
            theirs = [run_cpsat(inst, limits, a, seed) for seed in range(a.repeat)]
            answers = {s for s, _ in ours + theirs if s != "?"}
            if len(answers) > 1:
                raise SystemExit(f"{path} {name}: the answers differ: {ours} {theirs}")
            row = dict(file=path.name, question=name, limits=limits, workers=a.workers, limit_s=a.time_limit)
            for who, runs in (("ours", ours), ("cpsat", theirs)):
                t = statistics.median(t for _, t in runs)
                row[who], row[who + "_s"] = "?" if t >= a.time_limit else answers.copy().pop(), round(t, 4)
            rows.append(row)
            print(f"{path.stem:22} {name:>9} {row['ours']:>5} {row['ours_s']:8.3f} {row['cpsat']:>6} "
                  f"{row['cpsat_s']:8.3f}", flush=True)
    if a.json:
        a.json.write_text("[\n" + ",\n".join(json.dumps(r) for r in rows) + "\n]\n")


if __name__ == "__main__":
    main()
