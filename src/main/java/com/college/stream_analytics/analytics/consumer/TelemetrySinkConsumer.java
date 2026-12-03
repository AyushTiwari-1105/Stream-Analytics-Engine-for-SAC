package com.college.stream_analytics.analytics.consumer;

import com.college.stream_analytics.analytics.entity.AnomalyAlert;
import com.college.stream_analytics.analytics.entity.ValidatedTelemetry;
import com.college.stream_analytics.analytics.repository.AnomalyAlertRepository;
import com.college.stream_analytics.analytics.repository.ValidatedTelemetryRepository;
import com.college.stream_analytics.analytics.stream.MsEsiStreamTopology;
import com.college.stream_analytics.analytics.stream.TelemetryEvaluationResult;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.kafka.annotation.KafkaListener;
import org.springframework.stereotype.Service;
import tools.jackson.databind.json.JsonMapper;

@Service
public class TelemetrySinkConsumer {

    private static final Logger log = LoggerFactory.getLogger(TelemetrySinkConsumer.class);

    private final ValidatedTelemetryRepository validatedRepository;
    private final AnomalyAlertRepository alertRepository;
    private final JsonMapper jsonMapper;

    public TelemetrySinkConsumer(
            ValidatedTelemetryRepository validatedRepository,
            AnomalyAlertRepository alertRepository,
            JsonMapper jsonMapper) {
        this.validatedRepository = validatedRepository;
        this.alertRepository = alertRepository;
        this.jsonMapper = jsonMapper;
    }

    @KafkaListener(
            topics = MsEsiStreamTopology.VALIDATED_TOPIC,
            groupId = "${spring.kafka.consumer.group-id:telemetry-sink-group}"
    )
    public void consumeValidatedTelemetry(String messageJson) {
        try {
            TelemetryEvaluationResult result =
                    jsonMapper.readValue(messageJson, TelemetryEvaluationResult.class);

            ValidatedTelemetry entity = new ValidatedTelemetry();
            entity.setEventId(result.eventId());
            entity.setEventType(result.eventType());
            entity.setSchemaVersion(result.schemaVersion());
            entity.setIngestedAtEpochMs(result.ingestedAtEpochMs());
            entity.setDetectedAtEpochMs(result.detectedAtEpochMs());
            entity.setDetectionLatencyMs(result.detectionLatencyMs());
            entity.setRepairedKey(result.repairedKey());
            entity.setStatusNote(result.primaryTrigger());
            entity.setHybridScore(result.hybridScore());
            entity.setPayloadJson(result.payloadJson());

            validatedRepository.save(entity);
        } catch (Exception e) {
            log.error("Failed to persist validated telemetry record: {}", messageJson, e);
        }
    }

    @KafkaListener(
            topics = MsEsiStreamTopology.ALERTS_TOPIC,
            groupId = "${spring.kafka.consumer.group-id:telemetry-sink-group}"
    )
    public void consumeAnomalyAlert(String messageJson) {
        try {
            TelemetryEvaluationResult result =
                    jsonMapper.readValue(messageJson, TelemetryEvaluationResult.class);

            AnomalyAlert alert = new AnomalyAlert();
            alert.setEventId(result.eventId());
            alert.setEventType(result.eventType());
            alert.setSchemaVersion(result.schemaVersion());
            alert.setIngestedAtEpochMs(result.ingestedAtEpochMs());
            alert.setDetectedAtEpochMs(result.detectedAtEpochMs());
            alert.setDetectionLatencyMs(result.detectionLatencyMs());
            alert.setValidJson(result.validJson());
            alert.setRepairedKey(result.repairedKey());
            alert.setPrimaryTrigger(result.primaryTrigger());
            alert.setObservedEntropy(result.observedEntropy());
            alert.setS1EntropyScore(result.s1EntropyScore());
            alert.setS2LevenshteinScore(result.s2LevenshteinScore());
            alert.setS3ZScore(result.s3ZScore());
            alert.setRawMaxAbsZ(result.rawMaxAbsZ());
            alert.setHybridScore(result.hybridScore());
            alert.setRawOrRepairedPayload(result.payloadJson());

            alertRepository.save(alert);
            log.warn("MS-ESI Anomaly persisted | eventId={} | trigger={} | hybridScore={} | latency={}ms",
                    result.eventId(), result.primaryTrigger(),
                    String.format("%.3f", result.hybridScore()), result.detectionLatencyMs());
        } catch (Exception e) {
            log.error("Failed to persist anomaly alert record: {}", messageJson, e);
        }
    }
}