# Fog Mode

Fog Mode tells a passenger, before they leave home, which train connection they are likely to miss and what to take instead. Enter a journey (a form, or one sentence of free text), and it estimates each connection's chance of failing from recent running delays and fog conditions, then lists other trains.

The hard part is predicting tomorrow's delay from today's running status. The model learns corrections to "tomorrow's delay equals the latest observed delay" and is used only when it is safe to. Otherwise the plain baseline answers, and the page says which one did.

## What is built, and what is not

| Part | Status |
|---|---|
| Spring Boot 4 (Java 21, Corretto): login, journey validation, connection-risk engine, alternatives, saved journeys, admin page | Built |
| Delay model (LightGBM quantile, calibrated ranges) and persistence baseline | Built and evaluated, see `docs/evaluation.md` |
| Agent: Strands Agents + local Ollama model, with an output checker and a template fallback | Built |
| Cedar policies (users, admin area, agent access) | Built, run in a container |
| LocalStack (S3, DynamoDB, SQS, Lambda) and SAM CLI | Built (collector, weather fetcher, feature builder) |
| OpenSearch (timetable, stations, delay history) | Built |
| Live running-status feed | **Not built.** The collector only produces mock data. |
| Rake linkage, nightly predictor, weekly retrain job | **Not built** |
| Finch | **Not used.** Docker is the runtime, see `docs/runtime-notes.md` |
| Firecracker, EKS Anywhere | **Documented only** (`sandbox/`, `infra/eks-anywhere/`) |
| PartyRock | **Not used** (`prompts/README.md`) |

The timetable is placeholder data: real train numbers and names, but illustrative times and running days. See `docs/data-sources.md` and `docs/limitations.md` before showing anyone a result.

## Run it

Requirements: Docker Desktop, Ollama with `qwen2.5:3b`, Python 3.11 or 3.12 for the training scripts.

```
copy .env.example .env          # then change the service token and the passwords
python -m venv venv
venv\Scripts\Activate.ps1
pip install -r training\requirements.txt -r ml-service\requirements.txt -r agent-service\requirements.txt
powershell -ExecutionPolicy Bypass -File scripts\first_run.ps1
docker compose --env-file .env -f infra/compose.yaml --profile app up -d --build
```

Open http://localhost:8080. `scripts\first_run.ps1` starts the infrastructure, loads the timetable, imports the delay history (if `data\external\pjay` exists), downloads weather and trains the model. It is safe to run again.

## Ports

| Port | What |
|---|---|
| 8080 | Web app and internal API (Spring Boot) |
| 8000 | Delay model service |
| 8001 | Agent service |
| 8002 | Cedar policy service |
| 9201 | OpenSearch (host side) |
| 4566 | LocalStack |
| 11434 | Ollama (on the host) |

## Checks

```
python -m pytest -q agent-service\tests                 (run inside agent-service)
.\mvnw.cmd -q test                                      (run inside backend)
python eval\regression\run_regression.py
python eval\agent-consistency\run_agent_eval.py
python eval\connection_backtest.py
```

## Folders

| Folder | Purpose |
|---|---|
| `backend/` | Spring Boot app |
| `ml-service/` | Delay prediction service, model registry |
| `agent-service/` | Language-model parsing and wording, checker, fallback |
| `policy-service/`, `policies/` | Cedar service and policies |
| `pipeline/` | SAM application: collector, weather fetcher, feature builder |
| `training/` | Dataset building, training, diagnostics |
| `eval/` | Regression cases, agent checks, backtest |
| `infra/` | Compose file, LocalStack and OpenSearch setup |
| `data/` | Timetable, stations, downloaded datasets |
| `docs/` | Architecture, flows, data, evaluation, limitations, demo |

| Route finder (direct trains and one change at the same station), each option with its miss risk | Built |
| Feedback on warnings (useful / not useful), counted on the admin page | Built |
| Login lockout (5 wrong passwords lock an account for 15 minutes, in memory) | Built |
| Scripts to start, stop and check everything on a Windows machine (`scripts/`) | Built |