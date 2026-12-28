# CLI Interface Contract

> M1 freezes existing module entrypoints. The unified `monitor <group> <command>` CLI is an M6 deliverable and is not introduced here.

## Existing entrypoints

### Agent

```bash
python -m monitor.agent --config config.yaml
python -m monitor.agent --config config.yaml --once
python -m monitor.agent --help
```

- `--config`: YAML path, default `config.yaml`.
- `--once`: collect one sample and print JSON.
- Exit `0` on successful dispatch; configuration/runtime errors remain visible to the caller.

### Dashboard

```bash
python -m monitor.dashboard --config config.yaml
python -m monitor.dashboard --config config.yaml --host 127.0.0.1 --port 8090
python -m monitor.dashboard --help
```

- `--config`: YAML path.
- `--host` and `--port`: optional overrides of the YAML dashboard settings.
- The process uses the shared runtime and does not create a second sampling loop.

### Hub

```bash
python -m monitor.hub --nodes hub.nodes.yaml --host 127.0.0.1 --port 8099
python -m monitor.hub --help
```

- `--nodes`: node registry YAML path.
- `--host` and `--port`: Hub bind settings.
- `hub.auth_token` is required before the Hub binds a port.

### Diagnostics and migration

```bash
python -m monitor.doctor --config config.example.yaml --env deploy/gpu-monitor.env.example --json
python -m monitor.config_migrate --old config.yaml --example config.example.yaml --dry-run
python -m monitor.init_config --check-python-env
```

## Compatibility rules

- Existing module entrypoints remain supported through M6's compatibility window.
- Argument parsing accepts an injectable `argv` in tests but keeps normal CLI behavior unchanged.
- Help output must not contain secret values.
- Configuration and authentication failures must return a non-zero process result or a structured HTTP/API failure; they must not silently start an unsafe service.
- A future unified CLI may wrap these entrypoints, but must preserve their behavior during the compatibility window.
