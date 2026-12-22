"""Бізнес-логіка API без залежності від FastAPI (щоб її можна було тестувати окремо)."""
import math
import random
import re
import time
from datetime import datetime, timedelta, timezone

from .activity import build_stats
from .auth import hash_password, verify_password
from .courses import course_of_topic
from .db import Database, UserExists
from .knowledge import update_mastery
from .recommender import HALF_LIFE_DAYS, MASTERED, REVIEW_AT, recommend
from .risk_model import mean_mastery, risk
from .teacher import student_summary, topic_summary

USERNAME_RE = re.compile(r"^[\w.\-]{3,32}$")


class ServiceError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def _now(now):
    return now or datetime.now(timezone.utc)


def normalize_username(username: str) -> str:
    return (username or "").strip().lower()


def register(db: Database, username: str, password: str, now=None) -> dict:
    name = normalize_username(username)
    if not USERNAME_RE.match(name):
        raise ServiceError(400, "Ім’я: 3–32 символи (літери, цифри, _ . -)")
    if not 6 <= len(password or "") <= 128:
        raise ServiceError(400, "Пароль має містити від 6 до 128 символів")
    try:
        db.create_user(name, hash_password(password), "student", _now(now))
    except UserExists:
        raise ServiceError(409, "Користувач із таким ім’ям уже існує")
    return {"username": name, "role": "student"}


def login(db: Database, username: str, password: str) -> dict:
    user = db.get_user(normalize_username(username))
    if not user or not verify_password(password or "", user["password_hash"]):
        raise ServiceError(401, "Неправильне ім’я або пароль")
    return {"username": user["username"], "role": user["role"]}


class LoginLimiter:
    """Обмежує підбір пароля: після кількох невдалих входів поспіль акаунт тимчасово блокується."""

    def __init__(self, max_failures: int = 5, window_seconds: int = 300, clock=time.monotonic):
        self.max_failures, self.window, self.clock = max_failures, window_seconds, clock
        self._failures = {}

    def _recent(self, key):
        now = self.clock()
        self._failures[key] = [t for t in self._failures.get(key, []) if now - t < self.window]
        return self._failures[key]

    def check(self, key: str):
        recent = self._recent(key)
        if len(recent) >= self.max_failures:
            wait = int(self.window - (self.clock() - recent[0])) + 1
            raise ServiceError(429, f"Забагато невдалих спроб входу. Спробуйте через {wait} с")

    def failure(self, key: str):
        self._recent(key).append(self.clock())

    def success(self, key: str):
        self._failures.pop(key, None)


def login_limited(db: Database, limiter: LoginLimiter, username: str, password: str) -> dict:
    key = normalize_username(username)
    limiter.check(key)
    try:
        user = login(db, username, password)
    except ServiceError as exc:
        if exc.status == 401:
            limiter.failure(key)
        raise
    limiter.success(key)
    return user


def ensure_teacher(db: Database, password: str, username: str = "teacher", now=None):
    if db.get_user(username) is None:
        db.create_user(username, hash_password(password), "teacher", _now(now))

MIN_ATTEMPTS = 5   # мінімум відповідей, щоб судити про питання


def get_course(courses: dict, course_id=None):
    """Повертає курс за ідентифікатором (за замовчуванням — перший)."""
    if course_id is None:
        return next(iter(courses.values()))
    if course_id not in courses:
        raise ServiceError(404, "Невідомий курс")
    return courses[course_id]


def list_courses(courses: dict) -> list:
    return [{"id": c.id, "title": c.title, "topics": len(c.graph.topics)} for c in courses.values()]


def course_topics(courses: dict, course_id=None) -> list:
    c = get_course(courses, course_id)
    return [{"id": t, "title": c.graph.title(t), "prerequisites": list(c.graph.prerequisites(t))}
            for t in c.graph.topics]


def target_difficulty(p_known: float) -> int:
    """Бажана складність питання (1–3) залежно від поточного засвоєння теми."""
    return 1 if p_known < 0.4 else 2 if p_known < 0.7 else 3


def pick_question(courses: dict, topic_id: str, exclude=None, rng=random,
                  mastery=None, recent=()) -> dict:
    """Обирає питання теми. Без mastery — випадкове (не те, що в exclude).
    З mastery — адаптивно: уникає нещодавніх питань і бере складність, найближчу до рівня студента."""
    course = course_of_topic(courses, topic_id)
    if course is None:
        raise ServiceError(404, "Невідома тема")
    pool = course.questions.get(topic_id, [])
    if not pool:
        raise ServiceError(404, "Для теми ще немає питань")
    avoid = set(recent) | {exclude}
    candidates = [x for x in pool if x["id"] not in avoid] or [x for x in pool if x["id"] != exclude] or pool
    if mastery is not None:
        target = target_difficulty(mastery)
        gap = min(abs(x.get("difficulty", 2) - target) for x in candidates)
        candidates = [x for x in candidates if abs(x.get("difficulty", 2) - target) == gap]
    q = rng.choice(candidates)
    return {"id": q["id"], "topic_id": topic_id, "text": q["text"], "options": q["options"],
            "difficulty": q.get("difficulty", 2)}


def pick_adaptive_question(db: Database, courses: dict, username: str, topic_id: str,
                           exclude=None, rng=random) -> dict:
    """Адаптивний вибір питання з урахуванням засвоєння теми й історії відповідей студента."""
    p = db.user_state(username)["mastery"].get(topic_id, 0.2)
    recent = db.recent_questions(username, topic_id, 3)
    return pick_question(courses, topic_id, exclude, rng, mastery=p, recent=recent)


def check_answer(db: Database, courses: dict, username: str, topic_id: str,
                 question_id: str, choice: int, now=None) -> dict:
    course = course_of_topic(courses, topic_id)
    if course is None:
        raise ServiceError(404, "Невідома тема")
    q = next((x for x in course.questions.get(topic_id, []) if x["id"] == question_id), None)
    if q is None:
        raise ServiceError(404, "Невідоме питання")
    if not isinstance(choice, int) or not 0 <= choice < len(q["options"]):
        raise ServiceError(400, "Некоректний варіант відповіді")
    correct = choice == q["answer"]
    state = db.user_state(username)
    new_p = update_mastery(state["mastery"].get(topic_id, 0.2), correct)
    db.record_answer(username, topic_id, question_id, correct, new_p, _now(now))
    return {"correct": correct, "correct_choice": q["answer"], "mastery": round(new_p, 3),
            "explanation": q.get("explanation", "")}


def profile(db: Database, courses: dict, username: str, course_id=None, now=None) -> dict:
    """Профіль: засвоєння тем (за курсом, якщо вказано) і ризик відсіву за всією активністю."""
    now = _now(now)
    u = db.user_state(username)
    stats = build_stats(u["attempts"], u["fails"], now)
    topics = set(get_course(courses, course_id).graph.topics) if course_id else None
    shown = {t: round(p, 3) for t, p in u["mastery"].items() if topics is None or t in topics}
    return {"mastery": shown, "dropout_risk": risk(stats, mean_mastery(u["mastery"]))}


def progress_history(db: Database, courses: dict, username: str, course_id=None) -> dict:
    """Динаміка засвоєння тем курсу по днях: повторне відтворення BKT за історією відповідей."""
    course = get_course(courses, course_id)
    topics = course.graph.topics
    mastery, daily = {}, {}
    for a in db.attempts_of(username):
        if a["topic_id"] not in topics:
            continue
        mastery[a["topic_id"]] = update_mastery(mastery.get(a["topic_id"], 0.2), a["correct"])
        day = a["created_at"].astimezone(timezone.utc).date()
        daily.setdefault(day, {}).update({a["topic_id"]: mastery[a["topic_id"]]})
    if not daily:
        return {"days": [], "topics": [], "series": {}}
    first, last = min(daily), max(daily)
    days = [first + timedelta(days=i) for i in range((last - first).days + 1)]
    started = [t for t in topics if any(t in d for d in daily.values())]
    series, current = {t: [] for t in started}, {}
    for day in days:
        current.update(daily.get(day, {}))
        for t in started:
            series[t].append(round(current[t], 3) if t in current else None)
    return {"days": [d.isoformat() for d in days],
            "topics": [{"id": t, "title": course.graph.title(t)} for t in started],
            "series": series}


def recommendation(db: Database, courses: dict, username: str, course_id=None, now=None) -> dict:
    now = _now(now)
    course = get_course(courses, course_id)
    u = db.user_state(username)
    mastery = {t: p for t, p in u["mastery"].items() if t in course.graph.topics}
    days = {t: (now - d).total_seconds() / 86400 for t, d in u["last"].items() if t in mastery}
    r = recommend(course.graph, mastery, days)
    return r.__dict__ if r else {"message": "Курс завершено"}


def teacher_students(db: Database, now=None) -> list:
    now = _now(now)
    rows = [student_summary(name, state, now) for name, state in db.all_states().items()]
    return sorted(rows, key=lambda r: -r["dropout_risk"])


def teacher_student_detail(db: Database, courses: dict, username: str, now=None) -> dict:
    """Картка студента для викладача: підсумок, причини ризику, прогрес по темах і рекомендації."""
    now = _now(now)
    user = db.get_user(normalize_username(username))
    if user is None or user["role"] != "student":
        raise ServiceError(404, "Студента не знайдено")
    name = user["username"]
    state = db.user_state(name)
    detail = {"summary": student_summary(name, state, now), "courses": []}
    for course in courses.values():
        topics = []
        for t in course.graph.topics:
            res = state["results"].get(t, {"correct": 0, "total": 0})
            topics.append({
                "id": t, "title": course.graph.title(t),
                "mastery": round(state["mastery"][t], 3) if t in state["mastery"] else None,
                "attempts": res["total"],
                "accuracy": round(res["correct"] / res["total"], 3) if res["total"] else None,
            })
        detail["courses"].append({
            "id": course.id, "title": course.title, "topics": topics,
            "recommendation": recommendation(db, courses, name, course.id, now=now),
        })
    return detail


def teacher_topics(db: Database, courses: dict, course_id=None) -> list:
    """Зведення за темами всіх курсів (або одного, якщо вказано)."""
    states = db.all_states()
    rows = []
    for course in ([get_course(courses, course_id)] if course_id else courses.values()):
        for row in topic_summary(states, list(course.graph.topics)):
            rows.append({**row, "title": course.graph.title(row["topic_id"]),
                         "course_id": course.id, "course_title": course.title})
    return rows


def teacher_heatmap(db: Database, courses: dict, course_id=None) -> dict:
    """Матриця «студент × тема»: засвоєння (або None, якщо тему ще не починали). Студенти — від найризикованіших."""
    course = get_course(courses, course_id)
    states = db.all_states()
    topics = [{"id": t, "title": course.graph.title(t)} for t in course.graph.topics]
    students = []
    for row in teacher_students(db):
        mastery = states[row["user_id"]]["mastery"]
        students.append({
            "user_id": row["user_id"],
            "dropout_risk": row["dropout_risk"],
            "cells": {t["id"]: (round(mastery[t["id"]], 3) if t["id"] in mastery else None) for t in topics},
        })
    return {"course_id": course.id, "course_title": course.title, "topics": topics, "students": students}


def review_forecast(db: Database, courses: dict, username: str, course_id=None, now=None) -> list:
    """Коли засвоєні теми почнуть забуватися: через скільки днів ефективне засвоєння впаде нижче порога повторення."""
    now = _now(now)
    course = get_course(courses, course_id)
    u = db.user_state(username)
    rows = []
    for t, p in u["mastery"].items():
        if t not in course.graph.topics or p < MASTERED:
            continue
        since = (now - u["last"][t]).total_seconds() / 86400
        left = HALF_LIFE_DAYS * math.log2(p / REVIEW_AT) - since
        rows.append({"topic_id": t, "title": course.graph.title(t), "mastery": round(p, 3),
                     "days_since": round(since, 1), "due_in_days": round(max(0.0, left), 1),
                     "status": "overdue" if left <= 0 else "soon" if left <= 2 else "ok"})
    return sorted(rows, key=lambda r: r["due_in_days"])


def question_stats(db: Database, courses: dict, course_id=None) -> list:
    """Аналіз питань за журналом: частка правильних відповідей і зауваження до складності чи ключа."""
    course = get_course(courses, course_id)
    counts = {}
    for a in db.all_attempts():
        if a["question_id"] is None:
            continue
        c = counts.setdefault(a["question_id"], [0, 0])
        c[0] += 1
        c[1] += a["correct"]
    rows = []
    for topic, qs in course.questions.items():
        for q in qs:
            n, ok = counts.get(q["id"], (0, 0))
            rate = ok / n if n else None
            suggested = None if n < MIN_ATTEMPTS else (1 if rate >= 0.85 else 2 if rate >= 0.5 else 3)
            note = ("мало даних" if n < MIN_ATTEMPTS else
                    "перевірте правильну відповідь" if rate < 0.2 else
                    "складність не збігається з даними" if suggested != q.get("difficulty", 2) else "")
            rows.append({"question_id": q["id"], "topic_id": topic, "topic_title": course.graph.title(topic),
                         "text": q["text"], "difficulty": q.get("difficulty", 2), "attempts": n,
                         "accuracy": None if rate is None else round(rate, 3),
                         "suggested_difficulty": suggested, "note": note})
    return sorted(rows, key=lambda r: (r["note"] in ("", "мало даних"), -(r["attempts"])))


def course_questions(courses: dict, course_id=None) -> dict:
    """Повний вміст курсу (разом із правильними відповідями) — лише для редактора викладача."""
    course = get_course(courses, course_id)
    return {"course_id": course.id, "title": course.title,
            "topics": [{"id": t, "title": course.graph.title(t),
                        "prerequisites": list(course.graph.prerequisites(t)),
                        "questions": course.questions[t]} for t in course.graph.topics]}
