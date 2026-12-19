package com.fogmode.web;

import java.time.LocalDate;
import java.time.format.DateTimeFormatter;
import java.util.Locale;

import org.springframework.security.core.Authentication;
import org.springframework.ui.Model;
import org.springframework.web.bind.annotation.ControllerAdvice;
import org.springframework.web.bind.annotation.ModelAttribute;

import com.fogmode.journey.DataCoverageService;

import jakarta.servlet.http.HttpServletRequest;

@ControllerAdvice
public class GlobalModelAdvice {

    private static final DateTimeFormatter SHOWN = DateTimeFormatter.ofPattern("d MMM yyyy", Locale.ENGLISH);

    private final DataCoverageService coverage;

    public GlobalModelAdvice(DataCoverageService coverage) {
        this.coverage = coverage;
    }

    @ModelAttribute
    public void addCommon(Authentication authentication, HttpServletRequest request, Model model) {
        if (authentication != null && authentication.isAuthenticated()) {
            model.addAttribute("currentUserEmail", authentication.getName());
            boolean admin = authentication.getAuthorities().stream()
                    .anyMatch(a -> "ROLE_ADMIN".equals(a.getAuthority()));
            model.addAttribute("isAdmin", admin);

            if ("/".equals(request.getRequestURI())) {
                String last = coverage.lastRealDate();
                if (last != null) {
                    try {
                        model.addAttribute("dataThrough", LocalDate.parse(last).format(SHOWN));
                    } catch (RuntimeException ignored) {
                        // no date shown
                    }
                }
            }
        }
    }
}