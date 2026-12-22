"""Заповнює базу демонстраційними студентами для показу кабінету викладача.

Запуск (з кореня проєкту):
    python -m scripts.seed_demo            # додає демо-студентів (існуючих пропускає)
    python -m scripts.seed_demo --reset    # видаляє демо-студентів і створює заново

Відповіді імітуються через ті самі функції, що й справжній API, з часовими
мітками в минулому, тому профілі, ризик відсіву й рекомендації виглядають так,
ніби студенти вчилися кілька днів.
"""
import argparse
import os
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app import service
from app.db import Database
from app.courses import load_courses

BASE = Path(__file__).parent.parent
PASSWORD = "demo123"
COURSE_ID = "python"   # демо-студенти вчать курс «Основи Python»

# username: (ймовірність правильної відповіді, [(днів тому, кількість відповідей)], помилок наприкінці, опис)
PROFILES = {
    "anna": (0.9, [(6, 4), (5, 4), (4, 5), (3, 4), (2, 5), (1, 4), (0, 3)], 0,
             "активна й успішна: низький ризик, швидко просувається курсом"),
    "olena": (0.75, [(5, 4), (3, 5), (1, 5)], 0,
              "стабільна: засвоєння середнє, ризик помірний"),
    "bohdan": (0.25, [(7, 2), (5, 2), (3, 3), (2, 3)], 4,
               "має труднощі: багато помилок, серія невдач, активність згасає"),
    "kateryna": (0.8, [(14, 6), (12, 8), (10, 6), (9, 4)], 0,
                 "давно не заходила (9 днів): високий ризик відсіву"),
    "dmytro": (0.6, [(0, 3)], 0,
               "новачок: лише кілька відповідей"),
}


# додаткова практика в іншому курсі: username: (курс, ймовірність правильної відповіді, розклад)
EXTRA = {
    "anna": ("sql", 0.95, [(2, 6), (1, 6)]),
    "olena": ("sql", 0.9, [(3, 5)]),
}


def practice(db, courses, username, course_id, accuracy, schedule, final_wrong, now, rng):
    graph, questions = courses[course_id].graph, courses[course_id].questions
    steps = [(d, i) for d, n in sorted(schedule, reverse=True) for i in range(n)]
    for idx, (days_ago, i) in enumerate(steps):
        moment = now - timedelta(days=days_ago, minutes=60 - 3 * i)
        rec = service.recommendation(db, courses, username, course_id, now=moment)
        # коли курс уже пройдено, студент повторює випадкову тему
        topic = rec.get("topic_id") or rng.choice(list(graph.topics))
        q = rng.choice(questions[topic])
        force_wrong = idx >= len(steps) - final_wrong
        right = rng.random() < accuracy and not force_wrong
        choice = q["answer"] if right else (q["answer"] + 1 + rng.randrange(3)) % len(q["options"])
        service.check_answer(db, courses, username, topic, q["id"], choice, now=moment)


def seed_user(db, courses, username, accuracy, schedule, final_wrong, now, rng):
    service.register(db, username, PASSWORD, now=now - timedelta(days=max(d for d, _ in schedule) + 1))
    practice(db, courses, username, COURSE_ID, accuracy, schedule, final_wrong, now, rng)
    if username in EXTRA:
        course_id, acc, extra_schedule = EXTRA[username]
        practice(db, courses, username, course_id, acc, extra_schedule, 0, now, rng)


def seed(db, courses, now=None, rng=None, reset=False):
    """Створює демо-студентів. Повертає список створених імен."""
    now = now or datetime.now(timezone.utc)
    rng = rng or random.Random(2027)
    created = []
    for username, (accuracy, schedule, final_wrong, _) in PROFILES.items():
        if db.get_user(username):
            if not reset:
                continue
            db.delete_user(username)
        seed_user(db, courses, username, accuracy, schedule, final_wrong, now, rng)
        created.append(username)
    return created


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--reset", action="store_true", help="видалити демо-студентів і створити заново")
    args = parser.parse_args()

    db = Database(os.environ.get("DATABASE_PATH", BASE / "data" / "app.db"))
    db.init()
    service.ensure_teacher(db, os.environ.get("TEACHER_PASSWORD", "teacher123"))
    courses = load_courses(BASE / "data" / "courses")

    created = seed(db, courses, reset=args.reset)
    skipped = [u for u in PROFILES if u not in created]
    print(f"Створено: {', '.join(created) or '—'}")
    if skipped:
        print(f"Пропущено (вже існують): {', '.join(skipped)}. Для повторного створення додайте --reset")
    print(f"\nПароль усіх демо-студентів: {PASSWORD}\n")
    for username, (_, _, _, note) in PROFILES.items():
        print(f"  {username:9} {note}")


if __name__ == "__main__":
    main()
