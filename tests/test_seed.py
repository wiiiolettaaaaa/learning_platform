import random
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from app import service
from app.db import Database
from app.courses import load_courses
from scripts.seed_demo import PROFILES, seed

BASE = Path(__file__).parent.parent
COURSES = load_courses(BASE / "data" / "courses")
NOW = datetime(2026, 11, 18, 12, 0, tzinfo=timezone.utc)


class SeedTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.tmp.name) / "seed.db")
        self.db.init()

    def tearDown(self):
        self.tmp.cleanup()

    def run_seed(self, **kw):
        return seed(self.db, COURSES, now=NOW, rng=random.Random(1), **kw)

    def rows(self):
        return {r["user_id"]: r for r in service.teacher_students(self.db, now=NOW)}

    def test_creates_all_demo_students(self):
        self.assertEqual(set(self.run_seed()), set(PROFILES))
        self.assertEqual(set(self.rows()), set(PROFILES))

    def test_extra_course_practice_is_seeded(self):
        self.run_seed()
        sql_topics = set(COURSES["sql"].graph.topics)
        for name in ("anna", "olena"):
            self.assertTrue(sql_topics & set(self.db.user_state(name)["mastery"]), name)
        self.assertFalse(sql_topics & set(self.db.user_state("bohdan")["mastery"]))

    def test_profiles_look_different(self):
        self.run_seed()
        rows = self.rows()
        self.assertLess(rows["anna"]["dropout_risk"], 0.3)
        self.assertGreater(rows["kateryna"]["dropout_risk"], 0.6)
        self.assertGreater(rows["kateryna"]["days_inactive"], 8)
        self.assertGreater(rows["bohdan"]["dropout_risk"], rows["anna"]["dropout_risk"])
        self.assertEqual(rows["dmytro"]["attempts_last_week"], 3)
        self.assertGreater(rows["anna"]["avg_mastery"], rows["bohdan"]["avg_mastery"])

    def test_bohdan_ends_with_fail_streak(self):
        self.run_seed()
        self.assertGreaterEqual(self.db.user_state("bohdan")["fails"], 4)

    def test_second_run_skips_existing(self):
        self.run_seed()
        self.assertEqual(self.run_seed(), [])

    def test_reset_recreates_without_duplicates(self):
        self.run_seed()
        before = len(self.db.user_state("dmytro")["attempts"])
        self.assertEqual(set(self.run_seed(reset=True)), set(PROFILES))
        self.assertEqual(len(self.db.user_state("dmytro")["attempts"]), before)

    def test_teacher_is_not_touched(self):
        service.ensure_teacher(self.db, "pass123", now=NOW)
        self.run_seed(reset=True)
        self.assertEqual(service.login(self.db, "teacher", "pass123")["role"], "teacher")


if __name__ == "__main__":
    unittest.main()
