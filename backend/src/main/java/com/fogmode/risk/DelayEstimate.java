package com.fogmode.risk;

import java.util.List;

public record DelayEstimate(
        String trainNumber,
        String stationCode,
        String status,
        Integer p10,
        Integer p50,
        Integer p90,
        String confidence,
        String dataSource,
        int historyDays,
        List<String> notes) {

    public boolean usable() {
        return "ok".equals(status) && p10 != null && p50 != null && p90 != null;
    }

    public static DelayEstimate missing(String trainNumber, String stationCode, String note) {
        return new DelayEstimate(trainNumber, stationCode, "no_data", null, null, null,
                "none", "none", 0, List.of(note));
    }
}