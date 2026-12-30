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
| 1 | The file cannot be read or parsed. For a parse error, the message has the line number |
| 2 | Usage error |
| 3 | Internal error: the roster breaks a rule or a limit |

| File | Content |
|---|---|
| `parse.blood` | Parser for roster files |
| `roster.blood` | The rules of a roster, as constraints |
| `rules.blood` | The groups of staff, and everything that depends on the group |
| `row.blood` | One person of a search: the literals and the fixed days |
| `doctor.blood`, `consultant.blood`, `nurse.blood` | The rules for three groups of NHS staff |
| `check.blood` | The final check of a roster, with its own limits |
| `search.blood` | The search within the limits, with a lower bound for the total |
| `improve.blood` | Large neighbourhood search that improves a roster |
| `main.blood` | Command line |

## Rules

Each roster obeys the
[Working Time Regulations 1998](https://www.legislation.gov.uk/uksi/1998/1833/contents).
One line in the file can add the rules for a group of NHS staff in England:

| Line | Group | Source |
|---|---|---|
| `rules resident-doctor 3` | Resident doctors | [2016 terms and conditions, version 14](https://www.nhsemployers.org/system/files/2026-06/Doctors-dentists-in-training-2016-TCS-version-14-June-2026.pdf), Schedule 3 |
| `rules consultant` | Consultants | [2003 terms and conditions, version 16](https://www.nhsemployers.org/system/files/2025-05/Terms-and-Conditions-Consultants-(England)-2003-Version-16-May-2025.pdf), Schedule 3 |
| `rules nurse` | Nurses, and all other staff on Agenda for Change | [NHS terms and conditions handbook, version 63](https://www.nhsemployers.org/publications/tchandbook), section 27 |

The rules apply to everybody in the file. A roster cannot mix groups. The file has no on-call periods,
leave, opt-out from the 48 hours, or contracted hours. `roster/bench/roster.py` gives more detail, and its
option `--staff` writes such rosters.

### Resident doctors

The number is the weekend limit: 3 permits work on 1 weekend in 3. Use 2 only for a rota that has the
local approval of paragraph 17.

| Paragraph | Rule |
|---|---|
| 7 | At most 48 hours a week on average, over 26 weeks |
| 8 | At most 72 hours in any 168 hours |
| 9 | At most 13 hours in a shift |
| 10, 11 | At most 4 consecutive long shifts (more than 10 hours), then 48 hours of rest |
| 12, 13 | At most 4 consecutive nights, and 46 hours of rest after one or more nights |
| 14 | Work on at most 7 consecutive days, then 48 hours of rest |
| 16 to 18 | Work on at most 1 weekend in 3, or 1 in 2 with approval |
| 19 | 11 hours of rest between shifts |

- There is no local agreement for a fifth long shift or an eighth day.
- The weekend limit is an average over the roster, rounded down, but at least one weekend. Thus a roster
  of 4 weeks permits 1 weekend with the limit of 1 in 3.
- With `--weekends 3`, `roster.py` divides the daytime cover at weekends by 4, because the usual cover needs
  44% of the people at each weekend.
- Before the search, the program compares the weekends that the cover needs with those that the contract
  permits, for all people together. If the cover needs more, there is no roster, and the answer is immediate.
- These rosters are much harder to solve: see [the limits](#limits).

### Consultants

The contract adds one rule: non-emergency work before 07:00, after 19:00 or at a weekend needs the
agreement of the consultant (paragraph 6). The line `agree PERSON` records it. All shifts count as
non-emergency work.

### Nurses

Section 27 has the same limits as the regulations, except for the weekly rest (paragraph 27.19). Two weekly
rests in one break need 70 hours, not 59. The search is slightly stricter: it counts a break with two rest
days once, even if the break has 70 hours. The handbook does not count unpaid meal breaks as work, but this
program counts the whole shift.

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
| 1 | Highest count at the optimum | 0.07, 0.05, 0.03 | 0.40, 0.42, 0.32 | 0.08, 0.08, 0.07 |
| 1 | Total at the optimum too | 0.15, 0.18, 0.27 | 0.20, 0.19, 0.15 | |
| 1 | Total below the optimum (impossible) | 0.13, 0.14, 0.05 | 0.13, 0.13, 0.09 | |
| 4 | Rules only | 0.20, 0.32, 0.18 | 1.0, 1.5, 0.8 | 0.27, 0.27, 0.26 |
| 4 | Highest count at the optimum | 0.31, 0.51, 0.43 | 4.5, 6.0, 5.3 | 0.30, 0.29, 0.30 |
| 4 | Total at the optimum too | 1.7, 1.4, 1.2 | 7.4, 7.7, 7.4 | |
| 4 | Total below the optimum (impossible) | 1.5, 1.2, 0.94 | 3.4, 13.4, 10.6 | |
| 26 | Rules only | 0.5, 1.9, 1.4 | -, -, - | 45.1, 7.7, 7.8 |

The results for all cores and for 26 weeks are from an earlier version.

A limit on the total needs a lower bound: the preferences that must be broken in any roster. The program gets
it from the linear relaxation of all rules, and adds it to the search as one more constraint.
`satsolver/relax.blood` explains why the constraint is correct for any rounding error. The times above
include this work. A total of at least the number of preferences is not a limit, so the program ignores it.

```mermaid
flowchart TD
    A[Rules, personal limit and total] --> S[Short search at the limit]
    S -->|roster found| D[Satisfiable]
    S -->|impossible| F[Unsatisfiable]
    S -->|no answer yet| B[Lower bound from the relaxation]
    B --> C[Search with the total equal to the bound]
    C -->|roster found| D
    C -->|impossible, and the total is below the limit| E[Increase the total by 1]
    E --> C
    C -->|impossible at the limit| F
    C -->|too many conflicts| G[Two searches at the limit take turns, with and without the bound]
    G --> D
    G --> F
```

For these rosters, the bound rounded up is equal to the lowest total. For resident doctors it is often lower, so
[the results vary more](#limits).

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
- A long roster for resident doctors can take minutes, or have no answer. With `--weekends 2`, the first valid
  roster took about 3 s for 4 weeks and 170 to 220 s for 26 weeks (seeds 1 to 3, six runs at the
  same time). With `--weekends 3`, it took 0.4 to 2.9 s for 6 weeks and 42 to 57 s for 26 weeks (seeds 1 to 3,
  one run at a time). CP-SAT with all cores took 9 s for 6 weeks, and 131 s for 26 weeks (seed 1 only).
- When the cover needs almost all permitted weekends of resident doctors, a roster can have no answer. Of 9
  rosters of 6 weeks with twice this daytime cover at weekends, which needed 96% to 100% of them, 3 had no
  answer after 120 s.
- With `--weekends 3`, a roster of 4 weeks from `roster.py` with 50 people and 8 shift types is impossible
  (seeds 1 to 20): it needs more than the 1 weekend for each person that the contract permits.
- With a total, a roster for resident doctors can be slow. On 22 invented rosters of 2 weeks with 12 to 22 people,
  2 had no answer in 30 s at the lowest total, and 1 had none at one below it. Before the program used the
  lower bound, these numbers were 3 and 13. With a total of 3 above the lowest, the bound costs more than it
  gives: the median time increased from 0.2 s to 1.0 s, and 1 roster had no answer, where all had one before.
- With a total near the optimum, a roster of 26 weeks had no answer after 100 s (seed 1, at most 11 for each
  person and 533, 534 or 600 in total). The relaxation alone takes 25 to 50 s for this size.
- It does not prove that a roster is optimal. To prove it for a known total, ask for one less.
- A roster can have at most 255 shift types.
