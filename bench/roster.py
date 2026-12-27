"""Invented staff rosters: the instance format, the generator and the rule checker.

Usage: roster.py OUT_DIR [--people N] [--shift-types 5..10] [--weeks W ...] [--seed S]

Day 0 is a Monday. Each person works at most one shift a day. The file has one item on each line, and
the one "roster" line is first:

  roster PEOPLE DAYS
  shift NAME START END          minutes after midnight; END > 1440 means that it ends on a later day
  cover DAY SHIFT COUNT         exactly COUNT people work this shift; a missing line means 0
  pref PERSON DAY off           the person wants no shift on this day
  pref PERSON DAY want SHIFT    the person wants this shift on this day
  pref PERSON DAY avoid SHIFT   the person does not want this shift on this day

SHIFT is the position of the shift in the file, from 0. Each broken preference costs 1. A person can
have one preference for each day.

The rules come from the Working Time Regulations 1998 (SI 1998/1833):

  Regulation 4   At most 48 hours a week on average, in every period of 17 weeks. For a shorter
                 roster the average is over the whole roster (regulation 4(4): a new worker).
  Regulation 6   Night workers: normal hours / (days - weekly rest days) is at most 8, over the
                 same periods. With one rest day a week this is 8 * 6 = 48 hours a week, so
                 regulation 4 already implies it.
  Regulation 10  11 hours of rest between shifts.
  Regulation 11  24 hours of rest in each week, or two such periods in each fortnight. Weeks start
                 on Monday. The 11 hours of regulation 10 do not count towards it.

Simplifications: the whole shift is working time, hours belong to the day on which the shift starts,
nobody has leave or an opt-out, there is no work before day 0, and no special hazard applies.
"""

import argparse
import random
from dataclasses import dataclass, field
from pathlib import Path

DAY = 24 * 60
DAILY_REST = 11 * 60
WEEKLY_REST = 24 * 60
WEEKLY_LIMIT = 48 * 60
NIGHT_LIMIT = 8 * 60
REFERENCE_WEEKS = 17

# Name, start, end, and the number of people on a weekday and on a weekend day.
# The first five types cover the full 24 hours.
CATALOGUE = [
    ("early", 7 * 60, 15 * 60, 6, 4),
    ("day", 9 * 60, 17 * 60, 6, 2),
    ("late", 14 * 60, 22 * 60, 5, 4),
    ("long-day", 7 * 60, 19 * 60 + 30, 4, 4),
    ("night", 22 * 60, 31 * 60, 3, 3),
    ("long-night", 19 * 60 + 30, 31 * 60 + 30, 3, 3),
    ("short-day", 8 * 60, 13 * 60, 2, 1),
    ("twilight", 17 * 60, 25 * 60, 2, 1),
    ("middle", 11 * 60, 19 * 60, 2, 1),
    ("short-evening", 17 * 60, 22 * 60, 1, 1),
]
# How often people ask for each day off, Monday first, and how many preferences they have a week.
OFF_WEIGHT = [1, 1, 1, 1, 2, 5, 4]
OFF_PER_WEEK, WANT_PER_WEEK, AVOID_PER_WEEK = 2, 2, 1


@dataclass(frozen=True)
class Shift:
    name: str
    start: int
    end: int

    @property
    def minutes(self):
        return self.end - self.start

    @property
    def is_night(self):
        """At least 3 hours between 11 p.m. and 6 a.m. (regulation 2)."""
        return sum(max(0, min(self.end, b) - max(self.start, a))
                   for a, b in ((0, 6 * 60), (23 * 60, 30 * 60))) >= 3 * 60


@dataclass(frozen=True)
class Pref:
    person: int
    day: int
    kind: str
    shift: int | None = None

    def broken(self, worked):
        """`worked` is the shift of this person on this day, or None."""
        if self.kind == "off":
            return worked is not None
        return (worked == self.shift) == (self.kind == "avoid")


@dataclass
class Instance:
    people: int
    days: int
    shifts: list = field(default_factory=list)
    cover: dict = field(default_factory=dict)
    prefs: list = field(default_factory=list)

    def reach(self):
        """The number of days after a shift that the shift, or the 11 hours of rest, can affect."""
        return min(self.days, (max(s.end for s in self.shifts) + DAILY_REST - 1) // DAY)

    def rest_conflict(self, first, second, gap):
        """True if `second` cannot start `gap` days after the day on which `first` started."""
        return gap * DAY + self.shifts[second].start - self.shifts[first].end < DAILY_REST

    def reference_periods(self):
        """The (first day, end day) of each period for the average hours."""
        length = min(self.days, 7 * REFERENCE_WEEKS)
        return [(d, d + length) for d in range(self.days - length + 1)]

    def rest_periods(self):
        """The (first day, end day, rest days) of each period for the weekly rest."""
        return [(d, min(d + 14, self.days), min(14, self.days - d) // 7) for d in range(0, self.days, 14)]


def generate(people, weeks, shift_types, seed):
    r = random.Random(f"{people}/{weeks}/{shift_types}/{seed}")
    inst = Instance(people, 7 * weeks, [Shift(n, a, b) for n, a, b, _, _ in CATALOGUE[:shift_types]])
    # The catalogue levels are for 50 people and 8 types. The scale keeps the hours for each person.
    hours = [sum(row[level] * (row[2] - row[1]) * days for level, days in ((3, 5), (4, 2)))
             for row in CATALOGUE]
    scale = people / 50 * sum(hours[:8]) / sum(hours[:shift_types])
    for d in range(inst.days):
        for s, row in enumerate(CATALOGUE[:shift_types]):
            level = row[4 if d % 7 >= 5 else 3] * scale
            inst.cover[d, s] = max(1, int(level + r.random()) + r.choice((-1, 0, 0, 0, 0, 1)))
    for p in range(people):
        for w in range(weeks):
            days = sorted(range(7), key=lambda d: r.random() ** (1 / OFF_WEIGHT[d]), reverse=True)
            for i, d in enumerate(days[: OFF_PER_WEEK + WANT_PER_WEEK + AVOID_PER_WEEK]):
                kind = "off" if i < OFF_PER_WEEK else "want" if i < OFF_PER_WEEK + WANT_PER_WEEK else "avoid"
                shift = None if kind == "off" else r.randrange(shift_types)
                inst.prefs.append(Pref(p, 7 * w + d, kind, shift))
    return inst


def write(inst, path):
    lines = [f"roster {inst.people} {inst.days}"]
    lines += [f"shift {s.name} {s.start} {s.end}" for s in inst.shifts]
    lines += [f"cover {d} {s} {n}" for (d, s), n in sorted(inst.cover.items())]
    lines += [f"pref {p.person} {p.day} {p.kind}" + ("" if p.shift is None else f" {p.shift}")
              for p in inst.prefs]
    Path(path).write_text("\n".join(lines) + "\n")


def read(path):
    inst, seen = None, set()
    for line in Path(path).read_text().splitlines():
        if not line.strip():
            continue
        kind, *v = line.split()
        if (inst is None) != (kind == "roster"):
            raise ValueError(f"{path}: the first line, and no other, must be the roster line: {line}")
        if kind == "roster":
            inst = Instance(int(v[0]), int(v[1]))
        elif kind == "shift":
            inst.shifts.append(Shift(v[0], int(v[1]), int(v[2])))
        elif kind == "cover":
            inst.cover[int(v[0]), int(v[1])] = int(v[2])
        elif kind == "pref":
            if (v[0], v[1]) in seen:
                raise ValueError(f"{path}: a second preference for this person and day: {line}")
            seen.add((v[0], v[1]))
            inst.prefs.append(Pref(int(v[0]), int(v[1]), v[2], int(v[3]) if len(v) > 3 else None))
        else:
            raise ValueError(f"{path}: unknown line: {line}")
    if inst is None:
        raise ValueError(f"{path}: no roster line")
    return inst


def check(inst, plan):
    """Returns the broken rules of `plan`, where plan[person][day] is a shift or None.

    This works from clock times and shares no rule code with the solver models.
    """
    errors = []
    for d in range(inst.days):
        for s in range(len(inst.shifts)):
            have, need = sum(row[d] == s for row in plan), inst.cover.get((d, s), 0)
            if have != need:
                errors.append(f"day {d}: {have} people on shift {s}, need {need}")
    for p, row in enumerate(plan):
        work = [(d, inst.shifts[s]) for d, s in enumerate(row) if s is not None]
        times = [(d * DAY + s.start, d * DAY + s.end) for d, s in work]
        for (_, end), (start, _) in zip(times, times[1:]):
            if start - end < 11 * 60:
                errors.append(f"person {p}: {start - end} minutes of rest before minute {start}")
        span = min(inst.days, 17 * 7)
        for a in range(inst.days - span + 1):
            here = [s for d, s in work if a <= d < a + span]
            minutes = sum(s.end - s.start for s in here)
            if minutes * 7 > 48 * 60 * span:
                errors.append(f"person {p}: {minutes} minutes of work in the {span} days from day {a}")
            nights = sum(s.is_night for s in here)
            if 2 * nights > len(here) and minutes > 8 * 60 * (span - span // 7):
                errors.append(f"person {p}: night work above 8 hours on average from day {a}")
        # A gap gives one weekly rest for each 24 hours after its first 11 hours. Each rest must be
        # inside one period and counts once, so the earliest period takes only what it needs.
        edges = [(-DAY, -DAY)] + times + [((inst.days + 1) * DAY,) * 2]
        gaps = [(end, start, max(0, start - end - 11 * 60) // (24 * 60))
                for (_, end), (start, _) in zip(edges, edges[1:])]
        for a in range(0, inst.days, 14):
            b = min(a + 14, inst.days)
            need, rests = (b - a) // 7, 0
            for i, (end, start, left) in enumerate(gaps):
                inside = max(0, min(start, b * DAY) - max(end, a * DAY)) // (24 * 60)
                used = min(left, inside, need - rests)
                gaps[i] = end, start, left - used
                rests += used
            if rests < need:
                errors.append(f"person {p}: {rests} weekly rests in days {a} to {b - 1}")
    return errors


def score(inst, plan):
    """Returns (highest personal count, total count) of broken preferences."""
    counts = [0] * inst.people
    for pref in inst.prefs:
        counts[pref.person] += pref.broken(plan[pref.person][pref.day])
    return max(counts), sum(counts)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out", type=Path)
    ap.add_argument("--people", type=int, default=50)
    ap.add_argument("--shift-types", type=int, default=8, choices=range(5, 11))
    ap.add_argument("--weeks", type=int, nargs="+", default=[1, 4, 26])
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    for weeks in a.weeks:
        inst = generate(a.people, weeks, a.shift_types, a.seed)
        path = a.out / f"roster-{a.people}p-{weeks}w-{a.shift_types}t-s{a.seed}.txt"
        write(inst, path)
        hours = sum(n * inst.shifts[s].minutes for (_, s), n in inst.cover.items()) / 60
        print(f"{path}: {hours / a.people / weeks:.1f} hours a week for each person, {len(inst.prefs)} preferences")


if __name__ == "__main__":
    main()
