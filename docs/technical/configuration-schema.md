# Configuration Schema Contract

> M1 external contract freeze; compatible with the current YAML/dataclass loader.

## Configuration sources and precedence

1. YAML configuration file supplied to the entrypoint.
2. Supported environment overrides, including dashboard host/port/token and notification enable flags.
3. Runtime commands or config editor may change only explicitly allowlisted fields and must use preview/validation before apply.

The repository examples are templates only. Real `config.yaml`, tokens, webhook URLs, SMTP passwords and generated service files must remain local.

## Stable sections

- `scenario_profile`, `scenario_messages`, `profile_templates`
- `monitor`: instance name, interval, command timeout and GPU IDs
- `platform`: profile and telemetry order
- `threshold`: usage, idle, process, temperature and warmup thresholds
- `alert`: cooldown, minimum interval, runtime/GPU error and recovery policy
- `dashboard`: host, port and Bearer authentication
- `logging`, `metrics`, `history`
- `hub_mirror`
- `notify`: control, channels, strategy, templates and escalation

## Security defaults

- Dashboard defaults to `127.0.0.1` and authentication is enabled in examples.
- Dashboard writes require a Bearer token. Reads follow `require_auth_for_read`; the current compatibility default is `false`.
- Hub inbound API authentication is always required; an empty Hub token is not anonymous access.
- WeCom Bridge `security.allowed_users: []` denies all users. `allow_all_users: true` is explicit opt-in.
- Redacted summaries and migration previews must not expose complete secrets.

## Validation contract

- Dashboard and SMTP ports are integers in `1..65535`.
- Intervals and timeouts are finite positive values.
- List fields reject scalar values rather than silently iterating strings.
- Unknown fields may be preserved by migration with a warning; dangerous fields are never made editable automatically.
- Configuration load, preview and apply use the same validation rules.
- Apply creates a backup and restores the original file if reload fails.

## Environment overrides

Current supported overrides include:

- `GPU_MONITOR_DASHBOARD_HOST`
- `GPU_MONITOR_DASHBOARD_PORT`
- `GPU_MONITOR_DASHBOARD_AUTH_TOKEN`
- `GPU_MONITOR_NOTIFY_ENABLED`
- `GPU_MONITOR_LOW_USAGE_NOTIFY_ENABLED`

Environment values override the corresponding YAML values and are not printed in full in diagnostics.

## Migration contract

`monitor.config_migrate` currently uses the example schema to plan additions and preserve compatible values. During M1 it remains the compatibility implementation:

```bash
python -m monitor.config_migrate --old config.yaml --example config.example.yaml --dry-run
```

Migration must be previewable, backed up before apply, safe to repeat, and non-destructive on failure. Explicit schema-version migration may be introduced after M1 without changing these guarantees.
