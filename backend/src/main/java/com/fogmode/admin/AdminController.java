package com.fogmode.admin;

import java.util.Map;

import org.springframework.http.HttpStatus;
import org.springframework.security.core.Authentication;
import org.springframework.stereotype.Controller;
import org.springframework.ui.Model;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.server.ResponseStatusException;

import com.fogmode.security.PolicyClient;
import com.fogmode.security.PolicyClient.Ref;

@Controller
@RequestMapping("/admin")
public class AdminController {

    private final AdminService admin;
    private final PolicyClient policy;

    public AdminController(AdminService admin, PolicyClient policy) {
        this.admin = admin;
        this.policy = policy;
    }

    @GetMapping
    public String dashboard(Authentication auth, Model model) {
        boolean allowed = policy.allowed(
                PolicyClient.user(auth.getName(), PolicyClient.roleOf(auth)),
                "viewAdmin",
                new Ref("AdminArea", "main", Map.of()));
        if (!allowed) {
            throw new ResponseStatusException(HttpStatus.FORBIDDEN, "Not allowed by policy");
        }
        model.addAttribute("overview", admin.collect());
        return "admin/dashboard";
    }
}