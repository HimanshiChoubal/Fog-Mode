package com.fogmode.internalapi;

import java.time.LocalDate;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.stream.Collectors;

import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.client.RestClientException;

import com.fogmode.alternatives.AlternativesService;
import com.fogmode.alternatives.AlternativesService.ConnectionAlternatives;
import com.fogmode.journey.JourneyLeg;
import com.fogmode.journey.JourneyRequest;
import com.fogmode.journey.JourneyValidationService;
import com.fogmode.journey.JourneyValidationService.ValidationResult;
import com.fogmode.journey.TimetableService;
import com.fogmode.journey.TimetableService.Station;
import com.fogmode.journey.TimetableService.Train;
import com.fogmode.journey.TrainFinder;
import com.fogmode.journey.TrainFinder.Trip;
import com.fogmode.orchestration.JourneyAssessmentService;
import com.fogmode.risk.JourneyAssessment;

import jakarta.validation.ConstraintViolation;
import jakarta.validation.Validator;

/** Read-only endpoints for the agent service. Every number comes from the engines, never from the agent. */
@RestController
@RequestMapping("/internal/v1")
public class InternalApiController {

    public record AssessResponse(
            String status,
            List<String> errors,
            JourneyAssessment assessment,
            List<ConnectionAlternatives> alternatives) {

        static AssessResponse invalid(List<String> errors) {
            return new AssessResponse("invalid", errors, null, List.of());
        }
    }

    private final TimetableService timetable;
    private final TrainFinder finder;
    private final JourneyValidationService validation;
    private final JourneyAssessmentService assessments;
    private final AlternativesService alternatives;
    private final Validator validator;

    public InternalApiController(TimetableService timetable, TrainFinder finder,
                                 JourneyValidationService validation, JourneyAssessmentService assessments,
                                 AlternativesService alternatives, Validator validator) {
        this.timetable = timetable;
        this.finder = finder;
        this.validation = validation;
        this.assessments = assessments;
        this.alternatives = alternatives;
        this.validator = validator;
    }

    @GetMapping("/stations/search")
    public List<Station> searchStations(@RequestParam("q") String q) {
        String needle = q == null ? "" : q.trim().toLowerCase(Locale.ROOT);
        if (needle.isEmpty()) {
            return List.of();
        }
        return timetable.listStations().stream()
                .filter(s -> s.code().equalsIgnoreCase(needle)
                        || (s.name() != null && s.name().toLowerCase(Locale.ROOT).contains(needle)))
                .limit(10)
                .collect(Collectors.toList());
    }

    @GetMapping("/trains/{trainNumber}")
    public ResponseEntity<Train> train(@PathVariable("trainNumber") String trainNumber) {
        return timetable.findTrain(trainNumber)
                .map(ResponseEntity::ok)
                .orElseGet(() -> ResponseEntity.notFound().build());
    }

    @GetMapping("/trains/between")
    public List<Trip> between(@RequestParam("from") String from,
                              @RequestParam("to") String to,
                              @RequestParam("date") LocalDate date) {
        String board = from.trim().toUpperCase(Locale.ROOT);
        String alight = to.trim().toUpperCase(Locale.ROOT);
        return finder.findTrips(List.of(board), alight, date.atStartOfDay(), 24, 10, t -> false);
    }

    @PostMapping("/journeys/assess")
    public ResponseEntity<AssessResponse> assess(@RequestBody JourneyRequest request) {
        normalize(request);

        List<String> errors = validator.validate(request).stream()
                .map(ConstraintViolation::getMessage)
                .distinct()
                .sorted()
                .collect(Collectors.toList());
        if (!errors.isEmpty()) {
            return ResponseEntity.status(HttpStatus.BAD_REQUEST).body(AssessResponse.invalid(errors));
        }

        try {
            ValidationResult result = validation.validate(request);
            if (!result.ok()) {
                return ResponseEntity.status(HttpStatus.UNPROCESSABLE_ENTITY)
                        .body(AssessResponse.invalid(result.errors()));
            }
            JourneyAssessment assessment = assessments.assess(result.journey());
            List<ConnectionAlternatives> alts = alternatives.forAssessment(assessment);
            return ResponseEntity.ok(new AssessResponse("ok", List.of(), assessment, alts));
        } catch (RestClientException e) {
            return ResponseEntity.status(HttpStatus.SERVICE_UNAVAILABLE)
                    .body(AssessResponse.invalid(List.of("The timetable service is not reachable.")));
        }
    }

    private static void normalize(JourneyRequest request) {
        List<JourneyLeg> legs = request.getLegs() == null ? new ArrayList<>() : new ArrayList<>(request.getLegs());
        legs.removeIf(l -> l == null
                || (blank(l.getTrainNumber()) && blank(l.getBoardStation()) && blank(l.getAlightStation())));
        for (JourneyLeg l : legs) {
            l.setTrainNumber(blank(l.getTrainNumber()) ? "" : l.getTrainNumber().trim());
            l.setBoardStation(blank(l.getBoardStation()) ? "" : l.getBoardStation().trim().toUpperCase(Locale.ROOT));
            l.setAlightStation(blank(l.getAlightStation()) ? "" : l.getAlightStation().trim().toUpperCase(Locale.ROOT));
        }
        request.setLegs(legs);
    }

    private static boolean blank(String s) {
        return s == null || s.isBlank();
    }
}