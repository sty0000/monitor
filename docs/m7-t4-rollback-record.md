# M7-T4 RollbackManager Record

- Added `monitor/rollback_manager.py` with explicit dry-run and file restore behavior.
- Missing backup is rejected; dry-run preserves target; explicit restore copies the backup.
- Update/Rollback tests: 3 passed.
- Real release switching, service restart and systemd rollback remain pending/blocked.
