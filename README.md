# Fog Mode

Warns you the day before you travel which train connection you are about to miss and what to take instead.

## Stack

Spring Boot (Corretto, Thymeleaf, HTMX), Python (FastAPI, LightGBM, Strands Agents), Ollama, LocalStack, SAM CLI, OpenSearch, Cedar, Docker.

## Folders

| Folder | Purpose |
|---|---|
| backend | Spring Boot app: pages, login, risk engine |
| ml-service | FastAPI delay prediction service |
| agent-service | Strands agent and output validator |
| pipeline | SAM Lambdas deployed to LocalStack |
| training | Dataset building, model training, backtests |
| policies | Cedar policies |
| infra | Compose files, LocalStack and OpenSearch setup |
| data | Timetable and station data |
| eval | Gold journeys and regression checks |
| docs | Architecture and demo notes |

## First-time setup (PowerShell)

```
copy .env.example .env
python -m venv venv
venv\Scripts\Activate.ps1
```

## Start infrastructure

```
docker compose -f infra/compose.yaml up -d
```

## Check it is running

```
curl http://localhost:4566/_localstack/health
curl http://localhost:9200
```