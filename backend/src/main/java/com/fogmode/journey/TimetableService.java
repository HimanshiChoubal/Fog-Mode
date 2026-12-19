package com.fogmode.journey;

import java.time.LocalTime;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;

import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.core.ParameterizedTypeReference;
import org.springframework.stereotype.Service;
import org.springframework.web.client.HttpClientErrorException;
import org.springframework.web.client.RestClient;

import com.fogmode.config.FogProperties;

@Service
public class TimetableService {

    private static final ParameterizedTypeReference<Map<String, Object>> MAP_TYPE =
            new ParameterizedTypeReference<>() {
            };

    private static final long TTL_MILLIS = 120_000;

    public record Station(String code, String name, int minTransferMinutes, List<String> nearby) {
    }

    public record Stop(int sequence, String stationCode, String stationName,
                       LocalTime arrival, LocalTime departure, int dayOffset) {
    }

    public record Train(String trainNumber, String trainName, String trainType,
                        Set<String> runsOn, List<Stop> stops) {
    }

    private final RestClient os;
    private final FogProperties.Opensearch cfg;

    private final TtlCache<Optional<Station>> stationCache = new TtlCache<>(TTL_MILLIS, 500);
    private final TtlCache<List<Station>> stationListCache = new TtlCache<>(TTL_MILLIS, 4);
    private final TtlCache<Optional<Train>> trainCache = new TtlCache<>(TTL_MILLIS, 500);
    private final TtlCache<Set<String>> trainsAtCache = new TtlCache<>(TTL_MILLIS, 500);

    public TimetableService(@Qualifier("openSearchClient") RestClient os, FogProperties props) {
        this.os = os;
        this.cfg = props.opensearch();
    }

    public Optional<Station> findStation(String code) {
        if (code == null || code.isBlank()) {
            return Optional.empty();
        }
        return stationCache.get(code, () -> loadStation(code));
    }

    public List<Station> listStations() {
        return stationListCache.get("all", this::loadStations);
    }

    public Optional<Train> findTrain(String trainNumber) {
        if (trainNumber == null || trainNumber.isBlank()) {
            return Optional.empty();
        }
        return trainCache.get(trainNumber, () -> loadTrain(trainNumber));
    }

    public Set<String> trainNumbersAt(String stationCode) {
        if (stationCode == null || stationCode.isBlank()) {
            return Set.of();
        }
        return trainsAtCache.get(stationCode, () -> loadTrainsAt(stationCode));
    }

    /** Forget everything that was read. Needed after reloading the timetable, otherwise it expires within 2 minutes. */
    public void clearCache() {
        stationCache.clear();
        stationListCache.clear();
        trainCache.clear();
        trainsAtCache.clear();
    }

    @SuppressWarnings("unchecked")
    private Optional<Station> loadStation(String code) {
        try {
            Map<String, Object> res = os.get()
                    .uri("/{index}/_doc/{id}", cfg.stationsIndex(), code)
                    .retrieve()
                    .body(MAP_TYPE);
            if (res == null || !Boolean.TRUE.equals(res.get("found"))) {
                return Optional.empty();
            }
            return Optional.of(toStation((Map<String, Object>) res.get("_source")));
        } catch (HttpClientErrorException.NotFound e) {
            return Optional.empty();
        }
    }

    private List<Station> loadStations() {
        Map<String, Object> body = Map.of(
                "size", 500,
                "sort", List.of(Map.of("code", "asc")),
                "query", Map.of("match_all", Map.of()));
        List<Station> stations = new ArrayList<>();
        for (Map<String, Object> src : search(cfg.stationsIndex(), body)) {
            stations.add(toStation(src));
        }
        return List.copyOf(stations);
    }

    private Optional<Train> loadTrain(String trainNumber) {
        Map<String, Object> body = Map.of(
                "size", 200,
                "sort", List.of(Map.of("stopSequence", "asc")),
                "query", Map.of("term", Map.of("trainNumber", trainNumber)));
        List<Map<String, Object>> sources = search(cfg.timetableIndex(), body);
        if (sources.isEmpty()) {
            return Optional.empty();
        }
        Map<String, Object> first = sources.get(0);
        Set<String> runsOn = new HashSet<>();
        if (first.get("runsOn") instanceof List<?> list) {
            for (Object o : list) {
                runsOn.add(String.valueOf(o).toUpperCase());
            }
        }
        List<Stop> stops = new ArrayList<>();
        for (Map<String, Object> src : sources) {
            stops.add(new Stop(
                    toInt(src.get("stopSequence"), 0),
                    str(src.get("stationCode")),
                    str(src.get("stationName")),
                    time(src.get("arrival")),
                    time(src.get("departure")),
                    toInt(src.get("dayOffset"), 0)));
        }
        return Optional.of(new Train(
                trainNumber,
                str(first.get("trainName")),
                str(first.get("trainType")),
                Set.copyOf(runsOn),
                List.copyOf(stops)));
    }

    private Set<String> loadTrainsAt(String stationCode) {
        Set<String> out = new HashSet<>();
        Map<String, Object> body = Map.of(
                "size", 1000,
                "_source", List.of("trainNumber"),
                "query", Map.of("term", Map.of("stationCode", stationCode)));
        for (Map<String, Object> src : search(cfg.timetableIndex(), body)) {
            Object n = src.get("trainNumber");
            if (n != null) {
                out.add(String.valueOf(n));
            }
        }
        return Set.copyOf(out);
    }

    @SuppressWarnings("unchecked")
    private List<Map<String, Object>> search(String index, Map<String, Object> body) {
        Map<String, Object> res = os.post()
                .uri("/{index}/_search", index)
                .body(body)
                .retrieve()
                .body(MAP_TYPE);
        List<Map<String, Object>> out = new ArrayList<>();
        if (res == null || !(res.get("hits") instanceof Map<?, ?> hitsWrapper)) {
            return out;
        }
        Object hitsRaw = ((Map<String, Object>) hitsWrapper).get("hits");
        if (hitsRaw instanceof List<?> hits) {
            for (Object hit : hits) {
                Object src = ((Map<String, Object>) hit).get("_source");
                if (src instanceof Map<?, ?>) {
                    out.add((Map<String, Object>) src);
                }
            }
        }
        return out;
    }

    private Station toStation(Map<String, Object> src) {
        List<String> nearby = new ArrayList<>();
        if (src.get("nearbyStations") instanceof List<?> list) {
            for (Object o : list) {
                nearby.add(String.valueOf(o));
            }
        }
        return new Station(
                str(src.get("code")),
                str(src.get("name")),
                toInt(src.get("minTransferMinutes"), 30),
                List.copyOf(nearby));
    }

    private static String str(Object o) {
        return o == null ? null : String.valueOf(o);
    }

    private static int toInt(Object o, int fallback) {
        return o instanceof Number n ? n.intValue() : fallback;
    }

    private static LocalTime time(Object o) {
        return (o == null || String.valueOf(o).isBlank()) ? null : LocalTime.parse(String.valueOf(o));
    }
}