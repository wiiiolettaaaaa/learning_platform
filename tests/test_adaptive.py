import json
import random
import tempfile
import unittest
from pathlib import Path

from app import service
from app.courses import load_courses
from app.db import Database

COURSES = load_courses(Path("data/courses"))


class DataTest(unittest.TestCase):
    def test_every_question_has_difficulty_and_explanation(self):
        for course in COURSES.values():
            for topic, qs in course.questions.items():
                for q in qs:
                    self.assertIn(q["difficulty"], (1, 2, 3), q["id"])
                    self.assertTrue(q["explanation"].strip(), q["id"])
                    self.assertTrue(0 <= q["answer"] < len(q["options"]), q["id"])

    def test_every_topic_has_all_difficulty_levels(self):
        for course in COURSES.values():
            for topic, qs in course.questions.items():
                self.assertGreaterEqual(len({q["difficulty"] for q in qs}), 2, topic)

    def test_at_least_ten_questions_per_topic_with_all_levels(self):
        for course in COURSES.values():
            for topic, qs in course.questions.items():
                self.assertGreaterEqual(len(qs), 10, topic)
                self.assertEqual({q["difficulty"] for q in qs}, {1, 2, 3}, topic)

    def test_correct_answers_are_spread_across_positions(self):
        from collections import Counter
        for course in COURSES.values():
            pos = Counter(q["answer"] for qs in course.questions.values() for q in qs)
            self.assertLess(max(pos.values()) / sum(pos.values()), 0.4, dict(pos))

    def test_options_within_question_are_distinct(self):
        for course in COURSES.values():
            for qs in course.questions.values():
                for q in qs:
                    self.assertEqual(len(q["options"]), len(set(q["options"])), q["id"])

    def test_question_ids_unique(self):
        ids = [q["id"] for c in COURSES.values() for qs in c.questions.values() for q in qs]
        self.assertEqual(len(ids), len(set(ids)))


class AdaptiveTest(unittest.TestCase):
    def test_target_difficulty_grows_with_mastery(self):
        self.assertEqual([service.target_difficulty(p) for p in (0.1, 0.5, 0.9)], [1, 2, 3])

    def test_picks_matching_difficulty(self):
        rng = random.Random(1)
        for _ in range(30):
            self.assertEqual(service.pick_question(COURSES, "variables", rng=rng, mastery=0.1)["difficulty"], 1)
            self.assertEqual(service.pick_question(COURSES, "variables", rng=rng, mastery=0.9)["difficulty"], 3)

    def test_avoids_recent_questions(self):
        rng = random.Random(2)
        recent = ["v1", "v2", "v3"]
        for _ in range(40):
            q = service.pick_question(COURSES, "variables", rng=rng, mastery=0.1, recent=recent)
            self.assertNotIn(q["id"], recent)

    def test_falls_back_when_everything_was_recent(self):
        ids = [q["id"] for q in COURSES["python"].questions["variables"]]
        q = service.pick_question(COURSES, "variables", exclude="v1", mastery=0.5, recent=ids)
        self.assertNotEqual(q["id"], "v1")

    def test_without_mastery_stays_random_and_hides_answer(self):
        q = service.pick_question(COURSES, "variables")
        self.assertNotIn("answer", q)
        self.assertNotIn("explanation", q)


class ExplanationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.tmp.name) / "t.db")
        self.db.init()
        service.register(self.db, "stud", "password1")

    def tearDown(self):
        self.tmp.cleanup()

    def test_check_answer_returns_explanation(self):
        q = next(x for x in COURSES["python"].questions["variables"] if x["id"] == "v1")
        wrong = next(i for i in range(len(q["options"])) if i != q["answer"])
        r = service.check_answer(self.db, COURSES, "stud", "variables", "v1", wrong)
        self.assertFalse(r["correct"])
        self.assertIn("float", r["explanation"])

    def test_adaptive_pick_remembers_history(self):
        for qid in ("v1", "v2", "v3"):
            service.check_answer(self.db, COURSES, "stud", "variables", qid, 0)
        self.assertEqual(self.db.recent_questions("stud", "variables", 3), ["v3", "v2", "v1"])
        rng = random.Random(3)
        for _ in range(20):
            q = service.pick_adaptive_question(self.db, COURSES, "stud", "variables", rng=rng)
            self.assertNotIn(q["id"], ("v1", "v2", "v3"))


if __name__ == "__main__":
    unittest.main()
