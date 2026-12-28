# M5-T4 Runtime Store Wiring Record

- `MonitorRuntimeService` now instantiates `HistoryStore`, `EventStore` and `MetricsSink` while retaining existing JSONL/deque/Prometheus compatibility paths.
- This is a wiring seam, not a complete behavior replacement; existing Runtime methods remain authoritative until migration tests cover each path.
- Runtime/history/event/metrics focused tests: 30 passed.
