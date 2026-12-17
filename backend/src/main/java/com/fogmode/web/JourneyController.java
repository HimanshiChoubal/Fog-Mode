package com.fogmode.web;

import java.time.LocalDate;
import java.time.format.DateTimeParseException;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.stream.Collectors;

import org.springframework.stereotype.Controller;
import org.springframework.ui.Model;
import org.springframework.validation.BindingResult;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.ModelAttribute;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.client.RestClientException;

import com.fogmode.alternatives.AlternativesService;
import com.fogmode.alternatives.AlternativesService.ConnectionAlternatives;
import com.fogmode.journey.JourneyLeg;
import com.fogmode.journey.JourneyRequest;
import com.fogmode.journey.JourneyValidationService;
import com.fogmode.journey.JourneyValidationService.ValidationResult;
import com.fogmode.journey.TimetableService;
import com.fogmode.orchestration.AgentClient;
import com.fogmode.orchestration.JourneyAssessmentService;
import com.fogmode.replay.ReplayService;
import com.fogmode.risk.JourneyAssessment;

import jakarta.validation.ConstraintViolation;
import jakarta.validation.Validator;

@Controller
@RequestMapping("/journeys")
public class JourneyController {

    private static final int FORM_ROWS = 3;

    private final TimetableService timetable;
    private final JourneyValidationService validation;
    private final JourneyAssessmentService assessments;
    private final AlternativesService alternativesService;
    private final ReplayService replays;
    private final AgentClient agent;
    private final Validator validator;

    public JourneyController(TimetableService timetable,
                             JourneyValidationService validation,
                             JourneyAssessmentService assessments,
                             AlternativesService alternativesService,
                             ReplayService replays,
                             AgentClient agent,
                             Validator validator) {
        this.timetable = timetable;
        this.validation = validation;
        this.assessments = assessments;
        this.alternativesService = alternativesService;
        this.replays = replays;
        this.agent = agent;
        this.validator = validator;
    }

    @GetMapping("/plan")
    public String plan(Model model) {
        JourneyRequest form = new JourneyRequest();
        pad(form);
        return render(model, form, List.of());
    }

    @PostMapping("/plan")
    public String submit(@ModelAttribute("form") JourneyRequest form, BindingResult binding, Model model) {
        List<String> errors = new ArrayList<>();

        if (binding.hasErrors()) {
            errors.add("Enter a valid travel date.");
        }
        if (form.getLegs() == null) {
            form.setLegs(new ArrayList<>());
        }
        form.getLegs().removeIf(JourneyController::isBlank);
        form.getLegs().forEach(JourneyController::clean);

        if (errors.isEmpty() && runFlow(form, model, errors)) {
            return "journey/validated";
        }

        pad(form);
        return render(model, form, errors);
    }

    @PostMapping("/ask")
    public String ask(@RequestParam("message") String message, Model model) {
        String text = message == null ? "" : message.trim();
        JourneyRequest blank = new JourneyRequest();
        pad(blank);
        model.addAttribute("message", text);

        if (text.isEmpty()) {
            return render(model, blank, List.of("Type your journey first."));
        }

        AgentClient.Chat chat;
        try {
            chat = agent.chat(text);
        } catch (RestClientException e) {
            return render(model, blank,
                    List.of("The assistant is not reachable right now. Please use the form below."));
        }

        if (chat == null || !"ok".equals(chat.status()) || chat.journey() == null) {
            if (chat != null) {
                model.addAttribute("agentMessage", chat.question());
            }
            List<String> problems = chat == null || chat.problems() == null ? List.of() : chat.problems();
            return render(model, blank, problems);
        }

        JourneyRequest request = new JourneyRequest();
        try {
            request.setTravelDate(LocalDate.parse(chat.journey().travelDate()));
        } catch (DateTimeParseException e) {
            return render(model, blank, List.of("The assistant returned an invalid date. Please use the form below."));
        }
        List<JourneyLeg> legs = new ArrayList<>();
        for (AgentClient.Leg leg : chat.journey().legs()) {
            legs.add(new JourneyLeg(leg.trainNumber(), leg.boardStation(), leg.alightStation()));
        }
        request.setLegs(legs);

        List<String> errors = new ArrayList<>();
        if (runFlow(request, model, errors)) {
            model.addAttribute("agent", chat);
            return "journey/validated";
        }
        pad(request);
        return render(model, request, errors);
    }

    /** Validates the journey and, when it is fine, fills the model for the result page. */
    private boolean runFlow(JourneyRequest form, Model model, List<String> errors) {
        List<String> violations = validator.validate(form).stream()
                .map(ConstraintViolation::getMessage)
                .distinct()
                .sorted()
                .collect(Collectors.toList());
        errors.addAll(violations);
        if (!errors.isEmpty()) {
            return false;
        }

        try {
            ValidationResult result = validation.validate(form);
            if (result.ok()) {
                JourneyAssessment assessment = assessments.assess(result.journey());
                List<ConnectionAlternatives> alternatives = alternativesService.forAssessment(assessment);
                boolean replay = replays.isReplay(result.journey());
                model.addAttribute("journey", result.journey());
                model.addAttribute("assessment", assessment);
                model.addAttribute("alternatives", alternatives);
                model.addAttribute("replay", replay);
                model.addAttribute("outcomes", replay ? replays.outcomes(result.journey()) : List.of());
                return true;
            }
            errors.addAll(result.errors());
        } catch (RestClientException e) {
            errors.add("The timetable service is not reachable. Check that OpenSearch is running.");
        }
        return false;
    }

    private String render(Model model, JourneyRequest form, List<String> errors) {
        model.addAttribute("form", form);
        model.addAttribute("errors", errors);
        try {
            model.addAttribute("stations", timetable.listStations());
        } catch (RestClientException e) {
            model.addAttribute("stations", List.of());
        }
        return "journey/plan";
    }

    private static void pad(JourneyRequest form) {
        if (form.getLegs() == null) {
            form.setLegs(new ArrayList<>());
        }
        while (form.getLegs().size() < FORM_ROWS) {
            form.getLegs().add(new JourneyLeg());
        }
    }

    private static boolean isBlank(JourneyLeg leg) {
        return leg == null
                || (blank(leg.getTrainNumber()) && blank(leg.getBoardStation()) && blank(leg.getAlightStation()));
    }

    private static boolean blank(String s) {
        return s == null || s.isBlank();
    }

    private static void clean(JourneyLeg leg) {
        leg.setTrainNumber(blank(leg.getTrainNumber()) ? "" : leg.getTrainNumber().trim());
        leg.setBoardStation(blank(leg.getBoardStation()) ? "" : leg.getBoardStation().trim().toUpperCase(Locale.ROOT));
        leg.setAlightStation(blank(leg.getAlightStation()) ? "" : leg.getAlightStation().trim().toUpperCase(Locale.ROOT));
    }
}