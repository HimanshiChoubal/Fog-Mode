package com.fogmode.orchestration;

import java.util.List;

import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.http.MediaType;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;

@Component
public class MlServiceClient {

    public record Item(String trainNumber, String stationCode, String targetDate) {
    }

    public record Request(List<Item> items) {
    }

    public record Prediction(
            String trainNumber,
            String stationCode,
            String targetDate,
            String status,
            Integer p10,
            Integer p50,
            Integer p90,
            String confidence,
            String method,
            String dataSource,
            int historyDays,
            List<String> notes) {
    }

    public record Response(String modelVersion, List<Prediction> predictions) {
    }

    private final RestClient client;

    public MlServiceClient(@Qualifier("mlServiceClient") RestClient client) {
        this.client = client;
    }

    public Response predict(List<Item> items) {
        return client.post()
                .uri("/predict")
                .contentType(MediaType.APPLICATION_JSON)
                .body(new Request(items))
                .retrieve()
                .body(Response.class);
    }
}