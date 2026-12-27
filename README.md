# satsolver

A Boolean satisfiability (SAT) solver written in [Blood](https://github.com/anomalyco/blood).
It reads a formula in DIMACS CNF format. It then finds a satisfying assignment, or reports that
none exists.

The long-term goal is a fast alternative to the
[OR-Tools CP-SAT solver](https://developers.google.com/optimization/cp/cp_solver). Today it
handles pure Boolean formulas and counting constraints. See the
[limits](satsolver/README.md#limits).

The repository is a Blood workspace with two packages:

| Package | Content |
|---|---|
| [`satsolver`](satsolver/README.md) | The solver, as a library and as a program that reads DIMACS files |
| [`roster`](roster/README.md) | Staff rosters: the first planned use of the solver |

`roster` depends on `satsolver`. The solver does not know about rosters.

## Build and test

You need the Blood compiler. This project was developed with version 0.0.23. Run these commands from
this folder:

```sh
mkdir -p build
blood build satsolver.main --release -o build/satsolver
blood build roster.main --release -o build/roster
blood check
blood test --release
```

## Credits

The code was written for this project, but the techniques are published work. The main sources are
MiniSat, Glucose, CaDiCaL, Kissat, MapleLCM, SatELite and ProbSAT. Several constants and
schedules follow CaDiCaL, Glucose and ProbSAT. The benchmark formulas come from the
[Global Benchmark Database](https://benchmark-database.de).
