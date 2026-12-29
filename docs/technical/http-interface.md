# HTTP Interface Contract

> M1 external contract freeze; current implementation, not the future M2 Command/Query API.

## General rules

- JSON endpoints return `Content-Type: application/json`.
- Errors use `{"ok": false, "error": "..."}` and do not include tokens, credentials, or raw upstream bodies.
- Dashboard write routes require `Authorization: Bearer <token>` when dashboard auth is enabled. Read routes remain compatible with `dashboard.auth.require_auth_for_read: false` by default.
- A rejected Dashboard request returns HTTP `401` and `WWW-Authenticate: Bearer`.
- Hub API routes always require a configured Hub Bearer Token. Missing Hub token is fail-closed; the Hub CLI refuses to start without one.
- Node tokens are outbound credentials only and must never appear in pages, JSON summaries, logs, or errors.
- Existing routes remain stable through M1. A unified `/api/command` endpoint is reserved for M2/M3 and is not introduced here.

## Dashboard read endpoints

| Method | Path | Auth | Success |
| --- | --- | --- | --- |
| GET | `/api/status` | Read policy | Runtime status JSON |
| GET | `/api/health` | Read policy | Health JSON with `ok`, `ready`, version and degraded domains |
| GET | `/api/history` | Read policy | History points and optional aggregation |
| GET | `/metrics` | Read policy | Prometheus text exposition |

`/api/history` supports the existing `limit`, `since`/`from`, `gpu`, `state`, `bucket`, `metric`, and `agg` query parameters. Invalid numeric or aggregation values return HTTP `400` with the standard error envelope.

`/api/health` clears `event_persist_error` on the next successful event write. A separate `history_persist_error` keeps the history domain degraded. `event_persist_failures` and `last_event_persist_failure_at` retain the failure count and last UTC timestamp for this process.

## Dashboard write/config endpoints

All require write authorization:

- `POST /api/notify` body `{"enabled": bool}`
- `POST /api/low-usage-notify` body `{"enabled": bool}`
- `POST /api/gpu-error-mute` body `{"gpu_id": int, "muted": bool}`
- `POST /api/test-notify` optional body `{"channel": string}`
- `POST /api/acknowledge-alert`
- `POST /api/alert-silence`
- `POST /api/reload-config`
- `GET /api/config/editable`
- `POST /api/config/preview`
- `POST /api/config/apply`
- `POST /api/config/profile-preview`
- `POST /api/config/profile-apply`

Queued runtime commands that expire before starting return HTTP `504` with `code: TIMEOUT` and are cancelled. Once execution has begun, a wait timeout returns `code: OUTCOME_UNKNOWN`. Check status before retrying. The Hub also reports an unknown outcome when its connection times out during ack or silence. A queued ack or silence is rejected if its alert changes before execution.

Configuration writes use the existing allowlist, preview-before-apply, backup, reload and rollback behavior. Tokens, webhook URLs, service paths, arbitrary paths and arbitrary commands are not editable through these routes.

## Hub endpoints

The Hub is a restricted aggregation adapter, not an arbitrary proxy or remote execution service.

- `GET /api/summary`
- `GET /api/hub/summary` (compatibility alias)
- `GET /api/hub/nodes/<name>/summary`
- `GET /api/hub/events`
- `POST /api/hub/events`
- `POST /api/hub/nodes/<name>/ack`
- `POST /api/hub/nodes/<name>/silence`
- `POST /api/hub/command` (whitelisted actions only)
- `POST /api/hub/ingress/webhook`
- `POST /api/hub/ingress/wecom`
- `POST /api/hub/ingress/websocket`

All Hub API routes require the Hub Bearer Token. Node targets must be declared in the nodes YAML by name or explicit alias. Shell, systemd, arbitrary HTTP proxying, arbitrary URL probing and bulk configuration changes are not supported.

## Bridge contract

The optional WeCom Bridge verifies the platform source, extracts a sender identity and applies its security policy before forwarding any text to the Hub. An empty `allowed_users` list denies every sender. `allow_all_users: true` is the explicit all-users opt-in. An unauthorized request must not call the Hub client.

## Compatibility policy

New fields may be added to successful responses, but existing route names, authentication behavior, error status classes and required fields must remain stable during M1. Breaking changes require a migration note in `docs/compatibility-matrix.md` and a release-checklist entry.
