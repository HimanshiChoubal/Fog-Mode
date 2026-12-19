package com.fogmode.alternatives;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.util.List;
import java.util.Optional;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.web.client.ResourceAccessException;

import com.fogmode.alternatives.AlternativesService.ConnectionAlternatives;
import com.fogmode.journey.TimetableService;
import com.fogmode.journey.TimetableService.Station;
import com.fogmode.journey.TrainFinder;
import com.fogmode.journey.TrainFinder.Trip;
import com.fogmode.journey.ValidatedJourney;
import com.fogmode.orchestration.MlServiceClient;
import com.fogmode.risk.ConnectionRisk;
import com.fogmode.risk.ConnectionRiskEngine;
import com.fogmode.risk.DelayEstimate;
import com.fogmode.risk.JourneyAssessment;

class AlternativesServiceTest {

    private static final LocalDate DAY = LocalDate.of(2026, 12, 27);

    private final TrainFinder finder = mock(TrainFinder.class);
    private final TimetableService timetable = mock(TimetableService.class);
    private final MlServiceClient ml = mock(MlServiceClient.class);
    private final AlternativesService service =
            new AlternativesService(finder, timetable, ml, new ConnectionRiskEngine(5000, 0.40, 0.0));

    /** The first train arrives 09:30 and the second leaves 10:00: 30 min of gap, 40 min needed. */
    private static ValidatedJourney journey() {
        ValidatedJourney.Leg first = new ValidatedJourney.Leg(1, "12723", "Telangana Express", "SUPERFAST",
                "NGP", "Nagpur", "NDLS", "New Delhi",
                LocalDateTime.of(2026, 12, 26, 16, 50), LocalDateTime.of(2026, 12, 27, 9, 30), LocalDate.of(2026, 12, 26));
        ValidatedJourney.Leg second = new ValidatedJourney.Leg(2, "12497", "Shan-e-Punjab Express", "SUPERFAST",
                "NDLS", "New Delhi", "ASR", "Amritsar Jn",
                LocalDateTime.of(2026, 12, 27, 10, 0), LocalDateTime.of(2026, 12, 27, 17, 0), DAY);
        ValidatedJourney.Connection c = new ValidatedJourney.Connection(1, 2, "NDLS", "New Delhi", "NDLS", "New Delhi",
                LocalDateTime.of(2026, 12, 27, 9, 30), LocalDateTime.of(2026, 12, 27, 10, 0), 30, 40, false);
        return new ValidatedJourney(LocalDate.of(2026, 12, 26), List.of(first, second), List.of(c));
    }

    private static JourneyAssessment assessment(String level) {
        DelayEstimate arrival = new DelayEstimate("12723", "NDLS", "ok", 0, 60, 150, "medium", "historical", 30, List.of());
        DelayEstimate departure = new DelayEstimate("12497", "NDLS", "ok", 0, 0, 10, "medium", "historical", 30, List.of());
        ConnectionRisk risk = new ConnectionRisk(1, 2, "New Delhi", 30, 40, -10, "ok", 0.9, 90, level,
                "medium", false, arrival, departure, List.of());
        return new JourneyAssessment(journey(), List.of(risk), "v", true, List.of());
    }

    private static Trip trip(String number, String name, LocalDateTime dep, LocalDateTime arr) {
        return new Trip(number, name, "SUPERFAST", "NDLS", "New Delhi", "ASR", "Amritsar Jn", dep, arr, DAY);
    }

    private static MlServiceClient.Prediction pred(String train, String station, int p10, int p50, int p90) {
        return new MlServiceClient.Prediction(train, station, DAY.toString(), "ok", p10, p50, p90,
                "medium", "persistence", "historical", 30, List.of());
    }

    private final Trip early = trip("12013", "Amritsar Shatabdi",
            LocalDateTime.of(2026, 12, 27, 10, 30), LocalDateTime.of(2026, 12, 27, 16, 30));
    private final Trip late = trip("12014", "Late Express",
            LocalDateTime.of(2026, 12, 27, 15, 15), LocalDateTime.of(2026, 12, 27, 21, 0));

    @BeforeEach
    void data() {
        when(timetable.findStation("NDLS")).thenReturn(Optional.of(new Station("NDLS", "New Delhi", 40, List.of())));
        when(finder.findTrips(any(), eq("ASR"), any(), anyInt(), anyInt(), any())).thenReturn(List.of(early, late));
    }

    @Test
    void anOptionLikelyToBeCaughtComesBeforeOneThatLeavesSooner() {
        when(ml.predict(any())).thenReturn(new MlServiceClient.Response("v", List.of(
                pred("12013", "NDLS", 0, 0, 10), pred("12013", "ASR", 0, 5, 20),
                pred("12014", "NDLS", 0, 0, 10), pred("12014", "ASR", 0, 5, 20))));

        ConnectionAlternatives result = service.forAssessment(assessment("red")).get(0);

        assertEquals(2, result.options().size());
        assertEquals("12014", result.options().get(0).trainNumber());
        assertTrue(result.options().get(0).makeConnectionPercent() >= 80);
        assertEquals("12013", result.options().get(1).trainNumber());
        assertTrue(result.options().get(1).makeConnectionPercent() < 80);
    }

    @Test
    void aConnectionThatLooksFineGetsNoSearch() {
        ConnectionAlternatives result = service.forAssessment(assessment("green")).get(0);
        assertTrue(result.options().isEmpty());
        verify(finder, never()).findTrips(any(), any(), any(), anyInt(), anyInt(), any());
    }

    @Test
    void withoutDelayEstimatesOnlyScheduledTimesAreShownAndTheUserIsTold() {
        when(ml.predict(any())).thenThrow(new ResourceAccessException("down"));

        ConnectionAlternatives result = service.forAssessment(assessment("red")).get(0);

        assertEquals(2, result.options().size());
        assertNull(result.options().get(0).makeConnectionPercent());
        assertEquals("12013", result.options().get(0).trainNumber()); // no estimates: soonest first
        assertTrue(result.notes().stream().anyMatch(n -> n.contains("not reachable")));
    }

    @Test
    void noTrainsMeansAnEmptyList() {
        when(finder.findTrips(any(), eq("ASR"), any(), anyInt(), anyInt(), any())).thenReturn(List.of());
        ConnectionAlternatives result = service.forAssessment(assessment("red")).get(0);
        assertTrue(result.options().isEmpty());
    }
}