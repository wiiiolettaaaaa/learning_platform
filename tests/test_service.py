import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app import service
from app.db import Database
from app.courses import load_courses

BASE = Path(__file__).parent.parent
COURSES = load_courses(BASE / "data" / "courses")
GRAPH = COURSES["python"].graph
QUESTIONS = COURSES["python"].questions
NOW = datetime(2026, 11, 18, 12, 0, tzinfo=timezone.utc)


def correct_choice(topic, qid):
    return next(q["answer"] for q in QUESTIONS[topic] if q["id"] == qid)


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.tmp.name) / "test.db")
        self.db.init()

    def tearDown(self):
        self.tmp.cleanup()

    def answer(self, user, topic, qid, ok, now=NOW):
        right = correct_choice(topic, qid)
        choice = right if ok else (right + 1) % 4
        return service.check_answer(self.db, COURSES, user, topic, qid, choice, now=now)

    # --- реєстрація й вхід ---
    def test_register_and_login(self):
        service.register(self.db, "  Ann  ", "secret1", now=NOW)
        self.assertEqual(service.login(self.db, "ann", "secret1"), {"username": "ann", "role": "student"})

    def test_register_validation(self):
        with self.assertRaises(service.ServiceError) as c:
            service.register(self.db, "ab", "secret1")
        self.assertEqual(c.exception.status, 400)
        with self.assertRaises(service.ServiceError) as c:
            service.register(self.db, "valid_name", "123")
        self.assertEqual(c.exception.status, 400)

    def test_duplicate_user(self):
        service.register(self.db, "ann", "secret1", now=NOW)
        with self.assertRaises(service.ServiceError) as c:
            service.register(self.db, "ANN", "other-pass", now=NOW)
        self.assertEqual(c.exception.status, 409)

    def test_wrong_password(self):
        service.register(self.db, "ann", "secret1", now=NOW)
        with self.assertRaises(service.ServiceError) as c:
            service.login(self.db, "ann", "nope")
        self.assertEqual(c.exception.status, 401)

    def test_teacher_seed_and_role(self):
        service.ensure_teacher(self.db, "pass123", now=NOW)
        service.ensure_teacher(self.db, "other", now=NOW)  # повторний виклик нічого не ламає
        self.assertEqual(service.login(self.db, "teacher", "pass123")["role"], "teacher")

    # --- навчання ---
    def test_correct_answer_raises_mastery_and_persists(self):
        service.register(self.db, "ann", "secret1", now=NOW)
        r1 = self.answer("ann", "variables", "v1", True)
        r2 = self.answer("ann", "variables", "v2", True)
        self.assertTrue(r1["correct"])
        self.assertGreater(r2["mastery"], r1["mastery"])
        prof = service.profile(self.db, COURSES, "ann", now=NOW)
        self.assertEqual(prof["mastery"]["variables"], r2["mastery"])
        # дані переживають «перезапуск»: новий об'єкт Database над тим самим файлом
        again = Database(self.db.path)
        self.assertEqual(again.user_state("ann")["results"]["variables"], {"correct": 2, "total": 2})

    def test_wrong_answers_build_fail_streak(self):
        service.register(self.db, "ann", "secret1", now=NOW)
        for _ in range(3):
            self.answer("ann", "variables", "v1", False)
        self.assertEqual(self.db.user_state("ann")["fails"], 3)
        self.answer("ann", "variables", "v1", True)
        self.assertEqual(self.db.user_state("ann")["fails"], 0)

    def test_unknown_topic_and_question(self):
        service.register(self.db, "ann", "secret1", now=NOW)
        with self.assertRaises(service.ServiceError):
            service.check_answer(self.db, COURSES, "ann", "nope", "v1", 0)
        with self.assertRaises(service.ServiceError):
            service.check_answer(self.db, COURSES, "ann", "variables", "zzz", 0)

    def test_pick_question_hides_answer_and_respects_exclude(self):
        q = service.pick_question(COURSES, "variables", exclude="v1")
        self.assertNotIn("answer", q)
        self.assertNotEqual(q["id"], "v1")

    def test_recommendation_starts_with_root_topic(self):
        service.register(self.db, "ann", "secret1", now=NOW)
        self.assertEqual(service.recommendation(self.db, COURSES, "ann", "python", now=NOW)["topic_id"], "variables")

    # --- кабінет викладача ---
    def test_teacher_views(self):
        service.ensure_teacher(self.db, "pass123", now=NOW)
        service.register(self.db, "active", "secret1", now=NOW)
        service.register(self.db, "idle", "secret1", now=NOW)
        for qid in ("v1", "v2", "v1", "v2", "v1"):
            self.answer("active", "variables", qid, True, now=NOW - timedelta(hours=1))
        self.answer("idle", "variables", "v1", False, now=NOW - timedelta(days=9))

        students = service.teacher_students(self.db, now=NOW)
        self.assertEqual([s["user_id"] for s in students], ["idle", "active"])  # ризикованіший першим
        self.assertNotIn("teacher", [s["user_id"] for s in students])

        topics = {t["topic_id"]: t for t in service.teacher_topics(self.db, COURSES, "python")}
        self.assertEqual(topics["variables"]["attempts"], 6)
        self.assertEqual(topics["variables"]["accuracy"], round(5 / 6, 3))
        self.assertIsNone(topics["recursion"]["accuracy"])


class TeacherDetailTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.tmp.name) / "d.db")
        self.db.init()
        service.ensure_teacher(self.db, "pass123", now=NOW)
        service.register(self.db, "ann", "secret1", now=NOW)
        for qid in ("v1", "v2"):
            service.check_answer(self.db, COURSES, "ann", "variables", qid,
                                 COURSES["python"].questions["variables"][0 if qid == "v1" else 1]["answer"],
                                 now=NOW - timedelta(days=9))

    def tearDown(self):
        self.tmp.cleanup()

    def test_detail_has_progress_per_course(self):
        d = service.teacher_student_detail(self.db, COURSES, "ANN", now=NOW)
        self.assertEqual(d["summary"]["user_id"], "ann")
        self.assertEqual({c["id"] for c in d["courses"]}, set(COURSES))
        py = next(c for c in d["courses"] if c["id"] == "python")
        var = next(t for t in py["topics"] if t["id"] == "variables")
        self.assertEqual(var["attempts"], 2)
        self.assertEqual(var["accuracy"], 1.0)
        self.assertGreater(var["mastery"], 0.8)
        self.assertIsNone(next(t for t in py["topics"] if t["id"] == "recursion")["mastery"])
        self.assertIn("explanation", py["recommendation"])

    def test_detail_explains_risk_of_idle_student(self):
        d = service.teacher_student_detail(self.db, COURSES, "ann", now=NOW)
        self.assertGreater(d["summary"]["dropout_risk"], 0.5)
        self.assertEqual(d["summary"]["factors"][0]["feature"], "days_inactive")

    def test_detail_rejects_unknown_user_and_teacher(self):
        for name in ("nobody", "teacher"):
            with self.assertRaises(service.ServiceError) as c:
                service.teacher_student_detail(self.db, COURSES, name, now=NOW)
            self.assertEqual(c.exception.status, 404)

    def test_students_list_contains_factors(self):
        rows = service.teacher_students(self.db, now=NOW)
        self.assertIn("factors", rows[0])


class SecurityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.tmp.name) / "s.db")
        self.db.init()
        service.register(self.db, "ann", "secret1", now=NOW)
        self.t = [0.0]
        self.limiter = service.LoginLimiter(max_failures=3, window_seconds=60, clock=lambda: self.t[0])

    def tearDown(self):
        self.tmp.cleanup()

    def bad_login(self):
        with self.assertRaises(service.ServiceError) as c:
            service.login_limited(self.db, self.limiter, "ann", "wrong-pass")
        return c.exception.status

    def test_blocks_after_repeated_failures(self):
        self.assertEqual([self.bad_login() for _ in range(3)], [401, 401, 401])
        self.assertEqual(self.bad_login(), 429)

    def test_correct_password_is_also_blocked_while_locked(self):
        for _ in range(3):
            self.bad_login()
        with self.assertRaises(service.ServiceError) as c:
            service.login_limited(self.db, self.limiter, "ann", "secret1")
        self.assertEqual(c.exception.status, 429)

    def test_lock_expires(self):
        for _ in range(3):
            self.bad_login()
        self.t[0] = 61
        self.assertEqual(service.login_limited(self.db, self.limiter, "ann", "secret1")["username"], "ann")

    def test_success_resets_counter(self):
        self.bad_login(); self.bad_login()
        service.login_limited(self.db, self.limiter, "ann", "secret1")
        self.assertEqual([self.bad_login() for _ in range(3)], [401, 401, 401])

    def test_limit_is_per_user(self):
        service.register(self.db, "bob", "secret1", now=NOW)
        for _ in range(3):
            self.bad_login()
        self.assertEqual(service.login_limited(self.db, self.limiter, "bob", "secret1")["username"], "bob")

    def test_answer_choice_is_validated(self):
        for bad in (-1, 4, 99, "1", None):
            with self.assertRaises(service.ServiceError) as c:
                service.check_answer(self.db, COURSES, "ann", "variables", "v1", bad, now=NOW)
            self.assertEqual(c.exception.status, 400)
        self.assertEqual(self.db.user_state("ann")["attempts"], [])   # некоректні відповіді не зберігаються


class ProgressHistoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.tmp.name) / "p.db")
        self.db.init()
        service.register(self.db, "ann", "secret1", now=NOW)

    def tearDown(self):
        self.tmp.cleanup()

    def answer(self, topic, qid, ok, day):
        q = next(x for c in COURSES.values() for x in c.questions.get(topic, []) if x["id"] == qid)
        service.check_answer(self.db, COURSES, "ann", topic, qid, q["answer"] if ok else (q["answer"] + 1) % 4,
                             now=NOW - timedelta(days=day))

    def test_empty_history(self):
        self.assertEqual(service.progress_history(self.db, COURSES, "ann", "python"), {"days": [], "topics": [], "series": {}})

    def test_series_fills_gaps_and_tracks_mastery(self):
        self.answer("variables", "v1", True, 4)
        self.answer("variables", "v2", True, 4)
        self.answer("variables", "v3", False, 1)       # перерва у 2 дні між заняттями
        h = service.progress_history(self.db, COURSES, "ann", "python")
        self.assertEqual(len(h["days"]), 4)
        s = h["series"]["variables"]
        self.assertGreater(s[0], 0.8)                  # після двох правильних відповідей
        self.assertEqual(s[0], s[1])                   # у дні без занять значення переноситься
        self.assertLess(s[3], s[2])                    # помилка знижує оцінку
        self.assertEqual([t["id"] for t in h["topics"]], ["variables"])

    def test_history_is_scoped_to_course(self):
        self.answer("variables", "v1", True, 1)
        self.answer("sql_select", "sel1", True, 1)
        py = service.progress_history(self.db, COURSES, "ann", "python")
        sq = service.progress_history(self.db, COURSES, "ann", "sql")
        self.assertEqual(list(py["series"]), ["variables"])
        self.assertEqual(list(sq["series"]), ["sql_select"])

    def test_days_before_first_attempt_of_a_topic_are_none(self):
        self.answer("variables", "v1", True, 3)
        self.answer("conditions", "c1", True, 1)
        h = service.progress_history(self.db, COURSES, "ann", "python")
        self.assertIsNone(h["series"]["conditions"][0])
        self.assertIsNotNone(h["series"]["conditions"][-1])


class QuestionBankTests(unittest.TestCase):
    def test_every_topic_has_questions(self):
        for course in COURSES.values():
            for topic in course.graph.topics:
                self.assertGreaterEqual(len(course.questions[topic]), 5, topic)

    def test_question_integrity(self):
        for course in COURSES.values():
            self.assertEqual(set(course.questions), set(course.graph.topics))
            for topic, qs in course.questions.items():
                ids = [q["id"] for q in qs]
                self.assertEqual(len(ids), len(set(ids)))
                for q in qs:
                    self.assertEqual(len(q["options"]), len(set(q["options"])))
                    self.assertIn(q["answer"], range(len(q["options"])))


class MultiCourseTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.tmp.name) / "m.db")
        self.db.init()
        service.register(self.db, "ann", "secret1", now=NOW)

    def tearDown(self):
        self.tmp.cleanup()

    def test_courses_listed(self):
        ids = [c["id"] for c in service.list_courses(COURSES)]
        self.assertIn("python", ids)
        self.assertIn("sql", ids)

    def test_unknown_course(self):
        with self.assertRaises(service.ServiceError) as c:
            service.course_topics(COURSES, "nope")
        self.assertEqual(c.exception.status, 404)

    def test_topic_ids_unique_across_courses(self):
        seen = [t for c in COURSES.values() for t in c.graph.topics]
        self.assertEqual(len(seen), len(set(seen)))

    def test_recommendation_is_scoped_to_course(self):
        self.assertEqual(service.recommendation(self.db, COURSES, "ann", "python", now=NOW)["topic_id"], "variables")
        self.assertEqual(service.recommendation(self.db, COURSES, "ann", "sql", now=NOW)["topic_id"], "sql_select")

    def test_progress_in_one_course_does_not_leak_into_other(self):
        q = COURSES["sql"].questions["sql_select"][0]
        for _ in range(3):
            service.check_answer(self.db, COURSES, "ann", "sql_select", q["id"], q["answer"], now=NOW)
        py = service.profile(self.db, COURSES, "ann", "python", now=NOW)
        sq = service.profile(self.db, COURSES, "ann", "sql", now=NOW)
        self.assertEqual(py["mastery"], {})
        self.assertIn("sql_select", sq["mastery"])
        # у курсі SQL після засвоєння SELECT відкриваються WHERE та ORDER BY
        nxt = service.recommendation(self.db, COURSES, "ann", "sql", now=NOW)["topic_id"]
        self.assertIn(nxt, ("sql_where", "sql_order"))

    def test_question_lookup_across_courses(self):
        self.assertTrue(service.pick_question(COURSES, "sql_join")["options"])

    def test_teacher_topics_cover_all_courses(self):
        rows = service.teacher_topics(self.db, COURSES)
        self.assertEqual({r["course_id"] for r in rows}, set(COURSES))
        self.assertEqual(len(service.teacher_topics(self.db, COURSES, "sql")), 5)


if __name__ == "__main__":
    unittest.main()
