"""Records CP-SAT results on rosters from roster.py, one process at a time.

Usage: roster_cpsat.py FILE... [--limits S ...] [--workers N ...] [--seed S] [--json OUT]

Objective: the highest personal count of broken preferences, then the total count. Both are in one
weighted sum, where the weight makes the first part always win. Each time limit is a separate run.
Times are CP-SAT's own wall_time and leave out the time to build the model.
Each roster is checked with roster.check, which does not use this model.
--workers 0 lets CP-SAT use all cores.
"""

import argparse
import json
import math
import time
from pathlib import Path

import ortools
from ortools.sat.python import cp_model

import roster


def build(inst, limits=None):
    """Without `limits`, minimises the objective. With (highest, total), only finds a roster within
    these limits, where None is no limit."""
    m = cp_model.CpModel()
    people, days, shifts = range(inst.people), range(inst.days), range(len(inst.shifts))
    x = [[[m.new_bool_var("") for _ in shifts] for _ in days] for _ in people]
    off = [[m.new_bool_var("") for _ in days] for _ in people]
    for p in people:
        for d in days:
            m.add_exactly_one(x[p][d] + [off[p][d]])
    for d in days:
        for s in shifts:
            m.add(sum(x[p][d][s] for p in people) == inst.cover.get((d, s), 0))

    # 11 hours of rest between shifts.
    for a in shifts:
        for gap in range(1, inst.reach() + 1):
            bad = [b for b in shifts if inst.rest_conflict(a, b, gap)]
            for p in people if bad else ():
                for d in days[:-gap]:
                    m.add_at_most_one([x[p][d][a]] + [x[p][d + gap][b] for b in bad])

    # A weekly rest is a free day after a shift that leaves room for the 11 hours of daily rest
    # outside that day. The next shift starts at `first` or later. A shift that ends after midnight
    # takes a part of the free day, and a longer shift can take a part of more days. This is safe, and
    # slightly stricter than the law.
    first = min((s.start for s in inst.shifts), default=roster.DAY)
    late = {gap: [s for s in shifts if inst.shifts[s].end > gap * roster.DAY
                  or gap * roster.DAY - inst.shifts[s].end + first < roster.DAILY_REST]
            for gap in range(1, inst.reach() + 1)}
    for p in people:
        rest = [m.new_bool_var("") for _ in days]
        for d in days:
            m.add_implication(rest[d], off[p][d])
            for gap, spoilers in late.items():
                if d >= gap and spoilers:
                    m.add_at_most_one([rest[d]] + [x[p][d - gap][s] for s in spoilers])
        if inst.staff == "nurse":
            rest = nurse_rest(m, inst, rest, [[x[p][d - gap][s] for gap, spoilers in late.items() if d >= gap
                                               for s in spoilers] + [off[p][d].negated()] for d in days])
        for a, b, need in inst.rest_periods():
            m.add(sum(rest[a:b]) >= need)

    # Average hours, in the largest unit that divides the length of each shift. This also gives the limit for night workers.
    unit = math.gcd(*(s.minutes for s in inst.shifts)) or 1
    periods = inst.reference_periods()
    for p in people:
        day_hours = [sum(inst.shifts[s].minutes // unit * x[p][d][s] for s in shifts) for d in days]
        limit = (periods[0][1] - periods[0][0]) * roster.WEEKLY_LIMIT // 7 // unit
        if len(periods) == 1:
            m.add(sum(day_hours) <= limit)
        else:
            most = sum(s.minutes for s in inst.shifts) // unit * inst.days
            total = [m.new_int_var(0, most, "") for _ in range(inst.days + 1)]
            m.add(total[0] == 0)
            for d in days:
                m.add(total[d + 1] == total[d] + day_hours[d])
            for a, b in periods:
                m.add(total[b] - total[a] <= limit)

    if inst.staff == "resident-doctor":
        for p in people:
            add_doctor(m, inst, x[p], off[p])
    if inst.staff == "consultant":
        for p in set(people) - inst.agreed:
            m.add(sum(x[p][d][s] for d in days for s in shifts if inst.needs_agreement(d, s)) == 0)

    broken = [[] for _ in people]
    for pref in inst.prefs:
        cell = off[pref.person][pref.day] if pref.kind == "off" else x[pref.person][pref.day][pref.shift]
        broken[pref.person].append(cell if pref.kind == "avoid" else 1 - cell)
    worst = m.new_int_var(0, max(map(len, broken)), "")
    for costs in broken:
        m.add(sum(costs) <= worst)
    weight = len(inst.prefs) + 1
    total = sum(c for costs in broken for c in costs)
    if limits is None:
        m.minimize(weight * worst + total)
    else:
        for value, limit in zip((worst, total), limits):
            if limit is not None:
                m.add(value <= limit)
    return m, x, weight


def nurse_rest(m, inst, rest, spoilers):
    """The rest days of one nurse that count, so that two rests in one break have at least 70 hours.

    In a break, the first rest day counts, the second does not, and each later one does. The first day of
    a fortnight counts only if it is the first rest day of its break. Thus 3 or 4 rest days (83 or 107
    hours) count at most 2 or 3 times, and 5 rest days (131 hours) at most 3 times. This is slightly
    stricter than the handbook. `spoilers[day]` are the reasons why a day is not a rest day."""
    counts = [m.new_bool_var("") for _ in rest]
    for d, c in enumerate(counts):
        m.add_implication(c, rest[d])
        if d == 0:
            continue
        first = m.new_bool_var("")
        m.add_bool_or(spoilers[d - 1]).only_enforce_if(first)
        if d % 14 == 0 or d == 1:
            m.add_implication(c, first)
        else:
            m.add_bool_or([c.negated(), first, rest[d - 1]])
            m.add_bool_or([c.negated(), first, rest[d - 2]])
    return counts


def add_doctor(m, inst, x, off):
    """The contract rules for one resident doctor, where x[day][shift] and off[day] are the variables."""
    days, shifts, day = range(inst.days), inst.shifts, roster.DAY
    long = [[x[d][s] for s, k in enumerate(shifts) if k.is_long] for d in days]
    night = [[x[d][s] for s, k in enumerate(shifts) if k.is_night] for d in days]
    busy = [m.new_bool_var("") for _ in range(inst.days + 1)]
    for d in days:
        for s, k in enumerate(shifts):
            if k.minutes > roster.LONGEST_SHIFT:
                m.add(x[d][s] == 0)
            m.add_implication(x[d][s], busy[d])
            if k.end > day:
                m.add_implication(x[d][s], busy[d + 1])

    def too_soon(s, d, gap, rest=roster.RUN_REST):
        """The shifts that start less than `rest` minutes after shift `s` of day `d`."""
        if d + gap >= inst.days:
            return []
        return [x[d + gap][b] for b, k in enumerate(shifts)
                if gap * day + k.start - shifts[s].end < rest]

    # After a night, the next day has another night, or no shift starts in the 46 hours after the night.
    for d in days[:-1]:
        for s, k in enumerate(shifts):
            if k.is_night:
                m.add_bool_or([x[d][s].negated(), off[d + 1]] + night[d + 1])
                for gap in (2, 3):
                    for later in too_soon(s, d, gap, roster.NIGHT_REST):
                        m.add_bool_or([x[d][s].negated(), off[d + 1].negated(), later.negated()])
    for d in days[:-4]:
        m.add(sum(sum(night[d:d + 5], [])) <= 4)
    for d in days[3:]:
        for s, k in enumerate(shifts):
            for gap in range(1, 4) if k.is_long else ():
                m.add(sum(sum(long[d - 3:d], [])) + x[d][s] + sum(too_soon(s, d, gap)) <= 4)
    for d in range(inst.days - 5):
        run = [b.negated() for b in busy[d:d + 7]]
        if d + 7 <= inst.days:
            m.add_bool_or(run + [busy[d + 7].negated()])
        for s, k in enumerate(shifts):
            last = d + 5 if k.end > day else d + 6
            for gap in range(2, 4):
                for later in too_soon(s, last, gap):
                    m.add_bool_or(run + [x[last][s].negated(), later.negated()])

    # The hours in a period are highest when it starts with a shift, or ends with one.
    for at in sorted({t % day for k in shifts for t in (k.start, k.end)}):
        for d in range(max(1, inst.days - 6)):
            a = d * day + at
            m.add(sum(max(0, min(e * day + k.end, a + roster.WINDOW) - max(e * day + k.start, a)) * x[e][s]
                      for e in days[max(0, d - 1):d + 8] for s, k in enumerate(shifts)) <= roster.WINDOW_LIMIT)

    weekends = []
    for d in range(5, inst.days + 1, 7):
        weekends.append(m.new_bool_var(""))
        for b in busy[d:d + 2]:
            m.add_implication(b, weekends[-1])
    m.add(sum(weekends) <= inst.most_weekends())


def plan_of(solver, x):
    return [[next((s for s, v in enumerate(day) if solver.boolean_value(v)), None) for day in row]
            for row in x]


class Trace(cp_model.CpSolverSolutionCallback):
    def __init__(self, weight):
        super().__init__()
        self.weight, self.points = weight, []

    def on_solution_callback(self):
        self.points.append([round(self.wall_time, 3), *divmod(round(self.objective_value), self.weight)])


def run(inst, limit, workers, seed):
    started = time.monotonic()
    model, x, weight = build(inst)
    built = time.monotonic() - started
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = limit
    solver.parameters.random_seed = seed
    if workers:
        solver.parameters.num_workers = workers
    trace = Trace(weight)
    status = solver.solve(model, trace)
    row = dict(limit_s=limit, workers=workers, seed=seed, status=solver.status_name(status),
               build_s=round(built, 3), wall_s=round(solver.wall_time, 3), first_s=None,
               worst=None, total=None, trace=trace.points)
    bound = max(0, round(solver.best_objective_bound))
    row["worst_bound"] = bound // weight
    if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        plan = plan_of(solver, x)
        errors = roster.check(inst, plan)
        if errors:
            raise SystemExit("invalid roster:\n" + "\n".join(errors[:20]))
        row["worst"], row["total"] = roster.score(inst, plan)
        if weight * row["worst"] + row["total"] != round(solver.objective_value):
            raise SystemExit("the objective value does not match the roster")
        row["first_s"] = trace.points[0][0]
        # The bound on the total holds only for rosters with the same highest count.
        row["total_bound"] = max(0, bound - weight * row["worst"])
    return row


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="+", type=Path)
    ap.add_argument("--limits", type=float, nargs="+", default=[10, 60, 300])
    ap.add_argument("--workers", type=int, nargs="+", default=[1, 0], help="0 uses all cores")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--json", type=Path)
    a = ap.parse_args()
    rows = []
    print(f"{'file':26} {'workers':>7} {'limit':>6} {'status':>9} {'first s':>8} {'wall s':>7} "
          f"{'highest':>8} {'bound':>5} {'total':>6} {'bound':>5}", flush=True)
    for path in a.files:
        inst = roster.read(path)
        for workers in a.workers:
            for limit in a.limits:
                r = dict(file=path.name, ortools=ortools.__version__, **run(inst, limit, workers, a.seed))
                rows.append(r)
                show = lambda k: "-" if r.get(k) is None else r[k]
                print(f"{path.stem:26} {workers or 'all':>7} {limit:6g} {r['status']:>9} {show('first_s'):>8} "
                      f"{r['wall_s']:7.1f} {show('worst'):>8} {r['worst_bound']:>5} {show('total'):>6} "
                      f"{show('total_bound'):>5}", flush=True)
                if a.json:
                    a.json.write_text("[\n" + ",\n".join(json.dumps(r) for r in rows) + "\n]\n")


if __name__ == "__main__":
    main()
