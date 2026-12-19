package com.fogmode.replay;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.util.List;
import java.util.Optional;

import org.junit.jupiter.api.Test;

import com.fogmode.journey.HistoryService;
import com.fogmode.journey.ValidatedJourney;

class ReplayServiceTest {

    private static final LocalDate ORIGIN_FIRST = LocalDate.of(2026, 12, 10);
    private static final LocalDate ORIGIN_SECOND = LocalDate.of(2026, 12, 11);

    private final HistoryService history = mock(HistoryService.class);
    private final ReplayService replay = new ReplayService(history);

    /** Gap 70 min, 40 min needed to change, so the spare time is 30 min. */
    private static ValidatedJourney journey(LocalDate travelDate) {
        ValidatedJourney.Leg first = new ValidatedJourney.Leg(1, "12723", "Telangana Express", "SUPERFAST",
                "NGP", "Nagpur", "NDLS", "New Delhi",
                LocalDateTime.of(2026, 12, 10, 16, 50), LocalDateTime.of(2026, 12, 11, 9, 30), ORIGIN_FIRST);
        ValidatedJourney.Leg second = new ValidatedJourney.Leg(2, "12497", "Shan-e-Punjab Express", "SUPERFAST",
                "NDLS", "New Delhi", "ASR", "Amritsar Jn",
                LocalDateTime.of(2026, 12, 11, 10, 40), LocalDateTime.of(2026, 12, 11, 18, 0), ORIGIN_SECOND);
        ValidatedJourney.Connection c = new ValidatedJourney.Connection(1, 2, "NDLS", "New Delhi", "NDLS", "New Delhi",
                LocalDateTime.of(2026, 12, 11, 9, 30), LocalDateTime.of(2026, 12, 11, 10, 40), 70, 40, false);
        return new ValidatedJourney(travelDate, List.of(first, second), List.of(c));
    }

    private void delays(Integer arrival, Integer departure) {
        when(history.actualDelay("12723", "NDLS", ORIGIN_FIRST)).thenReturn(Optional.ofNullable(arrival));
        when(history.actualDelay("12497", "NDLS", ORIGIN_SECOND)).thenReturn(Optional.ofNullable(departure));
    }

    private ReplayService.Outcome outcome() {
        return replay.outcomes(journey(ORIGIN_FIRST)).get(0);
    }

    @Test
    void aLateFirstTrainMeansTheConnectionWasMissed() {
        delays(80, 0);
        assertTrue(outcome().missed());
        assertTrue(outcome().text().contains("missed"));
    }

    @Test
    void aSmallDelayLeavesTheConnectionMade() {
        delays(20, 0);
        assertFalse(outcome().missed());
        assertTrue(outcome().text().contains("made"));
    }

    @Test
    void aDelayEqualToTheSpareTimeIsStillMade() {
        delays(30, 0);
        assertFalse(outcome().missed());
    }

    @Test
    void aLateSecondTrainCanSaveTheConnection() {
        delays(80, 60);
        assertFalse(outcome().missed());
    }

    @Test
    void missingDataGivesNoVerdict() {
        delays(null, 0);
        assertNull(outcome().missed());
        assertTrue(outcome().text().contains("not in the dataset"));
    }

    @Test
    void onlyPastDatesAreReplays() {
        assertTrue(replay.isReplay(journey(LocalDate.of(2020, 1, 1))));
        assertFalse(replay.isReplay(journey(LocalDate.now().plusDays(5))));
    }

    @Test
    void theOutcomeNamesBothDelays() {
        delays(80, 0);
        assertEquals(80, outcome().arrivalDelay());
        assertEquals(0, outcome().departureDelay());
    }
}