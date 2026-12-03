package com.college.stream_analytics.analytics.controller;

import com.college.stream_analytics.analytics.dto.GenericEventDto;
import com.college.stream_analytics.analytics.entity.RawEvent;
import jakarta.validation.Valid;
import org.apache.kafka.clients.producer.ProducerRecord;
import org.apache.kafka.common.header.internals.RecordHeader;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.kafka.core.KafkaTemplate;
import org.springframework.web.bind.annotation.*;
import tools.jackson.databind.json.JsonMapper;

import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;

@RestController
@RequestMapping("/api/v1/events")
public class EventIngestionController {

    private static final String RAW_TOPIC = "raw-events";

    private final KafkaTemplate<String, String> kafkaTemplate;
    private final JsonMapper jsonMapper;

    public EventIngestionController(KafkaTemplate<String,String> kafkaTemplate,JsonMapper jsonMapper) {
        this.jsonMapper=jsonMapper;
        this.kafkaTemplate=kafkaTemplate;
    }

    @PostMapping
    public ResponseEntity<?> ingestTelemetry( @RequestHeader("X-Event-Type") String eventType,
            @RequestHeader(value= "X-Schema-Version", defaultValue = "1") Integer schemaVersion,
            @RequestHeader(value = "X-Event-Id", required = false) String eventId,
            @RequestBody String rawPayload) {

        if (rawPayload == null || rawPayload.isBlank()) {
            return ResponseEntity.badRequest().body(Map.of("error", "Empty telemetry payload"));
        }

        String resolvedEventId = (eventId != null && !eventId.isBlank())
                ? eventId
                : UUID.randomUUID().toString();
        long ingestedAtEpochMs = Instant.now().toEpochMilli();

        Map<String, Object> envelope = new LinkedHashMap<>();
        envelope.put("eventId", resolvedEventId);
        envelope.put("eventType", eventType);
        envelope.put("schemaVersion", schemaVersion);
        envelope.put("ingestedAtEpochMs", ingestedAtEpochMs);
        envelope.put("rawPayload", rawPayload);

        try {
            String envelopeJson = jsonMapper.writeValueAsString(envelope);
            // Key by eventType so stateful Welford & Levenshtein baselines partition cleanly
            ProducerRecord<String, String> record = new ProducerRecord<>(RAW_TOPIC, eventType, rawPayload);
            record.headers().add(new RecordHeader("X-Schema-Version",
                    String.valueOf(schemaVersion).getBytes(StandardCharsets.UTF_8)));
            record.headers().add(new RecordHeader("X-Event-Id",
                    resolvedEventId.getBytes(StandardCharsets.UTF_8)));
            record.headers().add(new RecordHeader("X-Ingested-At",
                    String.valueOf(ingestedAtEpochMs).getBytes(StandardCharsets.UTF_8)));

            kafkaTemplate.send(record);

            return ResponseEntity.status(HttpStatus.ACCEPTED).body(Map.of(
                    "status", "QUEUED",
                    "eventId", resolvedEventId,
                    "ingestedAtEpochMs", ingestedAtEpochMs
            ));
        } catch (Exception e) {
            return ResponseEntity.status(HttpStatus.INTERNAL_SERVER_ERROR)
                    .body(Map.of("error", "Failed to publish telemetry to stream"));
        }
    }
}