# M5-T4 HistoryStore Record

- Added `monitor/history_store.py` as a compatibility query/aggregation seam.
- It preserves point append, limit selection and existing `aggregate_history_points` behavior.
- `tests/test_history_store.py`: 1 passed.
- RuntimeService history migration and EventStore/MetricsSink extraction remain pending.
