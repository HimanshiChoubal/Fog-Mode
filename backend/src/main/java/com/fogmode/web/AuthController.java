package com.fogmode.web;

import java.time.Instant;

import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Controller;
import org.springframework.ui.Model;
import org.springframework.validation.BindingResult;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.ModelAttribute;
import org.springframework.web.bind.annotation.PostMapping;

import com.fogmode.user.User;
import com.fogmode.user.UserRepository;

import jakarta.validation.Valid;

@Controller
public class AuthController {

    private final UserRepository users;
    private final PasswordEncoder encoder;

    public AuthController(UserRepository users, PasswordEncoder encoder) {
        this.users = users;
        this.encoder = encoder;
    }

    @GetMapping("/login")
    public String login() {
        return "auth/login";
    }

    @GetMapping("/register")
    public String registerForm(Model model) {
        model.addAttribute("form", new RegisterForm());
        return "auth/register";
    }

    @PostMapping("/register")
    public String register(@Valid @ModelAttribute("form") RegisterForm form, BindingResult result) {
        if (form.getPassword() != null && !form.getPassword().equals(form.getConfirmPassword())) {
            result.rejectValue("confirmPassword", "mismatch", "Passwords do not match");
        }
        if (result.hasErrors()) {
            return "auth/register";
        }

        User user = new User(
                form.getEmail(),
                encoder.encode(form.getPassword()),
                form.getDisplayName().trim(),
                "USER",
                Instant.now().toString());

        boolean created;
        try {
            created = users.create(user);
        } catch (software.amazon.awssdk.core.exception.SdkException e) {
            result.reject("unavailable", "The user database is not responding. Please try again in a minute.");
            return "auth/register";
        }
        if (!created) {
            result.rejectValue("email", "duplicate", "An account with this email already exists");
            return "auth/register";
        }
        return "redirect:/login?registered";
    }
}