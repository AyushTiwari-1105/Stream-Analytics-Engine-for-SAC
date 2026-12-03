package com.college.stream_analytics.analytics.stream;

public record TelemetryEvaluationResult(
        String eventId,
        String eventType,
        int schemaVersion,
        long ingestedAtEpochMs,
        long detectedAtEpochMs,
        long detectionLatencyMs,
        boolean anomaly,
        boolean validJson,
        boolean repairedKey,
        String primaryTrigger,
        double observedEntropy,
        double s1EntropyScore,
        double s2LevenshteinScore,
        double s3ZScore,
        double rawMaxAbsZ,
        double hybridScore,
        String payloadJson
) {}