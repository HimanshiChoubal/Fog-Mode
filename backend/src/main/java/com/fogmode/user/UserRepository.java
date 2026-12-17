package com.fogmode.user;

import java.util.Optional;

import org.springframework.stereotype.Repository;

import com.fogmode.config.FogProperties;

import software.amazon.awssdk.enhanced.dynamodb.DynamoDbEnhancedClient;
import software.amazon.awssdk.enhanced.dynamodb.DynamoDbTable;
import software.amazon.awssdk.enhanced.dynamodb.Key;
import software.amazon.awssdk.enhanced.dynamodb.TableSchema;
import software.amazon.awssdk.enhanced.dynamodb.model.PutItemEnhancedRequest;
import software.amazon.awssdk.services.dynamodb.model.ConditionalCheckFailedException;

@Repository
public class UserRepository {

    private final DynamoDbTable<User> table;

    public UserRepository(DynamoDbEnhancedClient client, FogProperties props) {
        this.table = client.table(props.aws().usersTable(), TableSchema.fromBean(User.class));
    }

    public Optional<User> findByEmail(String email) {
        if (email == null || email.isBlank()) {
            return Optional.empty();
        }
        User user = table.getItem(Key.builder().partitionValue(normalize(email)).build());
        return Optional.ofNullable(user);
    }

    public boolean existsByEmail(String email) {
        return findByEmail(email).isPresent();
    }

    /** Creates a new user. Returns false if the email is already registered. */
    public boolean create(User user) {
        user.setEmail(normalize(user.getEmail()));
        try {
            table.putItem(PutItemEnhancedRequest.builder(User.class)
                    .item(user)
                    .conditionExpression(software.amazon.awssdk.enhanced.dynamodb.Expression.builder()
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
        table.putItem(user);
    }

    public static String normalize(String email) {
        return email == null ? null : email.trim().toLowerCase();
    }
}