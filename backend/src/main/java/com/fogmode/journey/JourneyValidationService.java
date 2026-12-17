package com.fogmode.journey;

import java.time.Duration;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.format.TextStyle;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.Optional;

import org.springframework.stereotype.Service;

import com.fogmode.journey.TimetableService.Station;
import com.fogmode.journey.TimetableService.Stop;
import com.fogmode.journey.TimetableService.Train;


import java.time.ZoneId;

import com.fogmode.config.FogProperties;



@Service
public class JourneyValidationService {

    private static final int DEFAULT_MIN_TRANSFER_MINUTES = 30;
    private static final int NEARBY_TRANSFER_EXTRA_MINUTES = 45;
    private static final long MAX_CONNECTION_GAP_MINUTES = 12 * 60;
    private static final int MAX_DAYS_SEARCH = 3;

    public record ValidationResult(ValidatedJourney journey, List<String> errors) {
        public boolean ok() {
            return errors.isEmpty() && journey != null;
        }
    }

    private final TimetableService timetable;
    private final boolean replayEnabled;

    public JourneyValidationService(TimetableService timetable, FogProperties props) {
        this.timetable = timetable;
        this.replayEnabled = props.replay() != null && props.replay().enabled();
    }
    public ValidationResult validate(JourneyRequest request) {
        List<String> errors = new ArrayList<>();
        List<ValidatedJourney.Leg> legs = new ArrayList<>();
        List<ValidatedJourney.Connection> connections = new ArrayList<>();

        LocalDate travelDate = request.getTravelDate();
        if (travelDate.isBefore(LocalDate.now(ZoneId.of("Asia/Kolkata"))) && !replayEnabled) {
            errors.add("Travel date cannot be in the past.");
            return new ValidationResult(null, errors);
        }

        if (travelDate == null) {
            errors.add("Travel date is required.");
            return new ValidationResult(null, errors);
        }

        List<JourneyLeg> inputs = request.getLegs();
        if (inputs == null || inputs.isEmpty()) {
            if (request.getFreeText() != null && !request.getFreeText().isBlank()) {
                errors.add("Free-text planning is not available yet. Please fill in the train legs.");
            } else {
                errors.add("Add at least one train leg.");
            }
            return new ValidationResult(null, errors);
        }

        boolean broken = false;
        ValidatedJourney.Leg prev = null;

        for (int i = 0; i < inputs.size(); i++) {
            JourneyLeg in = inputs.get(i);
            int n = i + 1;
            String trainNo = in.getTrainNumber();
            String board = in.getBoardStation();
            String alight = in.getAlightStation();

            Optional<Train> trainOpt = timetable.findTrain(trainNo);
            if (trainOpt.isEmpty()) {
                errors.add("Leg " + n + ": train " + trainNo + " is not in the timetable.");
                broken = true;
                continue;
            }
            Train train = trainOpt.get();

            Stop b = findStop(train, board);
            Stop a = findStop(train, alight);
            if (b == null) {
                errors.add("Leg " + n + ": train " + trainNo + " does not stop at " + board + ".");
                broken = true;
            }
            if (a == null) {
                errors.add("Leg " + n + ": train " + trainNo + " does not stop at " + alight + ".");
                broken = true;
            }
            if (b == null || a == null) {
                continue;
            }
            if (b.sequence() >= a.sequence()) {
                errors.add("Leg " + n + ": train " + trainNo + " does not run from " + board
                        + " to " + alight + " in that direction.");
                broken = true;
                continue;
            }
            if (b.departure() == null || a.arrival() == null) {
                errors.add("Leg " + n + ": the timetable has no usable times for this section of train "
                        + trainNo + ".");
                broken = true;
                continue;
            }
            if (broken) {
                continue;
            }

            ValidatedJourney.Leg leg;
            if (prev == null) {
                LocalDate originDate = travelDate.minusDays(b.dayOffset());
                if (!runsOn(train, originDate)) {
                    errors.add("Leg " + n + ": train " + trainNo + " does not run on "
                            + dow(originDate) + " " + originDate + ", the day it starts its journey.");
                    broken = true;
                    continue;
                }
                LocalDateTime dep = travelDate.atTime(b.departure());
                LocalDateTime arr = originDate.plusDays(a.dayOffset()).atTime(a.arrival());
                if (!arr.isAfter(dep)) {
                    errors.add("Leg " + n + ": the timetable data for train " + trainNo
                            + " looks inconsistent.");
                    broken = true;
                    continue;
                }
                leg = buildLeg(n, train, b, a, dep, arr, originDate);
            } else {
                leg = null;
                LocalDate base = prev.scheduledArrival().toLocalDate();
                for (int k = 0; k <= MAX_DAYS_SEARCH; k++) {
                    LocalDate depDate = base.plusDays(k);
                    LocalDate originDate = depDate.minusDays(b.dayOffset());
                    if (!runsOn(train, originDate)) {
                        continue;
                    }
                    LocalDateTime dep = depDate.atTime(b.departure());
                    if (dep.isBefore(prev.scheduledArrival())) {
                        continue;
                    }
                    LocalDateTime arr = originDate.plusDays(a.dayOffset()).atTime(a.arrival());
                    if (!arr.isAfter(dep)) {
                        continue;
                    }
                    leg = buildLeg(n, train, b, a, dep, arr, originDate);
                    break;
                }
                if (leg == null) {
                    errors.add("Leg " + n + ": no departure of train " + trainNo + " from " + board
                            + " after you arrive from leg " + (n - 1) + ".");
                    broken = true;
                    continue;
                }

                long gap = Duration.between(prev.scheduledArrival(), leg.scheduledDeparture()).toMinutes();
                if (gap > MAX_CONNECTION_GAP_MINUTES) {
                    errors.add("Leg " + n + " departs about " + Math.round(gap / 60.0)
                            + " hours after leg " + (n - 1) + " arrives. That is a separate journey,"
                            + " not a connection.");
                    broken = true;
                    continue;
                }

                boolean stationChange = !prev.alightCode().equals(leg.boardCode());
                int minTransfer;
                if (!stationChange) {
                    minTransfer = timetable.findStation(leg.boardCode())
                            .map(Station::minTransferMinutes)
                            .orElse(DEFAULT_MIN_TRANSFER_MINUTES);
                } else {
                    Optional<Station> sa = timetable.findStation(prev.alightCode());
                    Optional<Station> sb = timetable.findStation(leg.boardCode());
                    final String boardCodeFinal = leg.boardCode();
                    final String prevAlightFinal = prev.alightCode();
                    boolean nearby = sa.map(s -> s.nearby().contains(boardCodeFinal)).orElse(false)
                            || sb.map(s -> s.nearby().contains(prevAlightFinal)).orElse(false);
                    if (!nearby) {
                        errors.add("Leg " + (n - 1) + " ends at " + prev.alightCode() + " but leg " + n
                                + " starts at " + leg.boardCode() + ", which is not a nearby station.");
                        broken = true;
                        continue;
                    }
                    int ma = sa.map(Station::minTransferMinutes).orElse(DEFAULT_MIN_TRANSFER_MINUTES);
                    int mb = sb.map(Station::minTransferMinutes).orElse(DEFAULT_MIN_TRANSFER_MINUTES);
                    minTransfer = Math.max(ma, mb) + NEARBY_TRANSFER_EXTRA_MINUTES;
                }

                connections.add(new ValidatedJourney.Connection(
                        n - 1, n,
                        prev.alightCode(), prev.alightName(),
                        leg.boardCode(), leg.boardName(),
                        prev.scheduledArrival(), leg.scheduledDeparture(),
                        gap, minTransfer, stationChange));
            }

            legs.add(leg);
            prev = leg;
        }

        if (!errors.isEmpty()) {
            return new ValidationResult(null, errors);
        }
        return new ValidationResult(new ValidatedJourney(travelDate, legs, connections), errors);
    }

    private static ValidatedJourney.Leg buildLeg(int number, Train train, Stop b, Stop a,
                                                 LocalDateTime dep, LocalDateTime arr, LocalDate originDate) {
        return new ValidatedJourney.Leg(
                number,
                train.trainNumber(), train.trainName(), train.trainType(),
                b.stationCode(), b.stationName(),
                a.stationCode(), a.stationName(),
                dep, arr, originDate);
    }

    private static Stop findStop(Train train, String code) {
        if (code == null) {
            return null;
        }
        return train.stops().stream()
                .filter(s -> code.equalsIgnoreCase(s.stationCode()))
                .findFirst()
                .orElse(null);
    }

    private static boolean runsOn(Train train, LocalDate originDate) {
        return train.runsOn().contains(dow(originDate));
    }

    private static String dow(LocalDate date) {
        return date.getDayOfWeek().getDisplayName(TextStyle.SHORT, Locale.ENGLISH).toUpperCase(Locale.ROOT);
    }
}