"""Compares the solver with OR-Tools CP-SAT on DIMACS files, one process at a time.

Usage: compare.py [--time-limit S] [--workers N] [--repeat R] [--baseline JSON] [--json OUT] FILE...

Both times leave out process start and file parsing. The CP-SAT time is its own
wall_time. Our time is the solve time that the binary prints. PAR2 counts an
unsolved file as twice the time limit.
"""

import argparse
import hashlib
import json
import math
import re
import statistics
import subprocess
from pathlib import Path


def read_cnf(path):
    """Read the formula accepted by the binary, including optional and undersized headers."""
    clauses, cur, n = [], [], 0
    with open(path, "rb") as source:
        for line in source:
            fields = line.split()
            if fields and fields[0] == b"p":
                n = int(fields[2])
                continue
            for field in fields:
                if field.startswith(b"c"):
                    break
                if field.startswith(b"%"):
                    return n, clauses
                lit = int(field)
                if lit:
                    n = max(n, abs(lit))
                    cur.append(lit)
                else:
                    clauses.append(cur)
                    cur = []
    return n, clauses


def run_cpsat(path, limit, workers):
    from ortools.sat.python import cp_model

    n, clauses = read_cnf(path)
    model = cp_model.CpModel()
    x = [model.new_bool_var("") for _ in range(n)]
    neg = [v.negated() for v in x]
    for c in clauses:
        model.add_bool_or([x[l - 1] if l > 0 else neg[-l - 1] for l in c])
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = limit
    if workers:
        solver.parameters.num_workers = workers
    status = solver.solve(model)
    names = {cp_model.OPTIMAL: "SAT", cp_model.FEASIBLE: "SAT", cp_model.INFEASIBLE: "UNSAT"}
    return names.get(status, "?"), solver.wall_time


def run_ours(path, limit, binary):
    try:
        p = subprocess.run([binary, str(path), "--quiet"], capture_output=True, text=True, timeout=limit * 1.2 + 5)
    except subprocess.TimeoutExpired:
        return "?", limit
    if p.returncode not in (10, 20):
        raise SystemExit(f"{path}: exit {p.returncode}: {p.stdout}{p.stderr}")
    t = int(re.search(r"solve_us (\d+)", p.stdout)[1]) / 1e6
    return ({10: "SAT", 20: "UNSAT"}[p.returncode], t) if t <= limit else ("?", limit)


def median_run(f, repeat):
    runs = [f() for _ in range(repeat)]
    solved = {s for s, _ in runs if s != "?"}
    if len(solved) > 1:
        raise SystemExit(f"inconsistent answers: {runs}")
    t = statistics.median(t for _, t in runs)
    return runs[0][0] if repeat == 1 else sorted(runs, key=lambda r: r[1])[repeat // 2][0], t


def baseline_results(path, settings):
    """Old rows without a content digest or matching solver settings are cache misses."""
    if not path:
        return {}
    return {row["sha256"]: (row["cpsat"], row["cpsat_s"])
            for row in json.loads(Path(path).read_text())
            if "sha256" in row and all(row.get(k) == v for k, v in settings.items())}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="+", type=Path)
    ap.add_argument("--time-limit", type=float, default=60)
    ap.add_argument("--workers", type=int, default=1, help="0 lets CP-SAT choose")
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--binary", default="build/satsolver")
    ap.add_argument("--baseline", help="JSON of an earlier run: reuse its CP-SAT results")
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    import ortools

    rows = []
    settings = dict(ortools=ortools.__version__, workers=a.workers, limit_s=a.time_limit, repeat=a.repeat)
    known = baseline_results(a.baseline, settings)
    print(f"{'file':34} {'ours':>6} {'s':>9} {'cp-sat':>7} {'s':>9} {'speed-up':>9}", flush=True)
    for path in a.files:
        with path.open("rb") as source:
            digest = hashlib.file_digest(source, "sha256").hexdigest()
        s1, t1 = median_run(lambda: run_ours(path, a.time_limit, a.binary), a.repeat)
        if digest in known:
            s2, t2 = known[digest]
        else:
            s2, t2 = median_run(lambda: run_cpsat(path, a.time_limit, a.workers), a.repeat)
        if "?" not in (s1, s2) and s1 != s2:
            raise SystemExit(f"{path}: WRONG ANSWER: ours {s1}, cp-sat {s2}")
        rows.append(dict(file=path.name, sha256=digest, **settings, ours=s1, ours_s=t1, cpsat=s2, cpsat_s=t2))
        print(f"{path.name[:34]:34} {s1:>6} {t1:9.3f} {s2:>7} {t2:9.3f} {t2 / max(t1, 1e-6):8.2f}x", flush=True)
    for who in ("ours", "cpsat"):
        par2 = sum(r[who + "_s"] if r[who] != "?" else 2 * a.time_limit for r in rows)
        print(f"{who}: solved {sum(r[who] != '?' for r in rows)}/{len(rows)}, PAR2 total {par2:.1f} s")
    # A shift of 0.1 s stops trivial files from dominating the mean.
    logs = [math.log((r["cpsat_s"] + 0.1) / (r["ours_s"] + 0.1)) for r in rows]
    print(f"shifted geometric mean speed-up {math.exp(sum(logs) / len(logs)):.2f}x, "
          f"faster on {sum(r['ours_s'] < r['cpsat_s'] for r in rows)}/{len(rows)}")
    if a.json:
        Path(a.json).write_text(json.dumps(rows, indent=1))


if __name__ == "__main__":
    main()
