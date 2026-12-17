package com.fogmode.journey;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.format.TextStyle;
import java.util.ArrayList;
import java.util.Collection;
import java.util.Comparator;
import java.util.List;
import java.util.Locale;
import java.util.Optional;
import java.util.Set;
import java.util.TreeSet;
import java.util.function.Predicate;

import org.springframework.stereotype.Service;

import com.fogmode.journey.TimetableService.Stop;
import com.fogmode.journey.TimetableService.Train;

@Service
public class TrainFinder {

    public record Trip(
            String trainNumber,
            String trainName,
            String trainType,
            String boardCode,
            String boardName,
            String alightCode,
            String alightName,
            LocalDateTime departure,
            LocalDateTime arrival,
            LocalDate originDate) {
    }

    private static final int MAX_TRAINS_CHECKED = 40;
    private static final int MAX_DAYS_SEARCH = 3;

    private final TimetableService timetable;

    public TrainFinder(TimetableService timetable) {
        this.timetable = timetable;
    }

    /** Direct trains from any of the boarding stations to the alighting station,
     *  departing between earliest and earliest + windowHours, soonest first. */
    public List<Trip> findTrips(Collection<String> boardCodes, String alightCode, LocalDateTime earliest,
                                int windowHours, int limit, Predicate<Trip> exclude) {
        Set<String> atAlight = timetable.trainNumbersAt(alightCode);
        Set<String> candidates = new TreeSet<>();
        for (String board : boardCodes) {
            for (String trainNo : timetable.trainNumbersAt(board)) {
                if (atAlight.contains(trainNo)) {
                    candidates.add(trainNo);
                }
            }
        }

        LocalDateTime latest = earliest.plusHours(windowHours);
        LocalDate base = earliest.toLocalDate();
        List<Trip> trips = new ArrayList<>();
        int checked = 0;

        for (String trainNo : candidates) {
            if (checked++ >= MAX_TRAINS_CHECKED) {
                break;
            }
            Optional<Train> opt = timetable.findTrain(trainNo);
            if (opt.isEmpty()) {
                continue;
            }
            Train train = opt.get();
            Stop alight = stop(train, alightCode);
            if (alight == null || alight.arrival() == null) {
                continue;
            }
            for (String boardCode : boardCodes) {
                Stop board = stop(train, boardCode);
                if (board == null || board.departure() == null || board.sequence() >= alight.sequence()) {
                    continue;
                }
                for (int k = 0; k <= MAX_DAYS_SEARCH; k++) {
                    LocalDate depDate = base.plusDays(k);
                    LocalDate originDate = depDate.minusDays(board.dayOffset());
                    if (!train.runsOn().contains(dow(originDate))) {
                        continue;
                    }
                    LocalDateTime dep = depDate.atTime(board.departure());
                    if (dep.isBefore(earliest) || dep.isAfter(latest)) {
                        continue;
                    }
                    LocalDateTime arr = originDate.plusDays(alight.dayOffset()).atTime(alight.arrival());
                    if (!arr.isAfter(dep)) {
                        continue;
                    }
                    Trip trip = new Trip(
                            train.trainNumber(), train.trainName(), train.trainType(),
                            board.stationCode(), board.stationName(),
                            alight.stationCode(), alight.stationName(),
                            dep, arr, originDate);
                    if (!exclude.test(trip)) {
                        trips.add(trip);
                    }
                }
            }
        }

        trips.sort(Comparator.comparing(Trip::departure).thenComparing(Trip::trainNumber));
        return trips.size() > limit ? new ArrayList<>(trips.subList(0, limit)) : trips;
    }

    private static Stop stop(Train train, String code) {
        return train.stops().stream()
                .filter(s -> code.equalsIgnoreCase(s.stationCode()))
                .findFirst()
                .orElse(null);
    }

    private static String dow(LocalDate date) {
        return date.getDayOfWeek().getDisplayName(TextStyle.SHORT, Locale.ENGLISH).toUpperCase(Locale.ROOT);
    }
}