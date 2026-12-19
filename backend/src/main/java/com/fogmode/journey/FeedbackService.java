package com.fogmode.journey;

import java.time.Instant;
import java.util.concurrent.ConcurrentHashMap;
import java.util.stream.Collectors;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;

import com.fogmode.config.FogProperties;
import com.fogmode.risk.JourneyAssessment;

import software.amazon.awssdk.enhanced.dynamodb.DynamoDbEnhancedClient;
import software.amazon.awssdk.enhanced.dynamodb.DynamoDbTable;
import software.amazon.awssdk.enhanced.dynamodb.TableSchema;

@Service
public class FeedbackService {

    public record Summary(long total, long helpful, long notHelpful) {
    }

    private static final int MAX_COMMENT = 300;

    private final DynamoDbTable<Feedback> table;
    private final boolean memory;
    private final ConcurrentHashMap<String, Feedback> mem = new ConcurrentHashMap<>();

    public FeedbackService(DynamoDbEnhancedClient client, FogProperties props,
                           @Value("${fog.storage.mode:dynamodb}") String mode) {
        this.table = client.table(props.aws().feedbackTable(), TableSchema.fromBean(Feedback.class));
        this.memory = "memory".equalsIgnoreCase(mode);
    }

    /** One entry per user and journey. Sending again replaces the earlier one. Level and confidence are computed here, not taken from the page. */
    public void record(String email, ValidatedJourney vj, JourneyAssessment assessment, boolean helpful, String comment) {
        Feedback f = new Feedback();
        f.setJourneyId(vj.travelDate() + "|" + SavedJourneyService.encodeLegs(vj));
        f.setFeedbackId(email);
        f.setHelpful(helpful ? "yes" : "no");
        f.setComment(clean(comment));
        f.setWorstLevel(SavedJourneyService.worstLevel(assessment));
        f.setConfidence(SavedJourneyService.weakestConfidence(assessment));
        f.setTravelDate(vj.travelDate().toString());
        f.setTrains(vj.legs().stream().map(ValidatedJourney.Leg::trainNumber).collect(Collectors.joining(",")));
        f.setCreatedAt(Instant.now().toString());
        if (memory) {
            mem.put(f.getJourneyId() + "#" + email, f);
        } else {
            table.putItem(f);
        }
    }

    public Summary summary() {
        long total = 0;
        long yes = 0;
        Iterable<Feedback> all = memory ? mem.values() : table.scan().items();
        for (Feedback f : all) {
            total++;
            if ("yes".equals(f.getHelpful())) {
                yes++;
            }
        }
        return new Summary(total, yes, total - yes);
    }

    private static String clean(String comment) {
        if (comment == null) {
            return null;
        }
        String c = comment.replaceAll("\\p{Cntrl}", " ").trim();
        if (c.isEmpty()) {
            return null;
        }
        return c.length() > MAX_COMMENT ? c.substring(0, MAX_COMMENT) : c;
    }
}