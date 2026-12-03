package com.college.stream_analytics.analytics.research;

import org.springframework.stereotype.Component;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;
import tools.jackson.databind.node.ObjectNode;

import java.util.*;

@Component
public class AnomalyMathUtils {

    private static final double KEY_REPAIR_SIMILARITY_THRESHOLD = 0.85;
    private static final int WELFORD_WARMUP_SAMPLES = 100;
    private static final int SYMBOL_WINDOW_LENGTH = 10;

    private final JsonMapper jsonMapper;

    public AnomalyMathUtils(JsonMapper jsonMapper) {
        this.jsonMapper = jsonMapper;
    }

    /**
     * Stage 1 (S1): Character-level Shannon Entropy H(X) over raw payload string.
     */
    public double calculateShannonEntropy(String input) {
        if (input == null || input.isEmpty()) {
            return 0.0;
        }
        Map<Character, Integer> freq = new HashMap<>();
        for (char c : input.toCharArray()) {
            freq.put(c, freq.getOrDefault(c, 0) + 1);
        }
        double entropy = 0.0;
        double len = input.length();
        for (int count : freq.values()) {
            double p = count / len;
            entropy -= p * (Math.log(p) / Math.log(2.0));
        }
        return entropy;
    }

    /**
     * Normalizes entropy drift |H_obs - H_baseline| into [0.0, 1.0].
     */
    public double normalizeEntropyScore(double observedEntropy, double baselineEntropy, double maxDeviation) {
        if (baselineEntropy <= 0.0) {
            return 0.0;
        }
        double diff = Math.abs(observedEntropy - baselineEntropy);
        return Math.min(1.0, diff / Math.max(0.1, maxDeviation));
    }

    /**
     * Stage 2 (S2): Levenshtein edit distance and normalized similarity in [0.0, 1.0].
     */
    public int calculateLevenshteinDistance(String s1, String s2) {
        int[][] dp = new int[s1.length() + 1][s2.length() + 1];
        for (int i = 0; i <= s1.length(); i++) dp[i][0] = i;
        for (int j = 0; j <= s2.length(); j++) dp[0][j] = j;

        for (int i = 1; i <= s1.length(); i++) {
            for (int j = 1; j <= s2.length(); j++) {
                int cost = (s1.charAt(i - 1) == s2.charAt(j - 1)) ? 0 : 1;
                dp[i][j] = Math.min(
                        Math.min(dp[i - 1][j] + 1, dp[i][j - 1] + 1),
                        dp[i - 1][j - 1] + cost
                );
            }
        }
        return dp[s1.length()][s2.length()];
    }

    public double normalizedLevenshteinSimilarity(String s1, String s2) {
        int maxLen = Math.max(s1.length(), s2.length());
        if (maxLen == 0) return 1.0;
        return 1.0 - ((double) calculateLevenshteinDistance(s1, s2) / maxLen);
    }

    /**
     * Parses raw JSON payload and attempts soft key repair using Levenshtein similarity >= 0.85.
     */
    public StructuralInspectionResult inspectAndRepairJson(String rawPayload, Set<String> expectedKeys) {
        try {
            JsonNode root = jsonMapper.readTree(rawPayload);
            if (!root.isObject()) {
                return new StructuralInspectionResult(false, false, 1.0, rawPayload, Map.of());
            }

            ObjectNode repairedNode = jsonMapper.createObjectNode();
            Map<String, Double> numericValues = new LinkedHashMap<>();
            boolean repairedAnyKey = false;
            double maxStructuralPenalty = 0.0;

            for (Map.Entry<String, JsonNode> entry : root.properties()) {
                String actualKey = entry.getKey();
                JsonNode val = entry.getValue();
                String resolvedKey = actualKey;

                if (!expectedKeys.isEmpty() && !expectedKeys.contains(actualKey)) {
                    String bestMatch = null;
                    double bestSim = 0.0;
                    for (String candidate : expectedKeys) {
                        double sim = normalizedLevenshteinSimilarity(actualKey, candidate);
                        if (sim > bestSim) {
                            bestSim = sim;
                            bestMatch = candidate;
                        }
                    }

                    if (bestMatch != null && bestSim >= KEY_REPAIR_SIMILARITY_THRESHOLD) {
                        resolvedKey = bestMatch;
                        repairedAnyKey = true;
                        maxStructuralPenalty = Math.max(maxStructuralPenalty, 1.0 - bestSim);
                    } else {
                        maxStructuralPenalty = 1.0;
                    }
                }

                repairedNode.set(resolvedKey, val);
                if (val.isNumber()) {
                    numericValues.put(resolvedKey, val.asDouble());
                }
            }

            String outputJson = repairedAnyKey ? jsonMapper.writeValueAsString(repairedNode) : rawPayload;
            return new StructuralInspectionResult(true, repairedAnyKey, maxStructuralPenalty, outputJson, numericValues);

        } catch (Exception parseError) {
            return new StructuralInspectionResult(false, false, 1.0, rawPayload, Map.of());
        }
    }

    /**
     * Quantizes a Z-score into a discrete 5-letter symbol (A..E) for sequence-level drift checks.
     */
    public char quantizeZScoreToSymbol(double signedZ) {
        if (signedZ < -2.0) return 'A';
        if (signedZ < -0.5) return 'B';
        if (signedZ <= 0.5) return 'C';
        if (signedZ <= 2.0) return 'D';
        return 'E';
    }

    /**
     * Measures adjacent multi-bin symbol jumps (|curr - prev| > 1) in [0.0, 1.0].
     * Smooth orbital sunlit/eclipse curves step by at most 1 bin (0.0), while erratic bursts score high.
     */
    public double calculateSymbolSequenceDrift(String recentSymbols) {
        if (recentSymbols == null || recentSymbols.length() < 4) {
            return 0.0;
        }
        int abruptJumps = 0;
        for (int i = 1; i < recentSymbols.length(); i++) {
            int diff = Math.abs(recentSymbols.charAt(i) - recentSymbols.charAt(i - 1));
            if (diff > 1) {
                abruptJumps++;
            }
        }
        return (double) abruptJumps / (recentSymbols.length() - 1);
    }

    /**
     * Stage 3 (S3): Evaluates Welford Z-score across numeric fields without contaminating baseline on anomalies.
     */
    public ZScoreEvaluation evaluateZScores(
            Map<String, Double> numericValues,
            ChannelState state,
            double zAnomalyThreshold) {

        double maxAbsZ = 0.0;
        double dominantSignedZ = 0.0;

        for (Map.Entry<String, Double> entry : numericValues.entrySet()) {
            String field = entry.getKey();
            double x = entry.getValue();
            WelfordStats stats = state.fieldStats.computeIfAbsent(field, k -> new WelfordStats());

            if (stats.count >= WELFORD_WARMUP_SAMPLES) {
                double jitterFloor = Math.max(Math.abs(stats.mean) * 0.015, 0.02);
                double effectiveStdDev = Math.max(stats.stdDev(), jitterFloor);
                double signedZ = (x - stats.mean) / effectiveStdDev;
                double absZ = Math.abs(signedZ);
                if (absZ > maxAbsZ) {
                    maxAbsZ = absZ;
                    dominantSignedZ = signedZ;
                }
            }
        }

        // Update Welford baseline only when frame is nominal (prevents anomaly poisoning)
        boolean isWithinBaseline = maxAbsZ <= zAnomalyThreshold;
        if (isWithinBaseline) {
            for (Map.Entry<String, Double> entry : numericValues.entrySet()) {
                state.fieldStats.get(entry.getKey()).update(entry.getValue());
            }
        }

        // Update symbolic window and compute adjacent multi-bin jump drift
        char symbol = quantizeZScoreToSymbol(dominantSignedZ);
        state.appendSymbol(symbol, SYMBOL_WINDOW_LENGTH);
        double sequenceDriftScore = calculateSymbolSequenceDrift(state.recentSymbols);

        // Normalize |Z| into [0.0, 1.0] where |Z| = 2.0 -> 0.5 and |Z| >= 4.0 -> 1.0
        double normalizedZScore = Math.min(1.0, maxAbsZ / 4.0);
        return new ZScoreEvaluation(maxAbsZ, normalizedZScore, sequenceDriftScore, isWithinBaseline);
    }

    /**
     * Hybrid Fusion: S_hybrid = w1*S1 + w2*S2 + w3*S3 (w1 + w2 + w3 = 1.0).
     */
    public double computeHybridScore(
            double s1Entropy, double s2Levenshtein, double s3ZScore,
            double w1, double w2, double w3) {
        return (w1 * s1Entropy) + (w2 * s2Levenshtein) + (w3 * s3ZScore);
    }

    // --- State & Result Records ---

    public static class WelfordStats {
        public long count = 0;
        public double mean = 0.0;
        public double m2 = 0.0;

        public void update(double x) {
            count++;
            double delta = x - mean;
            mean += delta / count;
            double delta2 = x - mean;
            m2 += delta * delta2;
        }

        public double stdDev() {
            return (count > 1) ? Math.sqrt(m2 / (count - 1)) : 0.0;
        }
    }

    public static class ChannelState {
        public Map<String, WelfordStats> fieldStats = new HashMap<>();
        public WelfordStats entropyStats = new WelfordStats();
        public String recentSymbols = "";

        public void appendSymbol(char c, int maxLen) {
            String next = recentSymbols + c;
            recentSymbols = (next.length() > maxLen) ? next.substring(next.length() - maxLen) : next;
        }
    }

    public record StructuralInspectionResult(
            boolean validJson,
            boolean repairedKey,
            double structuralScore,
            String payloadJson,
            Map<String, Double> numericValues
    ) {}

    public record ZScoreEvaluation(
            double rawMaxAbsZ,
            double normalizedZScore,
            double sequenceDriftScore,
            boolean withinBaseline
    ) {}
}