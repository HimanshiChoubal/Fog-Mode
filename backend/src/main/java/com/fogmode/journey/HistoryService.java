package com.fogmode.journey;

import java.time.LocalDate;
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
}