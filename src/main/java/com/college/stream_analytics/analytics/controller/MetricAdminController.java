package com.college.stream_analytics.analytics.controller;

import com.college.stream_analytics.analytics.entity.AggregatedMetric;
import com.college.stream_analytics.analytics.repository.AggregatedMetricRepository;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;


@RestController
@RequestMapping("/api/v1/admin/metrics")
public class MetricAdminController {

    private final AggregatedMetricRepository metricRepository;

    public MetricAdminController(AggregatedMetricRepository metricRepository) {
        this.metricRepository = metricRepository;
    }


    @GetMapping
    public List<AggregatedMetric> listMetrics() {
        return metricRepository.findAll();
    }
}
