package com.college.stream_analytics.analytics.repository;

import com.college.stream_analytics.analytics.entity.AnomalyAlert;
import org.springframework.data.jpa.repository.JpaRepository;

import java.util.List;

public interface AnomalyAlertRepository extends JpaRepository<AnomalyAlert, Long> {

    long countByEventType(String eventType);

    long countByEventTypeAndPrimaryTrigger(String eventType, String primaryTrigger);

    List<AnomalyAlert> findTop50ByEventTypeOrderByDetectedAtEpochMsDesc(String eventType);
}