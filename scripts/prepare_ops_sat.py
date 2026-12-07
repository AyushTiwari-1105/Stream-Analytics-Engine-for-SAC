import csv
import random
import sys

SEED = 42
FEATURE_COLS = ["skew", "kurtosis", "n_peaks"]


def main():
    in_path = sys.argv[1] if len(sys.argv) > 1 else r"E:\Coding\stream-analytics\scripts\dataset.csv"
    out_path = sys.argv[2] if len(sys.argv) > 2 else r"E:\Coding\stream-analytics\scripts\ops_sat_prepared.csv"

    train_rows = []
    eval_nom_rows = []
    eval_anom_rows = []

    with open(in_path, mode="r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            try:
                rec = {
                    "skew": round(float(row["skew"]), 6),
                    "kurtosis": round(float(row["kurtosis"]), 6),
                    "n_peaks": round(float(row["n_peaks"]), 6),
                    "anomaly": int(float(row["anomaly"])),
                }
            except (ValueError, KeyError):
                continue

            is_train = int(float(row.get("train", 0))) == 1
            if rec["anomaly"] == 1:
                eval_anom_rows.append(rec)
            elif is_train:
                train_rows.append(rec)
            else:
                eval_nom_rows.append(rec)

    rng = random.Random(SEED)
    rng.shuffle(train_rows)
    eval_pool = eval_nom_rows + eval_anom_rows
    rng.shuffle(eval_pool)

    combined = []
    for idx, rec in enumerate(train_rows + eval_pool):
        combined.append({
            "timestamp": idx,
            "skew": rec["skew"],
            "kurtosis": rec["kurtosis"],
            "n_peaks": rec["n_peaks"],
            "anomaly": rec["anomaly"],
        })

    fieldnames = ["timestamp", "skew", "kurtosis", "n_peaks", "anomaly"]
    with open(out_path, mode="w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(combined)

    print(
        f"Prepared {len(combined)} rows with original columns {FEATURE_COLS} "
        f"(TRAIN={len(train_rows)}, EVAL_NOM={len(eval_nom_rows)}, EVAL_ANOM={len(eval_anom_rows)})"
    )
    print(f"Saved to {out_path}")


if __name__ == "__main__":
    main()