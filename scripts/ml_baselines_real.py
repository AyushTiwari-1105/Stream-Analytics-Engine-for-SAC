import csv
import json
import random
import time
import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.svm import OneClassSVM
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import precision_recall_fscore_support, average_precision_score

CSV_PATH = r"E:\Coding\stream-analytics\scripts\ops_sat_prepared.csv"
TRAIN_COUNT = 1273
SEED = 42
FEATURES = ["battery_v", "obc_temp", "solar_i"]


def load_prepared_stream(csv_path: str, mixed_mode: bool = False, injection_rate: float = 0.06):
    rng = random.Random(SEED)
    records = []
    with open(csv_path, mode="r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for idx, row in enumerate(reader):
            split = "TRAIN" if idx < TRAIN_COUNT else "EVAL"
            payload = {
                "battery_v": float(row["battery_v"]),
                "obc_temp": float(row["obc_temp"]),
                "solar_i": float(row["solar_i"]),
            }
            raw_str = json.dumps(payload)
            is_anom = int(float(row["anomaly"])) == 1

            if mixed_mode and split == "EVAL" and not is_anom and rng.random() < injection_rate:
                fault = rng.choice(["ZSCORE_SPIKE", "SYNTAX_CORRUPT", "KEY_BITFLIP"])
                if fault == "ZSCORE_SPIKE":
                    payload["battery_v"] = round(payload["battery_v"] + rng.choice([-12.0, 12.0]), 6)
                    raw_str = json.dumps(payload)
                    is_anom = True
                elif fault == "SYNTAX_CORRUPT":
                    raw_str = raw_str[:-5] + "!@#$corrupt"
                    is_anom = True
                elif fault == "KEY_BITFLIP":
                    val = payload.pop("battery_v")
                    payload["batterx_v"] = val
                    raw_str = json.dumps(payload)
                    # Key-only bit-flip should be repaired rather than alerted
                    is_anom = False

            records.append({"split": split, "raw": raw_str, "is_anomaly": is_anom})
    return records


def parse_tabular_strict(raw_str: str):
    """Standard ML feature extractor: fails on broken JSON or mutated dictionary keys."""
    try:
        obj = json.loads(raw_str)
        if not isinstance(obj, dict):
            return None
        vals = []
        for k in FEATURES:
            if k not in obj or not isinstance(obj[k], (int, float)):
                return None
            vals.append(float(obj[k]))
        return vals
    except Exception:
        return None


def evaluate_suite(title: str, records: list[dict]):
    train_recs = [r for r in records if r["split"] == "TRAIN"]
    eval_recs = [r for r in records if r["split"] == "EVAL"]

    X_train = np.array([parse_tabular_strict(r["raw"]) for r in train_recs])
    scaler = StandardScaler().fit(X_train)
    X_train_scaled = scaler.transform(X_train)

    y_true = np.array([1 if r["is_anomaly"] else 0 for r in eval_recs])
    parsed_eval = [parse_tabular_strict(r["raw"]) for r in eval_recs]
    valid_mask = np.array([p is not None for p in parsed_eval])
    X_eval_valid = scaler.transform(np.array([p for p in parsed_eval if p is not None]))

    models = {
        "Static Z-Score (|Z| > 4.5)": None,
        "Isolation Forest": IsolationForest(n_estimators=150, contamination=0.10, random_state=SEED).fit(X_train_scaled),
        "One-Class SVM (RBF)": OneClassSVM(kernel="rbf", nu=0.10, gamma="scale").fit(X_train_scaled),
    }

    print(f"\n=== {title} (Eval={len(eval_recs)}, Unparsed/Schema-Dropped={np.sum(~valid_mask)}) ===")
    print(f"{'Model':<28} {'Prec':>8} {'Recall':>8} {'F1':>8} {'PR-AUC':>8} {'Infer(ms/ev)':>13}")
    print("-" * 77)

    for name, clf in models.items():
        t0 = time.perf_counter()
        y_pred = np.zeros(len(eval_recs), dtype=int)
        y_scores = np.zeros(len(eval_recs), dtype=float)

        if clf is None:
            max_z = np.max(np.abs(X_eval_valid), axis=1)
            y_pred[valid_mask] = (max_z > 4.5).astype(int)
            y_scores[valid_mask] = max_z
        else:
            raw_pred = clf.predict(X_eval_valid)
            y_pred[valid_mask] = (raw_pred == -1).astype(int)
            y_scores[valid_mask] = -clf.decision_function(X_eval_valid)

        infer_ms = ((time.perf_counter() - t0) * 1000.0) / len(eval_recs)
        prec, rec, f1, _ = precision_recall_fscore_support(y_true, y_pred, average="binary", zero_division=0)
        pr_auc = average_precision_score(y_true, y_scores)
        print(f"{name:<28} {prec:>8.4f} {rec:>8.4f} {f1:>8.4f} {pr_auc:>8.4f} {infer_ms:>13.4f}")


if __name__ == "__main__":
    evaluate_suite("EXPERIMENT A: PURE REAL ESA OPS-SAT", load_prepared_stream(CSV_PATH, mixed_mode=False))
    evaluate_suite("EXPERIMENT B: REAL ESA OPS-SAT + MIXED CORRUPTION", load_prepared_stream(CSV_PATH, mixed_mode=True))