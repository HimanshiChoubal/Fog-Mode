package com.fogmode.web;

import java.util.List;

import org.springframework.security.core.Authentication;
import org.springframework.stereotype.Controller;
import org.springframework.ui.Model;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.ModelAttribute;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.client.RestClientException;
import org.springframework.web.servlet.mvc.support.RedirectAttributes;

import com.fogmode.journey.JourneyRequest;
import com.fogmode.journey.JourneyValidationService;
import com.fogmode.journey.JourneyValidationService.ValidationResult;
import com.fogmode.journey.SavedJourneyService;
import com.fogmode.orchestration.JourneyAssessmentService;
import com.fogmode.risk.JourneyAssessment;
import com.fogmode.security.PolicyClient;

import software.amazon.awssdk.core.exception.SdkException;

@Controller
@RequestMapping("/history")
public class HistoryController {

    private static final String DENIED = "You are not allowed to do that.";

    private final SavedJourneyService saved;
    private final JourneyValidationService validation;
    private final JourneyAssessmentService assessments;
    private final PolicyClient policy;

    public HistoryController(SavedJourneyService saved,
                             JourneyValidationService validation,
                             JourneyAssessmentService assessments,
                             PolicyClient policy) {
        this.saved = saved;
        this.validation = validation;
        this.assessments = assessments;
        this.policy = policy;
    }

    private boolean may(Authentication auth, String action, String journeyId) {
        String email = auth.getName();
        return policy.allowed(
                PolicyClient.user(email, PolicyClient.roleOf(auth)),
                action,
                PolicyClient.journeyOwnedBy(journeyId, email));
    }

    @GetMapping
    public String list(Authentication auth, Model model) {
        model.addAttribute("max", SavedJourneyService.MAX_SAVED);
        if (!may(auth, "viewJourney", "list")) {
            model.addAttribute("entries", List.of());
            model.addAttribute("error", DENIED);
            return "history/list";
        }
        try {
            model.addAttribute("entries", saved.list(auth.getName()));
        } catch (SdkException e) {
            model.addAttribute("entries", List.of());
            model.addAttribute("error", "Your saved journeys could not be loaded right now.");
        }
        return "history/list";
    }

    @PostMapping("/save")
    public String save(@ModelAttribute JourneyRequest form, Authentication auth, RedirectAttributes redirect) {
        if (!may(auth, "saveJourney", "new")) {
            redirect.addFlashAttribute("error", DENIED);
            return "redirect:/history";
        }
        try {
            ValidationResult result = validation.validate(form);
            if (!result.ok()) {
                redirect.addFlashAttribute("error", String.join(" ", result.errors()));
                return "redirect:/history";
            }
            JourneyAssessment assessment = assessments.assess(result.journey());
            switch (saved.save(auth.getName(), result.journey(), assessment)) {
                case SAVED -> redirect.addFlashAttribute("notice", "Journey saved.");
                case UPDATED -> redirect.addFlashAttribute("notice", "This journey was already saved. Its result was refreshed.");
                case LIMIT_REACHED -> redirect.addFlashAttribute("error",
                        "You can save up to " + SavedJourneyService.MAX_SAVED + " journeys. Delete one first.");
            }
        } catch (RestClientException e) {
            redirect.addFlashAttribute("error", "The timetable service is not reachable, so nothing was saved.");
        } catch (SdkException e) {
            redirect.addFlashAttribute("error", "Saving failed. Check that LocalStack is running.");
        }
        return "redirect:/history";
    }

    @PostMapping("/{id}/delete")
    public String delete(@PathVariable("id") String id, Authentication auth, RedirectAttributes redirect) {
        if (!may(auth, "deleteJourney", id)) {
            redirect.addFlashAttribute("error", DENIED);
            return "redirect:/history";
        }
        try {
            saved.delete(auth.getName(), id);
            redirect.addFlashAttribute("notice", "Journey deleted.");
        } catch (SdkException e) {
            redirect.addFlashAttribute("error", "Deleting failed. Check that LocalStack is running.");
        }
        return "redirect:/history";
    }
}