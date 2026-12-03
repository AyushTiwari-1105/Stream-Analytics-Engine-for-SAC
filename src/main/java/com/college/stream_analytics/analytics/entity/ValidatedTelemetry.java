package com.college.stream_analytics.analytics.entity;

import jakarta.persistence.*;

@Entity
@Table(
        name = "validated_telemetry",
        indexes = {
                @Index(name = "idx_valid_event_type", columnList = "eventType"),
                @Index(name = "idx_valid_ingested_at", columnList = "ingestedAtEpochMs")
        }
)
public class ValidatedTelemetry {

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
    private boolean repairedKey;

    @Column(nullable = false)
    private String statusNote;

    @Column(nullable = false)
    private double hybridScore;

    @Column(columnDefinition = "TEXT", nullable = false)
    private String payloadJson;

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

    public boolean isRepairedKey() { return repairedKey; }
    public void setRepairedKey(boolean repairedKey) { this.repairedKey = repairedKey; }

    public String getStatusNote() { return statusNote; }
    public void setStatusNote(String statusNote) { this.statusNote = statusNote; }

    public double getHybridScore() { return hybridScore; }
    public void setHybridScore(double hybridScore) { this.hybridScore = hybridScore; }

    public String getPayloadJson() { return payloadJson; }
    public void setPayloadJson(String payloadJson) { this.payloadJson = payloadJson; }
}