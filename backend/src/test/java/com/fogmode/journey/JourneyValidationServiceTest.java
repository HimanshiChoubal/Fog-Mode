package com.fogmode.journey;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

import java.time.LocalDate;
import java.time.LocalTime;
import java.util.List;
import java.util.Optional;
import java.util.Set;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

import com.fogmode.config.FogProperties;
import com.fogmode.journey.JourneyValidationService.ValidationResult;
import com.fogmode.journey.TimetableService.Station;
import com.fogmode.journey.TimetableService.Stop;
import com.fogmode.journey.TimetableService.Train;

class JourneyValidationServiceTest {

    static final Set<String> ALL_DAYS = Set.of("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN");
    private static final LocalDate DAY = LocalDate.of(2026, 12, 26); // a Saturday

    private final TimetableService timetable = mock(TimetableService.class);

    static Stop stop(int seq, String code, String arrival, String departure, int dayOffset) {
        return new Stop(seq, code, code, arrival == null ? null : LocalTime.parse(arrival),
                departure == null ? null : LocalTime.parse(departure), dayOffset);
    }

    static Train train(String number, Set<String> days, Stop... stops) {
        return new Train(number, "Train " + number, "SUPERFAST", days, List.of(stops));
    }

    static FogProperties props(boolean replay) {
        return new FogProperties(null, null, null, null, null, new FogProperties.Replay(replay), null);
    }

    @BeforeEach
    void timetableData() {
        when(timetable.findTrain("12723")).thenReturn(Optional.of(train("12723", ALL_DAYS,
                stop(0, "NGP", null, "16:50", 0), stop(1, "NDLS", "09:30", null, 1))));
        when(timetable.findTrain("12497")).thenReturn(Optional.of(train("12497", ALL_DAYS,
                stop(0, "NDLS", null, "15:15", 0), stop(1, "ASR", "22:45", null, 0))));
        when(timetable.findTrain("12013")).thenReturn(Optional.of(train("12013", ALL_DAYS,
                stop(0, "NDLS", null, "07:20", 0), stop(1, "ASR", "13:35", null, 0))));
        when(timetable.findStation("NDLS")).thenReturn(Optional.of(new Station("NDLS", "New Delhi", 40, List.of())));
    }

    private JourneyValidationService service(boolean replay) {
        return new JourneyValidationService(timetable, props(replay));
    }

    private static JourneyRequest request(LocalDate day, JourneyLeg... legs) {
        JourneyRequest r = new JourneyRequest();
        r.setTravelDate(day);
        r.setLegs(List.of(legs));
        return r;
    }

    @Test
    void comfortableChangeHasTheScheduledGap() {
        ValidationResult r = service(true).validate(request(DAY,
                new JourneyLeg("12723", "NGP", "NDLS"), new JourneyLeg("12497", "NDLS", "ASR")));
        assertTrue(r.ok(), () -> String.valueOf(r.errors()));
        assertEquals(1, r.journey().connections().size());
        assertEquals(345L, r.journey().connections().get(0).scheduledBufferMinutes());
        assertEquals(40, r.journey().connections().get(0).minTransferMinutes());
    }

    @Test
    void overnightTrainArrivesOnTheNextDay() {
        ValidationResult r = service(true).validate(request(DAY, new JourneyLeg("12723", "NGP", "NDLS")));
        assertTrue(r.ok(), () -> String.valueOf(r.errors()));
        assertEquals(DAY.plusDays(1), r.journey().legs().get(0).scheduledArrival().toLocalDate());
    }

    @Test
    void unknownTrainIsRejected() {
        when(timetable.findTrain("99999")).thenReturn(Optional.empty());
        ValidationResult r = service(true).validate(request(DAY, new JourneyLeg("99999", "NGP", "NDLS")));
        assertFalse(r.ok());
        assertTrue(r.errors().stream().anyMatch(e -> e.contains("not in the timetable")));
    }

    @Test
    void wrongDirectionIsRejected() {
        ValidationResult r = service(true).validate(request(DAY, new JourneyLeg("12723", "NDLS", "NGP")));
        assertFalse(r.ok());
        assertTrue(r.errors().stream().anyMatch(e -> e.contains("does not run from")));
    }

    @Test
    void trainThatDoesNotRunOnThatDayIsRejected() {
        when(timetable.findTrain("12723")).thenReturn(Optional.of(train("12723", Set.of("MON"),
                stop(0, "NGP", null, "16:50", 0), stop(1, "NDLS", "09:30", null, 1))));
        ValidationResult r = service(true).validate(request(LocalDate.of(2026, 12, 22), // a Tuesday
                new JourneyLeg("12723", "NGP", "NDLS")));
        assertFalse(r.ok());
        assertTrue(r.errors().stream().anyMatch(e -> e.contains("does not run on")));
    }

    @Test
    void secondTrainTheNextDayIsASeparateJourney() {
        ValidationResult r = service(true).validate(request(DAY,
                new JourneyLeg("12723", "NGP", "NDLS"), new JourneyLeg("12013", "NDLS", "ASR")));
        assertFalse(r.ok());
        assertTrue(r.errors().stream().anyMatch(e -> e.contains("separate journey")));
    }

    @Test
    void pastDatesNeedReplayMode() {
        LocalDate past = LocalDate.of(2020, 1, 1);
        ValidationResult blocked = service(false).validate(request(past, new JourneyLeg("12497", "NDLS", "ASR")));
        assertFalse(blocked.ok());
        assertTrue(blocked.errors().stream().anyMatch(e -> e.contains("cannot be in the past")));

        ValidationResult allowed = service(true).validate(request(past, new JourneyLeg("12497", "NDLS", "ASR")));
        assertTrue(allowed.ok(), () -> String.valueOf(allowed.errors()));
    }
}