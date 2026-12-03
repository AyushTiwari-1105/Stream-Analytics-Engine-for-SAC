package com.college.stream_analytics.analytics.entity;

import jakarta.persistence.*;

@Entity
@Table(
        name = "anomaly_alerts",
        indexes = {
                @Index(name = "idx_alert_event_type", columnList = "eventType"),
                @Index(name = "idx_alert_trigger", columnList = "primaryTrigger"),
                @Index(name = "idx_alert_detected_at", columnList = "detectedAtEpochMs")
        }
)
public class AnomalyAlert {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(nullable = false, unique = true)
    private String eventId;

    @Column(nullable = false)
    private String eventType;

    @Column(nullable = false)
    private int schemaVersion;

    @Column(nullable = false)
    private long ingestedAtEpochMs;

    @Column(nullable = false)
    private long detectedAtEpochMs;

    @Column(nullable = false)
    private long detectionLatencyMs;

    @Column(nullable = false)
    private boolean validJson;

    @Column(nullable = false)
    private boolean repairedKey;

    @Column(nullable = false)
    private String primaryTrigger;

    @Column(nullable = false)
    private double observedEntropy;

    @Column(nullable = false)
    private double s1EntropyScore;

    @Column(nullable = false)
    private double s2LevenshteinScore;

    @Column(nullable = false)
    private double s3ZScore;

    @Column(nullable = false)
    private double rawMaxAbsZ;

    @Column(nullable = false)
    private double hybridScore;

    @Column(columnDefinition = "TEXT", nullable = false)
    private String rawOrRepairedPayload;

    public Long getId() { return id; }

    public String getEventId() { return eventId; }
    public void setEventId(String eventId) { this.eventId = eventId; }

    public String getEventType() { return eventType; }
    public void setEventType(String eventType) { this.eventType = eventType; }

    public int getSchemaVersion() { return schemaVersion; }
    public void setSchemaVersion(int schemaVersion) { this.schemaVersion = schemaVersion; }

    public long getIngestedAtEpochMs() { return ingestedAtEpochMs; }
    public void setIngestedAtEpochMs(long ingestedAtEpochMs) { this.ingestedAtEpochMs = ingestedAtEpochMs; }

    public long getDetectedAtEpochMs() { return detectedAtEpochMs; }
    public void setDetectedAtEpochMs(long detectedAtEpochMs) { this.detectedAtEpochMs = detectedAtEpochMs; }

    public long getDetectionLatencyMs() { return detectionLatencyMs; }
    public void setDetectionLatencyMs(long detectionLatencyMs) { this.detectionLatencyMs = detectionLatencyMs; }

    public boolean isValidJson() { return validJson; }
    public void setValidJson(boolean validJson) { this.validJson = validJson; }

    public boolean isRepairedKey() { return repairedKey; }
    public void setRepairedKey(boolean repairedKey) { this.repairedKey = repairedKey; }

    public String getPrimaryTrigger() { return primaryTrigger; }
    public void setPrimaryTrigger(String primaryTrigger) { this.primaryTrigger = primaryTrigger; }

    public double getObservedEntropy() { return observedEntropy; }
    public void setObservedEntropy(double observedEntropy) { this.observedEntropy = observedEntropy; }

    public double getS1EntropyScore() { return s1EntropyScore; }
    public void setS1EntropyScore(double s1EntropyScore) { this.s1EntropyScore = s1EntropyScore; }

    public double getS2LevenshteinScore() { return s2LevenshteinScore; }
    public void setS2LevenshteinScore(double s2LevenshteinScore) { this.s2LevenshteinScore = s2LevenshteinScore; }

    public double getS3ZScore() { return s3ZScore; }
    public void setS3ZScore(double s3ZScore) { this.s3ZScore = s3ZScore; }

    public double getRawMaxAbsZ() { return rawMaxAbsZ; }
    public void setRawMaxAbsZ(double rawMaxAbsZ) { this.rawMaxAbsZ = rawMaxAbsZ; }

    public double getHybridScore() { return hybridScore; }
    public void setHybridScore(double hybridScore) { this.hybridScore = hybridScore; }

    public String getRawOrRepairedPayload() { return rawOrRepairedPayload; }
    public void setRawOrRepairedPayload(String rawOrRepairedPayload) { this.rawOrRepairedPayload = rawOrRepairedPayload; }
}