import argparse
import csv
import json
import math
import os
import random
import time
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple


@dataclass
class TelemetryRow:
    timestamp: str
    battery_v: float
    obc_temp: float
    solar_i: float
    real_esa_anomaly: int  # 0 = nominal, 1 = labelled ESA anomaly


def load_esa_ops_sat_csv(csv_path: str) -> List[TelemetryRow]:
    """
    Loads an ESA OPS-SAT CSV file chronologically without shuffling.
    Supports either explicit keys (battery_v, obc_temp, solar_i) or maps
    the first three numeric telemetry columns automatically.
    """
    rows: List[TelemetryRow] = []
    with open(csv_path, mode="r", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames:
            raise ValueError(f"CSV file {csv_path} has no headers.")

        # Detect label column if present
        label_col = next(
            (c for c in reader.fieldnames if c.lower() in {"anomaly", "label", "is_anomaly"}),
            None,
        )
        time_col = next(
            (c for c in reader.fieldnames if "time" in c.lower() or "date" in c.lower()),
            None,
        )

        # Map target schema fields or pick first 3 numeric telemetry channels
        target_cols = ["battery_v", "obc_temp", "solar_i"]
        has_explicit_cols = all(c in reader.fieldnames for c in target_cols)

        numeric_candidates = [
            c for c in reader.fieldnames
            if c not in {label_col, time_col, "segment", "channel", "id"}
        ]

        for idx, raw_row in enumerate(reader):
            try:
                if has_explicit_cols:
                    b_v = float(raw_row["battery_v"])
                    temp = float(raw_row["obc_temp"])
                    s_i = float(raw_row["solar_i"])
                else:
                    if len(numeric_candidates) < 3:
                        raise ValueError("CSV must contain at least 3 numeric telemetry columns.")
                    b_v = float(raw_row[numeric_candidates[0]])
                    temp = float(raw_row[numeric_candidates[1]])
                    s_i = float(raw_row[numeric_candidates[2]])

                label = int(float(raw_row[label_col])) if label_col and raw_row.get(label_col) else 0
                ts = raw_row[time_col] if time_col and raw_row.get(time_col) else str(idx)
                rows.append(TelemetryRow(ts, b_v, temp, s_i, 1 if label > 0 else 0))
            except (ValueError, TypeError):
                continue

    return rows


def generate_synthetic_orbital_stream(num_samples: int = 2000, seed: int = 42) -> List[TelemetryRow]:
    """
    Fallback LEO spacecraft housekeeping generator (90-minute sunlit/eclipse cycle)
    used when no local ESA OPS-SAT CSV path is supplied.
    """
    rng = random.Random(seed)
    rows: List[TelemetryRow] = []
    for step in range(num_samples):
        orbital_phase = (2.0 * math.pi * step) / 90.0
        sunlit = math.sin(orbital_phase) > -0.2
        battery_v = 8.15 + 0.18 * math.sin(orbital_phase) + rng.gauss(0.0, 0.025)
        obc_temp = 23.0 + 3.5 * math.sin(orbital_phase - 0.4) + rng.gauss(0.0, 0.18)
        solar_i = (0.48 + 0.06 * math.cos(orbital_phase) + rng.gauss(0.0, 0.01)) if sunlit else max(0.0, rng.gauss(0.01, 0.003))
        rows.append(TelemetryRow(f"T+{step}s", round(battery_v, 4), round(obc_temp, 4), round(solar_i, 4), 0))
    return rows


class SyntheticFaultInjector:
    """
    Applies controlled simulated telemetry faults (Experiments 2-6).
    All synthetic faults are explicitly tagged in the audit log and must
    never be reported as confirmed physical radiation events.
    """

    def __init__(self, mode: str, injection_rate: float, seed: int = 42):
        self.mode = mode
        self.injection_rate = injection_rate
        self.rng = random.Random(seed)
        self.burst_remaining = 0

    def apply(self, row: TelemetryRow) -> Tuple[str, str, int]:
        """
        Returns: (payload_string, simulated_fault_type, synthetic_anomaly_flag)
        Note: KEY_BIT_FLIP is a recoverable structural mutation (expected to be
        auto-repaired by Stage 2 Levenshtein and routed to validated-telemetry).
        """
        base_dict = {
            "battery_v": row.battery_v,
            "obc_temp": row.obc_temp,
            "solar_i": row.solar_i,
        }

        if self.mode == "NONE":
            return json.dumps(base_dict), "NONE", 0

        # Handle active multi-frame burst drift (Experiment 3)
        if self.burst_remaining > 0:
            step_offset = 7 - self.burst_remaining
            self.burst_remaining -= 1
            base_dict["battery_v"] = round(row.battery_v - (0.65 * step_offset), 4)
            base_dict["obc_temp"] = round(row.obc_temp + (4.2 * step_offset), 4)
            return json.dumps(base_dict), "SIM_BURST_DRIFT", 1

        if self.rng.random() >= self.injection_rate:
            return json.dumps(base_dict), "NONE", 0

        chosen_fault = self.mode
        if self.mode == "MIXED_BENCHMARK":
            chosen_fault = self.rng.choice([
                "KEY_BIT_FLIP",
                "SYNTAX_CORRUPTION",
                "ISOLATED_SPIKE",
                "BURST_DRIFT",
            ])

        if chosen_fault == "KEY_BIT_FLIP":
            # Single-character bit-flip in JSON key -> tests Stage 2 Levenshtein auto-repair
            corrupted = json.dumps(base_dict).replace('"battery_v"', '"batterx_v"', 1)
            return corrupted, "SIM_KEY_BIT_FLIP", 0

        if chosen_fault == "SYNTAX_CORRUPTION":
            # High-entropy / broken JSON delimiter -> tests Stage 1 Shannon Entropy
            raw = json.dumps(base_dict)
            noise = "".join(self.rng.choice("!@#$%^&*~`|\\?<>") for _ in range(14))
            corrupted = raw[:12] + noise + raw[15:]
            return corrupted, "SIM_SYNTAX_CORRUPTION", 1

        if chosen_fault == "ISOLATED_SPIKE":
            # Single-frame +7 sigma numerical spike -> tests Experiment 2 & 5 Z-score
            direction = self.rng.choice([-1.0, 1.0])
            base_dict["battery_v"] = round(row.battery_v + direction * 3.85, 4)
            return json.dumps(base_dict), "SIM_ISOLATED_SPIKE", 1

        if chosen_fault == "BURST_DRIFT":
            # Start a 6-frame sustained drift -> tests Experiment 3 sequence drift
            self.burst_remaining = 5
            base_dict["battery_v"] = round(row.battery_v - 0.65, 4)
            base_dict["obc_temp"] = round(row.obc_temp + 4.2, 4)
            return json.dumps(base_dict), "SIM_BURST_DRIFT", 1

        return json.dumps(base_dict), "NONE", 0


def post_telemetry_frame(
    api_url: str,
    api_key: str,
    event_type: str,
    schema_version: int,
    event_id: str,
    payload: str,
) -> int:
    req = urllib.request.Request(
        url=api_url,
        data=payload.encode("utf-8"),
        method="POST",
        headers={
            "Content-Type": "text/plain",
            "X-API-Key": api_key,
            "X-Event-Type": event_type,
            "X-Schema-Version": str(schema_version),
            "X-Event-Id": event_id,
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception as e:
        print(f"[ERROR] Request failed for {event_id}: {e}")
        return 0


def run_replay(args: argparse.Namespace) -> None:
    if args.csv and os.path.exists(args.csv):
        print(f"Loading ESA OPS-SAT dataset from: {args.csv}")
        dataset = load_esa_ops_sat_csv(args.csv)
    else:
        print("No --csv provided; generating 2,000 synthetic orbital housekeeping frames.")
        dataset = generate_synthetic_orbital_stream(num_samples=2000, seed=args.seed)

    total = len(dataset)
    if total < 50:
        raise ValueError(f"Dataset too small ({total} rows) for 60/20/20 chronological split.")

    # Strict chronological 60/20/20 partition (prevents temporal leakage)
    train_end = int(0.60 * total)
    val_end = int(0.80 * total)

    injector = SyntheticFaultInjector(
        mode=args.mode,
        injection_rate=args.injection_rate,
        seed=args.seed,
    )
    sleep_interval = (1.0 / args.rate_hz) if args.rate_hz > 0 else 0.0

    print(
        f"Total frames: {total} | Train (0..{train_end - 1}): {train_end} | "
        f"Val ({train_end}..{val_end - 1}): {val_end - train_end} | "
        f"Test ({val_end}..{total - 1}): {total - val_end}"
    )

    with open(args.log_csv, mode="w", newline="", encoding="utf-8") as log_file:
        writer = csv.writer(log_file)
        writer.writerow([
            "sequence_idx",
            "split",
            "timestamp",
            "event_id",
            "real_esa_anomaly",
            "simulated_fault_type",
            "ground_truth_anomaly",
            "http_status",
        ])

        for idx, row in enumerate(dataset):
            if idx < train_end:
                split = "TRAIN"
                # Keep training split clean so RocksDB Welford & entropy baselines learn normal behavior
                payload = json.dumps({
                    "battery_v": row.battery_v,
                    "obc_temp": row.obc_temp,
                    "solar_i": row.solar_i,
                })
                fault_type = "NONE"
                syn_flag = 0
            elif idx < val_end:
                split = "VALIDATION"
                payload, fault_type, syn_flag = injector.apply(row)
            else:
                split = "TEST"
                payload, fault_type, syn_flag = injector.apply(row)

            ground_truth_anomaly = 1 if (row.real_esa_anomaly == 1 or syn_flag == 1) else 0
            event_id = f"{split.lower()}-{idx:06d}-{uuid.uuid4().hex[:8]}"

            status = post_telemetry_frame(
                api_url=args.api_url,
                api_key=args.api_key,
                event_type=args.event_type,
                schema_version=args.schema_version,
                event_id=event_id,
                payload=payload,
            )

            writer.writerow([
                idx,
                split,
                row.timestamp,
                event_id,
                row.real_esa_anomaly,
                fault_type,
                ground_truth_anomaly,
                status,
            ])

            if (idx + 1) % 250 == 0 or (idx + 1) == total:
                print(f"[{split}] Streamed {idx + 1}/{total} frames (last HTTP={status})")

            if sleep_interval > 0:
                time.sleep(sleep_interval)

    print(f"Replay complete. Ground-truth log saved to {args.log_csv}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="ESA OPS-SAT Chronological Replayer & Fault Injector")
    parser.add_argument("--csv", type=str, default="", help="Path to ESA OPS-SAT CSV file")
    parser.add_argument(
        "--mode",
        type=str,
        default="MIXED_BENCHMARK",
        choices=[
            "NONE",
            "KEY_BIT_FLIP",
            "SYNTAX_CORRUPTION",
            "ISOLATED_SPIKE",
            "BURST_DRIFT",
            "MIXED_BENCHMARK",
        ],
        help="Fault injection experiment mode",
    )
    parser.add_argument("--injection-rate", type=float, default=0.08, help="Fault injection probability (0.0 to 1.0)")
    parser.add_argument("--rate-hz", type=float, default=200.0, help="Streaming rate in frames/sec (0 = max speed)")
    parser.add_argument("--api-url", type=str, default="http://localhost:8080/api/v1/events")
    parser.add_argument("--api-key", type=str, default="file-server-secret-key-123")
    parser.add_argument("--event-type", type=str, default="OPS_SAT_HKTM")
    parser.add_argument("--schema-version", type=int, default=1)
    parser.add_argument("--log-csv", type=str, default="replay_ground_truth.csv")
    parser.add_argument("--seed", type=int, default=42)

    run_replay(parser.parse_args())