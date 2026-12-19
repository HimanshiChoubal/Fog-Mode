package com.fogmode.web;

import java.util.ArrayList;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

import org.springframework.stereotype.Component;

import com.fogmode.alternatives.AlternativesService.ConnectionAlternatives;
import com.fogmode.risk.ConnectionRisk;
import com.fogmode.risk.JourneyAssessment;

/** Turns the engine's numbers into plain sentences for the result page. Used in templates as @plain. */
@Component("plain")
public class PlainLanguage {

    public record Answer(String tone, String title, String detail) {
    }

    private static final Pattern OLD_DATA = Pattern.compile("latest observation is (\\d+) days? before");
    private static final Pattern LITTLE_DATA = Pattern.compile("Only (\\d+) day");

    public String duration(Number minutes) {
        if (minutes == null) {
            return "unknown";
        }
        long m = minutes.longValue();
        if (m < 1) {
            return "0 min";
        }
        if (m < 60) {
            return m + " min";
        }
        long h = m / 60;
        long rest = m % 60;
        return rest == 0 ? h + " h" : h + " h " + rest + " min";
    }
 
        public String between(java.time.LocalDateTime from, java.time.LocalDateTime to) {
        if (from == null || to == null) {
            return "";
        }
        return duration(java.time.Duration.between(from, to).toMinutes());
    }
    
    public String late(Number minutes) {
        if (minutes == null) {
            return "at an unknown time";
        }
        return minutes.longValue() < 5 ? "about on time" : "about " + duration(minutes) + " late";
    }

    public boolean lowTrust(ConnectionRisk r) {
        return r.testData() || "low".equals(r.confidence()) || "none".equals(r.confidence());
    }

    public String sureness(String confidence) {
        if (confidence == null) {
            return "Not available";
        }
        return switch (confidence) {
            case "high" -> "High";
            case "medium" -> "Medium";
            case "low" -> "Low, because we have little recent data";
            default -> "Not available";
        };
    }

    public String makeLabel(Integer percent) {
        if (percent == null) {
            return "No estimate";
        }
        if (percent >= 80) {
            return "Good chance";
        }
        if (percent >= 50) {
            return "Fair chance";
        }
        return "Unlikely";
    }

    private String chance(ConnectionRisk r) {
        int p = r.missPercent() == null ? 0 : r.missPercent();
        return p == 0 ? "The chance of missing it is under 1%." : "There is about a " + p + "% chance of missing it.";
    }

    public Answer verdict(ConnectionRisk r, boolean hasAlternatives) {
        String station = r.stationName();
        if (!r.hasEstimate()) {
            return new Answer("unsure", "We cannot estimate your change at " + station,
                    "We do not have enough delay data for these trains. Check live running status before you leave.");
        }
        boolean thin = lowTrust(r);
        String rough = thin ? " This is a rough estimate because we have little recent data." : "";

        switch (r.level()) {
            case "red":
                return new Answer("bad", "You will likely miss your change at " + station,
                        chance(r) + (hasAlternatives
                                ? " Take one of the other trains below."
                                : " No other direct train was found in the next day, so consider leaving earlier.") + rough);
            case "amber":
                return new Answer("warn", "Your change at " + station + " is at risk",
                        chance(r) + (hasAlternatives
                                ? " Look at the other trains below."
                                : " Consider an earlier train.") + rough);
            default:
                if (thin) {
                    return new Answer("unsure", "Your change at " + station + " looks fine, but our data is thin",
                            chance(r) + " Allow extra time and check live running status before you leave.");
                }
                return new Answer("good", "You should make your change at " + station,
                        chance(r) + " You have " + duration(Math.max(0, r.slackMinutes()))
                                + " to spare after the time you need to change.");
        }
    }

    public Answer overall(JourneyAssessment assessment, List<ConnectionAlternatives> alternatives) {
        List<ConnectionRisk> connections = assessment.connections();
        if (connections.isEmpty()) {
            return new Answer("good", "One train, no change to miss",
                    "Your journey has a single train, so there is no connection to miss. Delays can still make you arrive late.");
        }
        int worst = 0;
        int worstRank = -1;
        for (int i = 0; i < connections.size(); i++) {
            int rank = rank(connections.get(i).level());
            if (rank > worstRank) {
                worstRank = rank;
                worst = i;
            }
        }
        boolean hasAlternatives = alternatives != null && alternatives.size() > worst
                && !alternatives.get(worst).options().isEmpty();
        return verdict(connections.get(worst), hasAlternatives);
    }

    private static int rank(String level) {
        return switch (level == null ? "unknown" : level) {
            case "red" -> 3;
            case "amber" -> 2;
            case "unknown" -> 1;
            default -> 0;
        };
    }

    public List<String> friendlyNotes(ConnectionRisk r) {
        Set<String> out = new LinkedHashSet<>();
        for (String note : r.notes()) {
            String low = note.toLowerCase();
            Matcher old = OLD_DATA.matcher(note);
            Matcher little = LITTLE_DATA.matcher(note);
            if (low.contains("mock")) {
                out.add("Part of the data behind this estimate is test data, not real train running status.");
            } else if (old.find()) {
                out.add("Our newest real train-running data is " + old.group(1)
                        + " days older than your travel date, so this is a rough estimate.");
            } else if (low.contains("no recent observation") || low.contains("baseline was used")) {
                out.add("The learned model was not used because there is no recent data. A simple estimate based on the latest known delay was used instead.");
            } else if (little.find()) {
                out.add("We have very little history for one of these trains.");
            } else if (low.contains("no delay history")) {
                out.add("We have no delay history for one of these trains.");
            } else if (low.contains("recorded at the change station")) {
                continue;
            } else if (low.contains("independent")) {
                out.add("We treat the two trains' delays as unrelated. In fog they often are related, so real risk may differ.");
            } else if (low.contains("inside the period the model was trained")) {
                out.add("This date is inside the period our model learned from, so a replay flatters it.");
            } else {
                out.add(note);
            }
        }
        return new ArrayList<>(out);
    }
}