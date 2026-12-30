"""Tests for roster.py. Run: python -m unittest discover bench"""

import importlib.util
import json
import subprocess
import sys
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

    def test_long_rosters_for_doctors_need_fewer_weekends_than_permitted(self):
        for weeks in (6, 26):
            for seed in range(1, 11):
                inst = roster.generate(50, weeks, 8, seed, "resident-doctor", 3)
                on = [sum(inst.cover[d, s] for s in range(8)) for d in range(inst.days)]
                needed = sum(max(on[d], on[d + 1]) for d in range(5, inst.days, 7))
                self.assertLess(needed, 0.95 * inst.people * inst.most_weekends())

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

    def test_records_have_exact_fields_and_valid_references(self):
        base = "roster 1 7\nrules consultant\nshift day 480 960\n"
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "r"
            for line in ("agree 0 false", "agree 1", "shift  480 960", "shift b 480 960 extra", "shift b 1440 1441",
                         "shift b 480 480", "shift b 0 1000000000", "cover 0 1 1", "cover 7 0 1",
                         "cover 0 0 -1", "cover 0 0 1 extra", "cover 0 0 1\nshift b 0 60",
                         "pref 1 0 off", "pref 0 7 off", "pref 0 0 off 0", "pref 0 0 unknown",
                         "pref 0 0 want", "pref 0 0 avoid -1", "pref 0 0 want 1", "pref 0 0 want 0 extra"):
                with self.subTest(line=line), self.assertRaises(ValueError):
                    path.write_text(base + line + "\n")
                    roster.read(path)

    def test_cover_and_preference_keys_are_numeric_and_unique(self):
        base = "roster 1 7\nshift day 480 960\n"
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "r"
            for records in ("cover 0 0 1\ncover 0 0 0", "cover 0 0 0\ncover 00 0 1",
                            "cover 0 0 0\ncover 0 0 0", "pref 0 0 off\npref 00 0 want 0"):
                with self.subTest(records=records), self.assertRaises(ValueError):
                    path.write_text(base + records + "\n")
                    roster.read(path)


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


# Shift types for the doctors' rules, by letter. N and K are nights, T ends at 01:00, M has exactly 10
# hours, S has 9.5 hours, X has exactly 13 hours and Y has one minute more.
DOCTOR_SHIFTS = {"E": (420, 900), "L": (840, 1320), "T": (1020, 1500), "D": (420, 1170), "N": (1170, 1890),
                 "K": (1320, 1860), "M": (540, 1140), "S": (480, 1050), "A": (300, 780), "B": (299, 780),
                 "X": (480, 1260), "Y": (480, 1261)}
# A row for one doctor, the number of weeks, "1 weekend in N", and the text of the error, if there is one.
DOCTOR_ROWS = [
    ("X", 1, 3, None), ("Y", 1, 3, "a shift of 781 minutes"),
    ("DDD-D", 2, 3, None), ("DDDD-N", 2, 3, None), ("DDDD-E", 2, 3, "after four long shifts"),
    ("DDDDD", 2, 3, "after four long shifts"), ("MMMMM", 2, 3, None),
    ("KKKK", 2, 3, None), ("KKKKK", 2, 3, "5 consecutive night shifts"),
    ("K--A", 2, 3, None), ("K--B", 2, 3, "2759 minutes of rest after a night shift"),
    ("K-K", 2, 3, "after a night shift"), ("T-E", 2, 3, None),
    ("DDD-DDS", 2, 3, None), ("DDD-DDM", 2, 3, "4350 minutes of work in the 168 hours"),
    ("EEEEEEE--E", 2, 3, None), ("EEEEEEE-E", 2, 3, "after seven days"),
    ("EEEEEEEE", 2, 3, "work on 8 consecutive days"), ("EEKKKK--E", 2, 3, None),
    ("EEKKKK--A", 2, 3, "after seven days"), ("EEEKKKK", 2, 3, "work on 8 consecutive days"),
    ("-------EEEKKKK", 2, 2, "work on 8 consecutive days"),
    ("-----E-------E", 4, 3, "work on 2 of 4 weekends"), ("-----E-------E", 4, 2, None),
    ("-----E-------E", 6, 3, None), ("-----E-----T", 3, 3, "work on 2 of 3 weekends"),
    ("-----E-----L", 3, 3, None), ("-----EE", 1, 3, None),
    (("MMMMM--" * 17) + ("MMMM---" * 9), 26, 3, None),
]


def doctor(text, weeks, weekends):
    """A roster of one doctor whose cover is exactly the row `text`, and its plan."""
    shifts = [roster.Shift(name, a, b) for name, (a, b) in DOCTOR_SHIFTS.items()]
    row = [None if c == "-" else list(DOCTOR_SHIFTS).index(c) for c in text.ljust(7 * weeks, "-")]
    cover = {(d, s): 1 for d, s in enumerate(row) if s is not None}
    return roster.Instance(1, 7 * weeks, shifts, cover, staff="resident-doctor", weekends=weekends), [row]


class Doctors(unittest.TestCase):
    def test_each_rule_at_its_limit(self):
        for text, weeks, weekends, message in DOCTOR_ROWS:
            with self.subTest(text=text, weekends=weekends):
                found = roster.check(*doctor(text, weeks, weekends))
                if message is None:
                    self.assertEqual(found, [])
                else:
                    self.assertIn(message, " ".join(found))

    def test_file_round_trip(self):
        inst = roster.generate(10, 3, 8, 1, "resident-doctor", 3)
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "r"
            roster.write(inst, path)
            self.assertEqual(roster.read(path), inst)
            for rules in ("rules nurse 2", "rules resident-doctor", "rules resident-doctor 4",
                          "rules resident-doctor 2\nrules resident-doctor 2"):
                path.write_text(f"roster 1 7\n{rules}\n")
                with self.assertRaises(ValueError):
                    roster.read(path)


def one_person(staff, text, agreed=()):
    shifts = [roster.Shift(name, a, b) for name, (a, b) in DOCTOR_SHIFTS.items()]
    row = [None if c == "-" else list(DOCTOR_SHIFTS).index(c) for c in text]
    cover = {(d, s): 1 for d, s in enumerate(row) if s is not None}
    return roster.Instance(1, len(row), shifts, cover, staff=staff, agreed=set(agreed)), [row]


# E ends at 15:00 and starts at 07:00, and L is from 14:00 to 22:00. Two rests in one break need 70 hours.
NURSE_ROWS = [("EEEEE--EEEEE--", True), ("ELLLL-LLLLLLLL", False), ("EEEEEE--EEEEEE", False), ("EEEEE--LLLLLLL", True),
              ("EEEEL--LLLLLLL", False), ("EEE-EEEE-EEEEE", True), ("EEEEE---EEEEEE", True)]


class NursesAndConsultants(unittest.TestCase):
    def test_nurse_rest(self):
        for text, good in NURSE_ROWS:
            with self.subTest(text=text):
                self.assertEqual(not roster.check(*one_person("nurse", text)), good)
        self.assertEqual(roster.check(*one_person(None, "EEEEEE--EEEEEE")), [])  # 64 hours

    def test_consultant_agreement(self):
        # M is from 09:00 to 19:00, D until 19:30, and A from 05:00. The last two rows have a weekend.
        for text, good in (("MMMM---", True), ("D------", False), ("A------", False), ("-----M-", False), ("------M", False)):
            with self.subTest(text=text):
                self.assertEqual(not roster.check(*one_person("consultant", text)), good)
                self.assertEqual(roster.check(*one_person("consultant", text, [0])), [])

    def test_file_round_trip(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "r"
            for staff in ("consultant", "nurse"):
                inst = roster.generate(10, 2, 8, 1, staff)
                self.assertEqual(len(inst.agreed), 8 if staff == "consultant" else 0)
                roster.write(inst, path)
                self.assertEqual(roster.read(path), inst)
            for lines in ("agree 0", "rules nurse\nagree 0", "rules consultant\nagree 1", "rules nurse 2"):
                path.write_text(f"roster 1 7\n{lines}\n")
                with self.assertRaises(ValueError):
                    roster.read(path)


class Preferences(unittest.TestCase):
    def test_broken(self):
        for kind, worked, broken in (("off", None, 0), ("off", 1, 1), ("want", 1, 0), ("want", 2, 1),
                                     ("want", None, 1), ("avoid", 1, 1), ("avoid", None, 0)):
            pref = roster.Pref(0, 0, kind, None if kind == "off" else 1)
            self.assertEqual(pref.broken(worked), broken, (kind, worked))


@unittest.skipUnless(importlib.util.find_spec("ortools"), "needs ortools")
class CpSat(unittest.TestCase):
    @unittest.skipUnless(Path("build/roster").is_file(), "needs the roster binary")
    def test_zero_optimum_skips_negative_limits_without_timing_them(self):
        with tempfile.TemporaryDirectory() as d:
            path, out = Path(d) / "r", Path(d) / "results.json"
            path.write_text("roster 1 7\n")
            run = subprocess.run([sys.executable, "-B", Path(__file__).with_name("roster_compare.py"),
                                  path, "--repeat", "1", "--json", out], capture_output=True, text=True, check=True)
            self.assertIn("highest- skipped", run.stdout)
            self.assertIn("total- skipped", run.stdout)
            rows = json.loads(out.read_text())
            self.assertEqual([row["question"] for row in rows], ["rules", "highest", "total"])
            self.assertTrue(all(row["ours"] == row["cpsat"] == "yes" for row in rows))

    def status(self, start, end, working_days):
        import roster_cpsat

        inst = roster.Instance(1, 7, [roster.Shift("a", start, end)], {(d, 0): 1 for d in range(working_days)},
                               [roster.Pref(0, 0, "off")])
        return roster_cpsat.run(inst, 10, 1, 1)["status"]

    def test_doctors_model_agrees_with_the_checker(self):
        import roster_cpsat
        from ortools.sat.python import cp_model

        for text, weeks, weekends, message in DOCTOR_ROWS:
            with self.subTest(text=text, weekends=weekends):
                inst, _ = doctor(text, weeks, weekends)
                inst.prefs = [roster.Pref(0, 0, "off")]
                status = cp_model.CpSolver().solve(roster_cpsat.build(inst, (None, None))[0])
                self.assertEqual(status, cp_model.INFEASIBLE if message else cp_model.OPTIMAL)

    def test_nurse_and_consultant_models(self):
        import roster_cpsat

        def possible(inst):
            inst.prefs = [roster.Pref(0, 0, "off")]
            return roster_cpsat.run(inst, 10, 1, 1)["status"] == "OPTIMAL"

        for text, good in NURSE_ROWS:
            # The model does not count a break of two rest days twice, even if it has 70 hours.
            with self.subTest(text=text):
                self.assertEqual(possible(one_person("nurse", text)[0]), good and text != "EEEEE--LLLLLLL")
        self.assertFalse(possible(one_person("consultant", "D------")[0]))
        self.assertTrue(possible(one_person("consultant", "D------", [0])[0]))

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
