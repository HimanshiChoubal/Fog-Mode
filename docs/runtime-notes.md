# Runtime notes

## Docker instead of Finch

The project was built on Windows on ARM64. Finch did not finish setup there:

- `finch.exe` was first blocked by Smart App Control.
- After that, `finch vm init` failed with: `wsl.exe --mount on ARM64 requires Windows version 27653 or newer`. That is a preview Windows build, and changing the operating system for this was not worth it.

So Docker Desktop is the runtime. `infra/compose.yaml` is plain Compose format. It should also run under `finch compose`, but I did not test that. See `infra/finch/README.md`.

## LocalStack

- The image is pinned to `localstack/localstack:4.4`. The latest image refused to start without an auth token.
- Data is not kept when the container is recreated: tables, buckets and queues are rebuilt by `infra/localstack/init/01-bootstrap.sh`, and accounts you registered are lost. Seeded demo and admin users are created again when the backend starts.
- The bootstrap script must have LF line endings, or it fails silently in the Linux container. The healthcheck waits for the last resource the script creates.

## Cedar

The official `cedarpy` wheels list Windows x86_64 but not Windows ARM64, and the Java binding ships a native library. So Cedar runs in a small Linux container (`policy-service`, Python 3.12) and Spring Boot calls it over HTTP. Policy tests run inside that container.

## HTTP/1.1

The JDK's default HTTP client asks to upgrade to HTTP/2, which uvicorn rejects with a 400. The Spring clients are configured for HTTP/1.1.

## OpenSearch

It listens on host port 9201, because 9200 was taken. Use `127.0.0.1` rather than `localhost`, which can resolve to IPv6 and fail. Index mappings must be created from `infra/opensearch/index-mappings`, not auto-created, or exact-match lookups return nothing. Recreate an index with the right mapping before loading data into it.

## The language model

Ollama runs on the host, not in a container. A 3B model on CPU takes up to a few minutes for the first call while it loads. The model fails the checker fairly often, and the template then answers. `eval/agent-consistency/run_agent_eval.py` measures how often.