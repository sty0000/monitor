# M5-T4 Event Query Wiring Record

- `RuntimeQueryService.events()` now reads recent events through the Runtime-owned `EventStore` seam.
- Existing event list response shape remains `{ok: true, events: [...]}`.
- Control/Runtime tests: 31 passed.
- History query replacement and complete persistence lifecycle extraction remain pending.
