"""Ризик відсіву: логістична регресія з ваг у models/dropout_logreg.json.

Модель навчається окремо (python -m ml.train), а тут використовується лише
формула sigmoid(w·x + b), тому під час роботи API бібліотеки ML не потрібні.
Якщо файлу моделі немає, використовується простий індикатор за правилами.
"""
import json
import math
from pathlib import Path

from .activity import ActivityStats, dropout_risk

MODELS_DIR = Path(__file__).parent.parent / "models"
REAL_MODEL = "dropout_logreg_real.json"    # навчена на реальних логах (ml.train --source db)
BASE_MODEL = "dropout_logreg.json"         # навчена на синтетичних даних


def load_model(models_dir: Path = MODELS_DIR):
    """Завантажує модель: спершу навчену на реальних логах, інакше синтетичну; None, якщо файлів немає."""
    for name in (REAL_MODEL, BASE_MODEL):
        try:
            return json.loads((Path(models_dir) / name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
    return None


MODEL = load_model()


def mean_mastery(mastery: dict) -> float:
    return sum(mastery.values()) / len(mastery) if mastery else 0.0


def _values(stats: ActivityStats, avg_mastery: float) -> list:
    return [stats.days_inactive, stats.fail_streak, stats.attempts_last_week, avg_mastery]


def _contributions(model: dict, values: list) -> list:
    """Внесок кожної ознаки в лог-шанси: coef * (x - mean) / scale."""
    return [c * (v - m) / (s or 1.0)
            for c, v, m, s in zip(model["coef"], values, model["mean"], model["scale"])]


def risk(stats: ActivityStats, avg_mastery: float, model=MODEL) -> float:
    """Ймовірність відсіву від 0 до 1 (моделлю або, за її відсутності, за правилами)."""
    if model is None:
        return dropout_risk(stats)
    z = model["intercept"] + sum(_contributions(model, _values(stats, avg_mastery)))
    z = max(-30.0, min(30.0, z))
    return round(1 / (1 + math.exp(-z)), 2)


def risk_factors(stats: ActivityStats, avg_mastery: float, model=MODEL) -> list:
    """Ознаки, відсортовані за внеском у ризик (найбільш підвищувальні першими)."""
    if model is None:
        return []
    pairs = zip(model["features"], _contributions(model, _values(stats, avg_mastery)))
    return sorted(((f, round(c, 3)) for f, c in pairs), key=lambda p: -p[1])


# «Здоровий» студент, з яким порівнюємо: щодня на зв'язку, без серії помилок, активний, із пристойним засвоєнням
HEALTHY = ActivityStats(days_inactive=0, fail_streak=0, attempts_last_week=8)
HEALTHY_MASTERY = 0.8
MIN_EFFECT = 0.03   # внески менші за цей поріг не показуємо
LOW_RISK = 0.3      # нижче цього ризику причини не потрібні

_LABELS = {
    "days_inactive": "Дні без практики",
    "fail_streak": "Серія помилок",
    "attempts_last_week": "Спроб за тиждень",
    "avg_mastery": "Середнє засвоєння",
}


def explain_risk(stats: ActivityStats, avg_mastery: float, model=MODEL, top: int = 3) -> list:
    """Причини ризику: наскільки він знизився б, якби ознака була як у «здорового» студента.

    Це контрфактичне пояснення: воно не залежить від складу навчальної вибірки й зрозуміле викладачеві
    («якби студент займався щодня, ризик був би нижчим на 60 %»). Повертає не більше `top` причин
    у порядку спадання впливу; якщо ризик низький (менше LOW_RISK), список порожній.
    """
    actual = risk(stats, avg_mastery, model)
    if actual < LOW_RISK:
        return []
    variants = {
        "days_inactive": (ActivityStats(HEALTHY.days_inactive, stats.fail_streak, stats.attempts_last_week), avg_mastery),
        "fail_streak": (ActivityStats(stats.days_inactive, HEALTHY.fail_streak, stats.attempts_last_week), avg_mastery),
        "attempts_last_week": (ActivityStats(stats.days_inactive, stats.fail_streak, HEALTHY.attempts_last_week), avg_mastery),
        "avg_mastery": (stats, HEALTHY_MASTERY),
    }
    values = {
        "days_inactive": str(stats.days_inactive),
        "fail_streak": str(stats.fail_streak),
        "attempts_last_week": str(stats.attempts_last_week),
        "avg_mastery": f"{avg_mastery:.0%}",
    }
    factors = []
    for feature, (alt_stats, alt_mastery) in variants.items():
        delta = round(actual - risk(alt_stats, alt_mastery, model), 2)
        if delta >= MIN_EFFECT:
            factors.append({"feature": feature, "text": f"{_LABELS[feature]}: {values[feature]}", "effect": delta})
    return sorted(factors, key=lambda f: -f["effect"])[:top]
