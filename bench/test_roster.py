"""Tests for roster.py. Run: python -m unittest discover bench"""

import importlib.util
import tempfile
import unittest
from pathlib import Path

import roster

EARLY, DAY, LATE, LONG_DAY, NIGHT, LONG_NIGHT, SHORT = range(7)


def errors(weeks, *rows):
    """The broken rules when the cover levels are exactly what `rows` give."""
    shifts = [roster.Shift(n, a, b) for n, a, b, _, _ in roster.CATALOGUE]
    inst = roster.Instance(len(rows), 7 * weeks, shifts)
    rows = [list(row) + [None] * (inst.days - len(row)) for row in rows]
    for row in rows:
        for d, s in enumerate(row):
            if s is not None:
                inst.cover[d, s] = inst.cover.get((d, s), 0) + 1
    return roster.check(inst, rows)


class Generator(unittest.TestCase):
    def test_same_seed_gives_same_roster(self):
        self.assertEqual(roster.generate(50, 4, 8, 1), roster.generate(50, 4, 8, 1))
        self.assertNotEqual(roster.generate(50, 4, 8, 1), roster.generate(50, 4, 8, 2))

    def test_everybody_has_the_same_number_of_preferences(self):
        for shift_types in range(5, 11):
            inst = roster.generate(50, 4, shift_types, 1)
            counts = [sum(p.person == person for p in inst.prefs) for person in range(50)]
            self.assertEqual(set(counts), {20})
            self.assertEqual(len({(p.person, p.day) for p in inst.prefs}), 1000)

    def test_file_round_trip(self):
        inst = roster.generate(10, 2, 6, 3)
        with tempfile.TemporaryDirectory() as d:
            roster.write(inst, Path(d) / "r")
            self.assertEqual(roster.read(Path(d) / "r"), inst)

    def test_one_preference_for_each_person_and_day(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "r"
            path.write_text("roster 1 7\nshift a 420 900\npref 0 0 off\npref 0 1 off\n")
            self.assertEqual(len(roster.read(path).prefs), 2)
            path.write_text("roster 1 7\nshift a 420 900\npref 0 0 off\npref 0 0 want 0\n")
            with self.assertRaises(ValueError):
                roster.read(path)

    def test_one_header_before_all_other_lines(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "r"
            for text in ("", "shift a 420 900\nroster 1 7\n", "roster 1 7\nshift a 420 900\nroster 2 7\n"):
                path.write_text(text)
                with self.assertRaises(ValueError):
                    roster.read(path)
            path.write_text("\nroster 1 7\n")
            self.assertEqual(roster.read(path), roster.Instance(1, 7))


class Checker(unittest.TestCase):
    def test_cover(self):
        inst = roster.generate(1, 1, 5, 1)
        self.assertTrue(any("need" in e for e in roster.check(inst, [[None] * 7])))

    def test_daily_rest(self):
        self.assertEqual(errors(1, [LATE, DAY]), [])  # 22:00 to 09:00 is exactly 11 hours
        self.assertIn("540 minutes of rest", errors(1, [LATE, EARLY])[0])

    def test_weekly_rest(self):
        self.assertEqual(errors(1, [EARLY] * 6), [])
        self.assertIn("0 weekly rests", " ".join(errors(1, [EARLY] * 7)))
        # A free day between a late and an early shift gives 33 hours, not 24 + 11.
        self.assertIn("0 weekly rests", errors(1, [EARLY, EARLY, LATE, None, EARLY, EARLY, EARLY])[0])

    def test_fortnight_rest(self):
        self.assertEqual(errors(2, [EARLY] * 12), [])
        self.assertIn("1 weekly rests", " ".join(errors(2, [EARLY] * 13)))

    def test_a_rest_counts_in_one_fortnight_only(self):
        # Days 13 and 14 are free, in different fortnights. Two rests need 24 + 24 + 11 = 59 hours.
        def row(last, first):
            return [None] + [SHORT] * 11 + [last, None, None, first] + [SHORT] * 11 + [None]
        self.assertEqual(errors(4, row(LATE, DAY)), [])  # exactly 59 hours
        self.assertIn("1 weekly rests in days 14 to 27", " ".join(errors(4, row(LATE, EARLY))))  # 57 hours
        # The first fortnight does not take the rest when it has enough without it.
        spare = [None, SHORT, None] + [SHORT] * 9 + [LATE, None, None, EARLY] + [SHORT] * 11 + [None]
        self.assertEqual(errors(4, spare), [])

    def test_average_hours(self):
        self.assertEqual(errors(1, [LONG_NIGHT] * 4), [])  # exactly 48 hours
        message = " ".join(errors(1, [LONG_NIGHT] * 5))
        self.assertIn("minutes of work", message)
        self.assertIn("night work", message)
        self.assertNotIn("night work", " ".join(errors(1, [LONG_DAY] * 4)))

    def test_average_hours_uses_every_17_weeks(self):
        # 50 hours a week for weeks 5 to 21: a period of 17 weeks that starts after day 0.
        week = [LONG_DAY] * 4 + [None] * 3
        self.assertEqual(errors(26, week * 4), [])
        message = " ".join(errors(26, [None] * 28 + week * 17))
        self.assertIn("in the 119 days from day 28", message)


class Preferences(unittest.TestCase):
    def test_broken(self):
        for kind, worked, broken in (("off", None, 0), ("off", 1, 1), ("want", 1, 0), ("want", 2, 1),
                                     ("want", None, 1), ("avoid", 1, 1), ("avoid", None, 0)):
            pref = roster.Pref(0, 0, kind, None if kind == "off" else 1)
            self.assertEqual(pref.broken(worked), broken, (kind, worked))


@unittest.skipUnless(importlib.util.find_spec("ortools"), "needs ortools")
class CpSat(unittest.TestCase):
    def status(self, start, end, working_days):
        import roster_cpsat

        inst = roster.Instance(1, 7, [roster.Shift("a", start, end)], {(d, 0): 1 for d in range(working_days)},
                               [roster.Pref(0, 0, "off")])
        return roster_cpsat.run(inst, 10, 1, 1)["status"]

    def test_hours_are_exact(self):
        self.assertEqual(self.status(420, 900, 6), "OPTIMAL")  # 48 hours
        self.assertEqual(self.status(420, 901, 6), "INFEASIBLE")

    def test_weekly_rest_is_inside_the_week(self):
        self.assertEqual(self.status(1200, 1440, 6), "OPTIMAL")
        self.assertEqual(self.status(1200, 1680, 6), "INFEASIBLE")

    def test_a_long_shift_affects_each_day_that_it_reaches(self):
        import roster_cpsat

        # Four short shifts, then one that ends on the last day, or at the midnight before it.
        cover = {(d, 0): 1 for d in range(4)} | {(4, 1): 1}
        for people, end, status in ((1, 2880, "OPTIMAL"), (1, 3000, "INFEASIBLE"), (2, 3000, "OPTIMAL")):
            shifts = [roster.Shift("short", 900, 960), roster.Shift("long", 900, end)]
            inst = roster.Instance(people, 7, shifts, cover)
            self.assertEqual(roster_cpsat.run(inst, 10, 1, 1)["status"], status, (people, end))


if __name__ == "__main__":
    unittest.main()
