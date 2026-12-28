# M5-T3 SnapshotStore Record

- Added `monitor/snapshot_store.py` with immutable `Snapshot` wrapper and deepcopy-backed `SnapshotStore`.
- Snapshot callers can mutate their returned value without mutating Runtime-owned source data.
- `tests/test_runtime_snapshot.py`: 2 passed.
- `RuntimeQueryService.status()` now reads through `SnapshotStore`, preserving the compatibility Runtime API while preventing callers from mutating Runtime-owned snapshot data.
- Focused control/snapshot/dashboard tests: 30 passed.