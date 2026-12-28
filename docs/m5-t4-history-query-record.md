# M5-T4 History Query Wiring Record

- `RuntimeQueryService.history()` now reads through the Runtime-owned `HistoryStore` seam.
- Existing query limit/metric/bucket/aggregation fields remain supported by the Store adapter.
- `RuntimeQueryService.events()` reads EventStore as recorded previously.
- Control/Runtime/History tests: 32 passed.
