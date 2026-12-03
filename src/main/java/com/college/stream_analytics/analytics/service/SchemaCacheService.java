package com.college.stream_analytics.analytics.service;

import com.college.stream_analytics.analytics.entity.EventSchema;
import com.college.stream_analytics.analytics.repository.EventSchemaRepository;
import org.springframework.stereotype.Service;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

import java.util.Collections;
import java.util.HashSet;
import java.util.Optional;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;

@Service
public class SchemaCacheService {
    private final EventSchemaRepository schemaRepository;
    private final JsonMapper jsonMapper;
    private final ConcurrentHashMap<String, Set<String>> expectedKeysCache = new ConcurrentHashMap<>();

    public SchemaCacheService(EventSchemaRepository schemaRepository, JsonMapper jsonMapper) {
        this.schemaRepository = schemaRepository;
        this.jsonMapper = jsonMapper;
    }

    public Set<String> getExpectedKeys(String eventType, int schemaVersion) {
        String cacheKey = eventType + ":" + schemaVersion;
        return expectedKeysCache.computeIfAbsent(cacheKey, k -> loadKeysFromDb(eventType, schemaVersion));
    }

    public void evict(String eventType, int schemaVersion) {
        expectedKeysCache.remove(eventType + ":" + schemaVersion);
    }

    private Set<String> loadKeysFromDb(String eventType, int schemaVersion) {
        Optional<EventSchema> schemaOpt = schemaRepository
                .findByEventTypeAndSchemaVersion(eventType, schemaVersion);

        if (schemaOpt.isEmpty()) {
            return Collections.emptySet();
        }

        try {
            JsonNode schemaRoot = jsonMapper.readTree(schemaOpt.get().getJsonSchemaDefinition());
            JsonNode propertiesNode = schemaRoot.get("properties");
            if (propertiesNode != null && propertiesNode.isObject()) {
                return Collections.unmodifiableSet(new HashSet<>(propertiesNode.propertyNames()));
            }
        } catch (Exception e) {
            throw new IllegalStateException("Corrupt JSON schema definition stored for " + eventType, e);
        }
        return Collections.emptySet();
    }
}
