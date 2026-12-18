package com.fogmode.admin;

import java.net.http.HttpClient;
import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;

import org.springframework.core.ParameterizedTypeReference;
import org.springframework.http.client.JdkClientHttpRequestFactory;
import org.springframework.stereotype.Service;
import org.springframework.web.client.RestClient;


import com.fogmode.journey.FeedbackService;


import com.fogmode.config.FogProperties;
import com.fogmode.journey.HistoryService;
import com.fogmode.security.PolicyClient;
@Service

public class AdminService {
    private final FeedbackService feedback;




    public record ServiceStatus(String name, boolean up, String detail) {
    }

    public record Overview(List<ServiceStatus> services, List<List<String>> model, List<List<String>> data,
                           String policyMode) {
    }

    private static final ParameterizedTypeReference<Map<String, Object>> MAP_TYPE =
            new ParameterizedTypeReference<>() {
            };

    private final FogProperties props;
    private final HistoryService history;
    private final PolicyClient policy;


    public AdminService(FogProperties props, HistoryService history, PolicyClient policy, FeedbackService feedback) {
        this.props = props;
        this.history = history;
        this.policy = policy;
        this.feedback = feedback;
    }


    public Overview collect() {
        List<ServiceStatus> services = new ArrayList<>();
        List<List<String>> modelRows = new ArrayList<>();
        List<List<String>> dataRows = new ArrayList<>();

        String token = props.services().internalToken();
        String policyUrl = props.policy() == null ? "http://127.0.0.1:8002" : props.policy().url();

        // ML service and the active model
        try {
            RestClient ml = quick(props.services().mlUrl(), token);
            Map<String, Object> health = ml.get().uri("/health").retrieve().body(MAP_TYPE);
            services.add(new ServiceStatus("Delay model service", true,
                    "model " + get(health, "modelVersion") + ", history store " + get(health, "historyStore")));
            Map<String, Object> model = ml.get().uri("/model").retrieve().body(MAP_TYPE);
            modelRows = rows(model == null ? null : model.get("rows"));
        } catch (RuntimeException e) {
            services.add(new ServiceStatus("Delay model service", false, "not reachable"));
            modelRows.add(List.of("Model", "not available while the service is down"));
        }

        // Agent
        try {
            Map<String, Object> health = quick(props.services().agentUrl(), null).get().uri("/health")
                    .retrieve().body(MAP_TYPE);
            boolean llm = health != null && Boolean.TRUE.equals(health.get("llmEnabled"));
            services.add(new ServiceStatus("Assistant (agent) service", true,
                    llm ? "language model " + get(health, "model") : "language model switched off, templates only"));
        } catch (RuntimeException e) {
            services.add(new ServiceStatus("Assistant (agent) service", false, "not reachable"));
        }

        // Cedar policy service
        try {
            Map<String, Object> health = quick(policyUrl, null).get().uri("/health").retrieve().body(MAP_TYPE);
            services.add(new ServiceStatus("Policy (Cedar) service", true,
                    get(health, "policyCount") + " policies loaded"));
        } catch (RuntimeException e) {
            services.add(new ServiceStatus("Policy (Cedar) service", false, "not reachable"));
        }

        // OpenSearch and the delay history
        try {
            HistoryService.Summary s = history.summary();
            long total = s.bySource().values().stream().mapToLong(Long::longValue).sum();
            services.add(new ServiceStatus("OpenSearch", true, total + " delay records"));
            dataRows.add(List.of("Real delay rows (historical)", String.valueOf(s.bySource().getOrDefault("historical", 0L))));
            dataRows.add(List.of("Live rows", String.valueOf(s.bySource().getOrDefault("live", 0L))));
            dataRows.add(List.of("Mock rows (excluded from training)", String.valueOf(s.bySource().getOrDefault("mock", 0L))));
            dataRows.add(List.of("Earliest date", s.first() == null ? "n/a" : s.first()));
            dataRows.add(List.of("Latest date", s.last() == null ? "n/a" : s.last()));
        } catch (RuntimeException e) {
            services.add(new ServiceStatus("OpenSearch", false, "not reachable"));
            dataRows.add(List.of("Delay history", "not available while OpenSearch is down"));
        }


        try {
            FeedbackService.Summary f = feedback.summary();
            dataRows.add(List.of("Feedback received", String.valueOf(f.total())));
            dataRows.add(List.of("Marked useful", String.valueOf(f.helpful())));
            dataRows.add(List.of("Marked not useful", String.valueOf(f.notHelpful())));
        } catch (RuntimeException e) {
            dataRows.add(List.of("Feedback", "not available while the database is down"));
        }


        String mode = policy.isEnabled()
                ? "Cedar checks are on. If the policy service cannot be reached, access is denied."
                : "Cedar checks are switched off (POLICY_ENABLED=false). Use this for development only.";
        return new Overview(services, modelRows, dataRows, mode);
    }

    private static String get(Map<String, Object> map, String key) {
        return map == null || map.get(key) == null ? "n/a" : String.valueOf(map.get(key));
    }

    private static List<List<String>> rows(Object raw) {
        List<List<String>> out = new ArrayList<>();
        if (raw instanceof List<?> list) {
            for (Object row : list) {
                if (row instanceof List<?> cells && cells.size() >= 2) {
                    out.add(List.of(String.valueOf(cells.get(0)), String.valueOf(cells.get(1))));
                }
            }
        }
        return out;
    }

    private static RestClient quick(String baseUrl, String token) {
        HttpClient http = HttpClient.newBuilder()
                .version(HttpClient.Version.HTTP_1_1)
                .connectTimeout(Duration.ofSeconds(2))
                .build();
        JdkClientHttpRequestFactory factory = new JdkClientHttpRequestFactory(http);
        factory.setReadTimeout(Duration.ofSeconds(3));
        RestClient.Builder builder = RestClient.builder().requestFactory(factory).baseUrl(baseUrl);
        if (token != null) {
            builder.defaultHeader("X-Internal-Token", token);
        }
        return builder.build();
    }
}