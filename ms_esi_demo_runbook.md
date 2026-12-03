# MS-ESI Telemetry Anomaly Detection — Live Demo Command Runbook

This runbook contains the complete set of PowerShell, Python, Docker Kafka, and PostgreSQL commands required to reset, run, and evaluate the MS-ESI streaming pipeline during a live demonstration.

---

## 1. Full Pipeline Reset (Run Before Every Demo)

> **Important:** Stop Spring Boot (`Ctrl + C`) first so the Kafka Streams consumer group releases its lock on the RocksDB state store before deleting internal topics.

```powershell
# 1. Auto-delete Kafka Streams internal changelog & repartition topics
docker exec analytics_kafka /opt/kafka/bin/kafka-topics.sh --list --bootstrap-server localhost:9092 |
  Where-Object { $_ -match "changelog|repartition" } |
  ForEach-Object {
    Write-Host "Deleting internal topic: $_"
    docker exec analytics_kafka /opt/kafka/bin/kafka-topics.sh --delete --topic $_ --bootstrap-server localhost:9092
  }

# 2. Delete local RocksDB state directories
Remove-Item -Recurse -Force ".\kafka-streams-state" -ErrorAction SilentlyContinue
Remove-Item -Recurse -Force "\tmp\kafka-streams-ms-esi" -ErrorAction SilentlyContinue

# 3. Clear PostgreSQL sink tables (keeps event_schemas intact)
docker exec -it analytics_postgres psql -U postgres -d analytics_db -c "TRUNCATE TABLE validated_telemetry, anomaly_alerts RESTART IDENTITY;"
```

### Verify Clean Kafka Topic State
Confirm that only `raw-events`, `validated-telemetry`, `anomaly-alerts`, and `__consumer_offsets` remain:

```powershell
docker exec analytics_kafka /opt/kafka/bin/kafka-topics.sh --list --bootstrap-server localhost:9092
```

---

## 2. Start Backend & Prepare ESA OPS-SAT Dataset

### Start the Spring Boot + Kafka Streams Engine
Run from the project root (`E:\Coding\stream-analytics`):

```powershell
mvn spring-boot:run
```
*Wait until the console logs `ms-esi-telemetry-engine` transitioning from `REBALANCING` to `RUNNING` before streaming telemetry.*

### Reshape the Raw ESA OPS-SAT CSV (Optional)
Run from `E:\Coding\stream-analytics\scripts` (only required if regenerating `ops_sat_prepared.csv` from `dataset.csv`):

```powershell
python prepare_ops_sat.py dataset.csv ops_sat_prepared.csv
```

---

## 3. Live Streaming Benchmarks & Scoring

Run all scripts from `E:\Coding\stream-analytics\scripts`. Perform a **Full Pipeline Reset** (Section 1) and restart Spring Boot between experiments so rows do not accumulate across runs.

### Experiment A — Real ESA OPS-SAT Pure Anomalies (`--mode NONE`)
Evaluates MS-ESI strictly on authentic spacecraft anomalies (`F1 ≈ 0.8282`):

```powershell
python esa_ops_sat_replayer.py --csv ops_sat_prepared.csv --mode NONE --rate-hz 200 --log-csv real_esa_pure_gt.csv
python demo_scorecard.py real_esa_pure_gt.csv
```

### Experiment B — Real ESA OPS-SAT + Mixed Radiation Corruption (`--mode MIXED_BENCHMARK`)
Evaluates MS-ESI on authentic spacecraft channels combined with bit-flipped keys, syntax noise, and sensor spikes (`F1 ≈ 0.8581`, auto-repairs mutated keys):

```powershell
python esa_ops_sat_replayer.py --csv ops_sat_prepared.csv --mode MIXED_BENCHMARK --injection-rate 0.06 --rate-hz 200 --log-csv real_esa_mixed_gt.csv
python demo_scorecard.py real_esa_mixed_gt.csv
```

### Experiment C — Synthetic 2,000-Frame Orbital Cycle Benchmark (Standalone)
Runs the built-in 90-step sunlit/eclipse orbital simulator with no external CSV dependency (`F1 = 1.0000`):

```powershell
python esa_ops_sat_replayer.py --mode MIXED_BENCHMARK --injection-rate 0.08 --rate-hz 200 --log-csv benchmark_ground_truth.csv
python demo_scorecard.py benchmark_ground_truth.csv
```

### Offline ML Baselines Comparison (Isolation Forest, One-Class SVM, Static Z-Score)
Generates the side-by-side comparison table on the exact same `60/20/20` ESA OPS-SAT split:

```powershell
python ml_baselines_real.py
```

---

## 4. PostgreSQL Verification Queries

### Check Row Count Split Between Sinks
```powershell
docker exec -it analytics_postgres psql -U postgres -d analytics_db -c "SELECT 'validated_telemetry' AS sink, COUNT(*) FROM validated_telemetry UNION ALL SELECT 'anomaly_alerts' AS sink, COUNT(*) FROM anomaly_alerts;"
```

### Inspect Trigger Breakdown, Auto-Repaired Keys, and Mean Latency
```powershell
docker exec -it analytics_postgres psql -U postgres -d analytics_db -c "SELECT 'validated_telemetry' AS sink, status_note AS category, COUNT(*) AS frames, ROUND(AVG(detection_latency_ms)::numeric, 2) AS avg_ms FROM validated_telemetry GROUP BY status_note UNION ALL SELECT 'anomaly_alerts' AS sink, primary_trigger AS category, COUNT(*) AS frames, ROUND(AVG(detection_latency_ms)::numeric, 2) AS avg_ms FROM anomaly_alerts GROUP BY primary_trigger ORDER BY sink DESC, frames DESC;"
```

### View Auto-Repaired JSON Payloads Rescued by Stage 2
```powershell
docker exec -it analytics_postgres psql -U postgres -d analytics_db -c "SELECT event_id, status_note, payload_json FROM validated_telemetry WHERE status_note = 'KEY_REPAIRED' LIMIT 10;"
```

---

## 5. Live Kafka Topic Inspection (Optional Terminal Tail)

Open two separate terminals during the demo to display real-time stream routing:

```powershell
# Terminal 1: Watch real-time anomaly alerts
docker exec -it analytics_kafka /opt/kafka/bin/kafka-console-consumer.sh --bootstrap-server localhost:9092 --topic anomaly-alerts

# Terminal 2: Watch real-time validated & auto-repaired telemetry
docker exec -it analytics_kafka /opt/kafka/bin/kafka-console-consumer.sh --bootstrap-server localhost:9092 --topic validated-telemetry
```