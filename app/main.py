"""REST API (FastAPI): вхід (JWT), навчання, профіль, кабінет викладача."""
import os
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel

from . import editor, service
from .auth import AuthError, create_token, decode_token, get_secret
from .db import Database
from .courses import load_courses

BASE = Path(__file__).parent.parent
TOKEN_TTL = 12 * 3600  # 12 годин

COURSES_DIR = Path(os.environ.get("COURSES_DIR", BASE / "data" / "courses"))
COURSES = load_courses(COURSES_DIR)

db = Database(os.environ.get("DATABASE_PATH", BASE / "data" / "app.db"))
db.init()
SECRET = get_secret(BASE / "data" / ".secret_key")
# Обліковий запис викладача створюється при першому запуску (пароль можна задати змінною TEACHER_PASSWORD)
service.ensure_teacher(db, os.environ.get("TEACHER_PASSWORD", "teacher123"))

app = FastAPI(title="Платформа персоналізованого навчання")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)
bearer = HTTPBearer(auto_error=False)
limiter = service.LoginLimiter()


class Credentials(BaseModel):
    username: str
    password: str


class QuestionIn(BaseModel):
    text: str
    options: list[str]
    answer: int
    difficulty: int = 2
    explanation: str = ""


class TopicIn(BaseModel):
    id: str
    title: str
    prerequisites: list[str] = []
    question: QuestionIn


class AnswerCheck(BaseModel):
    topic_id: str
    question_id: str
    choice: int
    user_id: Optional[str] = None  # ігнорується: користувач береться з токена


def _call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except service.ServiceError as exc:
        raise HTTPException(exc.status, exc.message)


def _token_response(user: dict) -> dict:
    return {
        "access_token": create_token(user["username"], user["role"], SECRET, TOKEN_TTL),
        "token_type": "bearer",
        "username": user["username"],
        "role": user["role"],
    }


def current_user(creds: Optional[HTTPAuthorizationCredentials] = Depends(bearer)) -> dict:
    if creds is None:
        raise HTTPException(401, "Потрібна авторизація")
    try:
        payload = decode_token(creds.credentials, SECRET)
    except AuthError as exc:
        raise HTTPException(401, str(exc))
    user = db.get_user(payload["sub"])
    if user is None:
        raise HTTPException(401, "Користувача не знайдено")
    return {"username": user["username"], "role": user["role"]}


def teacher_only(user: dict = Depends(current_user)) -> dict:
    if user["role"] != "teacher":
        raise HTTPException(403, "Доступ лише для викладача")
    return user


def _own_or_teacher(user: dict, user_id: str):
    if user["role"] != "teacher" and user["username"] != service.normalize_username(user_id):
        raise HTTPException(403, "Немає доступу до чужих даних")


# --- вхід ---
@app.post("/auth/register")
def register(c: Credentials):
    return _token_response(_call(service.register, db, c.username, c.password))


@app.post("/auth/login")
def login(c: Credentials):
    return _token_response(_call(service.login_limited, db, limiter, c.username, c.password))


@app.get("/auth/me")
def me(user: dict = Depends(current_user)):
    return user


# --- навчання ---
@app.get("/courses")
def courses(user: dict = Depends(current_user)):
    return service.list_courses(COURSES)


@app.get("/topics")
def topics(course: Optional[str] = None, user: dict = Depends(current_user)):
    return _call(service.course_topics, COURSES, course)


@app.get("/topics/{topic_id}/question")
def question(topic_id: str, exclude: Optional[str] = None, user: dict = Depends(current_user)):
    return _call(service.pick_adaptive_question, db, COURSES, user["username"], topic_id, exclude)


@app.post("/answers/check")
def check_answer(a: AnswerCheck, user: dict = Depends(current_user)):
    return _call(service.check_answer, db, COURSES, user["username"], a.topic_id, a.question_id, a.choice)


@app.get("/profile/{user_id}")
def profile(user_id: str, course: Optional[str] = None, user: dict = Depends(current_user)):
    _own_or_teacher(user, user_id)
    return _call(service.profile, db, COURSES, service.normalize_username(user_id), course)


@app.get("/profile/{user_id}/history")
def profile_history(user_id: str, course: Optional[str] = None, user: dict = Depends(current_user)):
    _own_or_teacher(user, user_id)
    return _call(service.progress_history, db, COURSES, service.normalize_username(user_id), course)


@app.get("/recommendation/{user_id}")
def recommendation(user_id: str, course: Optional[str] = None, user: dict = Depends(current_user)):
    _own_or_teacher(user, user_id)
    return _call(service.recommendation, db, COURSES, service.normalize_username(user_id), course)


# --- кабінет викладача ---
@app.get("/teacher/students")
def teacher_students(user: dict = Depends(teacher_only)):
    return service.teacher_students(db)


@app.get("/teacher/students/{username}")
def teacher_student(username: str, user: dict = Depends(teacher_only)):
    return _call(service.teacher_student_detail, db, COURSES, username)


@app.get("/teacher/topics")
def teacher_topics(course: Optional[str] = None, user: dict = Depends(teacher_only)):
    return _call(service.teacher_topics, db, COURSES, course)


@app.get("/teacher/heatmap")
def teacher_heatmap(course: Optional[str] = None, user: dict = Depends(teacher_only)):
    return _call(service.teacher_heatmap, db, COURSES, course)


@app.get("/teacher/questions")
def teacher_questions(course: Optional[str] = None, user: dict = Depends(teacher_only)):
    return _call(service.question_stats, db, COURSES, course)


@app.get("/teacher/course/{course_id}")
def teacher_course(course_id: str, user: dict = Depends(teacher_only)):
    return _call(service.course_questions, COURSES, course_id)


@app.post("/teacher/topics/{topic_id}/questions")
def teacher_add_question(topic_id: str, q: QuestionIn, user: dict = Depends(teacher_only)):
    return _call(editor.add_question, COURSES, COURSES_DIR, topic_id, q.model_dump())


@app.delete("/teacher/topics/{topic_id}/questions/{question_id}")
def teacher_delete_question(topic_id: str, question_id: str, user: dict = Depends(teacher_only)):
    _call(editor.delete_question, COURSES, COURSES_DIR, topic_id, question_id)
    return {"deleted": question_id}


@app.post("/teacher/courses/{course_id}/topics")
def teacher_add_topic(course_id: str, t: TopicIn, user: dict = Depends(teacher_only)):
    return _call(editor.add_topic, COURSES, COURSES_DIR, course_id, t.id, t.title, t.prerequisites,
                 t.question.model_dump())


@app.get("/review/{user_id}")
def review(user_id: str, course: Optional[str] = None, user: dict = Depends(current_user)):
    _own_or_teacher(user, user_id)
    return _call(service.review_forecast, db, COURSES, service.normalize_username(user_id), course)
