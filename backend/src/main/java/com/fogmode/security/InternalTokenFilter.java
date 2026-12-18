package com.fogmode.security;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.List;
import java.util.Map;

import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.authority.SimpleGrantedAuthority;
import org.springframework.security.core.context.SecurityContext;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.web.filter.OncePerRequestFilter;

import com.fogmode.security.PolicyClient.Ref;

import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;

/** Lets the agent service call /internal/** with a shared token, and only where Cedar allows it. */
public class InternalTokenFilter extends OncePerRequestFilter {

    private final byte[] expected;
    private final PolicyClient policy;

    public InternalTokenFilter(String token, PolicyClient policy) {
        this.expected = token == null ? new byte[0] : token.getBytes(StandardCharsets.UTF_8);
        this.policy = policy;
    }

    @Override
    protected boolean shouldNotFilter(HttpServletRequest request) {
        return !request.getRequestURI().startsWith("/internal/");
    }

    @Override
    protected void doFilterInternal(HttpServletRequest request, HttpServletResponse response, FilterChain chain)
            throws ServletException, IOException {
        String given = request.getHeader("X-Internal-Token");
        boolean valid = expected.length > 0
                && given != null
                && MessageDigest.isEqual(given.getBytes(StandardCharsets.UTF_8), expected);
        if (!valid) {
            response.sendError(HttpServletResponse.SC_UNAUTHORIZED, "Invalid service token");
            return;
        }

        if (!permittedByPolicy(request.getRequestURI())) {
            response.sendError(HttpServletResponse.SC_FORBIDDEN, "Not allowed by policy");
            return;
        }

        SecurityContext context = SecurityContextHolder.createEmptyContext();
        context.setAuthentication(new UsernamePasswordAuthenticationToken(
                "internal-service", null, List.of(new SimpleGrantedAuthority("ROLE_SERVICE"))));
        SecurityContextHolder.setContext(context);
        chain.doFilter(request, response);
    }

    /** Every endpoint is described to Cedar. Anything not listed here counts as "changes things" and is denied. */
    private boolean permittedByPolicy(String path) {
        String id;
        boolean readOnly;
        String area;
        if (path.equals("/internal/v1/stations/search")) {
            id = "stations.search";
            readOnly = true;
            area = "timetable";
        } else if (path.startsWith("/internal/v1/trains/")) {
            id = "trains.lookup";
            readOnly = true;
            area = "timetable";
        } else if (path.equals("/internal/v1/journeys/assess")) {
            id = "journeys.assess"; // a POST, but it only computes and stores nothing
            readOnly = true;
            area = "assessment";
        } else {
            id = "unknown";
            readOnly = false;
            area = "unknown";
        }
        return policy.allowed(
                new Ref("Service", "agent", Map.of()),
                "callInternal",
                new Ref("Endpoint", id, Map.of("readOnly", readOnly, "area", area)));
    }
}