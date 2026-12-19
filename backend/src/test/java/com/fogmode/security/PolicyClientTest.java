package com.fogmode.security;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.util.List;
import java.util.Map;

import org.junit.jupiter.api.Test;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.authority.SimpleGrantedAuthority;

import com.fogmode.config.FogProperties;

class PolicyClientTest {

    private static FogProperties props(boolean enabled, String url) {
        return new FogProperties(null, null,
                new FogProperties.Services("http://127.0.0.1:1", "http://127.0.0.1:1", "token"),
                null, null, null, new FogProperties.Policy(enabled, url));
    }

    private static boolean ask(PolicyClient client) {
        return client.allowed(PolicyClient.user("a@x.com", "USER"), "viewJourney",
                PolicyClient.journeyOwnedBy("j1", "a@x.com"));
    }

    @Test
    void anUnreachablePolicyServiceMeansDeny() {
        assertFalse(ask(new PolicyClient(props(true, "http://127.0.0.1:1"))));
    }

    @Test
    void whenSwitchedOffEverythingIsAllowed() {
        PolicyClient client = new PolicyClient(props(false, "http://127.0.0.1:1"));
        assertFalse(client.isEnabled());
        assertTrue(ask(client));
    }

    @Test
    void theRoleComesFromTheAuthorities() {
        var admin = new UsernamePasswordAuthenticationToken("a", null, List.of(new SimpleGrantedAuthority("ROLE_ADMIN")));
        var user = new UsernamePasswordAuthenticationToken("b", null, List.of(new SimpleGrantedAuthority("ROLE_USER")));
        assertEquals("ADMIN", PolicyClient.roleOf(admin));
        assertEquals("USER", PolicyClient.roleOf(user));
    }

    @Test
    void aJourneyIsDescribedWithItsOwner() {
        PolicyClient.Ref ref = PolicyClient.journeyOwnedBy("j1", "a@x.com");
        assertEquals("Journey", ref.type());
        assertEquals(Map.of("type", "User", "id", "a@x.com"), ref.attrs().get("owner"));
    }
}