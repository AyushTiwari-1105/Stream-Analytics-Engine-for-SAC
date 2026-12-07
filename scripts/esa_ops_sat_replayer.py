import argparse
import csv
import json
import math
import os
import random
import statistics
import time
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass
from typing import Dict, List, Tuple


@dataclass
class TelemetryRow:
    timestamp: str
    values: Dict[str, float]
    real_esa_anomaly: int  # 0 = nominal, 1 = labelled ESA anomaly


def load_esa_ops_sat_csv(csv_path: str) -> Tuple[List[str], List[TelemetryRow]]:
    """
    Loads an ESA OPS-SAT CSV file chronologically while preserving its exact
    telemetry column names (e.g., skew, kurtosis, n_peaks).
    """
    rows: List[TelemetryRow] = []
    with open(csv_path, mode="r", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames:
            raise ValueError(f"CSV file {csv_path} has no headers.")

        label_col = next(
            (c for c in reader.fieldnames if c.lower() in {"anomaly", "label", "is_anomaly"}),
            None,
        )
        time_col = next(
            (c for c in reader.fieldnames if "time" in c.lower() or "date" in c.lower()),
            None,
        )

        ignored = {label_col, time_col, "segment", "channel", "id", "train"}
        feature_cols = [c for c in reader.fieldnames if c not in ignored]
        if len(feature_cols) < 1:
            raise ValueError(f"CSV must contain at least 1 numeric telemetry column. Found: {reader.fieldnames}")

        for idx, raw_row in enumerate(reader):
            try:
                vals = {col: float(raw_row[col]) for col in feature_cols}
                label = int(float(raw_row[label_col])) if label_col and raw_row.get(label_col) else 0
                ts = raw_row[time_col] if time_col and raw_row.get(time_col) else str(idx)
                rows.append(TelemetryRow(ts, vals, 1 if label > 0 else 0))
            except (ValueError, TypeError):
                continue

    return feature_cols, rows


def generate_synthetic_orbital_stream(num_samples: int = 2000, seed: int = 42) -> Tuple[List[str], List[TelemetryRow]]:
    """
    Fallback LEO spacecraft housekeeping generator (90-minute sunlit/eclipse cycle)
    used when no local ESA OPS-SAT CSV path is supplied.
    """
    rng = random.Random(seed)
    feature_cols = ["battery_v", "obc_temp", "solar_i"]
    rows: List[TelemetryRow] = []
    for step in range(num_samples):
        orbital_phase = (2.0 * math.pi * step) / 90.0
        sunlit = math.sin(orbital_phase) > -0.2
        battery_v = 8.15 + 0.18 * math.sin(orbital_phase) + rng.gauss(0.0, 0.025)
        obc_temp = 23.0 + 3.5 * math.sin(orbital_phase - 0.4) + rng.gauss(0.0, 0.18)
        solar_i = (0.48 + 0.06 * math.cos(orbital_phase) + rng.gauss(0.0, 0.01)) if sunlit else max(0.0, rng.gauss(0.01, 0.003))
        rows.append(
            TelemetryRow(
                f"T+{step}s",
                {
                    "battery_v": round(battery_v, 4),
                    "obc_temp": round(obc_temp, 4),
                    "solar_i": round(solar_i, 4),
                },
                0,
            )
        )
    return feature_cols, rows


class SyntheticFaultInjector:
    """
    Applies controlled simulated telemetry faults dynamically across any schema keys.
    All synthetic faults are explicitly tagged in the audit log.
    """

    def __init__(
        self,
        mode: str,
        injection_rate: float,
        feature_cols: List[str],
        channel_stds: Dict[str, float],
        seed: int = 42,
    ):
        self.mode = mode
        self.injection_rate = injection_rate
        self.feature_cols = feature_cols
        self.channel_stds = channel_stds
        # Keys with len >= 7 retain >= 0.85 Levenshtein similarity after a 1-char bit-flip
        self.repairable_keys = [k for k in feature_cols if len(k) >= 7] or feature_cols
        self.rng = random.Random(seed)
        self.burst_remaining = 0

    def _flip_one_char(self, key: str) -> str:
        idx = self.rng.randint(1, max(1, len(key) - 2))
        replacement = "x" if key[idx] != "x" else "z"
        return key[:idx] + replacement + key[idx + 1:]

    def apply(self, row: TelemetryRow) -> Tuple[str, str, int]:
        """
        Returns: (payload_string, simulated_fault_type, synthetic_anomaly_flag)
        Note: KEY_BIT_FLIP is a recoverable structural mutation (expected to be
        auto-repaired by Stage 2 Levenshtein and routed to validated-telemetry).
        """
        base_dict = dict(row.values)

        if self.mode == "NONE":
            return json.dumps(base_dict), "NONE", 0

        # Handle active multi-frame burst drift
        if self.burst_remaining > 0:
            step_offset = 7 - self.burst_remaining
            self.burst_remaining -= 1
            ch0 = self.feature_cols[0]
            base_dict[ch0] = round(base_dict[ch0] - (1.4 * self.channel_stds[ch0] * step_offset), 6)
            if len(self.feature_cols) > 1:
                ch1 = self.feature_cols[1]
                base_dict[ch1] = round(base_dict[ch1] + (1.4 * self.channel_stds[ch1] * step_offset), 6)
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
            target_key = self.rng.choice(self.repairable_keys)
            mutated_key = self._flip_one_char(target_key)
            corrupted = json.dumps(base_dict).replace(f'"{target_key}"', f'"{mutated_key}"', 1)
            return corrupted, "SIM_KEY_BIT_FLIP", 0

        if chosen_fault == "SYNTAX_CORRUPTION":
            raw = json.dumps(base_dict)
            noise = "".join(self.rng.choice("!@#$%^&*~`|\\?<>") for _ in range(14))
            cut = min(12, max(2, len(raw) // 3))
            corrupted = raw[:cut] + noise + raw[cut + 3:]
            return corrupted, "SIM_SYNTAX_CORRUPTION", 1

        if chosen_fault == "ISOLATED_SPIKE":
            target_col = self.rng.choice(self.feature_cols)
            direction = self.rng.choice([-1.0, 1.0])
            spike = max(7.5 * self.channel_stds[target_col], 1.0)
            base_dict[target_col] = round(base_dict[target_col] + direction * spike, 6)
            return json.dumps(base_dict), "SIM_ISOLATED_SPIKE", 1

        if chosen_fault == "BURST_DRIFT":
            self.burst_remaining = 5
            ch0 = self.feature_cols[0]
            base_dict[ch0] = round(base_dict[ch0] - (1.4 * self.channel_stds[ch0]), 6)
            if len(self.feature_cols) > 1:
                ch1 = self.feature_cols[1]
                base_dict[ch1] = round(base_dict[ch1] + (1.4 * self.channel_stds[ch1]), 6)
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
        feature_cols, dataset = load_esa_ops_sat_csv(args.csv)
    else:
        print("No --csv provided; generating 2,000 synthetic orbital housekeeping frames.")
        feature_cols, dataset = generate_synthetic_orbital_stream(num_samples=2000, seed=args.seed)

    total = len(dataset)
    if total < 50:
        raise ValueError(f"Dataset too small ({total} rows) for 60/20/20 chronological split.")

    train_end = int(0.60 * total)
    val_end = int(0.80 * total)

    channel_stds: Dict[str, float] = {}
    for col in feature_cols:
        train_vals = [r.values[col] for r in dataset[:train_end]]
        std_val = statistics.stdev(train_vals) if len(train_vals) > 1 else 1.0
        channel_stds[col] = std_val if std_val > 1e-6 else 1.0

    injector = SyntheticFaultInjector(
        mode=args.mode,
        injection_rate=args.injection_rate,
        feature_cols=feature_cols,
        channel_stds=channel_stds,
        seed=args.seed,
    )
    sleep_interval = (1.0 / args.rate_hz) if args.rate_hz > 0 else 0.0

    print(
        f"Schema columns: {feature_cols} | SchemaVersion: {args.schema_version} | "
        f"Total: {total} | Train: {train_end} | Val: {val_end - train_end} | Test: {total - val_end}"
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
                payload = json.dumps(row.values)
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
    parser.add_argument("--schema-version", type=int, default=3)at
    parser.add_argument("--log-csv", type=str, default="replay_ground_truth.csv")
    parser.add_argument("--seed", type=int, default=42)

    run_replay(parser.parse_args())