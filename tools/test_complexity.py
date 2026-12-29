import unittest

from complexity import LIMIT, lowered, too_complex


class ComplexityTest(unittest.TestCase):
    def test_a_new_function_has_the_limit(self):
        self.assertEqual(too_complex({"a": LIMIT}, {}), [])
        self.assertEqual(len(too_complex({"a": LIMIT + 1}, {})), 1)

    def test_an_older_function_cannot_become_more_complex(self):
        self.assertEqual(too_complex({"a": 20}, {"a": 20}), [])
        self.assertEqual(len(too_complex({"a": 21}, {"a": 20})), 1)

    def test_permitted_values_only_decrease(self):
        now = {"lower": 15, "higher": 25, "simple": LIMIT, "new": 30}
        allowed = {"lower": 20, "higher": 20, "simple": 20, "deleted": 20}
        self.assertEqual(lowered(now, allowed), {"lower": 15, "higher": 20})


if __name__ == "__main__":
    unittest.main()
