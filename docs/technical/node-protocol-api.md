# Node Protocol API Schema

> M3-T3 draft contract. Existing summary aliases remain compatible.

## Common response rules

- JSON responses use UTF-8 and stable `ok` boolean where applicable.
- Errors do not include credentials or complete upstream bodies.
- `protocol_version: 1` is the current internal protocol model.
- Node-level failures are represented in aggregate results rather than failing the entire Controller response.

## Health

```text
GET /api/health
```

Expected fields include `ok`, `ready`, `version`, `monitor_state`, `consecutive_failures`, `last_error`, `last_sample_timestamp`, `degraded_domains`, `collector_errors`, `notifier_health` and `config_warnings`.

## Status

```text
GET /api/status
```

Expected fields include `timestamp`, `version`, `monitor_state`, `sample`, `events`, `config_summary`, acknowledgement and silence summaries. `sample` may contain GPU and platform data; secrets must be redacted.

## History and events

```text
GET /api/history
GET /api/hub/events
POST /api/hub/events
```

History supports existing filter and aggregation parameters. Hub events are append-only observations, deduplicated by `event_id`, and must not trigger commands.

## Command

The formal versioned `/api/command` endpoint remains a future M2/M3 task. Current compatibility routes are the Dashboard write endpoints and Hub restricted command/ingress routes. They require authentication and accept only allowlisted actions.

## Error categories

```text
UNAUTHORIZED
INVALID_RESPONSE
PROTOCOL_MISMATCH
TIMEOUT
UNREACHABLE
NODE_ERROR
COMMAND_REJECTED
```

## Security

Node registry is the only source of node URLs. Only HTTP/HTTPS URLs without embedded credentials are accepted. Node tokens are outbound-only and never serialized into status, errors, events or pages.
