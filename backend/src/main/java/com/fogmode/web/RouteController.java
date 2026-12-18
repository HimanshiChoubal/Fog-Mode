package com.fogmode.web;

import java.time.LocalDate;
import java.time.LocalTime;
import java.time.format.DateTimeParseException;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;

import org.springframework.stereotype.Controller;
import org.springframework.ui.Model;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.client.RestClientException;

import com.fogmode.journey.RouteService;
import com.fogmode.journey.TimetableService;

@Controller
@RequestMapping("/journeys/route")
public class RouteController {

    private final TimetableService timetable;
    private final RouteService routes;

    public RouteController(TimetableService timetable, RouteService routes) {
        this.timetable = timetable;
        this.routes = routes;
    }

    @GetMapping
    public String form(Model model) {
        return render(model, "", "", "", "00:00", List.of(), List.of(), false);
    }

    @PostMapping
    public String search(@RequestParam("from") String from,
                         @RequestParam("to") String to,
                         @RequestParam("date") String date,
                         @RequestParam(value = "time", defaultValue = "00:00") String time,
                         Model model) {
        String f = from.trim().toUpperCase(Locale.ROOT);
        String t = to.trim().toUpperCase(Locale.ROOT);
        List<String> errors = new ArrayList<>();

        LocalDate day = null;
        LocalTime clock = LocalTime.MIDNIGHT;
        try {
            day = LocalDate.parse(date.trim());
        } catch (DateTimeParseException e) {
            errors.add("Enter a valid date.");
        }
        try {
            clock = LocalTime.parse(time.trim());
        } catch (DateTimeParseException e) {
            errors.add("Enter a valid time.");
        }

        try {
            if (timetable.findStation(f).isEmpty()) {
                errors.add("Unknown station code: " + f + ".");
            }
            if (timetable.findStation(t).isEmpty()) {
                errors.add("Unknown station code: " + t + ".");
            }
            if (f.equals(t)) {
                errors.add("The two stations must be different.");
            }
            List<RouteService.Option> options = List.of();
            if (errors.isEmpty()) {
                options = routes.search(f, t, day, clock);
            }
            return render(model, f, t, date, time, options, errors, errors.isEmpty());
        } catch (RestClientException e) {
            errors.add("The timetable service is not reachable. Check that OpenSearch is running.");
            return render(model, f, t, date, time, List.of(), errors, false);
        }
    }

    private String render(Model model, String from, String to, String date, String time,
                          List<RouteService.Option> options, List<String> errors, boolean searched) {
        model.addAttribute("from", from);
        model.addAttribute("to", to);
        model.addAttribute("date", date);
        model.addAttribute("time", time);
        model.addAttribute("options", options);
        model.addAttribute("errors", errors);
        model.addAttribute("searched", searched);
        try {
            model.addAttribute("stations", timetable.listStations());
        } catch (RestClientException e) {
            model.addAttribute("stations", List.of());
        }
        return "journey/route";
    }
}