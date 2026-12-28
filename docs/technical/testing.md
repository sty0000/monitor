# Monitor Testing Strategy

## Levels

1. Unit tests: configuration, collection parsing, alert evaluation, command models and redaction.
2. Contract tests: Dashboard APIs, Hub APIs, Bridge callbacks, CLI outputs and config migration.
3. Failure-injection tests: persistence, notification, node and migration failure paths.
4. Target-environment smoke tests: Linux, NVIDIA, DCGM, systemd, multi-Agent, WeCom sandbox and rollback.

## Local commands

```bash
python -m pytest tests -q
cd integrations/wecom_bridge && python -m pytest tests -q
python -m py_compile monitor/*.py tests/*.py
python -m monitor.doctor --config config.example.yaml --env deploy/gpu-monitor.env.example --skip-network-checks --skip-systemd-checks --json
python -m monitor.config_migrate --old config.example.yaml --example config.example.yaml --dry-run
```

## Evidence

Local test success is not evidence for real Linux/NVIDIA/DCGM/systemd or WeCom sandbox behavior. Such tasks remain blocked in [`../implementation-plan.md`](../implementation-plan.md) until the required environment and command evidence are recorded.
