"""Побудова навчальної вибірки з реальних логів (таблиця attempts).

Для кожного студента беруться моменти спостереження через кожні `step_days` діб, починаючи
з `min_days` діб після першої спроби. У момент t ознаки обчислюються лише за відповідями ДО t
(так само, як це робить сервер у реальному часі), а мітка дорівнює 1, якщо протягом наступних
`horizon_days` діб студент не зробив жодної спроби. Моменти, для яких майбутнє ще не настало
(t + горизонт > now), пропускаються: мітка в них невідома.
"""
from bisect import bisect_left
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from app.knowledge import update_mastery
from ml.simulate import HORIZON


def build_dataset(attempts: list, now: datetime = None, horizon_days: int = HORIZON,
                  step_days: int = 3, min_days: int = 7):
    """attempts: [{username, topic_id, correct, created_at}]. Повертає (X, y, groups)."""
    now = now or datetime.now(timezone.utc)
    horizon = timedelta(days=horizon_days)
    by_user = defaultdict(list)
    for a in attempts:
        by_user[a["username"]].append(a)

    X, y, groups = [], [], []
    for gid, username in enumerate(sorted(by_user)):
        events = sorted(by_user[username], key=lambda a: a["created_at"])
        times = [e["created_at"] for e in events]
        t = times[0].replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=min_days)
        idx, streak, mastery = 0, 0, {}
        while t + horizon <= now:
            while idx < len(events) and times[idx] < t:       # додаємо відповіді, що були до моменту t
                e = events[idx]
                mastery[e["topic_id"]] = update_mastery(mastery.get(e["topic_id"], 0.2), e["correct"])
                streak = 0 if e["correct"] else streak + 1
                idx += 1
            if idx > 0:
                week_start = bisect_left(times, t - timedelta(days=7), 0, idx)
                X.append([
                    (t - times[idx - 1]).days,                 # дні без активності
                    streak,                                    # серія помилок
                    idx - week_start,                          # спроби за останні 7 діб
                    sum(mastery.values()) / len(mastery),      # середнє засвоєння
                ])
                no_future = idx >= len(events) or times[idx] >= t + horizon
                y.append(1 if no_future else 0)
                groups.append(gid)
            t += timedelta(days=step_days)
    return X, y, groups
