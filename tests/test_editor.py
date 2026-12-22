"""Тести прогнозу повторення, аналізу питань і редактора курсів."""
import json
import shutil
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app import editor, service
from app.courses import load_courses
from app.db import Database

BASE = Path(__file__).resolve().parent.parent / "data" / "courses"
NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


def good(**kw):
    q = {"text": "Скільки буде 2+2?", "options": ["3", "4", "5"], "answer": 1, "difficulty": 1, "explanation": "Сума."}
    q.update(kw)
    return q


class EditorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name) / "courses"
        shutil.copytree(BASE, self.dir)
        self.courses = load_courses(self.dir)

    def tearDown(self):
        self.tmp.cleanup()

    def test_add_question_persists_and_loads(self):
        q = editor.add_question(self.courses, self.dir, "loops", good())
        self.assertEqual(len(self.courses["python"].questions["loops"]), 11)
        saved = json.loads((self.dir / "python" / "questions.json").read_text(encoding="utf-8"))
        self.assertIn(q["id"], [x["id"] for x in saved["loops"]])
        self.assertEqual(len(load_courses(self.dir)["python"].questions["loops"]), 11)

    def test_invalid_question_rejected_and_nothing_written(self):
        before = (self.dir / "python" / "questions.json").read_text(encoding="utf-8")
        bad = [good(options=["a", "a"]), good(answer=5), good(difficulty=7), good(text=" "),
               good(options=["a"]), good(answer=True)]
        for raw in bad:
            with self.assertRaises(service.ServiceError) as cm:
                editor.add_question(self.courses, self.dir, "loops", raw)
            self.assertEqual(cm.exception.status, 400)
        self.assertEqual(before, (self.dir / "python" / "questions.json").read_text(encoding="utf-8"))

    def test_unknown_topic(self):
        with self.assertRaises(service.ServiceError) as cm:
            editor.add_question(self.courses, self.dir, "nope", good())
        self.assertEqual(cm.exception.status, 404)

    def test_delete_question_and_guard_last(self):
        qid = self.courses["python"].questions["loops"][0]["id"]
        editor.delete_question(self.courses, self.dir, "loops", qid)
        self.assertNotIn(qid, [q["id"] for q in self.courses["python"].questions["loops"]])
        with self.assertRaises(service.ServiceError):
            editor.delete_question(self.courses, self.dir, "loops", qid)
        for q in list(self.courses["python"].questions["loops"])[:-1]:
            editor.delete_question(self.courses, self.dir, "loops", q["id"])
        last = self.courses["python"].questions["loops"][0]["id"]
        with self.assertRaises(service.ServiceError) as cm:
            editor.delete_question(self.courses, self.dir, "loops", last)
        self.assertEqual(cm.exception.status, 400)

    def test_add_topic_with_prerequisite(self):
        r = editor.add_topic(self.courses, self.dir, "python", "classes", "Класи", ["functions"], good())
        self.assertEqual(r["topic_id"], "classes")
        self.assertIn("classes", self.courses["python"].graph.topics)
        self.assertEqual(list(self.courses["python"].graph.prerequisites("classes")), ["functions"])
        self.assertIn("classes", load_courses(self.dir)["python"].graph.topics)

    def test_add_topic_validation(self):
        cases = [("Bad Id", "Назва", [], 400), ("loops", "Назва", [], 409),
                 ("newtopic", "Назва", ["ghost"], 400), ("newtopic", "x", [], 400)]
        for tid, title, pre, status in cases:
            with self.assertRaises(service.ServiceError) as cm:
                editor.add_topic(self.courses, self.dir, "python", tid, title, pre, good())
            self.assertEqual(cm.exception.status, status, tid)
        self.assertNotIn("newtopic", self.courses["python"].graph.topics)

    def test_topic_id_unique_across_courses(self):
        with self.assertRaises(service.ServiceError) as cm:
            editor.add_topic(self.courses, self.dir, "python", "sql_join", "Дубль", [], good())
        self.assertEqual(cm.exception.status, 409)


class ForecastTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Database(str(Path(self.tmp.name) / "t.db"))
        self.db.init()
        self.courses = load_courses(BASE)

    def tearDown(self):
        self.tmp.cleanup()

    def _user(self, name):
        self.db.create_user(name, "x", "student", NOW)

    def test_forecast_only_mastered_topics_sorted(self):
        self._user("f1")
        qs = self.courses["python"].questions
        for t, p, days in (("variables", 0.95, 1), ("loops", 0.92, 10), ("functions", 0.4, 1)):
            self.db.record_answer("f1", t, qs[t][0]["id"], True, p, NOW - timedelta(days=days))
        rows = service.review_forecast(self.db, self.courses, "f1", "python", now=NOW)
        ids = [r["topic_id"] for r in rows]
        self.assertNotIn("functions", ids)
        self.assertEqual(ids, ["loops", "variables"])
        self.assertEqual(rows[0]["status"], "overdue")
        self.assertEqual(rows[0]["due_in_days"], 0.0)
        self.assertGreater(rows[1]["due_in_days"], 0)

    def test_question_stats_accuracy_and_notes(self):
        qs = self.courses["python"].questions["loops"]
        easy, hard = qs[0], qs[1]
        for i in range(6):
            name = f"s{i}"
            self._user(name)
            self.db.record_answer(name, "loops", easy["id"], True, 0.5, NOW)
            self.db.record_answer(name, "loops", hard["id"], False, 0.3, NOW)
        rows = {r["question_id"]: r for r in service.question_stats(self.db, self.courses, "python")}
        self.assertEqual(rows[easy["id"]]["accuracy"], 1.0)
        self.assertEqual(rows[easy["id"]]["suggested_difficulty"], 1)
        self.assertEqual(rows[hard["id"]]["accuracy"], 0.0)
        self.assertEqual(rows[hard["id"]]["note"], "перевірте правильну відповідь")
        untouched = rows[qs[2]["id"]]
        self.assertEqual((untouched["attempts"], untouched["accuracy"], untouched["note"]), (0, None, "мало даних"))
        first = service.question_stats(self.db, self.courses, "python")[0]
        self.assertEqual(first["note"], "перевірте правильну відповідь" if first["question_id"] == hard["id"] else first["note"])


if __name__ == "__main__":
    unittest.main()
