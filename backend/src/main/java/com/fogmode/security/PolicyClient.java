package com.fogmode.security;

import java.net.http.HttpClient;
import java.time.Duration;
import java.util.Map;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.MediaType;
import org.springframework.http.client.JdkClientHttpRequestFactory;
import org.springframework.security.core.Authentication;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;

import com.fogmode.config.FogProperties;

/** Asks the Cedar policy service. Fails closed: when it cannot be reached, the answer is "no". */
@Component
public class PolicyClient {

    private static final Logger log = LoggerFactory.getLogger(PolicyClient.class);

    public record Ref(String type, String id, Map<String, Object> attrs) {
    }

    public record Request(Ref principal, String action, Ref resource) {
    }

    public record Reply(String decision) {
    }

    private final boolean enabled;
    private final RestClient client;

    public PolicyClient(FogProperties props) {
        FogProperties.Policy cfg = props.policy();
        this.enabled = cfg == null || cfg.enabled();
        String url = cfg == null || cfg.url() == null ? "http://127.0.0.1:8002" : cfg.url();

        HttpClient http = HttpClient.newBuilder()
                .version(HttpClient.Version.HTTP_1_1)
                .connectTimeout(Duration.ofSeconds(2))
                .build();
        JdkClientHttpRequestFactory factory = new JdkClientHttpRequestFactory(http);
        factory.setReadTimeout(Duration.ofSeconds(3));

        this.client = RestClient.builder()
                .requestFactory(factory)
                .baseUrl(url)
                .defaultHeader("X-Internal-Token", props.services().internalToken())
                .build();
    }

    public boolean isEnabled() {
        return enabled;
    }

    public boolean allowed(Ref principal, String action, Ref resource) {
        if (!enabled) {
            return true;
        }
        try {
            Reply reply = client.post()
                    .uri("/v1/authorize")
                    .contentType(MediaType.APPLICATION_JSON)
                    .body(new Request(principal, action, resource))
                    .retrieve()
                    .body(Reply.class);
            boolean ok = reply != null && "allow".equals(reply.decision());
            if (!ok) {
                log.info("AUDIT policy denied: principal={} action={} resource={}", principal.id(), action, resource.id());
            }
            return ok;
        } catch (RuntimeException e) {
            log.warn("Policy check could not be completed, so access is denied: {}", e.getMessage());
            return false;
        }
    }

    public static Ref user(String email, String role) {
        return new Ref("User", email, Map.of("role", role));
    }

    public static Ref journeyOwnedBy(String id, String ownerEmail) {
        return new Ref("Journey", id, Map.of("owner", Map.of("type", "User", "id", ownerEmail)));
    }

    public static String roleOf(Authentication auth) {
        return auth.getAuthorities().stream().anyMatch(a -> "ROLE_ADMIN".equals(a.getAuthority()))
                ? "ADMIN" : "USER";
    }
}