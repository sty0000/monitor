# M5-T4 MetricsSink Wiring Record

- Runtime notify/consecutive-failure metric updates now delegate through `MetricsSink` instead of writing those gauges directly at each path.
- Existing metric names and labels remain unchanged.
- Runtime/MetricsSink focused tests: 28 passed.
- Full Metrics lifecycle extraction remains pending.
