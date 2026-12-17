package com.fogmode.risk;

import java.util.List;

public record ConnectionRisk(
        int fromLeg,
        int toLeg,
        String stationName,
        long scheduledBufferMinutes,
        int minTransferMinutes,
        long slackMinutes,
        String status,
        Double missProbability,
        Integer missPercent,
        String level,
        String confidence,
        boolean testData,
        DelayEstimate arrivalDelay,
        DelayEstimate departureDelay,
        List<String> notes) {

    public boolean hasEstimate() {
        return "ok".equals(status);
    }

    public String label() {
        return switch (level) {
            case "green" -> "Likely OK";
            case "amber" -> "At risk";
            case "red" -> "Likely to miss";
            default -> "No estimate";
        };
    }
}