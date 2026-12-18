package com.fogmode.security;

import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.ZoneId;

import org.junit.jupiter.api.Test;

class LoginAttemptServiceTest {

    static class TestClock extends Clock {
        private Instant now = Instant.parse("2026-12-18T10:00:00Z");

        void advance(Duration d) {
            now = now.plus(d);
        }

        @Override
        public ZoneId getZone() {
            return ZoneId.of("UTC");
        }

        @Override
        public Clock withZone(ZoneId zone) {
            return this;
        }

        @Override
        public Instant instant() {
            return now;
        }
    }

    private final TestClock clock = new TestClock();
    private final LoginAttemptService service = new LoginAttemptService(clock);

    private void fail(String email, int times) {
        for (int i = 0; i < times; i++) {
            service.failed(email);
        }
    }

    @Test
    void fourFailuresDoNotLockButTheFifthDoes() {
        fail("a@x.com", 4);
        assertFalse(service.isLocked("a@x.com"));
        fail("a@x.com", 1);
        assertTrue(service.isLocked("a@x.com"));
    }

    @Test
    void theLockEndsAfterFifteenMinutes() {
        fail("a@x.com", 5);
        clock.advance(Duration.ofMinutes(14));
        assertTrue(service.isLocked("a@x.com"));
        clock.advance(Duration.ofMinutes(2));
        assertFalse(service.isLocked("a@x.com"));
    }

    @Test
    void aSuccessfulLoginClearsTheCount() {
        fail("a@x.com", 4);
        service.succeeded("a@x.com");
        fail("a@x.com", 4);
        assertFalse(service.isLocked("a@x.com"));
    }

    @Test
    void oldFailuresOutsideTheWindowDoNotAdd() {
        fail("a@x.com", 4);
        clock.advance(Duration.ofMinutes(16));
        fail("a@x.com", 4);
        assertFalse(service.isLocked("a@x.com"));
    }

    @Test
    void emailsAreMatchedWithoutRegardToCase() {
        service.failed("A@X.com");
        service.failed("a@x.COM ");
        service.failed("a@x.com");
        service.failed("A@x.com");
        service.failed("a@X.com");
        assertTrue(service.isLocked("a@x.com"));
    }

    @Test
    void otherAccountsAreNotAffected() {
        fail("a@x.com", 5);
        assertFalse(service.isLocked("b@x.com"));
    }
}