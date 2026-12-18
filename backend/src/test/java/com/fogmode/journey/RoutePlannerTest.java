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

import com.fogmode.journey.RoutePlanner.Itinerary;
import com.fogmode.journey.TimetableService.Station;
import com.fogmode.journey.TrainFinder.Trip;

import static com.fogmode.journey.JourneyValidationServiceTest.ALL_DAYS;
import static com.fogmode.journey.JourneyValidationServiceTest.stop;
import static com.fogmode.journey.JourneyValidationServiceTest.train;

class RoutePlannerTest {

    private static final LocalDateTime START = LocalDate.of(2026, 12, 26).atStartOfDay();

    private final TimetableService timetable = mock(TimetableService.class);
    private final TrainFinder finder = new TrainFinder(timetable);
    private final RoutePlanner planner = new RoutePlanner(finder, timetable);

    @BeforeEach
    void data() {
        when(timetable.trainNumbersAt("NGP")).thenReturn(Set.of("12723"));
        when(timetable.trainNumbersAt("NDLS")).thenReturn(Set.of("12723", "12497", "12013"));
        when(timetable.trainNumbersAt("ASR")).thenReturn(Set.of("12497", "12013"));
        when(timetable.findTrain("12723")).thenReturn(Optional.of(train("12723", ALL_DAYS,
                stop(0, "NGP", null, "16:50", 0), stop(1, "NDLS", "09:30", null, 1))));
        when(timetable.findTrain("12497")).thenReturn(Optional.of(train("12497", ALL_DAYS,
                stop(0, "NDLS", null, "15:15", 0), stop(1, "ASR", "22:45", null, 0))));
        when(timetable.findTrain("12013")).thenReturn(Optional.of(train("12013", ALL_DAYS,
                stop(0, "NDLS", null, "07:20", 0), stop(1, "ASR", "13:35", null, 0))));
        when(timetable.findStation("NDLS")).thenReturn(Optional.of(new Station("NDLS", "New Delhi", 40, List.of())));
    }

    @Test
    void findsTheChangeAtNewDelhi() {
        List<Itinerary> found = planner.plan("NGP", "ASR", START, 5);
        assertEquals(1, found.size());
        Itinerary it = found.get(0);
        assertEquals(List.of("12723", "12497"), it.legs().stream().map(Trip::trainNumber).toList());
        assertEquals(345L, it.gapMinutes());
        assertEquals("NDLS", it.legs().get(0).alightCode());
        assertEquals("NDLS (NDLS)", it.changeStation()); // the test helper uses the code as the station name
    }

    @Test
    void doesNotOfferAChangeShorterThanTheMinimum() {
        when(timetable.findTrain("12497")).thenReturn(Optional.of(train("12497", ALL_DAYS,
                stop(0, "NDLS", null, "10:00", 0), stop(1, "ASR", "17:00", null, 0)))); // 30 min after arrival
        assertTrue(planner.plan("NGP", "ASR", START, 5).isEmpty());
    }

    @Test
    void directTrainsAreListedWithoutAChange() {
        List<Itinerary> found = planner.plan("NGP", "NDLS", START, 5);
        assertEquals(1, found.size());
        assertEquals(1, found.get(0).legs().size());
        assertEquals(null, found.get(0).changeStation());
    }
}