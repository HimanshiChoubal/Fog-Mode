package com.fogmode.config;

import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.http.MediaType;
import org.springframework.web.client.RestClient;

@Configuration
public class OpenSearchConfig {

    @Bean("openSearchClient")
    public RestClient openSearchClient(FogProperties props) {
        return RestClient.builder()
                .baseUrl(props.opensearch().url())
                .defaultHeader("Content-Type", MediaType.APPLICATION_JSON_VALUE)
                .defaultHeader("Accept", MediaType.APPLICATION_JSON_VALUE)
                .build();
    }

    @Bean("mlServiceClient")
    public RestClient mlServiceClient(FogProperties props) {
        return RestClient.builder()
                .baseUrl(props.services().mlUrl())
                .defaultHeader("X-Internal-Token", props.services().internalToken())
                .build();
    }

    @Bean("agentServiceClient")
    public RestClient agentServiceClient(FogProperties props) {
        return RestClient.builder()
                .baseUrl(props.services().agentUrl())
                .defaultHeader("X-Internal-Token", props.services().internalToken())
                .build();
    }
}