package com.fogmode.journey;

import java.time.LocalDate;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;

import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.core.ParameterizedTypeReference;
import org.springframework.stereotype.Service;
import org.springframework.web.client.RestClient;

import com.fogmode.config.FogProperties;

@Service
public class HistoryService {

    private static final ParameterizedTypeReference<Map<String, Object>> MAP_TYPE =
            new ParameterizedTypeReference<>() {
            };

    public record Summary(Map<String, Long> bySource, String first, String last) {
    }

    private final RestClient os;
    private final FogProperties.Opensearch cfg;

    public HistoryService(@Qualifier("openSearchClient") RestClient os, FogProperties props) {
        this.os = os;
        this.cfg = props.opensearch();
    }

    /** The delay (minutes, never below 0) recorded for a train at a station on a run date. Mock rows are ignored. */
    @SuppressWarnings("unchecked")
    public Optional<Integer> actualDelay(String trainNumber, String stationCode, LocalDate runDate) {
        Map<String, Object> body = Map.of(
                "size", 1,
                "sort", List.of(Map.of("snapshotTime", "desc")),
                "query", Map.of("bool", Map.of(
                        "filter", List.of(
                                Map.of("term", Map.of("trainNumber", trainNumber)),
                                Map.of("term", Map.of("stationCode", stationCode)),
                                Map.of("term", Map.of("runDate", runDate.toString()))),
                        "must_not", List.of(Map.of("term", Map.of("source", "mock"))))));

        Map<String, Object> res = os.post()
                .uri("/{index}/_search", cfg.historyIndex())
                .body(body)
                .retrieve()
                .body(MAP_TYPE);

        if (res == null || !(res.get("hits") instanceof Map<?, ?> wrapper)) {
            return Optional.empty();
        }
        Object hitsRaw = ((Map<String, Object>) wrapper).get("hits");
        if (!(hitsRaw instanceof List<?> hits) || hits.isEmpty()) {
            return Optional.empty();
        }
        Object src = ((Map<String, Object>) hits.get(0)).get("_source");
        if (src instanceof Map<?, ?> m && ((Map<String, Object>) m).get("delayMinutes") instanceof Number n) {
            return Optional.of(Math.max(0, n.intValue()));
        }
        return Optional.empty();
    }

    /** How much delay history there is, by source, and which dates it covers. */
    @SuppressWarnings("unchecked")
    public Summary summary() {
        Map<String, Object> body = Map.of(
                "size", 0,
                "aggs", Map.of(
                        "by_source", Map.of("terms", Map.of("field", "source", "size", 10)),
                        "first", Map.of("min", Map.of("field", "runDate")),
                        "last", Map.of("max", Map.of("field", "runDate"))));

        Map<String, Object> res = os.post()
                .uri("/{index}/_search", cfg.historyIndex())
                .body(body)
                .retrieve()
                .body(MAP_TYPE);

        Map<String, Long> bySource = new LinkedHashMap<>();
        String first = null;
        String last = null;
        if (res != null && res.get("aggregations") instanceof Map<?, ?> aggsRaw) {
            Map<String, Object> aggs = (Map<String, Object>) aggsRaw;
            if (aggs.get("by_source") instanceof Map<?, ?> bs
                    && ((Map<String, Object>) bs).get("buckets") instanceof List<?> buckets) {
                for (Object b : buckets) {
                    Map<String, Object> bucket = (Map<String, Object>) b;
                    bySource.put(String.valueOf(bucket.get("key")), ((Number) bucket.get("doc_count")).longValue());
                }
            }
            first = day(aggs.get("first"));
            last = day(aggs.get("last"));
        }
        return new Summary(bySource, first, last);
    }

    private static String day(Object agg) {
        if (agg instanceof Map<?, ?> m && m.get("value_as_string") != null) {
            String s = String.valueOf(m.get("value_as_string"));
            return s.length() >= 10 ? s.substring(0, 10) : s;
        }
        return null;
    }
}