package com.fogmode.journey;

import java.time.Duration;
import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.stream.Collectors;

import org.springframework.stereotype.Service;

import com.fogmode.journey.TimetableService.Station;
import com.fogmode.journey.TrainFinder.Trip;

/** Finds direct trains and trains with one change at the same station. Schedule only, no risk. */
@Service
public class RoutePlanner {

    public record Itinerary(List<Trip> legs) {

        public LocalDateTime departure() {
            return legs.get(0).departure();
        }

        public LocalDateTime arrival() {
            return legs.get(legs.size() - 1).arrival();
        }

        public long totalMinutes() {
            return Duration.between(departure(), arrival()).toMinutes();
        }

        public String changeStation() {
            return legs.size() > 1 ? legs.get(0).alightName() + " (" + legs.get(0).alightCode() + ")" : null;
        }

        public Long gapMinutes() {
            return legs.size() > 1
                    ? Duration.between(legs.get(0).arrival(), legs.get(1).departure()).toMinutes()
                    : null;
        }
    }

    private static final int WINDOW_HOURS = 24;
    private static final int MAX_FIRST_TRAINS = 40;
    private static final int MAX_FIRST_LEGS = 60;
    private static final int MAX_GAP_MINUTES = 12 * 60; // same rule as journey validation
    private static final int DEFAULT_MIN_TRANSFER_MINUTES = 30;

    private final TrainFinder finder;
    private final TimetableService timetable;

    public RoutePlanner(TrainFinder finder, TimetableService timetable) {
        this.finder = finder;
        this.timetable = timetable;
    }

    public List<Itinerary> plan(String origin, String destination, LocalDateTime earliest, int limit) {
        Map<String, Itinerary> found = new LinkedHashMap<>();

        for (Trip t : finder.findTrips(List.of(origin), destination, earliest, WINDOW_HOURS, 10, x -> false)) {
            add(found, new Itinerary(List.of(t)));
        }

        List<Trip> firsts = finder.tripsFrom(origin, earliest, WINDOW_HOURS, MAX_FIRST_TRAINS);
        int examined = 0;
        for (Trip first : firsts) {
            if (examined++ >= MAX_FIRST_LEGS) {
                break;
            }
            String via = first.alightCode();
            if (via.equals(destination) || via.equals(origin)) {
                continue;
            }
            int minTransfer = timetable.findStation(via)
                    .map(Station::minTransferMinutes)
                    .orElse(DEFAULT_MIN_TRANSFER_MINUTES);
            LocalDateTime from = first.arrival().plusMinutes(minTransfer);
            int window = Math.max(1, (MAX_GAP_MINUTES - minTransfer) / 60);

            List<Trip> seconds = finder.findTrips(List.of(via), destination, from, window, 3,
                    t2 -> t2.trainNumber().equals(first.trainNumber()));
            for (Trip second : seconds) {
                long gap = Duration.between(first.arrival(), second.departure()).toMinutes();
                if (gap < minTransfer || gap > MAX_GAP_MINUTES) {
                    continue;
                }
                add(found, new Itinerary(List.of(first, second)));
            }
        }

        List<Itinerary> all = new ArrayList<>(found.values());
        all.sort(Comparator.comparing(Itinerary::arrival).thenComparingInt(i -> i.legs().size()));
        return all.size() > limit ? new ArrayList<>(all.subList(0, limit)) : all;
    }

    private static void add(Map<String, Itinerary> found, Itinerary it) {
        String key = it.legs().stream()
                .map(t -> t.trainNumber() + "@" + t.departure())
                .collect(Collectors.joining("|"));
        found.putIfAbsent(key, it);
    }
}