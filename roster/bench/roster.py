"""Invented staff rosters: the instance format, the generator and the rule checker.

Usage: roster.py OUT_DIR [--people N] [--shift-types 5..10] [--weeks W ...] [--seed S]
                 [--staff resident-doctor|consultant|nurse] [--weekends 2|3]

Day 0 is a Monday. Each person works at most one shift a day. The file has one item on each line, and
the one "roster" line is first:

  roster PEOPLE DAYS
  rules resident-doctor N       adds the NHS rules below, with work on at most 1 weekend in N (2 or 3)
  rules consultant              adds the NHS rule for consultants
  rules nurse                   adds the NHS rule for nurses
  agree PERSON                  this consultant agreed to work outside 07:00 to 19:00, Monday to Friday
  shift NAME START END          minutes after midnight; END > 1440 means that it ends on a later day
  cover DAY SHIFT COUNT         exactly COUNT people work this shift; a missing line means 0
  pref PERSON DAY off           the person wants no shift on this day
  pref PERSON DAY want SHIFT    the person wants this shift on this day
  pref PERSON DAY avoid SHIFT   the person does not want this shift on this day

SHIFT is the position of the shift in the file, from 0. Declare shifts before cover. Each day and
shift can have one cover line, even for zero people. Each broken preference costs 1. A person can
have one preference for each day. Records must have exactly the fields shown.

The rules come from the Working Time Regulations 1998 (SI 1998/1833):

  Regulation 4   At most 48 hours a week on average, in every period of 17 weeks. For a shorter
                 roster the average is over the whole roster (regulation 4(4): a new worker).
  Regulation 6   Night workers: normal hours / (days - weekly rest days) is at most 8, over the
                 same periods. With one rest day a week this is 8 * 6 = 48 hours a week, so
                 regulation 4 already implies it.
  Regulation 10  11 hours of rest between shifts.
  Regulation 11  24 hours of rest in each week, or two such periods in each fortnight. Weeks start
                 on Monday. The 11 hours of regulation 10 do not count towards it.

With a "rules" line, everybody belongs to one group of NHS staff in England. The rules for resident
doctors come from Schedule 3 of the 2016 terms and conditions of service, version 14 (June 2026):

  Paragraph 7       The average of 48 hours a week is over 26 weeks (regulation 25A), not 17.
  Paragraph 8       At most 72 hours of work in any period of 168 hours.
  Paragraph 9       At most 13 hours in a shift.
  Paragraph 10, 11  Long shifts have more than 10 hours. At most four on consecutive days, and 48 hours
                    of rest after the fourth.
  Paragraph 12, 13  Night shifts have at least 3 hours between 23:00 and 06:00. At most four in a row,
                    and 46 hours of rest after one or more nights.
  Paragraph 14      Work on at most seven consecutive days, and 48 hours of rest after the seventh. A
                    shift that passes midnight counts on both days.
  Paragraph 16-18   Work on at most 1 weekend in 3, or 1 in 2 with local approval, as an average over
                    the roster. A Friday night that ends on Saturday counts. A roster that is too short
                    for one such weekend still permits one.
  Paragraph 19      11 hours of rest between shifts, as in regulation 10.

Regulation 21(c)(i) excludes regulation 6 for doctors in training, so its average for night workers does
not apply to them. Regulation 11 can also be excluded, with compensatory rest. This file keeps it. There
are no on-call periods (paragraphs 24 to 46), and no local agreement for a fifth long shift or an eighth
day (paragraph 15). The breaks of paragraph 21 are paid, and are not in a roster.

The rule for consultants comes from the 2003 terms and conditions, version 16 (May 2025). It applies to
non-emergency work, which includes the regular work of emergency specialties:

  Schedule 3, paragraph 6   Work before 07:00, after 19:00 or at a weekend needs the agreement of the
                            consultant.

The rule for nurses comes from the NHS terms and conditions of service handbook, version 63. It applies
to all staff on Agenda for Change:

  Paragraph 27.19   35 hours of rest in each week, with the 11 hours of daily rest. In a fortnight, one
                    break of 70 hours or two of 35 hours are also sufficient. Under regulation 11, 59
                    hours are sufficient for two rests in one break.

The other limits of section 27 are those of regulations 4, 6 and 10. Contracted hours are not limits here:
the 37.5 hours a week of the handbook, or the ten programmed activities of a consultant.

Simplifications: the whole shift is working time, including the breaks, hours belong to the day on which the shift starts,
nobody has leave or an opt-out, there is no work before day 0, and no special hazard applies.
"""

import argparse
import math
import random
import re
from dataclasses import dataclass, field
from pathlib import Path

DAY = 24 * 60
DAILY_REST = 11 * 60
WEEKLY_REST = 24 * 60
WEEKLY_LIMIT = 48 * 60
NIGHT_LIMIT = 8 * 60
REFERENCE_WEEKS = 17
DOCTOR_REFERENCE_WEEKS = 26
LONGEST_SHIFT = 13 * 60
LONG_SHIFT = 10 * 60
NIGHT_REST = 46 * 60
RUN_REST = 48 * 60
PLAIN_START, PLAIN_END = 7 * 60, 19 * 60
WINDOW, WINDOW_LIMIT = 168 * 60, 72 * 60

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
    def is_long(self):
        return self.minutes > LONG_SHIFT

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
    # The NHS staff group of everybody: "resident-doctor", "consultant", "nurse" or None.
    staff: str | None = None
    # A resident doctor works at most one weekend in this number.
    weekends: int | None = None
    # The consultants who agreed to work outside 07:00 to 19:00 from Monday to Friday.
    agreed: set = field(default_factory=set)

    def reach(self):
        """The number of days after a shift that the shift, or the 11 hours of rest, can affect."""
        last = max((s.end for s in self.shifts), default=0)
        return min(self.days, (last + DAILY_REST - 1) // DAY)

    def rest_conflict(self, first, second, gap):
        """True if `second` cannot start `gap` days after the day on which `first` started."""
        return gap * DAY + self.shifts[second].start - self.shifts[first].end < DAILY_REST

    def most_weekends(self):
        """A Friday night can end on the Saturday after the roster, so that Saturday counts."""
        return max(1, len(range(5, self.days + 1, 7)) // self.weekends)

    def needs_agreement(self, day, shift):
        s = self.shifts[shift]
        return day % 7 >= 5 or s.start < PLAIN_START or s.end > PLAIN_END

    def reference_periods(self):
        """The (first day, end day) of each period for the average hours."""
        length = min(self.days, 7 * (DOCTOR_REFERENCE_WEEKS if self.staff == "resident-doctor" else REFERENCE_WEEKS))
        return [(d, d + length) for d in range(self.days - length + 1)]

    def rest_periods(self):
        """The (first day, end day, rest days) of each period for the weekly rest."""
        return [(d, min(d + 14, self.days), min(14, self.days - d) // 7) for d in range(0, self.days, 14)]


def generate(people, weeks, shift_types, seed, staff=None, weekends=None):
    r = random.Random(f"{people}/{weeks}/{shift_types}/{seed}")
    inst = Instance(people, 7 * weeks, [Shift(n, a, b) for n, a, b, _, _ in CATALOGUE[:shift_types]],
                    staff=staff, weekends=weekends)
    # The catalogue levels are for 50 people and 8 types. The scale keeps the hours for each person.
    hours = [sum(row[level] * (row[2] - row[1]) * days for level, days in ((3, 5), (4, 2)))
             for row in CATALOGUE]
    scale = people / 50 * sum(hours[:8]) / sum(hours[:shift_types])
    for d in range(inst.days):
        for s, row in enumerate(CATALOGUE[:shift_types]):
            level = row[4 if d % 7 >= 5 else 3] * scale
            # The catalogue needs 44% of the people at each weekend, which is too many for 1 weekend in 3.
            # A roster of 4 weeks permits only 1 weekend in 4, so it can still be impossible.
            if weekends == 3 and d % 7 >= 5 and not inst.shifts[s].is_night:
                level /= 4
            inst.cover[d, s] = max(1, int(level + r.random()) + r.choice((-1, 0, 0, 0, 0, 1)))
    for p in range(people):
        for w in range(weeks):
            days = sorted(range(7), key=lambda d: r.random() ** (1 / OFF_WEIGHT[d]), reverse=True)
            for i, d in enumerate(days[: OFF_PER_WEEK + WANT_PER_WEEK + AVOID_PER_WEEK]):
                kind = "off" if i < OFF_PER_WEEK else "want" if i < OFF_PER_WEEK + WANT_PER_WEEK else "avoid"
                shift = None if kind == "off" else r.randrange(shift_types)
                inst.prefs.append(Pref(p, 7 * w + d, kind, shift))
    if staff == "consultant":
        inst.agreed = set(r.sample(range(people), people * 4 // 5))
    return inst


def write(inst, path):
    lines = [f"roster {inst.people} {inst.days}"]
    if inst.staff:
        lines.append(f"rules {inst.staff}" + (f" {inst.weekends}" if inst.weekends else ""))
    lines += [f"agree {p}" for p in sorted(inst.agreed)]
    lines += [f"shift {s.name} {s.start} {s.end}" for s in inst.shifts]
    lines += [f"cover {d} {s} {n}" for (d, s), n in sorted(inst.cover.items())]
    lines += [f"pref {p.person} {p.day} {p.kind}" + ("" if p.shift is None else f" {p.shift}")
              for p in inst.prefs]
    Path(path).write_text("\n".join(lines) + "\n")


def number(text, end=2**64):
    """An unsigned roster field, optionally bounded by a dimension of the roster."""
    if not re.fullmatch(r"\+?[0-9]+", text):
        raise ValueError(f"expected an unsigned integer, got {text!r}")
    value = int(text)
    if value >= end:
        raise ValueError(f"expected a number below {end}, got {text!r}")
    return value


def read(path):
    inst, seen = None, set()
    for line in Path(path).read_text().splitlines():
        if not line.strip():
            continue
        kind, *v = line.split()
        if (inst is None) != (kind == "roster"):
            raise ValueError(f"{path}: the first line, and no other, must be the roster line: {line}")
        if kind == "roster" and len(v) == 2:
            inst = Instance(number(v[0]), number(v[1]))
        elif kind == "rules":
            if inst.staff:
                raise ValueError(f"{path}: repeated rules: {line}")
            if len(v) == 2 and v[0] == "resident-doctor":
                inst.weekends = number(v[1])
                if inst.weekends not in (2, 3):
                    raise ValueError(f"{path}: invalid weekend limit: {line}")
            elif v not in (["consultant"], ["nurse"]):
                raise ValueError(f"{path}: unknown rules: {line}")
            inst.staff = v[0]
        elif kind == "agree" and len(v) == 1:
            if inst.staff != "consultant":
                raise ValueError(f"{path}: only a consultant can agree: {line}")
            inst.agreed.add(number(v[0], inst.people))
        elif kind == "shift" and len(v) == 3:
            start, end = number(v[1], DAY), number(v[2], 1_000_000_000)
            if end <= start or len(inst.shifts) == 255 or inst.cover:
                raise ValueError(f"{path}: invalid or misplaced shift: {line}")
            inst.shifts.append(Shift(v[0], start, end))
        elif kind == "cover" and len(v) == 3:
            key = number(v[0], inst.days), number(v[1], len(inst.shifts))
            if key in inst.cover:
                raise ValueError(f"{path}: repeated cover for this day and shift: {line}")
            inst.cover[key] = number(v[2])
        elif kind == "pref" and len(v) in (3, 4):
            person, day = number(v[0], inst.people), number(v[1], inst.days)
            if (person, day) in seen:
                raise ValueError(f"{path}: a second preference for this person and day: {line}")
            seen.add((person, day))
            if v[2] == "off" and len(v) == 3:
                shift = None
            elif v[2] in ("want", "avoid") and len(v) == 4:
                shift = number(v[3], len(inst.shifts))
            else:
                raise ValueError(f"{path}: invalid preference: {line}")
            inst.prefs.append(Pref(person, day, v[2], shift))
        else:
            raise ValueError(f"{path}: invalid record: {line}")
    if inst is None:
        raise ValueError(f"{path}: no roster line")
    return inst


def check(inst, plan):
    """Returns the broken rules of `plan`, where plan[person][day] is a shift or None.

    This works from clock times and shares no rule code with the solver models.
    """
    errors = []
    doctors, nurses = inst.staff == "resident-doctor", inst.staff == "nurse"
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
        span = min(inst.days, (26 if doctors else 17) * 7)
        for a in range(inst.days - span + 1):
            here = [s for d, s in work if a <= d < a + span]
            minutes = sum(s.end - s.start for s in here)
            if minutes * 7 > 48 * 60 * span:
                errors.append(f"person {p}: {minutes} minutes of work in the {span} days from day {a}")
            nights = sum(s.is_night for s in here)
            if not doctors and 2 * nights > len(here) and minutes > 8 * 60 * (span - span // 7):
                errors.append(f"person {p}: night work above 8 hours on average from day {a}")
        # A gap gives one weekly rest for each 24 hours after its first 11 hours. Each rest must be
        # inside one period and counts once, so the earliest period takes only what it needs. For a
        # nurse, a gap gives one for each 35 hours.
        edges = [(-DAY, -DAY)] + times + [((inst.days + 1) * DAY,) * 2]
        gaps = [(end, start, max(0, start - end) // (35 * 60) if nurses else max(0, start - end - 11 * 60) // (24 * 60))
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
        if inst.staff == "consultant" and p not in inst.agreed:
            errors += [f"person {p}: work at minute {start} without agreement" for start, end in times
                       if any(m // 60 % 24 not in range(7, 19) or m // DAY % 7 >= 5 for m in range(start, end))]
        if doctors:
            errors += [f"person {p}: {e}" for e in check_doctor(inst, work, times)]
    return errors


def check_doctor(inst, work, times):
    """The rules of the contract for one resident doctor. `work` has the day and shift of each `times`."""
    hour = 60
    nights = longs = 0
    busy = set()
    for i, ((day, shift), (start, end)) in enumerate(zip(work, times)):
        if end - start > 13 * hour:
            yield f"a shift of {end - start} minutes on day {day}"
        follows = i > 0 and work[i - 1][0] == day - 1
        rest = start - times[i - 1][1] if i else math.inf
        if nights and not (shift.is_night and follows) and rest < 46 * hour:
            yield f"{rest} minutes of rest after a night shift, before day {day}"
        if longs >= 4 and rest < 48 * hour:
            yield f"{rest} minutes of rest after four long shifts, before day {day}"
        nights = (nights if follows else 0) + 1 if shift.is_night else 0
        longs = (longs if follows else 0) + 1 if end - start > 10 * hour else 0
        if nights > 4:
            yield f"{nights} consecutive night shifts on day {day}"
        # The hours are highest when the period starts with a shift, or ends with one.
        for a in (start, end - 168 * hour):
            minutes = sum(max(0, min(e, a + 168 * hour) - max(s, a)) for s, e in times[max(0, i - 9):i + 10])
            if minutes > 72 * hour:
                yield f"{minutes} minutes of work in the 168 hours from minute {a}"
        busy.update(range(start // DAY, (end - 1) // DAY + 1))
    for first in sorted(d for d in busy if d - 1 not in busy):
        length = next(n for n in range(1, len(busy) + 1) if first + n not in busy)
        if length > 7:
            yield f"work on {length} consecutive days from day {first}"
        elif length == 7:
            i = max(i for i, (start, _) in enumerate(times) if start < (first + 7) * DAY)
            if i + 1 < len(times) and times[i + 1][0] - times[i][1] < 48 * hour:
                yield f"less than 48 hours of rest after seven days from day {first}"
    saturdays = range(5, inst.days + 1, 7)
    weekends = sum(d in busy or d + 1 in busy for d in saturdays)
    if weekends > 1 and weekends * inst.weekends > len(saturdays):
        yield f"work on {weekends} of {len(saturdays)} weekends"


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
    ap.add_argument("--staff", choices=("resident-doctor", "consultant", "nurse"), help="adds the rules of this NHS group")
    ap.add_argument("--weekends", type=int, choices=(2, 3), default=3, help="resident doctors work 1 weekend in N")
    a = ap.parse_args()
    limit = a.weekends if a.staff == "resident-doctor" else None
    a.out.mkdir(parents=True, exist_ok=True)
    for weeks in a.weeks:
        inst = generate(a.people, weeks, a.shift_types, a.seed, a.staff, limit)
        kind = f"-{a.staff}{limit or ''}" if a.staff else ""
        path = a.out / f"roster-{a.people}p-{weeks}w-{a.shift_types}t{kind}-s{a.seed}.txt"
        write(inst, path)
        hours = sum(n * inst.shifts[s].minutes for (_, s), n in inst.cover.items()) / 60
        print(f"{path}: {hours / a.people / weeks:.1f} hours a week for each person, {len(inst.prefs)} preferences")


if __name__ == "__main__":
    main()
