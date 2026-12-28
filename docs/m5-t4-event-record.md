# M5-T4 EventStore Record

- Added `monitor/event_store.py` as an append/recent compatibility seam over existing runtime event persistence.
- `tests/test_event_store.py`: 1 passed.
- Existing runtime event redaction and persistence behavior remains the authoritative path; direct RuntimeService wiring remains pending.
