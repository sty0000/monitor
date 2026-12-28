# M6-T4 Legacy Entrypoint Record

- `monitor.agent.main()` and `monitor.dashboard.main()` retain existing behavior and now emit `DeprecationWarning` directing new scripts to `monitor.commands_cli`.
- Existing CLI argument shapes remain unchanged.
- Legacy service delegation and unified CLI tests: 12 passed.
- Hub/doctor/init_config/config_migrate remain compatibility entrypoints; their deprecation policy remains pending M6-T4 completion.
