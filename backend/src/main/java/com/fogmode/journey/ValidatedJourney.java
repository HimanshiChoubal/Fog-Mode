package com.fogmode.journey;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.util.List;

public record ValidatedJourney(LocalDate travelDate, List<Leg> legs, List<Connection> connections) {

    public record Leg(
    int number,
    String trainNumber,
    String trainName,
    String trainType,
    String boardCode,
    String boardName,
    String alightCode,
    String alightName,
    LocalDateTime scheduledDeparture,
    LocalDateTime scheduledArrival,
    LocalDate originDate) {
    }

    public record Connection(
    int fromLeg,
    int toLeg,
    String arriveStationCode,
    String arriveStationName,
    String departStationCode,
    String departStationName,
    LocalDateTime scheduledArrival,
    LocalDateTime scheduledDeparture,
    long scheduledBufferMinutes,
    int minTransferMinutes,
    boolean stationChange) {
    }
}