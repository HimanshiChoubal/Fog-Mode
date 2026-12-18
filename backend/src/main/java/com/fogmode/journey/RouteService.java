package com.fogmode.journey;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.LocalTime;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;

import org.springframework.stereotype.Service;

import com.fogmode.journey.JourneyValidationService.ValidationResult;
import com.fogmode.journey.RoutePlanner.Itinerary;
import com.fogmode.journey.TrainFinder.Trip;
import com.fogmode.orchestration.JourneyAssessmentService;
import com.fogmode.risk.ConnectionRisk;
import com.fogmode.risk.JourneyAssessment;

@Service
public class RouteService {

    public record Option(
            List<Trip> legs,
            String travelDate,
            LocalDateTime departure,
            LocalDateTime arrival,
            long totalMinutes,
            String changeStation,
            Long gapMinutes,
            String level,
            Integer missPercent,
            String confidence,
            boolean testData) {

        public String label() {
            return switch (level) {
                case "none" -> "Direct train";
                case "green" -> "Likely OK";
                case "amber" -> "At risk";
                case "red" -> "Likely to miss";
                default -> "No estimate";
            };
        }
    }

    private static final int MAX_ASSESSED = 8;
    private static final int MAX_SHOWN = 6;

    private final RoutePlanner planner;
    private final JourneyValidationService validation;
    private final JourneyAssessmentService assessments;

    public RouteService(RoutePlanner planner, JourneyValidationService validation, JourneyAssessmentService assessments) {
        this.planner = planner;
        this.validation = validation;
        this.assessments = assessments;
    }

    public List<Option> search(String from, String to, LocalDate date, LocalTime time) {
        List<Itinerary> found = planner.plan(from, to, date.atTime(time), MAX_ASSESSED);
        List<Option> options = new ArrayList<>();

        for (Itinerary it : found) {
            JourneyRequest request = new JourneyRequest();
            request.setTravelDate(it.departure().toLocalDate());
            List<JourneyLeg> legs = new ArrayList<>();
            for (Trip t : it.legs()) {
                legs.add(new JourneyLeg(t.trainNumber(), t.boardCode(), t.alightCode()));
            }
            request.setLegs(legs);

            ValidationResult result = validation.validate(request);
            if (!result.ok()) {
                continue;
            }
            JourneyAssessment assessment = assessments.assess(result.journey());

            Integer miss = null;
            boolean testData = false;
            for (ConnectionRisk r : assessment.connections()) {
                if (r.hasEstimate() && (miss == null || r.missPercent() > miss)) {
                    miss = r.missPercent();
                }
                testData = testData || r.testData();
            }

            options.add(new Option(
                    it.legs(),
                    request.getTravelDate().toString(),
                    it.departure(),
                    it.arrival(),
                    it.totalMinutes(),
                    it.changeStation(),
                    it.gapMinutes(),
                    SavedJourneyService.worstLevel(assessment),
                    miss,
                    SavedJourneyService.weakestConfidence(assessment),
                    testData));
        }

        options.sort(Comparator.comparingInt((Option o) -> bucket(o.level())).thenComparing(Option::arrival));
        return options.size() > MAX_SHOWN ? new ArrayList<>(options.subList(0, MAX_SHOWN)) : options;
    }

    /** Safe options first (direct trains and green connections), risky ones last. */
    private static int bucket(String level) {
        return switch (level) {
            case "none", "green" -> 0;
            case "amber", "unknown" -> 1;
            default -> 2;
        };
    }
}