import csv
import random
import sys
from collections import defaultdict

SEED = 42
PREFERRED_CHANNELS = ["CADC0872", "CADC0873", "CADC0874"]
METADATA_COLS = {
    "anomaly", "label", "train", "segment", "channel",
    "sampling", "duration", "len", "id", "index", "timestamp"
}


def load_long_format(rows: list[dict], fieldnames: list[str]) -> list[dict]:
    by_channel_nom = defaultdict(list)
    by_channel_anom = defaultdict(list)

    seg_points = defaultdict(list)
    seg_meta = {}
    for r in rows:
        ch = r["channel"].strip()
        seg = r["segment"].strip()
        anom = int(float(r["anomaly"]))
        ts = r["timestamp"].strip()
        val = float(r["value"])
        seg_points[(ch, seg)].append((ts, val))
        seg_meta[(ch, seg)] = anom

    for (ch, seg), pts in seg_points.items():
        pts.sort(key=lambda x: x[0])
        if seg_meta[(ch, seg)] == 0:
            by_channel_nom[ch].append(pts)
        else:
            by_channel_anom[ch].append(pts)

    eligible = [
        ch for ch in by_channel_nom
        if len(by_channel_nom[ch]) >= 5 and len(by_channel_anom[ch]) >= 2
    ]
    if all(ch in eligible for ch in PREFERRED_CHANNELS):
        chosen = PREFERRED_CHANNELS
    else:
        eligible.sort(key=lambda c: len(by_channel_nom[c]) + len(by_channel_anom[c]), reverse=True)
        chosen = eligible[:3]

    if len(chosen) < 3:
        raise ValueError(f"Found fewer than 3 multi-class channels in CSV: {chosen}")

    print(f"Selected ESA OPS-SAT channels -> battery_v={chosen[0]}, obc_temp={chosen[1]}, solar_i={chosen[2]}")

    rng = random.Random(SEED)
    for ch in chosen:
        rng.shuffle(by_channel_nom[ch])
        rng.shuffle(by_channel_anom[ch])

    def flatten_segments(seg_lists_per_ch: list[list[list[tuple]]], label: int) -> list[dict]:
        streams = [[pt for seg in seg_list for pt in seg] for seg_list in seg_lists_per_ch]
        min_len = min(len(s) for s in streams)
        return [
            {
                "timestamp": streams[0][i][0],
                "battery_v": round(streams[0][i][1], 6),
                "obc_temp": round(streams[1][i][1], 6),
                "solar_i": round(streams[2][i][1], 6),
                "anomaly": label,
            }
            for i in range(min_len)
        ]

    nom_rows = flatten_segments([by_channel_nom[ch] for ch in chosen], 0)
    anom_rows = flatten_segments([by_channel_anom[ch] for ch in chosen], 1)

    rng.shuffle(nom_rows)
    nom_rows = nom_rows[:1700]
    anom_rows = anom_rows[:423]

    train_cut = 1273
    train_part = nom_rows[:train_cut]
    eval_pool = nom_rows[train_cut:] + anom_rows
    rng.shuffle(eval_pool)

    combined = train_part + eval_pool
    print(f"Prepared {len(combined)} frames (TRAIN clean={len(train_part)}, EVAL nom={len(nom_rows) - train_cut}, EVAL real_anom={len(anom_rows)})")
    return combined


def load_wide_or_segment_format(rows: list[dict], fieldnames: list[str]) -> list[dict]:
    lower_map = {c.lower(): c for c in fieldnames}
    anom_col = next(c for c in fieldnames if "anom" in c.lower() or "label" in c.lower())
    train_col = lower_map.get("train")
    ts_col = next((c for c in fieldnames if "time" in c.lower() or "ts" in c.lower()), None)

    # Prefer scale-invariant waveform features across multi-channel ESA segments
    preferred_features = ["skew", "kurtosis", "n_peaks", "diff_peaks", "std", "mean"]
    chosen_cols = [lower_map[f] for f in preferred_features if f in lower_map][:3]

    if len(chosen_cols) < 3:
        for c in fieldnames:
            if c.lower() in METADATA_COLS or c in chosen_cols:
                continue
            try:
                float(rows[0][c])
                chosen_cols.append(c)
            except (ValueError, TypeError):
                continue
            if len(chosen_cols) == 3:
                break

    print(f"Mapped ESA telemetry features -> battery_v={chosen_cols[0]}, obc_temp={chosen_cols[1]}, solar_i={chosen_cols[2]} (label={anom_col})")

    rng = random.Random(SEED)
    train_part = []
    eval_nom = []
    eval_anom = []

    for idx, r in enumerate(rows):
        try:
            label = int(float(r[anom_col]))
            v0 = round(float(r[chosen_cols[0]]), 6)
            v1 = round(float(r[chosen_cols[1]]), 6)
            v2 = round(float(r[chosen_cols[2]]), 6)
        except (ValueError, TypeError):
            continue

        rec = {
            "timestamp": r[ts_col] if ts_col else str(idx),
            "battery_v": v0,
            "obc_temp": v1,
            "solar_i": v2,
            "anomaly": label,
        }

        is_train_flag = (int(float(r[train_col])) == 1) if train_col else False
        if is_train_flag and label == 0:
            train_part.append(rec)
        elif label == 1:
            eval_anom.append(rec)
        else:
            eval_nom.append(rec)

    # Fallback if CSV had no explicit 'train' column
    if not train_part:
        rng.shuffle(eval_nom)
        cut = int(0.75 * len(eval_nom))
        train_part = eval_nom[:cut]
        eval_nom = eval_nom[cut:]
    else:
        rng.shuffle(train_part)

    eval_pool = eval_nom + eval_anom
    rng.shuffle(eval_pool)

    combined = train_part + eval_pool
    print(f"Prepared {len(combined)} frames (TRAIN clean={len(train_part)}, EVAL nom={len(eval_nom)}, EVAL real_anom={len(eval_anom)})")
    return combined


def main():
    in_path = sys.argv[1] if len(sys.argv) > 1 else r"E:\Coding\stream-analytics\scripts\dataset.csv"
    out_path = sys.argv[2] if len(sys.argv) > 2 else r"E:\Coding\stream-analytics\scripts\ops_sat_prepared.csv"

    with open(in_path, mode="r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        fieldnames = reader.fieldnames or []
        rows = list(reader)

    lower_fields = {c.lower() for c in fieldnames}
    if {"channel", "value", "anomaly"}.issubset(lower_fields):
        prepared = load_long_format(rows, fieldnames)
    else:
        prepared = load_wide_or_segment_format(rows, fieldnames)

    with open(out_path, mode="w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["timestamp", "battery_v", "obc_temp", "solar_i", "anomaly"])
        writer.writeheader()
        writer.writerows(prepared)

    print(f"Saved prepared dataset to {out_path}")


if __name__ == "__main__":
    main()