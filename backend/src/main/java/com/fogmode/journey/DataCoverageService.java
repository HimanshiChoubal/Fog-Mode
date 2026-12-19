package com.fogmode.journey;

import java.util.List;
import java.util.Map;

import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.core.ParameterizedTypeReference;
import org.springframework.stereotype.Service;
import org.springframework.web.client.RestClient;

import com.fogmode.config.FogProperties;

/** The newest day for which real (non-mock) delay data exists. Cached for 5 minutes. */
@Service
public class DataCoverageService {

    private static final ParameterizedTypeReference<Map<String, Object>> MAP_TYPE =
            new ParameterizedTypeReference<>() {
            };
    private static final long TTL_MILLIS = 300_000;

    private final RestClient os;
    private final String index;
    private volatile String last;
    private volatile long checkedAt;

    public DataCoverageService(@Qualifier("openSearchClient") RestClient os, FogProperties props) {
        this.os = os;
        this.index = props.opensearch().historyIndex();
    }

    @SuppressWarnings("unchecked")
    public String lastRealDate() {
        long now = System.currentTimeMillis();
        if (checkedAt != 0 && now - checkedAt < TTL_MILLIS) {
            return last;
        }
        String value = null;
        try {
            Map<String, Object> body = Map.of(
                    "size", 0,
                    "query", Map.of("bool", Map.of("must_not", List.of(Map.of("term", Map.of("source", "mock"))))),
                    "aggs", Map.of("last", Map.of("max", Map.of("field", "runDate"))));
            Map<String, Object> res = os.post()
                    .uri("/{index}/_search", index)
                    .body(body)
                    .retrieve()
                    .body(MAP_TYPE);
            if (res != null && res.get("aggregations") instanceof Map<?, ?> aggs
                    && ((Map<String, Object>) aggs).get("last") instanceof Map<?, ?> agg
                    && ((Map<String, Object>) agg).get("value_as_string") != null) {
                String s = String.valueOf(((Map<String, Object>) agg).get("value_as_string"));
                value = s.length() >= 10 ? s.substring(0, 10) : s;
            }
        } catch (RuntimeException e) {
            value = null;
        }
        last = value;
        checkedAt = now;
        return value;
    }
}