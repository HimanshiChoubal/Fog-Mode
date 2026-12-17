#!/bin/bash
set -e

REGION="ap-south-1"
echo "[fog-mode] bootstrapping LocalStack resources..."

# ---------- S3 ----------
awslocal s3 mb s3://fog-raw-snapshots --region $REGION || true
awslocal s3 mb s3://fog-model-artifacts --region $REGION || true

# ---------- DynamoDB ----------
awslocal dynamodb create-table \
  --table-name fog_users \
  --attribute-definitions AttributeName=email,AttributeType=S \
  --key-schema AttributeName=email,KeyType=HASH \
  --billing-mode PAY_PER_REQUEST \
  --region $REGION || true

awslocal dynamodb create-table \
  --table-name fog_journeys \
  --attribute-definitions AttributeName=userEmail,AttributeType=S AttributeName=journeyId,AttributeType=S \
  --key-schema AttributeName=userEmail,KeyType=HASH AttributeName=journeyId,KeyType=RANGE \
  --billing-mode PAY_PER_REQUEST \
  --region $REGION || true

awslocal dynamodb create-table \
  --table-name fog_predictions \
  --attribute-definitions AttributeName=trainDate,AttributeType=S AttributeName=stationCode,AttributeType=S \
  --key-schema AttributeName=trainDate,KeyType=HASH AttributeName=stationCode,KeyType=RANGE \
  --billing-mode PAY_PER_REQUEST \
  --region $REGION || true

awslocal dynamodb create-table \
  --table-name fog_feedback \
  --attribute-definitions AttributeName=journeyId,AttributeType=S AttributeName=feedbackId,AttributeType=S \
  --key-schema AttributeName=journeyId,KeyType=HASH AttributeName=feedbackId,KeyType=RANGE \
  --billing-mode PAY_PER_REQUEST \
  --region $REGION || true

# ---------- SQS ----------
awslocal sqs create-queue --queue-name fog-feature-dlq --region $REGION || true

DLQ_ARN=$(awslocal sqs get-queue-attributes \
  --queue-url http://sqs.${REGION}.localhost.localstack.cloud:4566/000000000000/fog-feature-dlq \
  --attribute-names QueueArn \
  --query 'Attributes.QueueArn' --output text --region $REGION)

awslocal sqs create-queue \
  --queue-name fog-feature-queue \
  --attributes "{\"RedrivePolicy\":\"{\\\"deadLetterTargetArn\\\":\\\"${DLQ_ARN}\\\",\\\"maxReceiveCount\\\":\\\"3\\\"}\",\"VisibilityTimeout\":\"120\"}" \
  --region $REGION || true

echo "[fog-mode] bootstrap complete."