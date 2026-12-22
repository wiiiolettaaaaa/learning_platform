"""Редактор курсів для викладача: додавання тем і питань, видалення питань.

Кожна зміна спершу перевіряється на копії у тимчасовому каталозі (ті самі правила, що й під час
завантаження курсу: граф без циклів, питання для кожної теми), і лише потім записується у файли
та підміняє курс у пам'яті. Некоректна зміна ніколи не потрапляє на диск.
"""
import json
import os
import re
import tempfile
import threading
from pathlib import Path

from .courses import load_course
from .service import ServiceError, get_course

_LOCK = threading.Lock()
TOPIC_ID = re.compile(r"^[a-z][a-z0-9_]{1,39}$")


def _clean_question(raw: dict) -> dict:
    text = (raw.get("text") or "").strip()
    options = [(o or "").strip() for o in raw.get("options") or []]
    explanation = (raw.get("explanation") or "").strip()
    if not 3 <= len(text) <= 300:
        raise ServiceError(400, "Текст питання має містити від 3 до 300 символів")
    if not 2 <= len(options) <= 6 or any(not o or len(o) > 200 for o in options):
        raise ServiceError(400, "Потрібно від 2 до 6 непорожніх варіантів відповіді (до 200 символів)")
    if len(set(options)) != len(options):
        raise ServiceError(400, "Варіанти відповіді мають бути різними")
    answer = raw.get("answer")
    if not isinstance(answer, int) or isinstance(answer, bool) or not 0 <= answer < len(options):
        raise ServiceError(400, "Правильна відповідь має бути одним із варіантів")
    if raw.get("difficulty") not in (1, 2, 3):
        raise ServiceError(400, "Складність має бути 1, 2 або 3")
    if len(explanation) > 500:
        raise ServiceError(400, "Пояснення задовге (максимум 500 символів)")
    return {"text": text, "options": options, "answer": answer,
            "difficulty": raw["difficulty"], "explanation": explanation}


def _write_json(path: Path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _commit(courses: dict, base: Path, course_id: str, meta: dict, questions: dict):
    """Перевіряє новий стан курсу й, якщо все гаразд, зберігає його та оновлює курс у пам'яті."""
    with tempfile.TemporaryDirectory() as tmp:
        probe = Path(tmp) / course_id
        probe.mkdir()
        _write_json(probe / "course.json", meta)
        _write_json(probe / "questions.json", questions)
        try:
            load_course(probe)
        except ValueError as exc:
            raise ServiceError(400, str(exc))
    target = Path(base) / course_id
    _write_json(target / "course.json", meta)
    _write_json(target / "questions.json", questions)
    courses[course_id] = load_course(target)


def _state(courses, base, topic_id):
    course = next((c for c in courses.values() if topic_id in c.graph.topics), None)
    if course is None:
        raise ServiceError(404, "Невідома тема")
    meta = json.loads((Path(base) / course.id / "course.json").read_text(encoding="utf-8"))
    questions = json.loads((Path(base) / course.id / "questions.json").read_text(encoding="utf-8"))
    return course, meta, questions


def _next_id(topic_id, existing):
    n = len(existing) + 1
    while f"{topic_id}_q{n}" in existing:
        n += 1
    return f"{topic_id}_q{n}"


def add_question(courses: dict, base, topic_id: str, raw: dict) -> dict:
    with _LOCK:
        course, meta, questions = _state(courses, base, topic_id)
        q = _clean_question(raw)
        all_ids = {x["id"] for c in courses.values() for qs in c.questions.values() for x in qs}
        q = {"id": _next_id(topic_id, all_ids), **q}
        questions[topic_id].append(q)
        _commit(courses, base, course.id, meta, questions)
        return q


def delete_question(courses: dict, base, topic_id: str, question_id: str) -> None:
    with _LOCK:
        course, meta, questions = _state(courses, base, topic_id)
        left = [q for q in questions[topic_id] if q["id"] != question_id]
        if len(left) == len(questions[topic_id]):
            raise ServiceError(404, "Невідоме питання")
        if not left:
            raise ServiceError(400, "У темі має лишитися хоча б одне питання")
        questions[topic_id] = left
        _commit(courses, base, course.id, meta, questions)


def add_topic(courses: dict, base, course_id: str, topic_id: str, title: str, prerequisites: list, first_question: dict) -> dict:
    with _LOCK:
        course = get_course(courses, course_id)
        topic_id = (topic_id or "").strip()
        title = (title or "").strip()
        if not TOPIC_ID.match(topic_id):
            raise ServiceError(400, "Ідентифікатор теми: латиниця, цифри й «_», 2–40 символів, починається з літери")
        if not 2 <= len(title) <= 80:
            raise ServiceError(400, "Назва теми має містити від 2 до 80 символів")
        if any(topic_id in c.graph.topics for c in courses.values()):
            raise ServiceError(409, "Тема з таким ідентифікатором уже існує")
        prerequisites = list(prerequisites or [])
        unknown = [p for p in prerequisites if p not in course.graph.topics]
        if unknown:
            raise ServiceError(400, f"Невідомі передумови: {', '.join(unknown)}")
        meta = json.loads((Path(base) / course.id / "course.json").read_text(encoding="utf-8"))
        questions = json.loads((Path(base) / course.id / "questions.json").read_text(encoding="utf-8"))
        meta["topics"][topic_id] = {"title": title, "prerequisites": prerequisites}
        all_ids = {x["id"] for c in courses.values() for qs in c.questions.values() for x in qs}
        q = {"id": _next_id(topic_id, all_ids), **_clean_question(first_question)}
        questions[topic_id] = [q]
        _commit(courses, base, course.id, meta, questions)
        return {"topic_id": topic_id, "title": title, "prerequisites": prerequisites}
