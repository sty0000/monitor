# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project overview

GPU Training Monitor is a lightweight Python GPU status dashboard and alerting tool for single training or inference nodes. It targets local/SSH-tunneled operation by default, with optional systemd, Prometheus/Grafana, and multi-instance Hub integrations.

The runtime is designed around a single shared monitor loop used by both CLI and Dashboard entrypoints: sampling GPU/system state, evaluating alert state, updating metrics/history/events, and sending notifications through configured channels.

## Development commands

Set up a local environment from the repository root:

```bash
conda create -n monitor python=3.10 -y
conda activate monitor
pip install -r requirements.txt
```

Run the main app modes:

```bash
# Dashboard; reads config.yaml by default
python -m monitor.dashboard --config config.yaml

# CLI monitor loop without UI
python -m monitor.agent --config config.yaml

# Collect one sample and print JSON
python -m monitor.agent --config config.yaml --once

# Multi-instance read-only Hub
python -m monitor.hub --nodes hub.nodes.yaml --host 127.0.0.1 --port 8099
```

Common validation commands:

```bash
# Full unit test suite
python -m pytest tests -q

# Run one test file
python -m pytest tests/test_runtime_service.py -q

# Run one test by node id
python -m pytest tests/test_runtime_service.py::test_name -q

# Syntax compile check used by release checklist
python -m py_compile monitor/*.py tests/*.py

# Deployment/config self-check without network/systemd checks
python -m monitor.doctor --config config.example.yaml --env deploy/gpu-monitor.env.example --skip-network-checks --skip-systemd-checks --json

# Config migration dry run
python -m monitor.config_migrate --old config.example.yaml --example config.example.yaml --dry-run
```

Release-oriented smoke commands are documented in `docs/release-checklist.md`. Compatibility boundaries are documented in `docs/compatibility-matrix.md`.

## Configuration and local files

- Real local configuration is `config.yaml`; it is ignored by Git. Example configs are `config.example.yaml` and `config.minimal.example.yaml`.
- Do not commit real tokens, webhook URLs, SMTP passwords, `hub.nodes.yaml`, `gpu-monitor.env*`, generated service files, Prometheus scrape configs, or `logs/`.
- Dashboard auth is enabled by default and requires `dashboard.auth.token`; environment overrides include `GPU_MONITOR_NOTIFY_ENABLED`, `GPU_MONITOR_LOW_USAGE_NOTIFY_ENABLED`, `GPU_MONITOR_DASHBOARD_AUTH_TOKEN`, `GPU_MONITOR_DASHBOARD_HOST`, and `GPU_MONITOR_DASHBOARD_PORT`.
- Dashboard should normally bind `127.0.0.1`; do not expose `0.0.0.0` without auth and an appropriate network boundary.

## Architecture map

- `monitor/service.py` provides entrypoint helpers. It loads config, configures logging, creates `MonitorRuntimeService`, and wires Dashboard/CLI modes to the same runtime.
- `monitor/runtime_service.py` is the central single-writer runtime. It owns the worker thread, command queue, latest sample, in-memory and persisted history/events, Prometheus registry, alert ack/silence state, notification dispatch, and config reload handling.
- `monitor/collector.py` gathers GPU and system data. It prefers configured telemetry sources (`nvml`, `dcgm`, `nvidia_smi`) and degrades locally when optional sources, process listing, or system memory fail. It returns normalized sample dictionaries consumed by the runtime.
- `monitor/state_machine.py` contains alert-state logic and alert/recovery message construction. Main states include `WARMUP`, `WAITING_ACTIVE`, `ARMING`, `ACTIVE`, `LOW_USAGE_ALERT`, `NO_PROCESS_ALERT`, `HIGH_TEMPERATURE_ALERT`, and `GPU_ERROR_ALERT`.
- `monitor/config.py` defines the dataclass configuration schema, YAML loading, environment overrides, validation, warnings, and redacted summaries. Add new config keys here first, then update examples/tests/docs as needed.
- `monitor/dashboard.py` builds the Flask Dashboard and API. It contains the inline HTML/JavaScript UI plus routes for status, health, history, metrics, notifications, alert silence/ack, config preview/apply, and profile preview/apply.
- `monitor/config_edit.py`, `monitor/profile_templates.py`, `monitor/config_migrate.py`, and `monitor/init_config.py` implement safe config editing, scenario profiles, schema migration, and installation/systemd initialization workflows.
- `monitor/notification_service.py` builds the failover notification chain. Concrete channels live in `monitor/notifiers/` and share common exception/HTTP behavior.
- `monitor/notification_policy.py` applies message templates and escalation policy on top of state-machine alerts.
- `monitor/hub.py` is a separate lightweight Flask app that polls multiple monitor nodes’ `/api/health` and `/api/status`; it also exposes a restricted command gateway (`list`, `status`, `summary`, `ack`, `silence`) and ingress/event-mirror endpoints. It must not become an arbitrary proxy, shell runner, systemd controller, or bulk config editor.
- `monitor/logging_utils.py` centralizes structured logging setup; runtime event/history JSONL persistence is handled inside `MonitorRuntimeService`.
- `monitor/telemetry_schema.py` normalizes optional advanced telemetry into stable metric fields.

## Code conventions

- Keep Python modules typed; new modules should use `from __future__ import annotations` like the existing code.
- Prefer dataclass-based config objects and add new config keys in `monitor/config.py` first, then update example configs, tests, and docs.
- Keep hardware, network, and systemd interactions mockable; unit tests must not require real NVIDIA hardware, external network access, or systemd.
- Dashboard write routes must go through runtime methods and `write=True` auth checks; avoid duplicating runtime state in Flask handlers.
- Preserve the single-writer runtime model in `MonitorRuntimeService`; do not introduce separate sampling loops for Dashboard-only behavior.
- For user-facing API errors, return structured JSON with `ok: false` and a clear `error` string.
- Follow the existing Conventional Commit style, e.g. `fix(dashboard): ...` or `feat(config): ...`.

## Testing patterns

Tests are in `tests/` and generally mirror runtime modules. Most hardware/system interactions are tested with fakes or monkeypatches; avoid requiring actual NVIDIA hardware, network access, or systemd in unit tests.

Notable test coverage areas:

- Collector parsing and degraded collection: `tests/test_collector.py`
- State transitions and alert messages: `tests/test_state_machine.py`
- Runtime loop, history, metrics, ack/silence, reload behavior: `tests/test_runtime_service.py`
- Dashboard/API behavior: `tests/test_dashboard.py`, `tests/test_api_schema.py`
- Config loading/editing/migration/init flows: `tests/test_config.py`, `tests/test_config_edit.py`, `tests/test_config_migrate.py`, `tests/test_init_config.py`
- Notification routing/policy/messages: `tests/test_notification_service.py`, `tests/test_notification_policy.py`, `tests/test_messages.py`
- Documentation and deploy examples: `tests/test_readme_links.py`, `tests/test_release_docs.py`, `tests/test_deploy_examples.py`

`tests/conftest.py` overrides `tmp_path` to create temporary directories under `.codex_tmp/pytest-tmp-path`; this keeps pytest temp output project-local and removable.

## Operational boundaries

- This project does not install NVIDIA drivers, DCGM, Conda, or system packages automatically.
- `install.sh` only prints safe install guidance unless explicitly run with `--run-init`.
- Keep `config.yaml` and `logs/` during upgrades or uninstall flows unless the user explicitly asks otherwise.
- For expensive or target-host validation, prefer `python -m monitor.doctor` first and explain systemd/GPU/DCGM implications before running commands that affect services.
