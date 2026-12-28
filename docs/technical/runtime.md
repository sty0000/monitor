# Monitor Runtime Interface

## Purpose

`MonitorRuntimeService` is the current compatibility runtime. It owns sampling lifecycle, the command queue, state evaluation, notifications, history, events and metrics.

## Public behavior

- `start()` starts the single worker.
- `stop()` stops the worker.
- `get_status()` returns the current status snapshot.
- `get_health()` returns readiness and degraded-domain state.
- `get_history(...)` returns filtered or aggregated history.
- Runtime control methods are reached through `RuntimeControlService` during the M2 migration.

## Command safety

A `Command` requires:

```text
name
request_id
source
actor
payload
```

Missing request ID is invalid. Missing source or actor is unauthorized. Runtime control records a redacted command event for accepted, rejected and failed commands.

## Error and degradation behavior

Collector, event persistence, history persistence, metrics and notifier errors are reflected in health/events where possible. A single optional failure must not terminate the monitor loop.

## Compatibility

The active sampling loop and command queue live in `MonitorRuntimeService`. Its bounded history and newest-first events also serve `RuntimeQueryService`. `MetricsSink` updates runtime metrics and `SnapshotStore` supplies query snapshots. Standalone engine, writer, queue, event/history store and notification-router experiments remain for contract tests. They do not own a second production loop or cache.

The optional `controller` package reads node APIs through `HttpNodeClient`. It shares `monitor.task_probe` with Agent collection and the SSH fallback. See [the Controller guide](../user/controller.md).
