package com.fogmode.security;

import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.util.Locale;
import java.util.concurrent.ConcurrentHashMap;

import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Component;

/** Locks an account for 15 minutes after 5 wrong passwords within 15 minutes. Kept in memory, so a restart clears it. */
@Component
public class LoginAttemptService {

    public static final int MAX_FAILURES = 5;
    public static final Duration WINDOW = Duration.ofMinutes(15);
    public static final Duration LOCK_FOR = Duration.ofMinutes(15);
    private static final int PURGE_ABOVE = 5_000;

    private record State(int failures, Instant firstFailure, Instant lockedUntil) {
        boolean lockedAt(Instant now) {
            return lockedUntil != null && now.isBefore(lockedUntil);
        }
    }

    private final ConcurrentHashMap<String, State> states = new ConcurrentHashMap<>();
    private final Clock clock;

    @Autowired
    public LoginAttemptService() {
        this(Clock.systemUTC());
    }

    LoginAttemptService(Clock clock) {
        this.clock = clock;
    }

    public void failed(String email) {
        String key = key(email);
        if (key.isEmpty()) {
            return;
        }
        Instant now = clock.instant();
        if (states.size() > PURGE_ABOVE) {
            states.entrySet().removeIf(e -> !e.getValue().lockedAt(now)
                    && now.isAfter(e.getValue().firstFailure().plus(WINDOW)));
        }
        states.compute(key, (k, s) -> {
            if (s != null && s.lockedAt(now)) {
                return s; // already locked: do not extend the lock
            }
            if (s == null || s.lockedUntil() != null || now.isAfter(s.firstFailure().plus(WINDOW))) {
                return new State(1, now, null);
            }
            int failures = s.failures() + 1;
            return failures >= MAX_FAILURES
                    ? new State(failures, s.firstFailure(), now.plus(LOCK_FOR))
                    : new State(failures, s.firstFailure(), null);
        });
    }

    public void succeeded(String email) {
        states.remove(key(email));
    }

    public boolean isLocked(String email) {
        State s = states.get(key(email));
        return s != null && s.lockedAt(clock.instant());
    }

    private static String key(String email) {
        return email == null ? "" : email.trim().toLowerCase(Locale.ROOT);
    }
}