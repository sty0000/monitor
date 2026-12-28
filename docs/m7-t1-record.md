# M7-T1 InstallPlan Record

- Added `monitor/install_plan.py` with read-only `PreflightChecker`, serializable `InstallPlan`, and `InstallPlanner`.
- Plans explicitly preserve existing config unless a later apply operation is authorized.
- CLI `install check/plan` is now wired to `PreflightChecker` and `InstallPlanner`; output includes stable `PREFLIGHT` code.
- CLI/install tests: 10 passed.- Integration with init_config, doctor and real systemd remains pending.
