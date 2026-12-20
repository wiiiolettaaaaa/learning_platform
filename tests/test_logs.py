import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.courses import load_courses
from app.db import Database
from app.knowledge import update_mastery
from app.risk_model import BASE_MODEL, REAL_MODEL, load_model
from ml.logs import build_dataset
from scripts.simulate_history import simulate_history

BASE = Path(__file__).parent.parent
D0 = datetime(2026, 9, 1, tzinfo=timezone.utc)


def attempt(user, day, correct=True, topic="variables", hour=10):
    return {"username": user, "topic_id": topic, "correct": correct,
            "created_at": D0 + timedelta(days=day, hours=hour)}


class BuildDatasetTests(unittest.TestCase):
    def test_features_and_labels_follow_the_timeline(self):
        # студент займався 10 днів поспіль (дні 0..9) і зник
        events = [attempt("ann", d) for d in range(10)]
        X, y, _ = build_dataset(events, now=D0 + timedelta(days=60), step_days=1)
        self.assertEqual(len(X), 40)                       # t = день 7 … день 46
        # перше спостереження (t = день 7): 7 відповідей за тиждень, серії помилок немає
        self.assertEqual(X[0][:3], [0, 0, 7])
        mastery = 0.2
        for _ in range(7):
            mastery = update_mastery(mastery, True)
        self.assertAlmostEqual(X[0][3], mastery)
        # доки в майбутньому є відповіді (дні 7-9), мітка 0; після останньої відповіді – 1
        self.assertEqual(y[:3], [0, 0, 0])
        self.assertTrue(all(v == 1 for v in y[3:]))
        # дні без активності зростають, спроб за тиждень стає дедалі менше
        self.assertGreater(X[10][0], X[3][0])
        self.assertEqual(X[-1][2], 0)

    def test_fail_streak_is_reconstructed(self):
        events = [attempt("bob", d) for d in range(5)] + [attempt("bob", 5, False), attempt("bob", 6, False)]
        X, _, _ = build_dataset(events, now=D0 + timedelta(days=60), step_days=1)
        self.assertEqual(X[0][1], 2)

    def test_future_is_not_labelled(self):
        events = [attempt("ann", d) for d in range(10)]
        # до кінця горизонту (14 діб) від першого моменту спостереження ще не минуло
        X, y, _ = build_dataset(events, now=D0 + timedelta(days=15))
        self.assertEqual((X, y), ([], []))

    def test_students_are_grouped(self):
        events = [attempt(u, d) for u in ("a", "b") for d in range(10)]
        _, _, groups = build_dataset(events, now=D0 + timedelta(days=60))
        self.assertEqual(set(groups), {0, 1})


class DatabaseExportTests(unittest.TestCase):
    def test_bulk_record_and_export(self):
        with tempfile.TemporaryDirectory() as d:
            db = Database(Path(d) / "t.db")
            db.init()
            db.create_user("ann", "x", "student", D0)
            db.create_user("teacher", "x", "teacher", D0)
            db.record_answers("ann", [("variables", "v1", True, 0.6, D0), ("variables", "v2", False, 0.28, D0 + timedelta(minutes=1))])
            rows = db.all_attempts()
            self.assertEqual([(r["username"], r["correct"]) for r in rows], [("ann", True), ("ann", False)])
            state = db.user_state("ann")
            self.assertEqual(state["fails"], 1)
            self.assertEqual(state["results"]["variables"], {"correct": 1, "total": 2})


class SimulatedHistoryTests(unittest.TestCase):
    def test_history_gives_trainable_dataset(self):
        courses = load_courses(BASE / "data" / "courses")
        with tempfile.TemporaryDirectory() as d:
            db = Database(Path(d) / "h.db")
            db.init()
            now = datetime(2026, 11, 1, tzinfo=timezone.utc)
            n = simulate_history(db, courses, n_students=25, now=now, seed=3)
            self.assertGreater(n, 500)
            X, y, groups = build_dataset(db.all_attempts(), now=now)
            self.assertGreater(len(X), 200)
            self.assertEqual(set(y), {0, 1})
            self.assertTrue(all(len(r) == 4 for r in X))
            self.assertGreaterEqual(len(set(groups)), 20)


class ModelSelectionTests(unittest.TestCase):
    def write(self, d, name, tag):
        (Path(d) / name).write_text('{"tag": "%s"}' % tag, encoding="utf-8")

    def test_real_model_has_priority(self):
        with tempfile.TemporaryDirectory() as d:
            self.write(d, BASE_MODEL, "synthetic")
            self.assertEqual(load_model(d)["tag"], "synthetic")
            self.write(d, REAL_MODEL, "real")
            self.assertEqual(load_model(d)["tag"], "real")

    def test_no_model_files(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(load_model(d))


if __name__ == "__main__":
    unittest.main()
