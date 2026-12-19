package com.fogmode.user;

import java.util.Optional;
import java.util.concurrent.ConcurrentHashMap;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Repository;

import com.fogmode.config.FogProperties;

import software.amazon.awssdk.enhanced.dynamodb.DynamoDbEnhancedClient;
import software.amazon.awssdk.enhanced.dynamodb.DynamoDbTable;
import software.amazon.awssdk.enhanced.dynamodb.Expression;
import software.amazon.awssdk.enhanced.dynamodb.Key;
import software.amazon.awssdk.enhanced.dynamodb.TableSchema;
import software.amazon.awssdk.enhanced.dynamodb.model.PutItemEnhancedRequest;
import software.amazon.awssdk.services.dynamodb.model.ConditionalCheckFailedException;

@Repository
public class UserRepository {

    private final DynamoDbTable<User> table;
    private final boolean memory;
    private final ConcurrentHashMap<String, User> mem = new ConcurrentHashMap<>();

    public UserRepository(DynamoDbEnhancedClient client, FogProperties props,
                          @Value("${fog.storage.mode:dynamodb}") String mode) {
        this.table = client.table(props.aws().usersTable(), TableSchema.fromBean(User.class));
        this.memory = "memory".equalsIgnoreCase(mode);
    }

    public Optional<User> findByEmail(String email) {
        if (email == null || email.isBlank()) {
            return Optional.empty();
        }
        String key = normalize(email);
        if (memory) {
            return Optional.ofNullable(mem.get(key));
        }
        return Optional.ofNullable(table.getItem(Key.builder().partitionValue(key).build()));
    }

    public boolean existsByEmail(String email) {
        return findByEmail(email).isPresent();
    }

    /** Creates a new user. Returns false if the email is already registered. */
    public boolean create(User user) {
        user.setEmail(normalize(user.getEmail()));
        if (memory) {
            return mem.putIfAbsent(user.getEmail(), user) == null;
        }
        try {
            table.putItem(PutItemEnhancedRequest.builder(User.class)
                    .item(user)
                    .conditionExpression(Expression.builder()
                            .expression("attribute_not_exists(email)")
                            .build())
                    .build());
            return true;
        } catch (ConditionalCheckFailedException e) {
            return false;
        }
    }

    public void save(User user) {
        user.setEmail(normalize(user.getEmail()));
        if (memory) {
            mem.put(user.getEmail(), user);
            return;
        }
        table.putItem(user);
    }

    public static String normalize(String email) {
        return email == null ? null : email.trim().toLowerCase();
    }
}