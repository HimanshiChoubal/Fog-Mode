package com.fogmode.risk;

import java.util.List;

import com.fogmode.journey.ValidatedJourney;

public record JourneyAssessment(
        ValidatedJourney journey,
        List<ConnectionRisk> connections,
        String modelVersion,
        boolean predictionServiceAvailable,
        List<String> warnings) {
}