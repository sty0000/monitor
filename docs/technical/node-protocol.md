# Agent/Controller Node Protocol

## Version

Current protocol version is `1`, exposed as `protocol_version` in internal NodeStatus serialization. Existing HTTP routes remain compatible during M3.

## Node status model

```text
NodeStatus:
  protocol_version
  node
  reachable
  health
  status
  error: {code, message} | null
```

Node tokens are outbound credentials only and are removed from serialized status. Error messages must not contain Authorization headers, URL credentials or complete upstream bodies.

## Error categories

- `TIMEOUT`
- `UNREACHABLE`
- `AUTH_FAILED`
- `INVALID_RESPONSE`
- `PROTOCOL_MISMATCH`
- `NODE_ERROR`

## Compatibility

The current Hub continues to expose `/api/summary` and `/api/hub/summary`. M3 protocol work adds the versioned model and fixtures before introducing a new formal `/api/command` contract.

### Controller compatibility in 0.3.0rc1

The Agent health and status endpoints publish `protocol_version: 1`. Status includes `ok`, `active_alert` and `sample`. A legacy unversioned status without `ok` is accepted only with an object sample and no error. The Controller uses `sample.timestamp` in UTC with timezone, GPU indices, and optional training, task and host information. It never forwards raw status snapshots. A failed health or status request prevents accepting an API sample.
