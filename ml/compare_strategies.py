"""Порівняння стратегій рекомендацій на імітованих студентах.

УВАГА: студенти синтетичні. Модель «справжнього» студента (приховані знання, забування,
вплив передумов) відрізняється від BKT рекомендатора, але лишається припущенням автора,
тому результат показує поведінку стратегій за цих припущень, а не на реальних людях.

Стратегії:
  random  – випадкова тема щоразу;
  linear  – теми за порядком графа, перехід далі після 3 правильних відповідей поспіль,
            повторення не передбачене;
  ours    – app.recommender: BKT + граф передумов + повторення із забуванням.

Запуск:  python -m ml.compare_strategies [--students 400] [--days 45]
"""
import argparse
import json
import math
import random
from pathlib import Path

from app.courses import load_courses
from app.knowledge import update_mastery
from app.recommender import recommend

PER_DAY = 5                 # питань на день
BREAK = (30, 39)            # дні без занять (перерва)
P_SLIP, P_GUESS = 0.12, 0.25        # «справжні» параметри студента (не збігаються з BKT)
P_LEARN_OK, P_LEARN_NO = 0.05, 0.01  # засвоєння за практику: передумови відомі / невідомі
STRATEGIES = ["random", "linear", "ours"]


def topo_order(graph):
    order, seen = [], set()

    def visit(t):
        if t in seen:
            return
        seen.add(t)
        for r in graph.prerequisites(t):
            visit(r)
        order.append(t)
    for t in graph.topics:
        visit(t)
    return order


class Student:
    def __init__(self, graph, rng):
        self.g, self.rng = graph, rng
        self.known = {t: (not graph.prerequisites(t) and rng.random() < 0.1) for t in graph.topics}
        base = rng.uniform(3, 9)
        self.half = {t: base for t in graph.topics}

    def answer(self, t):
        ok = self.rng.random() < ((1 - P_SLIP) if self.known[t] else P_GUESS)
        if not self.known[t]:
            pre = all(self.known[r] for r in self.g.prerequisites(t))
            if self.rng.random() < (P_LEARN_OK if pre else P_LEARN_NO):
                self.known[t] = True
        return ok

    def end_of_day(self, practiced_ok):
        for t in self.g.topics:
            if self.known[t]:
                if t in practiced_ok:
                    self.half[t] = min(60.0, self.half[t] * 1.25)
                elif self.rng.random() < 1 - 0.5 ** (1 / self.half[t]):
                    self.known[t] = False

    def known_fraction(self):
        return sum(self.known.values()) / len(self.known)


def run_student(course, strategy, days, seed):
    g = course.graph
    rng = random.Random(seed)
    st = Student(g, rng)
    pick_rng = random.Random(seed + 1)
    order = topo_order(g)
    mastery, last_day = {}, {}
    cur, streak = 0, 0
    curve, first_full = [], None
    for day in range(days):
        practiced_ok = set()
        if not (BREAK[0] <= day <= BREAK[1]):
            for _ in range(PER_DAY):
                if strategy == "random":
                    t = pick_rng.choice(order)
                elif strategy == "linear":
                    t = order[min(cur, len(order) - 1)] if cur < len(order) else pick_rng.choice(order)
                else:
                    rec = recommend(g, mastery, {k: day - v for k, v in last_day.items()})
                    t = rec.topic_id if rec else pick_rng.choice(order)
                ok = st.answer(t)
                if ok:
                    practiced_ok.add(t)
                mastery[t] = update_mastery(mastery.get(t, 0.2), ok)
                last_day[t] = day
                if strategy == "linear":
                    streak = streak + 1 if ok else 0
                    if streak >= 3 and cur < len(order):
                        cur, streak = cur + 1, 0
        st.end_of_day(practiced_ok)
        f = st.known_fraction()
        curve.append(f)
        if first_full is None and f == 1.0:
            first_full = day + 1
    return curve, first_full


def compare(students=400, days=60, seed=2026):
    courses = load_courses(Path(__file__).resolve().parent.parent / "data" / "courses")
    result = {"students_per_course": students, "days": days, "per_day": PER_DAY,
              "break_days": list(BREAK), "strategies": {}}
    for name in STRATEGIES:
        curves, auc, final, full, before_break = [], [], [], [], []
        for ci, course in enumerate(courses.values()):
            for s in range(students):
                curve, ff = run_student(course, name, days, seed + 1000 * ci + 3 * s)
                curves.append(curve)
                auc.append(sum(curve) / days)
                final.append(curve[-1])
                before_break.append(curve[BREAK[0] - 1])
                full.append(ff)
        n = len(curves)
        mean_curve = [sum(c[d] for c in curves) / n for d in range(days)]
        done = [f for f in full if f is not None]
        sd = math.sqrt(sum((a - sum(auc) / n) ** 2 for a in auc) / (n - 1))
        result["strategies"][name] = {
            "mean_known_fraction": round(sum(auc) / n, 3),
            "ci95": round(1.96 * sd / math.sqrt(n), 3),
            "known_before_break": round(sum(before_break) / n, 3),
            "known_at_end": round(sum(final) / n, 3),
            "share_ever_full": round(len(done) / n, 3),
            "median_days_to_full": sorted(done)[len(done) // 2] if done else None,
            "curve": [round(x, 3) for x in mean_curve],
        }
    return result


def plot(result, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    names = {"random": "Випадкова", "linear": "Лінійна", "ours": "Запропонована"}
    fig, ax = plt.subplots(figsize=(7, 4))
    b0, b1 = result["break_days"]
    ax.axvspan(b0 + 1, b1 + 1, color="#eee", label="перерва")
    for k, v in result["strategies"].items():
        ax.plot(range(1, result["days"] + 1), v["curve"], label=names[k], lw=2)
    ax.set_xlabel("День"); ax.set_ylabel("Частка засвоєних тем (істинна)")
    ax.set_ylim(0, 1); ax.grid(alpha=.3); ax.legend()
    fig.tight_layout(); fig.savefig(path, dpi=200); plt.close(fig)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--students", type=int, default=400)
    ap.add_argument("--days", type=int, default=60)
    ap.add_argument("--out-dir", default="models")
    a = ap.parse_args()
    res = compare(a.students, a.days)
    out = Path(a.out_dir); out.mkdir(exist_ok=True)
    (out / "strategy_comparison.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        plot(res, out / "strategy_comparison.png")
    except ImportError:
        print("matplotlib не встановлено — графік пропущено")
    for k, v in res["strategies"].items():
        print(f"{k:7s} середня частка {v['mean_known_fraction']:.3f} ±{v['ci95']:.3f} | "
              f"до перерви {v['known_before_break']:.3f} | у кінці {v['known_at_end']:.3f} | "
              f"колись усе: {v['share_ever_full']:.0%} (медіана дня {v['median_days_to_full']})")


if __name__ == "__main__":
    main()
