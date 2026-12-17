package com.fogmode.alternatives;

import java.time.Duration;
import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Optional;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;
import org.springframework.web.client.RestClientException;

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

@Service
public class AlternativesService {

    private static final Logger log = LoggerFactory.getLogger(AlternativesService.class);

    private static final int WINDOW_HOURS = 24;
    private static final int SEARCH_LIMIT = 40;
    private static final int MAX_CANDIDATES = 8;
    private static final int MAX_OPTIONS = 3;
    private static final int DEFAULT_MIN_TRANSFER_MINUTES = 30;
    private static final int NEARBY_TRANSFER_EXTRA_MINUTES = 45; // same rule as journey validation
    private static final int GOOD_MAKE_PERCENT = 80;

    public record Alternative(
            String trainNumber,
            String trainName,
            String trainType,
            String boardCode,
            String boardName,
            String alightCode,
            String alightName,
            LocalDateTime scheduledDeparture,
            LocalDateTime scheduledArrival,
            Integer makeConnectionPercent,
            Integer expectedDelayMinutes,
            LocalDateTime expectedArrival,
            String confidence,
            boolean testData,
            boolean stationChange,
            List<String> notes) {
    }

    public record ConnectionAlternatives(int fromLeg, int toLeg, List<Alternative> options, List<String> notes) {
    }

    private final TrainFinder finder;
    private final TimetableService timetable;
    private final MlServiceClient ml;
    private final ConnectionRiskEngine engine;

    public AlternativesService(TrainFinder finder, TimetableService timetable, MlServiceClient ml,
                               ConnectionRiskEngine engine) {
        this.finder = finder;
        this.timetable = timetable;
        this.ml = ml;
        this.engine = engine;
    }

    /** One entry per connection, in order. Only amber and red connections get a search. */
    public List<ConnectionAlternatives> forAssessment(JourneyAssessment assessment) {
        List<ConnectionAlternatives> out = new ArrayList<>();
        List<ValidatedJourney.Connection> connections = assessment.journey().connections();
        for (int i = 0; i < connections.size(); i++) {
            ValidatedJourney.Connection c = connections.get(i);
            ConnectionRisk risk = assessment.connections().get(i);
            if (!"red".equals(risk.level()) && !"amber".equals(risk.level())) {
                out.add(new ConnectionAlternatives(c.fromLeg(), c.toLeg(), List.of(), List.of()));
                continue;
            }
            try {
                out.add(search(assessment.journey(), c, risk));
            } catch (RuntimeException e) {
                log.warn("Alternatives search failed: {}", e.getMessage());
                out.add(new ConnectionAlternatives(c.fromLeg(), c.toLeg(), List.of(),
                        List.of("Alternatives could not be searched right now.")));
            }
        }
        return out;
    }

    private ConnectionAlternatives search(ValidatedJourney journey, ValidatedJourney.Connection c, ConnectionRisk risk) {
        List<String> notes = new ArrayList<>();
        ValidatedJourney.Leg next = journey.legs().get(c.toLeg() - 1);
        String destination = next.alightCode();

        Optional<Station> here = timetable.findStation(c.arriveStationCode());
        int minHere = here.map(Station::minTransferMinutes).orElse(DEFAULT_MIN_TRANSFER_MINUTES);
        List<String> boardCodes = new ArrayList<>();
        boardCodes.add(c.arriveStationCode());
        here.ifPresent(s -> boardCodes.addAll(s.nearby()));

        DelayEstimate arrival = risk.arrivalDelay();
        int bestCaseDelay = arrival.usable() ? arrival.p10() : 0;

        LocalDateTime earliest = c.scheduledArrival().plusMinutes(minHere);
        List<Trip> found = finder.findTrips(boardCodes, destination, earliest, WINDOW_HOURS, SEARCH_LIMIT,
                t -> t.trainNumber().equals(next.trainNumber())
                        && t.departure().equals(next.scheduledDeparture())
                        && t.boardCode().equals(next.boardCode()));

        // Keep trains that could be caught even when the first train runs at its best-case delay.
        Map<String, Integer> minByStation = new HashMap<>();
        List<Trip> chosen = new ArrayList<>();
        for (Trip t : found) {
            int need = minTransferFor(t.boardCode(), c.arriveStationCode(), minHere, minByStation);
            LocalDateTime plausible = c.scheduledArrival().plusMinutes((long) bestCaseDelay + need);
            if (!t.departure().isBefore(plausible)) {
                chosen.add(t);
            }
            if (chosen.size() >= MAX_CANDIDATES) {
                break;
            }
        }
        if (journey.legs().size() > c.toLeg()) {
            notes.add("Trains after this change are not rechecked for these alternatives.");
        }
        if (chosen.isEmpty()) {
            return new ConnectionAlternatives(c.fromLeg(), c.toLeg(), List.of(), notes);
        }

        LinkedHashSet<MlServiceClient.Item> items = new LinkedHashSet<>();
        for (Trip t : chosen) {
            items.add(new MlServiceClient.Item(t.trainNumber(), t.boardCode(), t.originDate().toString()));
            items.add(new MlServiceClient.Item(t.trainNumber(), t.alightCode(), t.originDate().toString()));
        }
        Map<String, DelayEstimate> estimates = new HashMap<>();
        try {
            MlServiceClient.Response response = ml.predict(new ArrayList<>(items));
            if (response != null && response.predictions() != null) {
                for (MlServiceClient.Prediction p : response.predictions()) {
                    estimates.put(key(p.trainNumber(), p.stationCode(), p.targetDate()), toEstimate(p));
                }
            }
        } catch (RestClientException e) {
            log.warn("Delay prediction failed for alternatives: {}", e.getMessage());
            notes.add("The delay prediction service is not reachable, so only scheduled times are shown.");
        }

        List<Alternative> options = new ArrayList<>();
        for (Trip t : chosen) {
            String date = t.originDate().toString();
            DelayEstimate departureEst = lookup(estimates, t.trainNumber(), t.boardCode(), date);
            DelayEstimate destinationEst = lookup(estimates, t.trainNumber(), t.alightCode(), date);

            boolean stationChange = !t.boardCode().equals(c.arriveStationCode());
            int need = minTransferFor(t.boardCode(), c.arriveStationCode(), minHere, minByStation);
            long buffer = Duration.between(c.scheduledArrival(), t.departure()).toMinutes();
            ValidatedJourney.Connection candidate = new ValidatedJourney.Connection(
                    c.fromLeg(), c.toLeg(),
                    c.arriveStationCode(), c.arriveStationName(),
                    t.boardCode(), t.boardName(),
                    c.scheduledArrival(), t.departure(),
                    buffer, need, stationChange);
            ConnectionRisk r = engine.assess(candidate, arrival, departureEst);

            Integer make = r.hasEstimate() ? Integer.valueOf(100 - r.missPercent()) : null;
            Integer expectedDelay = destinationEst.usable() ? destinationEst.p50() : null;
            LocalDateTime expectedArrival = expectedDelay == null ? null : t.arrival().plusMinutes(expectedDelay);

            List<String> altNotes = new ArrayList<>();
            if (stationChange) {
                altNotes.add("Leaves from " + t.boardName() + " (" + t.boardCode()
                        + "), a different station. Allow time to travel between stations.");
            }
            if (expectedDelay == null) {
                altNotes.add("No delay estimate for the arrival, so only the scheduled arrival time is known.");
            }

            boolean test = (r.hasEstimate() && r.testData())
                    || (destinationEst.usable() && isTestData(destinationEst.dataSource()));

            options.add(new Alternative(
                    t.trainNumber(), t.trainName(), t.trainType(),
                    t.boardCode(), t.boardName(), t.alightCode(), t.alightName(),
                    t.departure(), t.arrival(),
                    make, expectedDelay, expectedArrival,
                    r.hasEstimate() ? r.confidence() : "none",
                    test, stationChange, altNotes));
        }

        options.sort(ORDER);
        List<Alternative> top = options.size() > MAX_OPTIONS ? new ArrayList<>(options.subList(0, MAX_OPTIONS)) : options;
        return new ConnectionAlternatives(c.fromLeg(), c.toLeg(), top, notes);
    }

    /** Good options (80%+ chance) come first, soonest expected arrival first.
     *  Then the rest by chance of making it. Options with no estimate come last. */
    private static final Comparator<Alternative> ORDER = (x, y) -> {
        int gx = group(x);
        int gy = group(y);
        if (gx != gy) {
            return Integer.compare(gx, gy);
        }
        if (gx == 0) {
            return arrivalKey(x).compareTo(arrivalKey(y));
        }
        if (gx == 1) {
            int byChance = Integer.compare(y.makeConnectionPercent(), x.makeConnectionPercent());
            return byChance != 0 ? byChance : arrivalKey(x).compareTo(arrivalKey(y));
        }
        return x.scheduledDeparture().compareTo(y.scheduledDeparture());
    };

    private static int group(Alternative a) {
        if (a.makeConnectionPercent() == null) {
            return 2;
        }
        return a.makeConnectionPercent() >= GOOD_MAKE_PERCENT ? 0 : 1;
    }

    private static LocalDateTime arrivalKey(Alternative a) {
        return a.expectedArrival() != null ? a.expectedArrival() : a.scheduledArrival();
    }

    private int minTransferFor(String boardCode, String arriveCode, int minHere, Map<String, Integer> cache) {
        if (boardCode.equals(arriveCode)) {
            return minHere;
        }
        int other = cache.computeIfAbsent(boardCode,
                code -> timetable.findStation(code).map(Station::minTransferMinutes).orElse(DEFAULT_MIN_TRANSFER_MINUTES));
        return Math.max(minHere, other) + NEARBY_TRANSFER_EXTRA_MINUTES;
    }

    private static boolean isTestData(String source) {
        return "mock".equals(source) || "mixed".equals(source) || "none".equals(source);
    }

    private static DelayEstimate lookup(Map<String, DelayEstimate> estimates, String train, String station, String date) {
        DelayEstimate e = estimates.get(key(train, station, date));
        return e != null ? e : DelayEstimate.missing(train, station, "No prediction was returned.");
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