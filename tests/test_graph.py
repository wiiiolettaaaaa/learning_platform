import json
import tempfile
import unittest
from pathlib import Path

from app.courses import load_courses
from app.graph import KnowledgeGraph


def graph(**topics):
    return KnowledgeGraph({t: {"title": t.upper(), "prerequisites": pre} for t, pre in topics.items()})


class GraphValidationTests(unittest.TestCase):
    def test_valid_dag_passes(self):
        graph(a=[], b=["a"], c=["a"], d=["b", "c"]).validate()

    def test_cycle_is_reported_with_path(self):
        with self.assertRaises(ValueError) as c:
            graph(a=["c"], b=["a"], c=["b"]).validate()
        self.assertIn("Цикл", str(c.exception))
        self.assertIn("→", str(c.exception))

    def test_self_prerequisite(self):
        with self.assertRaises(ValueError):
            graph(a=["a"]).validate()

    def test_unknown_prerequisite(self):
        with self.assertRaises(ValueError) as c:
            graph(a=["ghost"]).validate()
        self.assertIn("ghost", str(c.exception))

    def test_missing_title(self):
        with self.assertRaises(ValueError):
            KnowledgeGraph({"a": {"prerequisites": []}}).validate()


class CourseLoadingTests(unittest.TestCase):
    def make(self, base, name, topics, questions):
        d = Path(base) / name
        d.mkdir()
        (d / "course.json").write_text(json.dumps({"title": name, "topics": topics}), encoding="utf-8")
        (d / "questions.json").write_text(json.dumps(questions), encoding="utf-8")

    def q(self):
        return [{"id": "q1", "text": "?", "options": ["a", "b"], "answer": 0}]

    def test_cyclic_course_is_rejected_with_its_name(self):
        with tempfile.TemporaryDirectory() as d:
            self.make(d, "bad", {"a": {"title": "A", "prerequisites": ["b"]}, "b": {"title": "B", "prerequisites": ["a"]}},
                      {"a": self.q(), "b": self.q()})
            with self.assertRaises(ValueError) as c:
                load_courses(Path(d))
            self.assertIn("bad", str(c.exception))

    def test_topic_without_questions_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            self.make(d, "c1", {"a": {"title": "A", "prerequisites": []}}, {})
            with self.assertRaises(ValueError):
                load_courses(Path(d))

    def test_duplicate_topic_ids_between_courses_are_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            for name in ("c1", "c2"):
                self.make(d, name, {"a": {"title": "A", "prerequisites": []}}, {"a": self.q()})
            with self.assertRaises(ValueError):
                load_courses(Path(d))

    def test_shipped_courses_are_valid(self):
        courses = load_courses(Path(__file__).parent.parent / "data" / "courses")
        self.assertGreaterEqual(len(courses), 2)


if __name__ == "__main__":
    unittest.main()
