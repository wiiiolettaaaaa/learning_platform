import unittest

from ml.compare_strategies import STRATEGIES, compare, run_student
from app.courses import load_courses
from pathlib import Path


class CompareStrategiesTest(unittest.TestCase):
    def test_deterministic(self):
        a = compare(students=10, days=30)
        b = compare(students=10, days=30)
        self.assertEqual(a, b)

    def test_result_shape_and_bounds(self):
        r = compare(students=10, days=30)
        self.assertEqual(set(r["strategies"]), set(STRATEGIES))
        for v in r["strategies"].values():
            self.assertEqual(len(v["curve"]), 30)
            self.assertTrue(all(0.0 <= x <= 1.0 for x in v["curve"]))
            self.assertTrue(0.0 <= v["mean_known_fraction"] <= 1.0)

    def test_proposed_beats_linear_without_review(self):
        r = compare(students=60, days=60)["strategies"]
        self.assertGreater(r["ours"]["mean_known_fraction"], r["linear"]["mean_known_fraction"])

    def test_curve_has_one_point_per_day(self):
        course = next(iter(load_courses(Path("data/courses")).values()))
        curve, _ = run_student(course, "ours", 60, 1)
        self.assertEqual(len(curve), 60)


if __name__ == "__main__":
    unittest.main()
