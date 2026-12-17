package com.fogmode.orchestration;

import java.util.List;
import java.util.Map;

import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.http.MediaType;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;

@Component
public class AgentClient {

    public record Leg(String trainNumber, String boardStation, String alightStation) {
    }

    public record Journey(String travelDate, List<Leg> legs) {
    }

    public record ConnectionText(int fromLeg, String text) {
    }

    public record Warning(String headline, List<ConnectionText> connections, List<String> footer) {
    }

    public record Chat(
            String status,
            String question,
            List<String> problems,
            Journey journey,
            Warning warning,
            String source,
            Map<String, Object> validation) {
    }

    public record ChatRequest(String message) {
    }

    private final RestClient client;

    public AgentClient(@Qualifier("agentHttpClient") RestClient client) {
        this.client = client;
    }

    public Chat chat(String message) {
        return client.post()
                .uri("/v1/chat")
                .contentType(MediaType.APPLICATION_JSON)
                .body(new ChatRequest(message))
                .retrieve()
                .body(Chat.class);
    }
}