"""Stops functions from becoming too complex.

Usage: complexity.py [--db DIR] [--update]

A function can have a cyclomatic complexity of at most LIMIT. The older functions above it are in
complexity.json with their values, which can only decrease. `--update` writes lower values to that
file and removes the functions that are now within the limit. It never permits an increase.
"""

import argparse
import json
import pathlib
import subprocess
import sys

LIMIT = 10
ALLOWED = pathlib.Path(__file__).with_name("complexity.json")
# `blood map` cuts its lists at this length.
MOST_FUNCTIONS = 100000


def too_complex(now, allowed):
    """The functions that are above the limit, and above their value in `allowed`."""
    return [
        f"{name}: complexity {cc}, at most {allowed.get(name, LIMIT)} permitted"
        for name, cc in sorted(now.items())
        if cc > allowed.get(name, LIMIT)
    ]


def lowered(now, allowed):
    """The values of `allowed` after each decrease. Functions within the limit are absent."""
    return {name: min(now[name], cc) for name, cc in sorted(allowed.items()) if now.get(name, 0) > LIMIT}


def measure(db):
    """The complexity of each function of this workspace, without its dependencies."""
    command = ["blood", "map", "--hotspots", "--json", "--limit", str(MOST_FUNCTIONS)]
    if db:
        command += ["--db", db]
    report = json.loads(subprocess.run(command, check=True, capture_output=True, text=True).stdout)
    [ranking] = [h for h in report["hotspots"] if h["metric"] == "cc"]
    now = {d["name"]: d["cc"] for d in ranking["defs"] if not d["module"].startswith(".blood/")}
    if not now:
        raise SystemExit("complexity: blood map reported no functions")
    return now


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--db")
    parser.add_argument("--update", action="store_true")
    args = parser.parse_args()
    now = measure(args.db)
    allowed = json.loads(ALLOWED.read_text())
    problems = too_complex(now, allowed)
    if problems:
        print("complexity: split these functions", *problems, sep="\n  ", file=sys.stderr)
        return 1
    after = lowered(now, allowed)
    if args.update:
        ALLOWED.write_text(json.dumps(after, indent=2) + "\n")
    elif after != allowed:
        print("complexity: some functions are simpler now. Run tools/complexity.py --update", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
