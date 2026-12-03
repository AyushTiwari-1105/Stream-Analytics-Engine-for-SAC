package com.college.stream_analytics.analytics.stream;

import com.college.stream_analytics.analytics.research.AnomalyMathUtils;
import com.college.stream_analytics.analytics.research.AnomalyMathUtils.ChannelState;
import com.college.stream_analytics.analytics.service.SchemaCacheService;
import org.apache.kafka.common.serialization.Serdes;
import org.apache.kafka.streams.StreamsBuilder;
import org.apache.kafka.streams.kstream.Branched;
import org.apache.kafka.streams.kstream.Consumed;
import org.apache.kafka.streams.kstream.KStream;
import org.apache.kafka.streams.kstream.Named;
import org.apache.kafka.streams.kstream.Produced;
import org.apache.kafka.streams.state.KeyValueStore;
import org.apache.kafka.streams.state.StoreBuilder;
import org.apache.kafka.streams.state.Stores;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Configuration;
import org.springframework.kafka.annotation.EnableKafkaStreams;
import tools.jackson.databind.json.JsonMapper;

@Configuration
@EnableKafkaStreams
public class MsEsiStreamTopology {

    public static final String RAW_TOPIC = "raw-events";
    public static final String VALIDATED_TOPIC = "validated-telemetry";
    public static final String ALERTS_TOPIC = "anomaly-alerts";
    public static final String STATE_STORE_NAME = "ms-esi-channel-state-store";

    private final AnomalyMathUtils mathUtils;
    private final SchemaCacheService schemaCache;
    private final JsonMapper jsonMapper;

    @Value("${ms-esi.weights.entropy:0.30}")
    private double w1Entropy;

    @Value("${ms-esi.weights.levenshtein:0.35}")
    private double w2Levenshtein;

    @Value("${ms-esi.weights.zscore:0.35}")
    private double w3ZScore;

    @Value("${ms-esi.thresholds.hybrid:0.45}")
    private double hybridThreshold;

    @Value("${ms-esi.thresholds.zscore:3.0}")
    private double zScoreThreshold;

    public MsEsiStreamTopology(
            AnomalyMathUtils mathUtils,
            SchemaCacheService schemaCache,
            JsonMapper jsonMapper) {
        this.mathUtils = mathUtils;
        this.schemaCache = schemaCache;
        this.jsonMapper = jsonMapper;
    }

    @Autowired
    public void buildPipeline(StreamsBuilder streamsBuilder) {
        // 1. Register RocksDB persistent state store for per-channel Welford & symbol windows
        StoreBuilder<KeyValueStore<String, ChannelState>> stateStoreBuilder =
                Stores.keyValueStoreBuilder(
                        Stores.persistentKeyValueStore(STATE_STORE_NAME),
                        Serdes.String(),
                        new ChannelStateSerde(jsonMapper)
                );
        streamsBuilder.addStateStore(stateStoreBuilder);

        // 2. Consume raw-events and execute the 3-stage MS-ESI processor
        KStream<String, String> rawStream = streamsBuilder.stream(
                RAW_TOPIC,
                Consumed.with(Serdes.String(), Serdes.String())
        );

        KStream<String, TelemetryEvaluationResult> evaluatedStream = rawStream.processValues(
                () -> new MsEsiFixedKeyProcessor(
                        STATE_STORE_NAME,
                        mathUtils,
                        schemaCache,
                        w1Entropy,
                        w2Levenshtein,
                        w3ZScore,
                        hybridThreshold,
                        zScoreThreshold
                ),
                Named.as("ms-esi-processor"),
                STATE_STORE_NAME
        );

        // 3. Branch flagged anomalies to anomaly-alerts and clean/repaired frames to validated-telemetry
        evaluatedStream.split(Named.as("ms-esi-router-"))
                .branch(
                        (key, result) -> result.anomaly(),
                        Branched.withConsumer(anomalyStream -> anomalyStream
                                .mapValues(this::serializeResult)
                                .to(ALERTS_TOPIC, Produced.with(Serdes.String(), Serdes.String())))
                )
                .defaultBranch(
                        Branched.withConsumer(cleanStream -> cleanStream
                                .mapValues(this::serializeResult)
                                .to(VALIDATED_TOPIC, Produced.with(Serdes.String(), Serdes.String())))
                );
    }

    private String serializeResult(TelemetryEvaluationResult result) {
        try {
            return jsonMapper.writeValueAsString(result);
        } catch (Exception e) {
            return "{\"eventId\":\"" + result.eventId() + "\",\"error\":\"serialization_failed\"}";
        }
    }
}