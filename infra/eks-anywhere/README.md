# EKS Anywhere (scaling notes, not run)

Nothing here was deployed or tested. It is a design note for how this system would move from a laptop to a cluster.

| Today | On a cluster |
|---|---|
| Docker Compose services (backend, ML, agent, policy) | One Deployment and Service each, with health checks and resource limits |
| LocalStack DynamoDB, S3, SQS, Lambda | The real AWS services (the SAM template is written for that), or the same services on a hybrid setup |
| OpenSearch container | A managed or operator-run OpenSearch cluster with snapshots |
| Shared service token | Separate identities per service, and mutual TLS or a service mesh |
| Environment variables | A secret store |
| Ollama on the host | A GPU node pool or a hosted model |
| Model files on a mounted folder | Model artifacts in S3, loaded by version |
| Training by hand | A scheduled job for weekly retraining with a drift check |

Open problems before this makes sense: a live data feed, a real timetable, and persistence for user data.