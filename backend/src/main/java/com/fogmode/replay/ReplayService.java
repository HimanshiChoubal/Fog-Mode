package com.fogmode.replay;

import java.time.LocalDate;
import java.time.ZoneId;
import java.util.ArrayList;
import java.util.List;
import java.util.Optional;

import org.springframework.stereotype.Service;
import org.springframework.web.client.RestClientException;

import com.fogmode.journey.HistoryService;
import com.fogmode.journey.ValidatedJourney;

@Service
public class ReplayService {

    public record Outcome(int fromLeg, int toLeg, Integer arrivalDelay, Integer departureDelay,
                          Boolean missed, String text) {
    }

    private static final ZoneId IST = ZoneId.of("Asia/Kolkata");

    private final HistoryService history;

    public ReplayService(HistoryService history) {
        this.history = history;
    }

    public boolean isReplay(ValidatedJourney journey) {
        return journey.travelDate().isBefore(LocalDate.now(IST));
    }

    /** What really happened on that day, one entry per connection. */
    public List<Outcome> outcomes(ValidatedJourney journey) {
        List<Outcome> out = new ArrayList<>();
        for (ValidatedJourney.Connection c : journey.connections()) {
            ValidatedJourney.Leg from = journey.legs().get(c.fromLeg() - 1);
            ValidatedJourney.Leg to = journey.legs().get(c.toLeg() - 1);

            Optional<Integer> arrival = lookup(from.trainNumber(), c.arriveStationCode(), from.originDate());
            Optional<Integer> departure = lookup(to.trainNumber(), c.departStationCode(), to.originDate());

            if (arrival.isEmpty() || departure.isEmpty()) {
                out.add(new Outcome(c.fromLeg(), c.toLeg(), arrival.orElse(null), departure.orElse(null), null,
                        "The real delays for this day are not in the dataset, so the outcome cannot be shown."));
                continue;
            }

            long slack = c.scheduledBufferMinutes() - c.minTransferMinutes();
            boolean missed = arrival.get() - departure.get() > slack;
            String text = "Train " + from.trainNumber() + " was " + late(arrival.get()) + " at "
                    + c.arriveStationCode() + " and train " + to.trainNumber() + " was "
                    + late(departure.get()) + " at " + c.departStationCode()
                    + ", so this connection would have been " + (missed ? "missed" : "made") + ".";
            out.add(new Outcome(c.fromLeg(), c.toLeg(), arrival.get(), departure.get(), missed, text));
        }
        return out;
    }

    private Optional<Integer> lookup(String train, String station, LocalDate originDate) {
        try {
            return history.actualDelay(train, station, originDate);
        } catch (RestClientException e) {
            return Optional.empty();
        }
    }

    private static String late(int minutes) {
        return minutes == 0 ? "on time" : minutes + " min late";
    }
}