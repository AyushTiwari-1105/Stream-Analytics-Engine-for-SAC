package com.college.stream_analytics.analytics.repository;

import com.college.stream_analytics.analytics.entity.ValidatedTelemetry;
import org.springframework.data.jpa.repository.JpaRepository;

import java.util.List;

public interface ValidatedTelemetryRepository extends JpaRepository<ValidatedTelemetry, Long> {

    long countByEventType(String eventType);

    long countByEventTypeAndRepairedKeyTrue(String eventType);

    List<ValidatedTelemetry> findTop50ByEventTypeOrderByDetectedAtEpochMsDesc(String eventType);
}