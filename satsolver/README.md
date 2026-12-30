# satsolver

A Boolean satisfiability (SAT) solver, as a library. The package `satsolver_cli` holds the program that
reads DIMACS CNF files. Run the commands on this page from the root folder of the repository.

## Build and run

```sh
mkdir -p build
blood build satsolver_cli.main --release -o build/satsolver
build/satsolver formula.cnf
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
| 1 | The file cannot be read or parsed. For a parse error, the message has the line number |
| 2 | Usage error |
| 3 | Internal error: the assignment does not satisfy the formula |

The program checks each assignment against the original formula before it prints it.

## Use from another package

Add `satsolver` to the `deps` of the package. A literal is `variable * 2`, plus 1 if it is negated.
Variables start at 0.

| Function | Purpose |
|---|---|
| `solve` | Simplifies and solves a formula. It takes clauses only |
| `Solver.new` | Makes a search for a number of variables |
| `add_clause`, `add_at_most`, `add_at_most_count`, `add_at_least_count` | Add constraints |
| `relax`, `least` | Give a lower bound on the number of true literals in a list, for all solutions |
| `add_relaxed_limit` | Adds the constraint that this bound and a limit on the list imply. It does not add the limit itself |
| `prefer` | Sets the value that the search tries first |
| `Solver.solve` | Searches, up to a limit on the conflicts |
| `is_true`, `model` | Read the assignment after the result `Sat` |
| `reset` | Discards search decisions and keeps fixed values and learned clauses |

Adding a constraint or calling `prefer` automatically resets the search. Read the model first.
You can set preferences before or after adding constraints for the next search.

The fields of `Solver` are private, except `stats`. The other methods of `Solver` are for this package
only, but the compiler does not enforce that.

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
| `literal.blood` | Helpers for literals, clauses in the arena and sort keys |
| `simplify.blood` | Subsumption, variable elimination, equivalent literals |
| `probe.blood` | Probing: assumes each variable both ways and keeps what must follow |
| `solver.blood` | Conflict-driven clause learning, restarts, clause deletion |
| `subsume.blood` | Subsumption and strengthening of clauses during the search |
| `vivify.blood` | Vivification: shortens clauses by propagation |
| `walk.blood` | Local search that improves the initial values for the search |
| `linear.blood` | Native counting constraints for the search |
| `relax.blood` | Lower bound for a list of literals, from the linear relaxation of the constraints |
| `rows.blood` | The constraints as one matrix, with pairs of exclusive literals merged into larger sets |
| `prices.blood` | Approximate solution of the linear relaxation |
| `solve.blood` | `solve` function, which simplifies and then searches |
| `../satsolver_cli/main.blood` | Command line |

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
python satsolver/bench/fetch.py 40 formulas --skip 40
BLOOD_CPU=native blood build satsolver_cli.main --release --opt 3 -o build/satsolver
python satsolver/bench/compare.py --time-limit 60 formulas/*.cnf
```

Use `--json results.json` to save a run. A later run with `--baseline results.json` reuses CP-SAT
results only when the formula contents, OR-Tools version, worker count, time limit and repeat count
match. Older baselines without this information cause a fresh run.

Add `--workers 0` to let CP-SAT choose its number of workers. `satsolver/bench/generate.py OUT_DIR` writes
additional formulas, such as factoring, graph colouring and pigeonhole problems.

## Limits

- It accepts clauses and counting constraints only. The program reads DIMACS files, which have no counting
  constraints. The solver has no general integer variables, objectives or global constraints, so it
  does not replace CP-SAT for other scheduling problems.
- It uses one thread, and has no time limit.
- It does not write a proof for an unsatisfiable result.
