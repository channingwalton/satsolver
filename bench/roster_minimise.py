"""Records the results of `satsolver roster --minimise`, one process at a time.

Usage: roster_minimise.py FILE... [--time-limit S] [--seeds N ...] [--binary PATH] [--json OUT]

Times start before the solver builds its model, and leave out process start and parsing.
Each final roster is checked with roster.check, which does not use the solver's model.
"""

import argparse
import json
import re
import subprocess
from pathlib import Path

import roster


def run(path, inst, limit, seed, binary):
    p = subprocess.run([binary, "roster", str(path), "--minimise", str(limit), "--seed", str(seed)],
                       capture_output=True, text=True, timeout=limit * 2 + 60)
    if p.returncode != 10:
        raise SystemExit(f"{path}: exit {p.returncode}: {p.stdout[-500:]}{p.stderr[-2000:]}")
    rows = [line.split()[1:] for line in p.stdout.splitlines() if line.startswith("v ")]
    plan = [[None if c == "-" else int(c) for c in row] for row in rows]
    errors = roster.check(inst, plan)
    if errors:
        raise SystemExit("invalid roster:\n" + "\n".join(errors[:20]))
    trace = [[int(t) / 1000, int(w), int(n)]
             for t, w, n in re.findall(r"c (\d+) ms highest (\d+) total (\d+)", p.stderr)]
    if trace and tuple(trace[-1][1:]) != roster.score(inst, plan):
        raise SystemExit("the reported score does not match the roster")
    return trace


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="+", type=Path)
    ap.add_argument("--time-limit", type=int, default=60)
    ap.add_argument("--seeds", type=int, nargs="+", default=[1, 2, 3])
    ap.add_argument("--binary", default="./satsolver")
    ap.add_argument("--json", type=Path)
    a = ap.parse_args()
    rows = []
    print(f"{'file':26} {'seed':>4} {'highest':>8} {'total':>6} {'reached at s':>12}", flush=True)
    for path in a.files:
        inst = roster.read(path)
        for seed in a.seeds:
            trace = run(path, inst, a.time_limit, seed, a.binary)
            at, worst, total = trace[-1]
            rows.append(dict(file=path.name, seed=seed, limit_s=a.time_limit, worst=worst, total=total,
                             reached_s=at, trace=trace))
            print(f"{path.stem:26} {seed:>4} {worst:>8} {total:>6} {at:12.1f}", flush=True)
    if a.json:
        a.json.write_text("[\n" + ",\n".join(json.dumps(r) for r in rows) + "\n]\n")


if __name__ == "__main__":
    main()
