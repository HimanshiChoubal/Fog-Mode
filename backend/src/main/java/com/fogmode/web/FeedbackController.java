package com.fogmode.web;

import org.springframework.security.core.Authentication;
import org.springframework.stereotype.Controller;
import org.springframework.web.bind.annotation.ModelAttribute;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.client.RestClientException;
import org.springframework.web.servlet.mvc.support.RedirectAttributes;

import com.fogmode.journey.FeedbackService;
import com.fogmode.journey.JourneyRequest;
import com.fogmode.journey.JourneyValidationService;
import com.fogmode.journey.JourneyValidationService.ValidationResult;
import com.fogmode.orchestration.JourneyAssessmentService;
import com.fogmode.risk.JourneyAssessment;

import software.amazon.awssdk.core.exception.SdkException;

@Controller
@RequestMapping("/feedback")
public class FeedbackController {

    private final FeedbackService feedback;
    private final JourneyValidationService validation;
    private final JourneyAssessmentService assessments;

    public FeedbackController(FeedbackService feedback, JourneyValidationService validation,
                              JourneyAssessmentService assessments) {
        this.feedback = feedback;
        this.validation = validation;
        this.assessments = assessments;
    }

    @PostMapping
    public String submit(@ModelAttribute JourneyRequest form,
                         @RequestParam("helpful") String helpful,
                         @RequestParam(value = "comment", required = false) String comment,
                         Authentication auth,
                         RedirectAttributes redirect) {
        boolean yes = "yes".equals(helpful);
        if (!yes && !"no".equals(helpful)) {
            redirect.addFlashAttribute("error", "Please choose useful or not useful.");
            return "redirect:/history";
        }
        try {
            ValidationResult result = validation.validate(form);
            if (!result.ok()) {
                redirect.addFlashAttribute("error", String.join(" ", result.errors()));
                return "redirect:/history";
            }
            JourneyAssessment assessment = assessments.assess(result.journey());
            feedback.record(auth.getName(), result.journey(), assessment, yes, comment);
            redirect.addFlashAttribute("notice", "Thanks, your feedback was saved.");
        } catch (RestClientException e) {
            redirect.addFlashAttribute("error", "The timetable service is not reachable, so the feedback was not saved.");
        } catch (SdkException e) {
            redirect.addFlashAttribute("error", "Saving failed. Check that LocalStack is running.");
        }
        return "redirect:/history";
    }
}