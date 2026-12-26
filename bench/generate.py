"""Writes benchmark formulas in DIMACS CNF. Usage: generate.py OUT_DIR"""

import random
import sys
from itertools import combinations
from pathlib import Path


class Cnf:
    def __init__(self):
        self.n = 0
        self.clauses = []

    def var(self):
        self.n += 1
        return self.n

    def add(self, *lits):
        self.clauses.append(lits)

    def and_(self, a, b):
        o = self.var()
        self.add(-o, a), self.add(-o, b), self.add(o, -a, -b)
        return o

    def xor(self, a, b):
        o = self.var()
        self.add(-o, a, b), self.add(-o, -a, -b), self.add(o, -a, b), self.add(o, a, -b)
        return o

    def or_(self, a, b):
        return -self.and_(-a, -b)

    def full(self, a, b, c):
        x = self.xor(a, b)
        return self.xor(x, c), self.or_(self.and_(a, b), self.and_(x, c))

    def half(self, a, b):
        return self.xor(a, b), self.and_(a, b)

    def write(self, path):
        with open(path, "w") as f:
            f.write(f"p cnf {self.n} {len(self.clauses)}\n")
            for c in self.clauses:
                f.write(" ".join(map(str, c)) + " 0\n")


def random_ksat(n, m, k, seed):
    r, f = random.Random(seed), Cnf()
    f.n = n
    for _ in range(m):
        f.add(*(v if r.random() < 0.5 else -v for v in r.sample(range(1, n + 1), k)))
    return f


def multiply(f, xs, ys, column_order):
    """An array multiplier (column_order False) or a column-compression multiplier."""
    cols = [[] for _ in range(len(xs) + len(ys) + 1)]
    if column_order:
        for i, x in enumerate(xs):
            for j, y in enumerate(ys):
                cols[i + j].append(f.and_(x, y))
        for i in range(len(cols) - 1):
            while len(cols[i]) > 1:
                if len(cols[i]) > 2:
                    s, c = f.full(cols[i].pop(0), cols[i].pop(0), cols[i].pop(0))
                else:
                    s, c = f.half(cols[i].pop(0), cols[i].pop(0))
                cols[i].append(s), cols[i + 1].append(c)
        return [c[0] if c else None for c in cols[: len(xs) + len(ys)]]
    acc = [f.and_(x, ys[0]) for x in xs] + [None] * len(ys)
    for j in range(1, len(ys)):
        carry = None
        for i, x in enumerate(xs):
            p, a = f.and_(x, ys[j]), acc[i + j]
            terms = [t for t in (p, a, carry) if t is not None]
            if len(terms) == 3:
                acc[i + j], carry = f.full(*terms)
            elif len(terms) == 2:
                acc[i + j], carry = f.half(*terms)
            else:
                acc[i + j], carry = terms[0], None
        acc[len(xs) + j] = carry
    return acc


def factoring(n, bits):
    f = Cnf()
    xs, ys = [f.var() for _ in range(bits)], [f.var() for _ in range(bits)]
    for i, o in enumerate(multiply(f, xs, ys, False)):
        if o is None:
            assert not n >> i & 1
        else:
            f.add(o if n >> i & 1 else -o)
    f.add(*xs[1:]), f.add(*ys[1:])
    return f


def multiplier_miter(bits):
    f = Cnf()
    xs, ys = [f.var() for _ in range(bits)], [f.var() for _ in range(bits)]
    a, b = multiply(f, xs, ys, False), multiply(f, ys, xs, True)
    f.add(*(f.xor(p, q) for p, q in zip(a, b) if p is not None and q is not None))
    return f


def pigeonhole(holes):
    f = Cnf()
    p = [[f.var() for _ in range(holes)] for _ in range(holes + 1)]
    for row in p:
        f.add(*row)
    for h in range(holes):
        for a, b in combinations(p, 2):
            f.add(-a[h], -b[h])
    return f


def queens(n):
    f = Cnf()
    q = [[f.var() for _ in range(n)] for _ in range(n)]
    lines = {}
    for r in range(n):
        f.add(*q[r]), f.add(*(q[i][r] for i in range(n)))
        for c in range(n):
            for key in (("r", r), ("c", c), ("d", r - c), ("a", r + c)):
                lines.setdefault(key, []).append(q[r][c])
    for line in lines.values():
        for a, b in combinations(line, 2):
            f.add(-a, -b)
    return f


def colouring(n, edges, colours, seed):
    r, f = random.Random(seed), Cnf()
    x = [[f.var() for _ in range(colours)] for _ in range(n)]
    for row in x:
        f.add(*row)
    for a, b in r.sample(list(combinations(range(n), 2)), edges):
        for c in range(colours):
            f.add(-x[a][c], -x[b][c])
    return f


def parity(n, seed, sat):
    """Parity constraints on the edges of a random cubic graph with `n` nodes (Tseitin)."""
    r, f = random.Random(seed), Cnf()
    f.n = 3 * n // 2
    ends = [node for node in range(n) for _ in range(3)]
    while True:
        r.shuffle(ends)
        edges = list(zip(ends[::2], ends[1::2]))
        if all(a != b for a, b in edges) and len({frozenset(e) for e in edges}) == len(edges):
            break
    rows = [[v + 1 for v, e in enumerate(edges) if node in e] for node in range(n)]
    hidden = [r.random() < 0.5 for _ in range(f.n + 1)]
    for k, row in enumerate(rows):
        # Each edge is in two rows, so one flipped row makes the system contradictory.
        rhs = (sum(hidden[v] for v in row) + (not sat and k == 0)) % 2
        for signs in range(8):
            if bin(signs).count("1") % 2 != rhs:
                f.add(*(-v if signs >> i & 1 else v for i, v in enumerate(row)))
    return f


def sudoku_like_latin(n, holes, seed):
    """Completion of a Latin square with `holes` empty cells."""
    r, f = random.Random(seed), Cnf()
    rows, cols, syms = (r.sample(range(n), n) for _ in range(3))
    square = [[syms[(rows[i] + cols[j]) % n] for j in range(n)] for i in range(n)]
    x = [[[f.var() for _ in range(n)] for _ in range(n)] for _ in range(n)]
    cells = [(i, j) for i in range(n) for j in range(n)]
    empty = set(r.sample(cells, holes))
    groups = [x[i][j] for i, j in cells]
    groups += [[x[i][j][k] for j in range(n)] for i in range(n) for k in range(n)]
    groups += [[x[i][j][k] for i in range(n)] for j in range(n) for k in range(n)]
    for g in groups:
        f.add(*g)
        for a, b in combinations(g, 2):
            f.add(-a, -b)
    for i, j in cells:
        if (i, j) not in empty:
            f.add(x[i][j][square[i][j]])
    return f


def main():
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    jobs = {}
    for s in range(4):
        jobs[f"rand3-250-{s}"] = random_ksat(250, 1065, 3, s)
    for s in range(3):
        jobs[f"rand3-300-{s}"] = random_ksat(300, 1278, 3, 100 + s)
        jobs[f"rand5-70-{s}"] = random_ksat(70, 1480, 5, s)
        jobs[f"rand3-big-{s}"] = random_ksat(20000, 78000, 3, s)
    jobs["factor-18"] = factoring(200443 * 183527, 18)
    jobs["factor-20"] = factoring(822161 * 701399, 20)
    jobs["factor-22"] = factoring(3500309 * 2750161, 22)
    jobs["factor-prime-17"] = factoring(4294967291, 17)
    for b in (6, 7, 8):
        jobs[f"miter-{b}"] = multiplier_miter(b)
    jobs["php-9"], jobs["php-10"] = pigeonhole(9), pigeonhole(10)
    jobs["queens-40"], jobs["queens-80"] = queens(40), queens(80)
    for s in range(3):
        jobs[f"colour-{s}"] = colouring(200, 200 * 8 // 2 + 15 * s, 4, s)
        jobs[f"latin-35-{s}"] = sudoku_like_latin(35, 515, s)
    for n in (30, 40):
        jobs[f"parity-unsat-{n}"], jobs[f"parity-sat-{n}"] = parity(n, 1, False), parity(n, 2, True)
    for name, f in jobs.items():
        f.write(out / f"{name}.cnf")


main()
