package com.fogmode.journey;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.util.List;
import java.util.Optional;
import java.util.Set;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

import com.fogmode.journey.TrainFinder.Trip;

import static com.fogmode.journey.JourneyValidationServiceTest.ALL_DAYS;
import static com.fogmode.journey.JourneyValidationServiceTest.stop;
import static com.fogmode.journey.JourneyValidationServiceTest.train;

class TrainFinderTest {

    private final TimetableService timetable = mock(TimetableService.class);
    private final TrainFinder finder = new TrainFinder(timetable);

    @BeforeEach
    void data() {
        when(timetable.trainNumbersAt("NGP")).thenReturn(Set.of("12723"));
        when(timetable.trainNumbersAt("NDLS")).thenReturn(Set.of("12723"));
        when(timetable.findTrain("12723")).thenReturn(Optional.of(train("12723", ALL_DAYS,
                stop(0, "NGP", null, "16:50", 0), stop(1, "NDLS", "09:30", null, 1))));
    }

    @Test
    void findsTheDepartureInsideTheWindow() {
        LocalDateTime earliest = LocalDate.of(2026, 12, 26).atStartOfDay();
        List<Trip> trips = finder.findTrips(List.of("NGP"), "NDLS", earliest, 24, 10, t -> false);
        assertEquals(1, trips.size());
        assertEquals(LocalDateTime.of(2026, 12, 26, 16, 50), trips.get(0).departure());
        assertEquals(LocalDateTime.of(2026, 12, 27, 9, 30), trips.get(0).arrival());
    }

    @Test
    void ignoresDeparturesOutsideTheWindow() {
        LocalDateTime earliest = LocalDateTime.of(2026, 12, 26, 17, 0);
        assertTrue(finder.findTrips(List.of("NGP"), "NDLS", earliest, 12, 10, t -> false).isEmpty());
    }

    @Test
    void ignoresTheWrongDirection() {
        LocalDateTime earliest = LocalDate.of(2026, 12, 26).atStartOfDay();
        assertTrue(finder.findTrips(List.of("NDLS"), "NGP", earliest, 24, 10, t -> false).isEmpty());
    }

    @Test
    void theExclusionFilterIsApplied() {
        LocalDateTime earliest = LocalDate.of(2026, 12, 26).atStartOfDay();
        assertTrue(finder.findTrips(List.of("NGP"), "NDLS", earliest, 24, 10, t -> true).isEmpty());
    }
}