package com.fogmode.risk;

import java.util.ArrayList;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Objects;
import java.util.Random;
import java.util.Set;

import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Service;

import com.fogmode.config.FogProperties;
import com.fogmode.journey.ValidatedJourney;

@Service
public class ConnectionRiskEngine {

    private static final double Z80 = 1.2816;
    private static final double AMBER_FROM = 0.15;
    private static final double MAX_CORRELATION = 0.95;

    private final int samples;
    private final double threshold;
    private final double rho;

    @Autowired
    public ConnectionRiskEngine(FogProperties props) {
        this(props.risk().monteCarloSamples(), props.risk().missThreshold(), props.risk().delayCorrelation());
    }

    public ConnectionRiskEngine(int samples, double threshold) {
        this(samples, threshold, 0.0);
    }

    /** rho is how strongly the two trains' delays move together (0 = independent). Only 0 to 0.95 is accepted. */
    public ConnectionRiskEngine(int samples, double threshold, double rho) {
        this.samples = Math.max(1000, samples);
        this.threshold = threshold;
        this.rho = Math.max(0.0, Math.min(MAX_CORRELATION, rho));
    }


    public ConnectionRisk assess(ValidatedJourney.Connection c, DelayEstimate arrival, DelayEstimate departure) {
        long slack = c.scheduledBufferMinutes() - c.minTransferMinutes();

        Set<String> notes = new LinkedHashSet<>();
        addNotes(notes, arrival);
        addNotes(notes, departure);

        if (!arrival.usable() || !departure.usable()) {
            notes.add("No probability is shown because a delay estimate is missing.");
            return new ConnectionRisk(
                    c.fromLeg(), c.toLeg(), c.arriveStationName(),
                    c.scheduledBufferMinutes(), c.minTransferMinutes(), slack,
                    "unknown", null, null, "unknown", "none", false,
                    arrival, departure, new ArrayList<>(notes));
        }

        long seed = Objects.hash(
                c.fromLeg(), c.toLeg(), c.scheduledArrival(), c.scheduledDeparture(),
                arrival.trainNumber(), arrival.stationCode(), arrival.p10(), arrival.p50(), arrival.p90(),
                departure.trainNumber(), departure.stationCode(), departure.p10(), departure.p50(), departure.p90());
        Random rng = new Random(seed);

        double second = Math.sqrt(1.0 - rho * rho);
        int misses = 0;
        for (int i = 0; i < samples; i++) {
            double z1 = rng.nextGaussian();
            double z2 = rho * z1 + second * rng.nextGaussian();
            double arrivalDelay = value(arrival, z1);
            double departureDelay = value(departure, z2);
            if (arrivalDelay - departureDelay > slack) {
                misses++;
            }
        }

        double p = misses / (double) samples;
        int percent = (int) Math.round(p * 100);
        String level = p >= threshold ? "red" : (p >= AMBER_FROM ? "amber" : "green");
        String confidence = weaker(arrival.confidence(), departure.confidence());
        boolean testData = isTestData(arrival.dataSource()) || isTestData(departure.dataSource());

        notes.add("The delay recorded at the change station is used for both the first train's arrival and the second train's departure.");
        if (rho == 0.0) {
            notes.add("Assumes the two trains' delays are independent. Fog often affects both, so real risk can differ.");
        } else {
            notes.add("Assumes the two trains' delays move together to a degree of " + rho
                    + " (set from past data).");
        }

        return new ConnectionRisk(
                c.fromLeg(), c.toLeg(), c.arriveStationName(),
                c.scheduledBufferMinutes(), c.minTransferMinutes(), slack,
                "ok", p, percent, level, confidence, testData,
                arrival, departure, new ArrayList<>(notes));
    }

    /** Two-piece normal fitted to p10, p50 and p90, evaluated at the standard-normal draw z. Early running counts as zero delay. */
    private static double value(DelayEstimate e, double z) {
        double sigmaLow = Math.max(0, (e.p50() - e.p10()) / Z80);
        double sigmaHigh = Math.max(0, (e.p90() - e.p50()) / Z80);
        double v = e.p50() + z * (z < 0 ? sigmaLow : sigmaHigh);
        return Math.max(0, v);
    }

    private static boolean isTestData(String source) {
        return "mock".equals(source) || "mixed".equals(source) || "none".equals(source);
    }

    private static void addNotes(Set<String> target, DelayEstimate e) {
        if (e.notes() != null) {
            target.addAll(e.notes());
        }
    }

    private static int rank(String confidence) {
        return switch (confidence == null ? "none" : confidence) {
            case "high" -> 3;
            case "medium" -> 2;
            case "low" -> 1;
            default -> 0;
        };
    }

    private static String weaker(String a, String b) {
        return rank(a) <= rank(b) ? a : b;
    }
}