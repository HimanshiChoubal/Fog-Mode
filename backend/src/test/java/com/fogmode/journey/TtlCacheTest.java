package com.fogmode.journey;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;

import java.util.concurrent.atomic.AtomicInteger;

import org.junit.jupiter.api.Test;

class TtlCacheTest {

    private long now = 1_000;
    private final TtlCache<String> cache = new TtlCache<>(100, 3, () -> now);

    @Test
    void loadsOnceWithinTheTimeLimit() {
        AtomicInteger calls = new AtomicInteger();
        cache.get("a", () -> "v" + calls.incrementAndGet());
        assertEquals("v1", cache.get("a", () -> "v" + calls.incrementAndGet()));
        assertEquals(1, calls.get());
    }

    @Test
    void loadsAgainAfterTheTimeLimit() {
        AtomicInteger calls = new AtomicInteger();
        cache.get("a", () -> "v" + calls.incrementAndGet());
        now += 101;
        assertEquals("v2", cache.get("a", () -> "v" + calls.incrementAndGet()));
    }

    @Test
    void aFailedLoadIsNotStored() {
        assertThrows(IllegalStateException.class,
                () -> cache.get("a", () -> {
                    throw new IllegalStateException("down");
                }));
        assertEquals("ok", cache.get("a", () -> "ok"));
    }

    @Test
    void differentKeysAreKeptApart() {
        cache.get("a", () -> "A");
        assertEquals("B", cache.get("b", () -> "B"));
        assertEquals("A", cache.get("a", () -> "other"));
    }

    @Test
    void staysWithinItsMaximumSize() {
        for (int i = 0; i < 5; i++) {
            cache.get("k" + i, () -> "x");
        }
        assertEquals(2, cache.size());
    }

    @Test
    void clearEmptiesIt() {
        cache.get("a", () -> "A");
        cache.clear();
        assertEquals(0, cache.size());
    }
}