package com.fogmode.config;

import org.springframework.boot.context.properties.ConfigurationProperties;

@ConfigurationProperties(prefix = "fog")
public record FogProperties(Aws aws, Opensearch opensearch, Services services, Risk risk, Seed seed,
                            Replay replay, Policy policy) {

    public record Aws(
            String region,
            String endpoint,
            String accessKey,
            String secretKey,
            String rawBucket,
            String modelsBucket,
            String usersTable,
            String journeysTable,
            String predictionsTable,
            String feedbackTable,
            String featuresQueue) {
    }

    public record Opensearch(String url, String timetableIndex, String historyIndex, String stationsIndex) {
    }

    public record Services(String mlUrl, String agentUrl, String internalToken) {
    }

    public record Risk(double missThreshold, int monteCarloSamples, double delayCorrelation) {
    }

    public record Seed(String adminEmail, String adminPassword, String demoEmail, String demoPassword) {
    }

    public record Replay(boolean enabled) {
    }

    public record Policy(boolean enabled, String url) {
    }
}