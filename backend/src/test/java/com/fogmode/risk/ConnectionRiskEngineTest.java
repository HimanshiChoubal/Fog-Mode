package com.fogmode.risk;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.time.LocalDateTime;
import java.util.List;

import org.junit.jupiter.api.Test;

import com.fogmode.journey.ValidatedJourney;

class ConnectionRiskEngineTest {

    private final ConnectionRiskEngine engine = new ConnectionRiskEngine(5000, 0.40);

    private static ValidatedJourney.Connection conn(long buffer, int minTransfer) {
        LocalDateTime arr = LocalDateTime.of(2026, 12, 18, 9, 30);
        return new ValidatedJourney.Connection(
                1, 2, "NDLS", "New Delhi", "NDLS", "New Delhi",
                arr, arr.plusMinutes(buffer), buffer, minTransfer, false);
    }

    private static DelayEstimate est(String train, int p10, int p50, int p90) {
        return new DelayEstimate(train, "NDLS", "ok", p10, p50, p90, "medium", "live", 10, List.of());
    }

    @Test
    void almostCertainMissWhenFirstTrainIsMuchLater() {
        ConnectionRisk r = engine.assess(conn(45, 40), est("12723", 250, 300, 350), est("12497", 0, 0, 0));
        assertEquals("red", r.level());
        assertTrue(r.missPercent() >= 99);
    }

    @Test
    void safeWhenNoDelayAndLargeBuffer() {
        ConnectionRisk r = engine.assess(conn(345, 40), est("12723", 0, 0, 0), est("12497", 0, 0, 0));
        assertEquals("green", r.level());
        assertEquals(0, r.missPercent());
    }

    @Test
    void noProbabilityWhenAnEstimateIsMissing() {
        DelayEstimate missing = DelayEstimate.missing("12723", "NDLS", "No history");
        ConnectionRisk r = engine.assess(conn(345, 40), missing, est("12497", 0, 0, 0));
        assertEquals("unknown", r.level());
        assertNull(r.missProbability());
    }

    @Test
    void sameInputGivesSameResult() {
        DelayEstimate a = est("12723", 20, 90, 200);
        DelayEstimate b = est("12497", 0, 10, 40);
        ConnectionRisk r1 = engine.assess(conn(120, 40), a, b);
        ConnectionRisk r2 = engine.assess(conn(120, 40), a, b);
        assertEquals(r1.missPercent(), r2.missPercent());
    }

    @Test
    void delaysThatMoveTogetherLowerTheMissChanceWhenThereIsSpareTime() {
        ConnectionRiskEngine independent = new ConnectionRiskEngine(5000, 0.40, 0.0);
        ConnectionRiskEngine together = new ConnectionRiskEngine(5000, 0.40, 0.95);
        ConnectionRisk a = independent.assess(conn(70, 40), est("12723", 20, 60, 100), est("12497", 20, 60, 100));
        ConnectionRisk b = together.assess(conn(70, 40), est("12723", 20, 60, 100), est("12497", 20, 60, 100));
        assertTrue(b.missPercent() < a.missPercent());
    }
}