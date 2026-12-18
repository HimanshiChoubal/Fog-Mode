# Finch

The project's compose file (`infra/compose.yaml`) is standard Compose format, so it is meant to work with Finch too:

```
finch vm init
finch compose --env-file .env -f infra/compose.yaml up -d
```

**Not tested.** On the Windows on ARM64 development machine Finch could not finish setup (the Windows build there lacks the `wsl --mount` support Finch needs on ARM64), so all work used Docker Desktop. See `docs/runtime-notes.md`.

On a Linux or x64 Windows machine, Finch is a drop-in to try. Things to check first: the Docker socket mount in the LocalStack service and the `host.docker.internal` entry for the agent service.