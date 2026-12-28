# M6-T4 Compatibility Entrypoint Record

- `monitor.agent`, `monitor.dashboard`, `monitor.hub` and `monitor.doctor` now emit DeprecationWarning directing new scripts to `monitor.commands_cli`.
- Existing argument and delegation behavior remains compatible.
- Legacy service/doctor/hub tests: 37 passed.
- `init_config` and `config_migrate` deprecation policy remains pending because their release/installation workflows must be coordinated with M7.
