package com.college.stream_analytics.analytics.stream;

import com.college.stream_analytics.analytics.research.AnomalyMathUtils;
import com.college.stream_analytics.analytics.research.AnomalyMathUtils.ChannelState;
import com.college.stream_analytics.analytics.research.AnomalyMathUtils.StructuralInspectionResult;
import com.college.stream_analytics.analytics.research.AnomalyMathUtils.ZScoreEvaluation;
import com.college.stream_analytics.analytics.service.SchemaCacheService;
import org.apache.kafka.common.header.Header;
import org.apache.kafka.common.header.Headers;
import org.apache.kafka.streams.processor.api.FixedKeyProcessor;
import org.apache.kafka.streams.processor.api.FixedKeyProcessorContext;
import org.apache.kafka.streams.processor.api.FixedKeyRecord;
import org.apache.kafka.streams.state.KeyValueStore;

import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.util.Set;

public class MsEsiFixedKeyProcessor
        implements FixedKeyProcessor<String, String, TelemetryEvaluationResult> {

    private static final int ENTROPY_WARMUP_SAMPLES = 100;

    private final String stateStoreName;
    private final AnomalyMathUtils mathUtils;
    private final SchemaCacheService schemaCache;
    private final double w1Entropy;
    private final double w2Levenshtein;
    private final double w3ZScore;
    private final double hybridThreshold;
    private final double zScoreThreshold;

    private FixedKeyProcessorContext<String, TelemetryEvaluationResult> context;
    private KeyValueStore<String, ChannelState> stateStore;

    public MsEsiFixedKeyProcessor(
            String stateStoreName,
            AnomalyMathUtils mathUtils,
            SchemaCacheService schemaCache,
            double w1Entropy,
            double w2Levenshtein,
            double w3ZScore,
            double hybridThreshold,
            double zScoreThreshold) {
        this.stateStoreName = stateStoreName;
        this.mathUtils = mathUtils;
        this.schemaCache = schemaCache;
        this.w1Entropy = w1Entropy;
        this.w2Levenshtein = w2Levenshtein;
        this.w3ZScore = w3ZScore;
        this.hybridThreshold = hybridThreshold;
        this.zScoreThreshold = zScoreThreshold;
    }

    @Override
    public void init(FixedKeyProcessorContext<String, TelemetryEvaluationResult> context) {
        this.context = context;
        this.stateStore = context.getStateStore(stateStoreName);
    }

    @Override
    public void process(FixedKeyRecord<String, String> record) {
        String eventType = (record.key() != null && !record.key().isBlank()) ? record.key() : "UNKNOWN";
        String rawPayload = (record.value() != null) ? record.value() : "";

        int schemaVersion = readIntHeader(record.headers(), "X-Schema-Version", 1);
        String eventId = readStringHeader(record.headers(), "X-Event-Id", "unknown");
        long ingestedAtMs = readLongHeader(record.headers(), "X-Ingested-At", 0L);

        String stateKey = eventType + ":v" + schemaVersion;
        ChannelState state = stateStore.get(stateKey);
        if (state == null) {
            state = new ChannelState();
        }

        // Stage 1 (S1): Character-level Shannon Entropy on untouched payload
        double observedEntropy = mathUtils.calculateShannonEntropy(rawPayload);
        double s1Score = 0.0;
        if (state.entropyStats.count >= ENTROPY_WARMUP_SAMPLES) {
            double allowedSpread = Math.max(0.45, 3.0 * state.entropyStats.stdDev());
            s1Score = mathUtils.normalizeEntropyScore(
                    observedEntropy, state.entropyStats.mean, allowedSpread);
        }

        // Stage 2 (S2): Structural JSON inspection & Levenshtein key auto-repair
        Set<String> expectedKeys = schemaCache.getExpectedKeys(eventType, schemaVersion);
        StructuralInspectionResult structResult = mathUtils.inspectAndRepairJson(rawPayload, expectedKeys);

        // Stage 3 (S3): Welford rolling Z-score + symbolic sequence Levenshtein drift
        double s2Score;
        double s3Score;
        double rawMaxAbsZ;

        if (structResult.validJson() && !structResult.numericValues().isEmpty()) {
            ZScoreEvaluation zEval = mathUtils.evaluateZScores(
                    structResult.numericValues(), state, zScoreThreshold);
            s2Score = Math.min(1.0, Math.max(structResult.structuralScore(), zEval.sequenceDriftScore()));
            s3Score = zEval.normalizedZScore();
            rawMaxAbsZ = zEval.rawMaxAbsZ();
        } else if (!structResult.validJson()) {
            s2Score = 1.0;
            s3Score = 0.0;
            rawMaxAbsZ = 0.0;
        } else {
            s2Score = structResult.structuralScore();
            s3Score = 0.0;
            rawMaxAbsZ = 0.0;
        }

        // Hybrid Fusion
        double hybridScore = mathUtils.computeHybridScore(
                s1Score, s2Score, s3Score, w1Entropy, w2Levenshtein, w3ZScore);
        boolean isAnomaly = hybridScore >= hybridThreshold
                || !structResult.validJson()
                || (rawMaxAbsZ > zScoreThreshold);

        // Update entropy baseline only on clean, non-anomalous frames
        if (!isAnomaly && structResult.validJson()) {
            state.entropyStats.update(observedEntropy);
        }
        stateStore.put(stateKey, state);

        long detectedAtMs = Instant.now().toEpochMilli();
        long latencyMs = (ingestedAtMs > 0L) ? Math.max(0L, detectedAtMs - ingestedAtMs) : 0L;
        String trigger = resolveTrigger(isAnomaly, structResult, s1Score, s2Score, s3Score);

        TelemetryEvaluationResult result = new TelemetryEvaluationResult(
                eventId,
                eventType,
                schemaVersion,
                ingestedAtMs,
                detectedAtMs,
                latencyMs,
                isAnomaly,
                structResult.validJson(),
                structResult.repairedKey(),
                trigger,
                observedEntropy,
                s1Score,
                s2Score,
                s3Score,
                rawMaxAbsZ,
                hybridScore,
                structResult.payloadJson()
        );

        context.forward(record.withValue(result));
    }

    private String resolveTrigger(
            boolean isAnomaly,
            StructuralInspectionResult structResult,
            double s1, double s2, double s3) {
        if (!isAnomaly) {
            return structResult.repairedKey() ? "KEY_REPAIRED" : "NOMINAL";
        }
        if (!structResult.validJson()) {
            return "SYNTAX_CORRUPTION";
        }
        if (s1 >= s2 && s1 >= s3) return "ENTROPY_SPIKE";
        if (s2 >= s1 && s2 >= s3) return "SEQUENCE_OR_KEY_DRIFT";
        return "ZSCORE_VALUE_SPIKE";
    }

    private String readStringHeader(Headers headers, String key, String fallback) {
        Header header = headers.lastHeader(key);
        return (header != null && header.value() != null)
                ? new String(header.value(), StandardCharsets.UTF_8)
                : fallback;
    }

    private int readIntHeader(Headers headers, String key, int fallback) {
        try {
            return Integer.parseInt(readStringHeader(headers, key, String.valueOf(fallback)));
        } catch (NumberFormatException e) {
            return fallback;
        }
    }

    private long readLongHeader(Headers headers, String key, long fallback) {
        try {
            return Long.parseLong(readStringHeader(headers, key, String.valueOf(fallback)));
        } catch (NumberFormatException e) {
            return fallback;
        }
    }
}