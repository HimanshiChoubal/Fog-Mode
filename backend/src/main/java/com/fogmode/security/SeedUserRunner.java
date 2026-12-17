package com.fogmode.security;

import java.time.Instant;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.boot.ApplicationArguments;
import org.springframework.boot.ApplicationRunner;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Component;

import com.fogmode.config.FogProperties;
import com.fogmode.user.User;
import com.fogmode.user.UserRepository;

@Component
public class SeedUserRunner implements ApplicationRunner {

    private static final Logger log = LoggerFactory.getLogger(SeedUserRunner.class);

    private final UserRepository users;
    private final PasswordEncoder encoder;
    private final FogProperties.Seed seed;

    public SeedUserRunner(UserRepository users, PasswordEncoder encoder, FogProperties props) {
        this.users = users;
        this.encoder = encoder;
        this.seed = props.seed();
    }

    @Override
    public void run(ApplicationArguments args) {
        try {
            seedUser(seed.adminEmail(), seed.adminPassword(), "Admin", "ADMIN");
            seedUser(seed.demoEmail(), seed.demoPassword(), "Demo User", "USER");
        } catch (Exception e) {
            log.warn("Could not seed users. Is LocalStack up and the fog_users table created? {}", e.getMessage());
        }
    }

    private void seedUser(String email, String rawPassword, String displayName, String role) {
        if (email == null || email.isBlank() || rawPassword == null || rawPassword.isBlank()) {
            return;
        }
        if (users.existsByEmail(email)) {
            log.info("Seed user {} already exists", email);
            return;
        }
        User user = new User(
                email,
                encoder.encode(rawPassword),
                displayName,
                role,
                Instant.now().toString());
        if (users.create(user)) {
            log.info("Seeded {} user {}", role, email);
        }
    }
}