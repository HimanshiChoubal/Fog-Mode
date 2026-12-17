package com.fogmode.orchestration;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;
import org.springframework.web.client.RestClientException;

import com.fogmode.journey.ValidatedJourney;
import com.fogmode.risk.ConnectionRisk;
import com.fogmode.risk.ConnectionRiskEngine;
import com.fogmode.risk.DelayEstimate;
import com.fogmode.risk.JourneyAssessment;

@Service
public class JourneyAssessmentService {

    private static final Logger log = LoggerFactory.getLogger(JourneyAssessmentService.class);

    private final MlServiceClient ml;
    private final ConnectionRiskEngine engine;

    public JourneyAssessmentService(MlServiceClient ml, ConnectionRiskEngine engine) {
        this.ml = ml;
        this.engine = engine;
    }

    public JourneyAssessment assess(ValidatedJourney journey) {
        List<ValidatedJourney.Connection> connections = journey.connections();
        if (connections.isEmpty()) {
            return new JourneyAssessment(journey, List.of(), null, true, List.of());
        }

        Map<Integer, ValidatedJourney.Leg> legs = new HashMap<>();
        for (ValidatedJourney.Leg leg : journey.legs()) {
            legs.put(leg.number(), leg);
        }

        LinkedHashSet<MlServiceClient.Item> items = new LinkedHashSet<>();
        for (ValidatedJourney.Connection c : connections) {
            ValidatedJourney.Leg from = legs.get(c.fromLeg());
            ValidatedJourney.Leg to = legs.get(c.toLeg());
            items.add(new MlServiceClient.Item(from.trainNumber(), c.arriveStationCode(), from.originDate().toString()));
            items.add(new MlServiceClient.Item(to.trainNumber(), c.departStationCode(), to.originDate().toString()));
        }

        Map<String, DelayEstimate> estimates = new HashMap<>();
        List<String> warnings = new ArrayList<>();
        String modelVersion = null;
        boolean available = true;

        try {
            MlServiceClient.Response response = ml.predict(new ArrayList<>(items));
            if (response != null) {
                modelVersion = response.modelVersion();
                if (response.predictions() != null) {
                    for (MlServiceClient.Prediction p : response.predictions()) {
                        estimates.put(key(p.trainNumber(), p.stationCode(), p.targetDate()), toEstimate(p));
                    }
                }
            }
        } catch (RestClientException e) {
            log.warn("Delay prediction service call failed: {}", e.getMessage());
            available = false;
            warnings.add("The delay prediction service is not reachable, so no delay estimates are shown.");
        }

        List<ConnectionRisk> risks = new ArrayList<>();
        for (ValidatedJourney.Connection c : connections) {
            ValidatedJourney.Leg from = legs.get(c.fromLeg());
            ValidatedJourney.Leg to = legs.get(c.toLeg());
            DelayEstimate arrival = lookup(estimates, from.trainNumber(), c.arriveStationCode(),
                    from.originDate().toString(), available);
            DelayEstimate departure = lookup(estimates, to.trainNumber(), c.departStationCode(),
                    to.originDate().toString(), available);
            risks.add(engine.assess(c, arrival, departure));
        }

        return new JourneyAssessment(journey, risks, modelVersion, available, warnings);
    }

    private static DelayEstimate lookup(Map<String, DelayEstimate> estimates, String train, String station,
                                        String date, boolean available) {
        DelayEstimate e = estimates.get(key(train, station, date));
        if (e != null) {
            return e;
        }
        String note = available
                ? "No prediction was returned for train " + train + " at " + station + "."
                : "Delay prediction service unavailable.";
        return DelayEstimate.missing(train, station, note);
    }

    private static DelayEstimate toEstimate(MlServiceClient.Prediction p) {
        return new DelayEstimate(
                p.trainNumber(), p.stationCode(), p.status(),
                p.p10(), p.p50(), p.p90(),
                p.confidence(), p.dataSource(), p.historyDays(),
                p.notes() == null ? List.of() : p.notes());
    }

    private static String key(String train, String station, String date) {
        return train + "|" + station + "|" + date;
    }
}