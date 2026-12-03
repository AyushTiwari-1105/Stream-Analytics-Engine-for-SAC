package com.college.stream_analytics.analytics.stream;

import com.college.stream_analytics.analytics.research.AnomalyMathUtils.ChannelState;
import org.apache.kafka.common.errors.SerializationException;
import org.apache.kafka.common.serialization.Deserializer;
import org.apache.kafka.common.serialization.Serde;
import org.apache.kafka.common.serialization.Serializer;
import tools.jackson.databind.json.JsonMapper;

public class ChannelStateSerde implements Serde<ChannelState> {

    private final JsonMapper jsonMapper;

    public ChannelStateSerde(JsonMapper jsonMapper) {
        this.jsonMapper = jsonMapper;
    }

    @Override
    public Serializer<ChannelState> serializer() {
        return (topic, data) -> {
            if (data == null) return null;
            try {
                return jsonMapper.writeValueAsBytes(data);
            } catch (Exception e) {
                throw new SerializationException("Failed to serialize ChannelState for RocksDB", e);
            }
        };
    }

    @Override
    public Deserializer<ChannelState> deserializer() {
        return (topic, bytes) -> {
            if (bytes == null || bytes.length == 0) return null;
            try {
                return jsonMapper.readValue(bytes, ChannelState.class);
            } catch (Exception e) {
                throw new SerializationException("Failed to deserialize ChannelState from RocksDB", e);
            }
        };
    }
}