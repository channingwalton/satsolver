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
| `linear.blood` | Native counting constraints for the search |
| `roster.blood` | Roster files, and their rules as constraints |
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

### Staff rosters

Staff rostering is the first planned use. This solver can find a roster within given limits, but it
cannot minimise yet. These are the CP-SAT results that it must match. `bench/roster.py` writes invented rosters with a fixed seed: 50 people,
8 shift types, exact cover levels, and 5 preferences a week for each person. The rules come from the
[Working Time Regulations 1998](https://www.legislation.gov.uk/uksi/1998/1833/contents). The file
gives the rules, the format and the simplifications.

The objective is the highest personal count of broken preferences, then the total. Each cell gives
the results for seeds 1, 2 and 3 as `highest/total`. "Optimal" means that CP-SAT proved the result,
in the time shown.

| Weeks | Workers | 10 s limit | 60 s limit | 300 s limit |
|---|---|---|---|---|
| 1 | 1 | 1/30, 1/29, 1/9, all optimal in 0.3 to 0.6 s | same | same |
| 1 | all | same, all optimal in 0.1 s | same | same |
| 4 | 1 | 2/78, 2/82, 2/91, all optimal in 3.8 to 5.3 s | same | same |
| 4 | all | same, all optimal in 0.8 to 1.3 s | same | same |
| 26 | 1 | none, none, none | none, none, none | none, none, none |
| 26 | all | none, none, 82/3708 | 25/843, 28/1013, 16/675 | 11/534 (optimal in 232 s), 10/479, 11/514 |

"None" means that CP-SAT found no roster. After 300 s with all cores, the results for seeds 2 and 3 were
at most 2 and 1 broken preferences above the proven bound. Runs with all cores vary: seed 3
was proved optimal at 11/513 in an earlier run. `bench/roster_cpsat.json` has every run, with the bounds
and the time of each improvement.

```sh
python -m unittest discover bench
for seed in 1 2 3; do python bench/roster.py rosters --seed $seed; done
python bench/roster_cpsat.py rosters/*.txt --json results.json
```

#### Yes/no questions

`satsolver roster FILE [--worst N] [--total N]` finds a roster that obeys the rules, with at most `N`
broken preferences for each person, or in total. It uses native counting constraints and one thread.
`bench/roster_compare.py` asks both solvers the same questions, without an objective. Times are in
seconds for seeds 1, 2 and 3. "-" means no answer within 60 s, or 300 s for 26 weeks.

| Weeks | Question | This solver | CP-SAT, 1 worker | CP-SAT, all cores |
|---|---|---|---|---|
| 1 | Rules only | 0.06, 0.05, 0.08 | 0.19, 0.12, 0.17 | 0.07, 0.06, 0.07 |
| 1 | Highest count at the optimum | 0.04, 0.03, 0.07 | 0.39, 0.40, 0.31 | 0.08, 0.08, 0.07 |
| 1 | Total at the optimum too | 2.7, 43.8, 1.5 | 0.19, 0.18, 0.15 | |
| 1 | Total below the optimum (impossible) | -, -, 0.06 | 0.13, 0.13, 0.09 | |
| 4 | Rules only | 0.44, 0.50, 0.41 | 1.0, 1.4, 0.8 | 0.27, 0.27, 0.26 |
| 4 | Highest count at the optimum | 0.28, 0.24, 1.2 | 4.4, 5.9, 5.3 | 0.30, 0.29, 0.30 |
| 4 | Total at the optimum too | -, 16.1, - | 7.2, 7.6, 7.3 | |
| 4 | Total below the optimum (impossible) | -, -, - | 3.3, 13.2, 10.5 | |
| 26 | Rules only | 0.5, 1.9, 1.4 | -, -, - | 45.1, 7.7, 7.8 |

This solver is faster at finding valid rosters, and much slower when the total is limited.

## Limits

- It accepts CNF formulas and staff rosters only. It has no integer variables, objectives or global constraints,
  so it does not replace CP-SAT for scheduling or optimisation. The roster command has counting
  constraints, but no objective.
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
