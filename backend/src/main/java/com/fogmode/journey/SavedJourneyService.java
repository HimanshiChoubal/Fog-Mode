package com.fogmode.journey;

import java.time.Instant;
import java.time.ZoneId;
import java.time.ZoneOffset;
import java.time.format.DateTimeFormatter;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.stream.Collectors;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;

import com.fogmode.config.FogProperties;
import com.fogmode.risk.JourneyAssessment;

import software.amazon.awssdk.enhanced.dynamodb.DynamoDbEnhancedClient;
import software.amazon.awssdk.enhanced.dynamodb.DynamoDbTable;
import software.amazon.awssdk.enhanced.dynamodb.Key;
import software.amazon.awssdk.enhanced.dynamodb.TableSchema;
import software.amazon.awssdk.enhanced.dynamodb.model.PageIterable;
import software.amazon.awssdk.enhanced.dynamodb.model.QueryConditional;
import software.amazon.awssdk.enhanced.dynamodb.model.QueryEnhancedRequest;

@Service
public class SavedJourneyService {

    public static final int MAX_SAVED = 50;

    public enum SaveResult { SAVED, UPDATED, LIMIT_REACHED }

    public record Entry(
            String id,
            String travelDate,
            String route,
            String trains,
            List<JourneyLeg> legs,
            String headline,
            String level,
            String confidence,
            String savedAt,
            String checkedAt) {
    }

    private static final List<String> SEVERITY = List.of("red", "amber", "unknown", "green");
    private static final List<String> CONFIDENCE_ORDER = List.of("none", "low", "medium", "high");
    private static final DateTimeFormatter ID_TIME =
            DateTimeFormatter.ofPattern("yyyyMMddHHmmssSSS").withZone(ZoneOffset.UTC);
    private static final DateTimeFormatter SHOWN =
            DateTimeFormatter.ofPattern("dd MMM yyyy HH:mm").withZone(ZoneId.of("Asia/Kolkata"));

    private final DynamoDbTable<Journey> table;
    private final boolean memory;
    private final ConcurrentHashMap<String, List<Journey>> mem = new ConcurrentHashMap<>();

    public SavedJourneyService(DynamoDbEnhancedClient client, FogProperties props,
                               @Value("${fog.storage.mode:dynamodb}") String mode) {
        this.table = client.table(props.aws().journeysTable(), TableSchema.fromBean(Journey.class));
        this.memory = "memory".equalsIgnoreCase(mode);
    }

    public SaveResult save(String email, ValidatedJourney vj, JourneyAssessment assessment) {
        String legs = encodeLegs(vj);
        String date = vj.travelDate().toString();
        List<Journey> existing = listRaw(email);

        Journey target = existing.stream()
                .filter(j -> date.equals(j.getTravelDate()) && legs.equals(j.getLegs()))
                .findFirst()
                .orElse(null);
        boolean update = target != null;
        if (!update && existing.size() >= MAX_SAVED) {
            return SaveResult.LIMIT_REACHED;
        }

        String now = Instant.now().toString();
        if (!update) {
            target = new Journey();
            target.setUserEmail(email);
            target.setJourneyId(ID_TIME.format(Instant.now()) + "-" + UUID.randomUUID().toString().substring(0, 4));
            target.setCreatedAt(now);
        }

        String level = worstLevel(assessment);
        target.setTravelDate(date);
        target.setOriginStation(vj.legs().get(0).boardCode());
        target.setDestinationStation(vj.legs().get(vj.legs().size() - 1).alightCode());
        target.setLegs(legs);
        target.setWorstLevel(level);
        target.setHeadline(headlineFor(level));
        target.setConfidence(weakestConfidence(assessment));
        target.setCheckedAt(now);
        put(email, target);
        return update ? SaveResult.UPDATED : SaveResult.SAVED;
    }

    public List<Entry> list(String email) {
        List<Entry> out = new ArrayList<>();
        for (Journey j : listRaw(email)) {
            if (out.size() >= MAX_SAVED) {
                break;
            }
            out.add(toEntry(j));
        }
        return out;
    }

    public void delete(String email, String journeyId) {
        if (memory) {
            mem.computeIfPresent(email, (k, list) -> {
                List<Journey> out = new ArrayList<>(list);
                out.removeIf(j -> journeyId.equals(j.getJourneyId()));
                return out;
            });
            return;
        }
        table.deleteItem(Key.builder().partitionValue(email).sortValue(journeyId).build());
    }

    private void put(String email, Journey journey) {
        if (!memory) {
            table.putItem(journey);
            return;
        }
        mem.compute(email, (k, list) -> {
            List<Journey> out = list == null ? new ArrayList<>() : new ArrayList<>(list);
            out.removeIf(j -> journey.getJourneyId().equals(j.getJourneyId()));
            out.add(journey);
            return out;
        });
    }

    private List<Journey> listRaw(String email) {
        if (memory) {
            return mem.getOrDefault(email, List.of()).stream()
                    .sorted(Comparator.comparing(Journey::getJourneyId).reversed())
                    .limit(MAX_SAVED + 1L)
                    .collect(Collectors.toList());
        }
        PageIterable<Journey> pages = table.query(QueryEnhancedRequest.builder()
                .queryConditional(QueryConditional.keyEqualTo(Key.builder().partitionValue(email).build()))
                .scanIndexForward(false)
                .build());
        return pages.items().stream().limit(MAX_SAVED + 1L).collect(Collectors.toList());
    }

    private Entry toEntry(Journey j) {
        List<JourneyLeg> legs = parseLegs(j.getLegs());
        String trains = legs.stream().map(JourneyLeg::getTrainNumber).collect(Collectors.joining(", "));
        return new Entry(
                j.getJourneyId(),
                j.getTravelDate(),
                route(legs),
                trains,
                legs,
                j.getHeadline(),
                j.getWorstLevel() == null ? "unknown" : j.getWorstLevel(),
                j.getConfidence(),
                shown(j.getCreatedAt()),
                shown(j.getCheckedAt()));
    }

    // ----- small pure helpers (covered by unit tests) -----

    public static String encodeLegs(ValidatedJourney vj) {
        return vj.legs().stream()
                .map(l -> l.trainNumber() + ":" + l.boardCode() + ":" + l.alightCode())
                .collect(Collectors.joining("|"));
    }

    public static List<JourneyLeg> parseLegs(String encoded) {
        List<JourneyLeg> legs = new ArrayList<>();
        if (encoded == null || encoded.isBlank()) {
            return legs;
        }
        for (String part : encoded.split("\\|")) {
            String[] f = part.split(":");
            if (f.length == 3) {
                legs.add(new JourneyLeg(f[0], f[1], f[2]));
            }
        }
        return legs;
    }

    public static String route(List<JourneyLeg> legs) {
        if (legs.isEmpty()) {
            return "";
        }
        StringBuilder sb = new StringBuilder(legs.get(0).getBoardStation());
        for (JourneyLeg l : legs) {
            sb.append(" → ").append(l.getAlightStation());
        }
        return sb.toString();
    }

    static String worstLevel(JourneyAssessment assessment) {
        if (assessment.connections().isEmpty()) {
            return "none";
        }
        for (String level : SEVERITY) {
            if (assessment.connections().stream().anyMatch(c -> level.equals(c.level()))) {
                return level;
            }
        }
        return "unknown";
    }

    static String headlineFor(String level) {
        return switch (level) {
            case "red" -> "A connection is likely to be missed";
            case "amber" -> "A connection is at risk";
            case "green" -> "Connections look OK";
            case "none" -> "Single train, no connection to check";
            default -> "No estimate for a connection";
        };
    }

    static String weakestConfidence(JourneyAssessment assessment) {
        if (assessment.connections().isEmpty()) {
            return "n/a";
        }
        String weakest = "high";
        for (var c : assessment.connections()) {
            String conf = c.confidence() == null ? "none" : c.confidence();
            if (CONFIDENCE_ORDER.indexOf(conf) < CONFIDENCE_ORDER.indexOf(weakest)) {
                weakest = conf;
            }
        }
        return weakest;
    }

    private static String shown(String iso) {
        if (iso == null || iso.isBlank()) {
            return "";
        }
        try {
            return SHOWN.format(Instant.parse(iso));
        } catch (RuntimeException e) {
            return iso;
        }
    }
}