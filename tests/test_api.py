"""Тести HTTP-рівня: маршрути, коди відповідей, ролі, обмеження входу, CORS.

Потребують fastapi та httpx (pip install fastapi httpx); без них пропускаються."""
import os
import tempfile
import unittest

_TMP = tempfile.TemporaryDirectory()
os.environ["DATABASE_PATH"] = os.path.join(_TMP.name, "api.db")
os.environ["TEACHER_PASSWORD"] = "teacher-pass-1"

try:
    from fastapi.testclient import TestClient
    from app import main, service
    AVAILABLE = True
except ImportError:  # немає fastapi або httpx
    AVAILABLE = False


def tearDownModule():
    _TMP.cleanup()


@unittest.skipUnless(AVAILABLE, "потрібні fastapi та httpx")
class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = TestClient(main.app)

    def setUp(self):
        main.limiter = service.LoginLimiter()

    def signup(self, name, password="password1"):
        r = self.c.post("/auth/register", json={"username": name, "password": password})
        self.assertEqual(r.status_code, 200, r.text)
        return {"Authorization": "Bearer " + r.json()["access_token"]}

    def teacher(self):
        r = self.c.post("/auth/login", json={"username": "teacher", "password": "teacher-pass-1"})
        self.assertEqual(r.status_code, 200, r.text)
        return {"Authorization": "Bearer " + r.json()["access_token"]}

    # --- автентифікація ---
    def test_protected_routes_need_token(self):
        for path in ("/courses", "/topics", "/auth/me", "/profile/x", "/recommendation/x", "/teacher/students"):
            self.assertEqual(self.c.get(path).status_code, 401, path)

    def test_register_login_me(self):
        h = self.signup("api_user1")
        self.assertEqual(self.c.get("/auth/me", headers=h).json(), {"username": "api_user1", "role": "student"})
        r = self.c.post("/auth/login", json={"username": "api_user1", "password": "password1"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["role"], "student")

    def test_duplicate_registration_and_wrong_password(self):
        self.signup("api_user2")
        r = self.c.post("/auth/register", json={"username": "api_user2", "password": "password1"})
        self.assertEqual(r.status_code, 409)
        r = self.c.post("/auth/login", json={"username": "api_user2", "password": "wrong"})
        self.assertEqual(r.status_code, 401)

    def test_tampered_token_rejected(self):
        h = self.signup("api_user3")
        bad = {"Authorization": h["Authorization"][:-3] + "abc"}
        self.assertEqual(self.c.get("/auth/me", headers=bad).status_code, 401)

    def test_login_rate_limit_after_five_failures(self):
        self.signup("api_user4")
        codes = [self.c.post("/auth/login", json={"username": "api_user4", "password": f"bad{i}"}).status_code
                 for i in range(7)]
        self.assertEqual(codes[:5], [401] * 5)
        self.assertEqual(codes[5:], [429, 429])
        ok = self.c.post("/auth/login", json={"username": "api_user4", "password": "password1"})
        self.assertEqual(ok.status_code, 429)  # навіть правильний пароль під час блокування

    # --- ролі й доступ до чужих даних ---
    def test_student_cannot_use_teacher_routes(self):
        h = self.signup("api_user5")
        for path in ("/teacher/students", "/teacher/students/api_user5", "/teacher/topics"):
            self.assertEqual(self.c.get(path, headers=h).status_code, 403, path)

    def test_student_cannot_read_other_profile(self):
        h = self.signup("api_user6")
        self.signup("api_user7")
        for path in ("/profile/api_user7", "/profile/api_user7/history", "/recommendation/api_user7"):
            self.assertEqual(self.c.get(path, headers=h).status_code, 403, path)
        self.assertEqual(self.c.get("/profile/api_user6", headers=h).status_code, 200)

    def test_teacher_sees_students(self):
        self.signup("api_user8")
        t = self.teacher()
        r = self.c.get("/teacher/students", headers=t)
        self.assertEqual(r.status_code, 200)
        self.assertIn("api_user8", [s["user_id"] for s in r.json()])
        self.assertEqual(self.c.get("/profile/api_user8", headers=t).status_code, 200)
        self.assertEqual(self.c.get("/teacher/students/api_user8", headers=t).status_code, 200)
        self.assertEqual(self.c.get("/teacher/topics", headers=t).status_code, 200)

    def test_heatmap_for_teacher_only(self):
        h = self.signup("api_user16")
        self.c.post("/answers/check", headers=h, json={"topic_id": "variables", "question_id": "v1", "choice": 0})
        self.assertEqual(self.c.get("/teacher/heatmap?course=python", headers=h).status_code, 403)
        data = self.c.get("/teacher/heatmap?course=python", headers=self.teacher()).json()
        self.assertEqual([t["id"] for t in data["topics"]][:2], ["variables", "conditions"])
        row = next(s for s in data["students"] if s["user_id"] == "api_user16")
        self.assertIsNotNone(row["cells"]["variables"])
        self.assertIsNone(row["cells"]["recursion"])
        self.assertEqual(self.c.get("/teacher/heatmap?course=nope", headers=self.teacher()).status_code, 404)

    # --- навчання ---
    def test_question_hides_answer_and_explanation(self):
        h = self.signup("api_user9")
        q = self.c.get("/topics/variables/question", headers=h).json()
        self.assertNotIn("answer", q)
        self.assertNotIn("explanation", q)
        self.assertEqual(self.c.get("/topics/nope/question", headers=h).status_code, 404)

    def test_answer_flow_returns_explanation_and_updates_profile(self):
        h = self.signup("api_user10")
        right = next(q["answer"] for q in main.COURSES["python"].questions["variables"] if q["id"] == "v1")
        r = self.c.post("/answers/check", headers=h,
                        json={"topic_id": "variables", "question_id": "v1", "choice": right})
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertTrue(body["correct"])
        self.assertTrue(body["explanation"])
        self.assertGreater(body["mastery"], 0.2)
        prof = self.c.get("/profile/api_user10", headers=h).json()
        self.assertAlmostEqual(prof["mastery"]["variables"], body["mastery"], places=3)

    def test_invalid_answers_rejected(self):
        h = self.signup("api_user11")
        base = {"topic_id": "variables", "question_id": "v1"}
        self.assertEqual(self.c.post("/answers/check", headers=h, json={**base, "choice": 9}).status_code, 400)
        self.assertEqual(self.c.post("/answers/check", headers=h, json={**base, "choice": -1}).status_code, 400)
        self.assertEqual(self.c.post("/answers/check", headers=h, json={**base, "choice": "a"}).status_code, 422)
        self.assertEqual(self.c.post("/answers/check", headers=h,
                                     json={"topic_id": "variables", "question_id": "zzz", "choice": 0}).status_code, 404)

    def test_user_is_taken_from_token_not_body(self):
        a = self.signup("api_user12")
        self.signup("api_user13")
        self.c.post("/answers/check", headers=a,
                    json={"topic_id": "variables", "question_id": "v1", "choice": 1, "user_id": "api_user13"})
        t = self.teacher()
        self.assertIn("variables", self.c.get("/profile/api_user12", headers=t).json()["mastery"])
        self.assertEqual(self.c.get("/profile/api_user13", headers=t).json()["mastery"], {})

    def test_courses_and_unknown_course(self):
        h = self.signup("api_user14")
        ids = {c["id"] for c in self.c.get("/courses", headers=h).json()}
        self.assertEqual(ids, {"python", "sql"})
        self.assertEqual(self.c.get("/topics?course=nope", headers=h).status_code, 404)

    def test_recommendation_for_new_student(self):
        h = self.signup("api_user15")
        r = self.c.get("/recommendation/api_user15?course=sql", headers=h).json()
        self.assertEqual(r["topic_id"], "sql_select")
        self.assertEqual(r["kind"], "learn")

    # --- CORS ---
    def test_cors_only_for_dev_frontend(self):
        ok = self.c.options("/courses", headers={"Origin": "http://localhost:5173",
                                                 "Access-Control-Request-Method": "GET"})
        self.assertEqual(ok.headers.get("access-control-allow-origin"), "http://localhost:5173")
        bad = self.c.options("/courses", headers={"Origin": "http://evil.example",
                                                  "Access-Control-Request-Method": "GET"})
        self.assertIsNone(bad.headers.get("access-control-allow-origin"))


    # --- прогноз повторення та редактор ---
    def test_review_forecast_access(self):
        h = self.signup("api_rev1")
        self.assertEqual(self.c.get("/review/api_rev1", headers=h).status_code, 200)
        self.assertEqual(self.c.get("/review/someone_else", headers=h).status_code, 403)
        self.assertEqual(self.c.get("/review/api_rev1", headers=self.teacher()).status_code, 200)

    def test_editor_is_teacher_only(self):
        h = self.signup("api_ed1")
        body = {"text": "Питання?", "options": ["a", "b"], "answer": 0, "difficulty": 1}
        for method, path in (("get", "/teacher/questions"), ("get", "/teacher/course/python"),
                             ("post", "/teacher/topics/loops/questions"),
                             ("delete", "/teacher/topics/loops/questions/l1")):
            r = getattr(self.c, method)(path, headers=h, **({"json": body} if method == "post" else {}))
            self.assertEqual(r.status_code, 403, path)

    def test_editor_flow_on_copy_of_courses(self):
        import shutil
        from pathlib import Path
        from app.courses import load_courses
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        d = Path(tmp.name) / "courses"
        shutil.copytree(main.COURSES_DIR, d)
        old_dir, old_courses = main.COURSES_DIR, main.COURSES
        main.COURSES_DIR, main.COURSES = d, load_courses(d)
        self.addCleanup(lambda: (setattr(main, "COURSES_DIR", old_dir), setattr(main, "COURSES", old_courses)))
        t = self.teacher()
        body = {"text": "Нове питання?", "options": ["так", "ні"], "answer": 0, "difficulty": 2, "explanation": "Бо так."}
        r = self.c.post("/teacher/topics/loops/questions", headers=t, json=body)
        self.assertEqual(r.status_code, 200, r.text)
        qid = r.json()["id"]
        self.assertTrue(any(q["id"] == qid for tp in self.c.get("/teacher/course/python", headers=t).json()["topics"]
                            for q in tp["questions"]))
        self.assertEqual(self.c.post("/teacher/topics/loops/questions", headers=t,
                                     json={**body, "answer": 9}).status_code, 400)
        self.assertEqual(self.c.delete(f"/teacher/topics/loops/questions/{qid}", headers=t).status_code, 200)
        self.assertEqual(self.c.delete(f"/teacher/topics/loops/questions/{qid}", headers=t).status_code, 404)
        r = self.c.post("/teacher/courses/python/topics", headers=t,
                        json={"id": "classes", "title": "Класи", "prerequisites": ["functions"], "question": body})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(self.c.get("/teacher/questions?course=python", headers=t).status_code, 200)


if __name__ == "__main__":
    unittest.main()
