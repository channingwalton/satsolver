# roster

A program that finds and improves staff rosters. It uses the [`satsolver`](../satsolver/README.md)
package. Run the commands on this page from the root folder of the repository.

## Build and run

```sh
mkdir -p build
blood build roster.main --release -o build/roster
build/roster FILE [--worst N] [--total N] [--minimise SECONDS] [--seed N]
```

The file format is in `roster/bench/roster.py`. The program checks each roster against the rules before
it prints it.

| Exit status | Meaning |
|---|---|
| 10 | Satisfiable |
| 20 | Unsatisfiable |
| 1 | The file cannot be read or parsed |
| 2 | Usage error |
| 3 | Internal error: the roster breaks a rule or a limit |

| File | Content |
|---|---|
| `roster.blood` | Roster files, and their rules as constraints |
| `improve.blood` | Large neighbourhood search that improves a roster |
| `main.blood` | Command line |

## Benchmarks

These are the CP-SAT results on rosters. The results of this program follow
[below](#minimisation). `roster/bench/roster.py` writes invented rosters with a fixed seed: 50 people,
8 shift types, exact cover levels, and 5 preferences a week for each person. The rules come from the
[Working Time Regulations 1998](https://www.legislation.gov.uk/uksi/1998/1833/contents). The file
gives the rules, the format and the simplifications.

Both solvers use a weekly rest rule that is slightly stricter than the regulations. After a shift that
ends late, a day off counts as weekly rest only if the earliest shift of the next day would also leave
enough rest, even when the person starts later. A day off never counts if a shift from an earlier
day ends in it. "Optimal", "proven" and "impossible" below are for this
stricter rule.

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
was proved optimal at 11/513 in an earlier run. `roster/bench/roster_cpsat.json` has every run, with the bounds
and the time of each improvement.

```sh
python -m unittest discover roster/bench
for seed in 1 2 3; do python roster/bench/roster.py rosters --seed $seed; done
python roster/bench/roster_cpsat.py rosters/*.txt --json results.json
```

### Yes/no questions

`roster FILE [--worst N] [--total N]` finds a roster that obeys the rules, with at most `N`
broken preferences for each person, or in total. It uses native counting constraints and one thread.
`roster/bench/roster_compare.py` asks both solvers the same questions, without an objective. Times are in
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

### Minimisation

`roster FILE --minimise SECONDS [--seed N]` finds a roster, then improves it with large
neighbourhood search on one thread. It frees a small block of people and days, keeps the rest, and
asks the search for a better block. It does not prove that a result is optimal. `--worst` and
`--total` still apply to the final roster.

This table has 26-week rosters, with results as `highest/total`. The solver was tuned on rosters 1
to 3 only. "Proven" means that CP-SAT proved this result optimal, or that it equals CP-SAT's bound.

| Roster | This solver, 1 thread, 60 s, 3 runs | Reached after | CP-SAT, all cores, 300 s |
|---|---|---|---|
| 1 | 11/534 in each run (proven) | 14 to 31 s | 11/534 |
| 2 | 10/477 in 2 runs (proven), 10/478 | 9 to 30 s | 10/479 |
| 3 | 11/513 in each run (proven) | 10 to 25 s | 11/514 |
| 4 | 11/534, 11/535 in 2 runs | 9 to 10 s | 11/535 |
| 5 | 11/519 in 2 runs, 11/520 | 22 to 42 s | 12/550 |
| 6 | 10/479 in each run (proven) | 7 to 17 s | 10/479 |
| 4, with 5 shift types | 7/348 in each run (proven) | 7 to 16 s | 7/348 |
| 4, with 10 shift types | 13/647 in each run | 13 to 25 s | 14/648 |

On 1 and 4 weeks, each of 18 runs reached the proven optimum, in 0.2 to 0.7 s and 0.9 to 8.6 s.
For these sizes, CP-SAT also gives the proof, in at most 1.3 s with all cores.

These rosters are simpler than real ones: people have no skills, contracts or leave, and the average of 36
hours a week leaves room below the limit of 48. `roster/bench/roster_minimise.py` repeats the runs.

## Limits

- It uses one thread. Only `--minimise` has a time limit. The time starts before the program builds its
  model, but the search for the first valid roster has no limit. The program looks at the time only
  between improvement steps, so it can stop a little late.
- `UNSATISFIABLE` means that no roster obeys the stricter weekly rest rule [above](#benchmarks). A
  roster that obeys the regulations can still exist.
- It does not prove that a roster is optimal.
- A roster can have at most 255 shift types.
