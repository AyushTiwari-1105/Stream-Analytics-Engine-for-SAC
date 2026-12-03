import csv
import subprocess
import statistics
import sys

GROUND_TRUTH_CSV = sys.argv[1] if len(sys.argv) > 1 else r"E:\Coding\stream-analytics\scripts\real_esa_pure_gt.csv"
POSTGRES_CONTAINER = "mydatabase"
DB_USER = "user"
DB_NAME = "user"


def query_postgres(sql: str) -> list[list[str]]:
    cmd = [
        "docker", "exec", POSTGRES_CONTAINER,
        "psql", "-U", DB_USER, "-d", DB_NAME,
        "-t", "-A", "-F", "\t", "-c", sql
    ]
    out = subprocess.check_output(cmd, text=True).strip()
    if not out:
        return []
    return [line.split("\t") for line in out.splitlines() if line.strip()]


def detect_label_columns(fieldnames: list[str]) -> tuple[str | None, str | None]:
    ignore = {"event_id", "eventid", "event_type", "eventtype", "split", "timestamp", "payload", "payload_json"}
    flag_col = None
    fault_col = None
    for col in fieldnames:
        low = col.strip().lower()
        if low in ignore:
            continue
        if any(k in low for k in ("anom", "label", "truth", "target", "corrupt", "is_inj")):
            flag_col = col
        elif any(k in low for k in ("fault", "inject", "mode", "kind", "class", "category")):
            fault_col = col
    return flag_col, fault_col


def main():
    gt_rows = {}
    with open(GROUND_TRUTH_CSV, mode="r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        fieldnames = reader.fieldnames or []
        flag_col, fault_col = detect_label_columns(fieldnames)

        for row in reader:
            eid = (row.get("event_id") or row.get("eventId") or "").strip()
            if not eid:
                continue
            split = (row.get("split") or "").strip().upper()
            fault_val = (row.get(fault_col) if fault_col else "").strip().upper()
            flag_val = (row.get(flag_col) if flag_col else "").strip().lower()

            clean_tokens = {"", "0", "false", "no", "none", "nominal", "clean", "normal"}
            is_anom = (flag_val not in clean_tokens) or (fault_val.lower() not in clean_tokens)
            label_str = fault_val if fault_val else ("ANOMALY" if is_anom else "NONE")
            gt_rows[eid] = {"split": split, "fault": label_str, "is_anomaly": is_anom}

    alerts = {
        r[0]: {"trigger": r[1], "latency": float(r[2])}
        for r in query_postgres("SELECT event_id, primary_trigger, COALESCE(detection_latency_ms, 0) FROM anomaly_alerts;")
    }
    validated = {
        r[0]: {"status": r[1], "latency": float(r[2])}
        for r in query_postgres("SELECT event_id, status_note, COALESCE(detection_latency_ms, 0) FROM validated_telemetry;")
    }

    tp = fp = fn = tn = 0
    repaired_rescued = 0
    all_latencies = []
    steady_latencies = []

    for idx, (eid, info) in enumerate(gt_rows.items()):
        lat = None
        if eid in alerts:
            lat = alerts[eid]["latency"]
        elif eid in validated:
            lat = validated[eid]["latency"]
            if validated[eid]["status"] == "KEY_REPAIRED":
                repaired_rescued += 1

        if lat is not None:
            all_latencies.append(lat)
            if idx >= 100:  # Post-warmup steady state
                steady_latencies.append(lat)

        if info["split"] == "TRAIN":
            continue

        is_key_only = ("KEY" in info["fault"]) and ("SPIKE" not in info["fault"]) and ("SYNTAX" not in info["fault"])
        expected_alert = info["is_anomaly"] and not is_key_only
        predicted_alert = eid in alerts

        if expected_alert and predicted_alert:
            tp += 1
        elif not expected_alert and predicted_alert:
            fp += 1
        elif expected_alert and not predicted_alert:
            fn += 1
        else:
            tn += 1

    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0
    mean_lat = statistics.mean(all_latencies) if all_latencies else 0.0
    steady_mean = statistics.mean(steady_latencies) if steady_latencies else 0.0
    steady_p95 = sorted(steady_latencies)[int(0.95 * len(steady_latencies))] if steady_latencies else 0.0

    print("\n================ MS-ESI LIVE BENCHMARK SCORECARD ================")
    print(f"CSV Columns Detected  : {fieldnames} (flag={flag_col}, fault={fault_col})")
    print(f"Total Logged Frames   : {len(gt_rows)}")
    print(f"Validated Persisted   : {len(validated)} (Auto-Repaired Keys Rescued: {repaired_rescued})")
    print(f"Anomaly Alerts Fired  : {len(alerts)}")
    print("-----------------------------------------------------------------")
    print(f"Eval Confusion Matrix : TP={tp} | FP={fp} | FN={fn} | TN={tn}")
    print(f"Precision             : {precision:.4f}")
    print(f"Recall                : {recall:.4f}")
    print(f"F1-Score              : {f1:.4f}")
    print(f"Steady-State Latency  : Mean = {steady_mean:.2f} ms | P95 = {steady_p95:.2f} ms (All-Run Mean = {mean_lat:.2f} ms)")
    print("=================================================================\n")


if __name__ == "__main__":
    main()