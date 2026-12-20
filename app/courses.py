"""Каталог курсів: кожен курс лежить у data/courses/<id>/ (course.json + questions.json)."""
import json
from dataclasses import dataclass
from pathlib import Path

from .graph import KnowledgeGraph


@dataclass
class Course:
    id: str
    title: str
    graph: KnowledgeGraph
    questions: dict   # {topic_id: [питання]}


def load_course(directory: Path) -> Course:
    meta = json.loads((directory / "course.json").read_text(encoding="utf-8"))
    questions = json.loads((directory / "questions.json").read_text(encoding="utf-8"))
    graph = KnowledgeGraph(meta["topics"])
    try:
        graph.validate()
    except ValueError as exc:
        raise ValueError(f"Курс «{directory.name}»: {exc}") from exc
    missing = [t for t in graph.topics if not questions.get(t)]
    if missing:
        raise ValueError(f"Курс «{directory.name}»: немає питань для тем {', '.join(missing)}")
    return Course(directory.name, meta["title"], graph, questions)


def load_courses(base: Path) -> dict:
    """Завантажує всі курси з каталогу (за алфавітом ідентифікаторів). Ідентифікатори тем унікальні між курсами."""
    courses = {}
    seen = {}
    for directory in sorted(Path(base).iterdir()):
        if not (directory / "course.json").exists():
            continue
        course = load_course(directory)
        for topic in course.graph.topics:
            if topic in seen:
                raise ValueError(f"Тема «{topic}» є і в курсі «{seen[topic]}», і в «{course.id}»")
            seen[topic] = course.id
        courses[course.id] = course
    if not courses:
        raise ValueError(f"У {base} не знайдено жодного курсу")
    return courses


def course_of_topic(courses: dict, topic_id: str):
    return next((c for c in courses.values() if topic_id in c.graph.topics), None)
