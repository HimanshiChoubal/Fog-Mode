package com.fogmode.config;

import java.net.http.HttpClient;
import java.time.Duration;

import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.http.MediaType;
import org.springframework.http.client.JdkClientHttpRequestFactory;
import org.springframework.web.client.RestClient;

@Configuration
public class OpenSearchConfig {

    /** Plain HTTP/1.1. The default client asks to upgrade to HTTP/2, which uvicorn rejects with a 400. */
    private static JdkClientHttpRequestFactory http11(Duration readTimeout) {
        HttpClient client = HttpClient.newBuilder()
                .version(HttpClient.Version.HTTP_1_1)
                .connectTimeout(Duration.ofSeconds(5))
                .build();
        JdkClientHttpRequestFactory factory = new JdkClientHttpRequestFactory(client);
        factory.setReadTimeout(readTimeout);
        return factory;
    }

    @Bean("openSearchClient")
    public RestClient openSearchClient(FogProperties props) {
        return RestClient.builder()
                .requestFactory(http11(Duration.ofSeconds(30)))
                .baseUrl(props.opensearch().url())
                .defaultHeader("Content-Type", MediaType.APPLICATION_JSON_VALUE)
                .defaultHeader("Accept", MediaType.APPLICATION_JSON_VALUE)
                .build();
    }

    @Bean("mlHttpClient")
    public RestClient mlHttpClient(FogProperties props) {
        return RestClient.builder()
                .requestFactory(http11(Duration.ofSeconds(30)))
                .baseUrl(props.services().mlUrl())
                .defaultHeader("X-Internal-Token", props.services().internalToken())
                .build();
    }

    @Bean("agentHttpClient")
    public RestClient agentHttpClient(FogProperties props) {
        return RestClient.builder()
                .requestFactory(http11(Duration.ofSeconds(180)))
                .baseUrl(props.services().agentUrl())
                .defaultHeader("X-Internal-Token", props.services().internalToken())
                .build();
    }
}