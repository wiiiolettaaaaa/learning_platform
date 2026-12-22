"""Сховище даних на SQLite (стандартна бібліотека, без додаткових залежностей).

Інтерфейс класу Database навмисно простий: для PostgreSQL достатньо написати
клас з тими самими методами.
"""
import sqlite3
from contextlib import contextmanager
from datetime import datetime

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    username TEXT PRIMARY KEY,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('student', 'teacher')),
    fails INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS attempts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL REFERENCES users(username),
    topic_id TEXT NOT NULL,
    question_id TEXT,
    correct INTEGER NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_attempts_user ON attempts (username, id);
CREATE TABLE IF NOT EXISTS mastery (
    username TEXT NOT NULL REFERENCES users(username),
    topic_id TEXT NOT NULL,
    p REAL NOT NULL,
    last_at TEXT NOT NULL,
    correct_count INTEGER NOT NULL DEFAULT 0,
    total_count INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (username, topic_id)
);
"""


class UserExists(Exception):
    pass


class Database:
    def __init__(self, path):
        self.path = str(path)

    @contextmanager
    def _conn(self):
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def init(self):
        with self._conn() as conn:
            conn.executescript(SCHEMA)

    # --- користувачі ---
    def create_user(self, username: str, password_hash: str, role: str, now: datetime):
        try:
            with self._conn() as conn:
                conn.execute(
                    "INSERT INTO users (username, password_hash, role, created_at) VALUES (?, ?, ?, ?)",
                    (username, password_hash, role, now.isoformat()),
                )
        except sqlite3.IntegrityError as exc:
            raise UserExists(username) from exc

    def get_user(self, username: str):
        with self._conn() as conn:
            row = conn.execute(
                "SELECT username, password_hash, role, fails FROM users WHERE username = ?", (username,)
            ).fetchone()
        return dict(row) if row else None

    def delete_user(self, username: str):
        """Видаляє користувача разом з усіма його відповідями й оцінками."""
        with self._conn() as conn:
            conn.execute("DELETE FROM attempts WHERE username = ?", (username,))
            conn.execute("DELETE FROM mastery WHERE username = ?", (username,))
            conn.execute("DELETE FROM users WHERE username = ?", (username,))

    # --- відповіді та засвоєння ---
    def record_answer(self, username: str, topic_id: str, question_id: str, correct: bool,
                      mastery: float, now: datetime):
        self.record_answers(username, [(topic_id, question_id, correct, mastery, now)])

    def record_answers(self, username: str, events: list):
        """Записує послідовність відповідей в одній транзакції.

        events: [(topic_id, question_id, correct, mastery_after, datetime)], у хронологічному порядку.
        """
        with self._conn() as conn:
            for topic_id, question_id, correct, mastery, now in events:
                ts = now.isoformat()
                conn.execute(
                    "INSERT INTO attempts (username, topic_id, question_id, correct, created_at) VALUES (?, ?, ?, ?, ?)",
                    (username, topic_id, question_id, int(correct), ts),
                )
                conn.execute(
                    """INSERT INTO mastery (username, topic_id, p, last_at, correct_count, total_count)
                       VALUES (?, ?, ?, ?, ?, 1)
                       ON CONFLICT (username, topic_id) DO UPDATE SET
                           p = excluded.p,
                           last_at = excluded.last_at,
                           correct_count = mastery.correct_count + excluded.correct_count,
                           total_count = mastery.total_count + 1""",
                    (username, topic_id, mastery, ts, int(correct)),
                )
                conn.execute(
                    "UPDATE users SET fails = CASE WHEN ? THEN 0 ELSE fails + 1 END WHERE username = ?",
                    (int(correct), username),
                )

    def attempts_of(self, username: str) -> list:
        """Історія відповідей одного студента в хронологічному порядку."""
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT topic_id, correct, created_at FROM attempts WHERE username = ? ORDER BY id", (username,)
            ).fetchall()
        return [{"topic_id": r["topic_id"], "correct": bool(r["correct"]),
                 "created_at": datetime.fromisoformat(r["created_at"])} for r in rows]

    def recent_questions(self, username: str, topic_id: str, limit: int = 3) -> list:
        """Ідентифікатори останніх питань теми, які бачив студент (від найновішого)."""
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT question_id FROM attempts WHERE username = ? AND topic_id = ? "
                "AND question_id IS NOT NULL ORDER BY id DESC LIMIT ?", (username, topic_id, limit)
            ).fetchall()
        return [r["question_id"] for r in rows]

    def all_attempts(self) -> list:
        """Уся історія відповідей студентів (для збору навчальної вибірки): список словників."""
        with self._conn() as conn:
            rows = conn.execute(
                """SELECT a.username, a.topic_id, a.question_id, a.correct, a.created_at
                   FROM attempts a JOIN users u ON u.username = a.username
                   WHERE u.role = 'student' ORDER BY a.username, a.id""").fetchall()
        return [{"username": r["username"], "topic_id": r["topic_id"], "question_id": r["question_id"],
                 "correct": bool(r["correct"]), "created_at": datetime.fromisoformat(r["created_at"])} for r in rows]

    @staticmethod
    def _state(conn, username: str) -> dict:
        row = conn.execute("SELECT fails FROM users WHERE username = ?", (username,)).fetchone()
        state = {"mastery": {}, "last": {}, "results": {}, "attempts": [], "fails": row["fails"] if row else 0}
        for r in conn.execute(
            "SELECT topic_id, p, last_at, correct_count, total_count FROM mastery WHERE username = ?", (username,)
        ):
            state["mastery"][r["topic_id"]] = r["p"]
            state["last"][r["topic_id"]] = datetime.fromisoformat(r["last_at"])
            state["results"][r["topic_id"]] = {"correct": r["correct_count"], "total": r["total_count"]}
        state["attempts"] = [
            datetime.fromisoformat(r["created_at"])
            for r in conn.execute("SELECT created_at FROM attempts WHERE username = ? ORDER BY id", (username,))
        ]
        return state

    def user_state(self, username: str) -> dict:
        """Стан студента: mastery, last, results, attempts, fails (формат, який очікують модулі аналізу)."""
        with self._conn() as conn:
            return self._state(conn, username)

    def all_states(self) -> dict:
        """Стани всіх студентів (без викладачів): {username: state}."""
        with self._conn() as conn:
            names = [r["username"] for r in conn.execute(
                "SELECT username FROM users WHERE role = 'student' ORDER BY username")]
            return {n: self._state(conn, n) for n in names}
