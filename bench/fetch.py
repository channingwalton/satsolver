"""Downloads a random sample of SAT Competition formulas.

Usage: fetch.py COUNT OUT_DIR [--query Q] [--skip K] [--seed N] [--max-mb M]
Q is a query for benchmark-database.de. The default selects main-track formulas that
MiniSat solves in one minute. Files larger than M megabytes (compressed) are left out.
--skip leaves out the first K formulas of the sample, which gives a disjoint sample.
"""

import argparse
import lzma
import random
import urllib.parse
import urllib.request
from pathlib import Path

HOST = "https://benchmark-database.de"


def get(url):
    return urllib.request.urlopen(url, timeout=120)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("count", type=int)
    ap.add_argument("out", type=Path)
    ap.add_argument("--query", default="minisat1m=yes and track like main%")
    ap.add_argument("--skip", type=int, default=0)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--max-mb", type=float, default=2)
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    query = urllib.parse.quote(a.query)
    listing = get(f"{HOST}/getinstances?query={query}&context=cnf").read().decode()
    ids = sorted(u.rsplit("/", 1)[1] for u in listing.split())
    random.Random(a.seed).shuffle(ids)
    kept = 0
    for i in ids:
        if kept == a.skip + a.count:
            break
        with get(f"{HOST}/file/{i}") as r:
            limit = int(a.max_mb * 1e6)
            data = r.read(limit + 1)
        if len(data) > limit:
            continue
        kept += 1
        if kept <= a.skip:
            continue
        if data[:6] == b"\xfd7zXZ\x00":
            data = lzma.decompress(data)
        (a.out / f"{i}.cnf").write_bytes(data)
        print(f"{kept - a.skip}/{a.count} {i} {len(data) / 1e6:.1f} MB", flush=True)


main()
