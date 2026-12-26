# satsolver

A Boolean satisfiability (SAT) solver written in [Blood](https://github.com/anomalyco/blood).
It reads a formula in DIMACS CNF format. It then finds a satisfying assignment, or reports that
none exists.

The long-term goal is a fast alternative to the
[OR-Tools CP-SAT solver](https://developers.google.com/optimization/cp/cp_solver). Today it
handles pure Boolean formulas only. See [Limits](#limits).

## Build and run

You need the Blood compiler. This project was developed with version 0.0.23.

```sh
blood build satsolver.main --release -o satsolver
./satsolver formula.cnf
```

Add `--quiet` after the file name to leave out the assignment. For example, this formula:

```
p cnf 3 3
1 -2 0
2 3 0
-1 0
```

gives this result, after some statistics on lines that start with `c`:

```
s SATISFIABLE
v -1 -2 3 0
```

| Exit status | Meaning |
|---|---|
| 10 | Satisfiable |
| 20 | Unsatisfiable |
| 1 | The file cannot be read or parsed |
| 2 | Usage error |
| 3 | Internal error: the assignment does not satisfy the formula |

The program checks each assignment against the original formula before it prints it.

## How it works

```mermaid
flowchart LR
    A[DIMACS file] --> B[Parse]
    B --> C[Simplify]
    C --> D[Search]
    D -->|satisfiable| E[Restore and check assignment]
    D -->|unsatisfiable| F[Report]
    E --> F
```

| File | Content |
|---|---|
| `dimacs.blood` | Formula type and parser |
| `simplify.blood` | Subsumption, variable elimination, equivalent literals |
| `probe.blood` | Probing: assumes each variable both ways and keeps what must follow |
| `solver.blood` | Conflict-driven clause learning, restarts, clause deletion, vivification |
| `walk.blood` | Local search that improves the initial values for the search |
| `main.blood` | `solve` function and command line |

## Benchmarks

The test set has 40 SAT Competition main-track formulas. They are a random sample of the formulas
that MiniSat solves in one minute, with a compressed size of at most 2 MB. They were not used to
tune the solver. The time limit was 60 seconds for each formula.

| CP-SAT configuration | Solved, this solver | Solved, CP-SAT | Faster on | Mean speed-up |
|---|---|---|---|---|
| 1 worker | 39 | 37 | 28 of 40 | 1.92x |
| Default workers (all cores) | 39 | 39 | 24 of 40 | 1.12x |

This solver used one thread in both rows.

Read these numbers with care:

- **CP-SAT wins on some formulas.** With one worker, the result ranged from 3.3 times slower to
  17 times faster. One formula was solved by CP-SAT only.
- **With all cores, the total favours CP-SAT.** The PAR2 total, which counts an unsolved formula
  as twice the time limit, was 358 s for CP-SAT and 404 s for this solver.
- **The sample favours formulas of moderate difficulty.** It says little about very hard ones.
- **Pigeonhole formulas are a known weakness.** CP-SAT solves 11 pigeons in 10 holes in 0.02 s.
  An early version of this solver did not finish in 30 s.
- **Each time is a single run,** so small differences are not meaningful.

The mean is a geometric mean with a shift of 0.1 s. Times leave out process start and parsing.
The machine was an Apple M4 Max with 16 cores and 64 GB of memory. The CP-SAT version was 9.15.6755.
This solver was built with `BLOOD_CPU=native` and `--opt 3`.

To repeat the comparison, install Python with the `ortools` package, then run:

```sh
python bench/fetch.py 40 formulas --skip 40
BLOOD_CPU=native blood build satsolver.main --release --opt 3 -o satsolver
python bench/compare.py --time-limit 60 formulas/*.cnf
```

Add `--workers 0` to let CP-SAT choose its number of workers. `bench/generate.py OUT_DIR` writes
additional formulas, such as factoring, graph colouring and pigeonhole problems.

## Limits

- It accepts CNF formulas only. It has no integer variables, objectives or global constraints,
  so it does not replace CP-SAT for scheduling or optimisation.
- It has no time limit option, and it uses one thread.
- It does not write a proof for an unsatisfiable result.

## Development

```sh
blood check
blood test --release
```

The tests compare the solver with a brute-force search on about 2,000 small random formulas.

## Credits

The code was written for this project, but the techniques are published work. The main sources are
MiniSat, Glucose, CaDiCaL, Kissat, MapleLCM, SatELite and ProbSAT. Several constants and
schedules follow CaDiCaL, Glucose and ProbSAT. The benchmark formulas come from the
[Global Benchmark Database](https://benchmark-database.de).
