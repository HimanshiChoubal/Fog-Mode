package com.fogmode.journey;

import java.util.concurrent.ConcurrentHashMap;
import java.util.function.LongSupplier;
import java.util.function.Supplier;

/** A small time-limited cache. A loader that fails stores nothing. */
final class TtlCache<V> {

    private record Entry<V>(V value, long expiresAtMillis) {
    }

    private final ConcurrentHashMap<String, Entry<V>> entries = new ConcurrentHashMap<>();
    private final long ttlMillis;
    private final int maxEntries;
    private final LongSupplier clock;

    TtlCache(long ttlMillis, int maxEntries) {
        this(ttlMillis, maxEntries, System::currentTimeMillis);
    }

    TtlCache(long ttlMillis, int maxEntries, LongSupplier clock) {
        this.ttlMillis = ttlMillis;
        this.maxEntries = maxEntries;
        this.clock = clock;
    }

    V get(String key, Supplier<V> loader) {
        long now = clock.getAsLong();
        Entry<V> hit = entries.get(key);
        if (hit != null && now < hit.expiresAtMillis()) {
            return hit.value();
        }
        V value = loader.get(); // may throw, and then nothing is stored
        if (entries.size() >= maxEntries) {
            entries.clear();
        }
        entries.put(key, new Entry<>(value, now + ttlMillis));
        return value;
    }

    void clear() {
        entries.clear();
    }

    int size() {
        return entries.size();
    }
}