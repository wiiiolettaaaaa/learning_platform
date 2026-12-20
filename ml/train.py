"""Навчання моделі ризику відсіву (логістична регресія) на синтетичній вибірці.

Запуск (з кореня проєкту):
    python -m ml.train                     # синтетична вибірка -> models/dropout_logreg.json
    python -m ml.train --source db        # реальні логи з бази -> models/dropout_logreg_real.json
Потрібні scikit-learn і numpy: pip install -r requirements-ml.txt
Модель із суфіксом _real має пріоритет у застосунку (див. app/risk_model.py).
"""
import argparse
import json
from pathlib import Path

import numpy as np
from sklearn.ensemble import GradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, precision_score, recall_score, roc_auc_score
from sklearn.model_selection import GroupShuffleSplit
from sklearn.preprocessing import StandardScaler

from app.activity import ActivityStats, dropout_risk
from ml.simulate import FEATURES, HORIZON, generate

OUT = Path(__file__).parent.parent / "models"


def evaluate_and_export(X, y, groups, source, seed, out_dir, model_name, metrics_name):
    """Навчає логістичну регресію, рахує метрики на студентах, яких не було в навчанні, і експортує ваги."""
    X, y, groups = map(np.array, (X, y, groups))
    # Ділимо за студентами, щоб точки одного студента не потрапили і в train, і в test
    split = GroupShuffleSplit(n_splits=1, test_size=0.25, random_state=seed)
    train, test = next(split.split(X, y, groups))
    scaler = StandardScaler().fit(X[train])

    logreg = LogisticRegression(max_iter=1000).fit(scaler.transform(X[train]), y[train])
    gboost = GradientBoostingClassifier(random_state=seed).fit(X[train], y[train])

    p_lr = logreg.predict_proba(scaler.transform(X[test]))[:, 1]
    p_gb = gboost.predict_proba(X[test])[:, 1]
    p_rules = np.array([dropout_risk(ActivityStats(int(r[0]), int(r[1]), int(r[2]))) for r in X[test]])
    pred = (p_lr >= 0.5).astype(int)

    def auc(truth, score):
        return round(roc_auc_score(truth, score), 3) if len(set(truth)) == 2 else None

    # Складніший випадок «раннього попередження»: студент ще активний (<= 2 днів без спроб)
    active = X[test][:, 0] <= 2
    yt = y[test][active]
    early = {
        "early_rows": int(active.sum()),
        "early_positive_rate": round(float(yt.mean()), 3) if len(yt) else None,
        "early_auc_rules": auc(yt, p_rules[active]),
        "early_auc_logreg": auc(yt, p_lr[active]),
        "early_auc_gradient_boosting": auc(yt, p_gb[active]),
    }
    metrics = {
        "data": source,
        "horizon_days": HORIZON,
        "students": int(len(set(groups.tolist()))),
        "rows": int(len(y)),
        "test_rows": int(len(test)),
        "positive_rate": round(float(y.mean()), 3),
        "auc_rules": auc(y[test], p_rules),
        "auc_logreg": auc(y[test], p_lr),
        "auc_gradient_boosting": auc(y[test], p_gb),
        "logreg_accuracy": round(accuracy_score(y[test], pred), 3),
        "logreg_precision": round(precision_score(y[test], pred, zero_division=0), 3),
        "logreg_recall": round(recall_score(y[test], pred, zero_division=0), 3),
        **early,
        "logreg_coefficients": {f: round(float(c), 3) for f, c in zip(FEATURES, logreg.coef_[0])},
    }
    model = {
        "features": FEATURES,
        "mean": scaler.mean_.tolist(),
        "scale": scaler.scale_.tolist(),
        "coef": logreg.coef_[0].tolist(),
        "intercept": float(logreg.intercept_[0]),
        "note": f"Навчено на: {source}",
    }
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / model_name).write_text(json.dumps(model, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / metrics_name).write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")
    return metrics


def main(source="simulated", n_students=4000, seed=42, db_path=None, out_dir=OUT, min_rows=300):
    if source == "simulated":
        X, y, groups = generate(n_students, seed)
        metrics = evaluate_and_export(X, y, groups, "synthetic (ml/simulate.py)", seed, out_dir,
                                      "dropout_logreg.json", "metrics.json")
    else:
        from app.db import Database
        from ml.logs import build_dataset
        path = Path(db_path or Path(__file__).parent.parent / "data" / "app.db")
        if not path.exists():
            raise SystemExit(f"Файл бази не знайдено: {path}. Вкажіть шлях через --db.")
        db = Database(path)
        db.init()
        X, y, groups = build_dataset(db.all_attempts())
        if len(X) < min_rows or len(set(y)) < 2 or len(set(groups)) < 8:
            raise SystemExit(
                f"Замало даних для навчання: {len(X)} спостережень від {len(set(groups))} студентів "
                f"(потрібно щонайменше {min_rows} спостережень, 8 студентів і обидва класи). "
                "Спостереження з'являються, коли після відповіді минуло 14 діб і відомо, чи повернувся студент.")
        metrics = evaluate_and_export(X, y, groups, "real logs (database)", seed, out_dir,
                                      "dropout_logreg_real.json", "metrics_real.json")
    print(json.dumps(metrics, ensure_ascii=False, indent=2))
    return metrics


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Навчання моделі ризику відсіву")
    parser.add_argument("--source", choices=["simulated", "db"], default="simulated",
                        help="simulated: синтетична вибірка; db: реальні логи з бази даних")
    parser.add_argument("--db", help="шлях до SQLite (для --source db), за замовчуванням data/app.db")
    parser.add_argument("--out-dir", default=str(OUT), help="куди зберегти модель і метрики")
    parser.add_argument("--min-rows", type=int, default=300, help="мінімум спостережень для --source db")
    args = parser.parse_args()
    main(args.source, db_path=args.db, out_dir=args.out_dir, min_rows=args.min_rows)
