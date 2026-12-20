"""Імітує багатотижневу історію навчання, щоб продемонструвати збір логів і перенавчання моделі.

УВАГА: це імітація, а не реальні дані. Скрипт записує в базу студентів `sim000`, `sim001`, …
з відповідями за останні `--days` діб (таблиці attempts і mastery заповнюються так само, як
під час справжньої роботи). Запуск (з кореня проєкту):

    python -m scripts.simulate_history --students 300 --db /tmp/history.db
    python -m ml.train --source db --db /tmp/history.db --out-dir /tmp/models

Не змішуйте імітовані логи з базою застосунку (data/app.db), якщо плануєте навчати модель на реальних даних.
"""
import argparse
import os
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app import service
from app.courses import load_courses
from app.db import Database
from app.knowledge import update_mastery
from app.recommender import recommend
from ml.simulate import DAYS, simulate_student

BASE = Path(__file__).parent.parent
COURSE_ID = "python"
PASSWORD = "sim-password"


def simulate_history(db, courses, n_students=100, days=DAYS, seed=7, now=None, prefix="sim"):
    """Записує в базу історію n_students студентів за `days` діб. Повертає кількість записаних відповідей."""
    now = now or datetime.now(timezone.utc)
    start = (now - timedelta(days=days)).replace(hour=0, minute=0, second=0, microsecond=0)
    graph, questions = courses[COURSE_ID].graph, courses[COURSE_ID].questions
    rng = random.Random(seed)
    total = 0
    for i in range(n_students):
        username = f"{prefix}{i:03d}"
        if db.get_user(username):
            continue
        service.register(db, username, PASSWORD, now=start)
        counts, _, _, outcomes = simulate_student(rng, with_outcomes=True)
        mastery, last_day, events = {}, {}, []
        for day in range(min(days, len(counts))):
            moment = start + timedelta(days=day, hours=8 + rng.randrange(10))
            for k, ok in enumerate(outcomes[day]):
                when = moment + timedelta(minutes=2 * k)
                rec = recommend(graph, mastery, {t: day - d for t, d in last_day.items()})
                topic = rec.topic_id if rec else rng.choice(list(graph.topics))
                p = update_mastery(mastery.get(topic, 0.2), ok)
                mastery[topic], last_day[topic] = p, day
                events.append((topic, rng.choice(questions[topic])["id"], ok, p, when))
        if events:
            db.record_answers(username, events)
            total += len(events)
    return total


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--students", type=int, default=100)
    parser.add_argument("--days", type=int, default=DAYS)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--db", default=os.environ.get("DATABASE_PATH", str(BASE / "data" / "history_demo.db")),
                        help="файл SQLite (за замовчуванням data/history_demo.db, окремо від бази застосунку)")
    args = parser.parse_args()
    db = Database(args.db)
    db.init()
    courses = load_courses(BASE / "data" / "courses")
    n = simulate_history(db, courses, args.students, args.days, args.seed)
    print(f"Записано {n} відповідей від {args.students} імітованих студентів у {args.db}")


if __name__ == "__main__":
    main()
