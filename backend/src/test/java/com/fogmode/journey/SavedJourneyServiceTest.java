package com.fogmode.journey;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.util.List;

import org.junit.jupiter.api.Test;

class SavedJourneyServiceTest {

    @Test
    void legsSurviveEncodingAndParsing() {
        List<JourneyLeg> legs = SavedJourneyService.parseLegs("12723:NGP:NDLS|12497:NDLS:ASR");
        assertEquals(2, legs.size());
        assertEquals("12497", legs.get(1).getTrainNumber());
        assertEquals("NDLS", legs.get(1).getBoardStation());
        assertEquals("ASR", legs.get(1).getAlightStation());
    }

    @Test
    void routeListsEveryStationOnce() {
        List<JourneyLeg> legs = SavedJourneyService.parseLegs("12723:NGP:NDLS|12497:NDLS:ASR");
        assertEquals("NGP → NDLS → ASR", SavedJourneyService.route(legs));
    }

    @Test
    void badInputGivesNoLegs() {
        assertTrue(SavedJourneyService.parseLegs(null).isEmpty());
        assertTrue(SavedJourneyService.parseLegs("garbage").isEmpty());
    }
}