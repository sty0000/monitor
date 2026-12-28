# 回滚手册

## 原则

回滚必须恢复到明确的备份或旧版本，不删除用户配置、历史、事件或日志。

## 配置回滚

配置更新前应创建备份，并先执行 preview/dry-run：

```bash
python -m monitor.config_migrate --old config.yaml --example config.example.yaml --dry-run
```

当前代码层可使用 `RollbackManager.restore_file` 的 dry-run 和显式 restore seam；正式服务级回滚仍需要 M7 的版本目录和 systemd adapter。

## 更新失败

更新失败的判断条件包括：

- 配置迁移失败；
- 服务无法启动；
- `/api/health` 未 ready；
- `/metrics` 不可用；
- 关键采样连续失败。

恢复顺序：

```text
停止新版本
  → 恢复 config/env/service
  → 恢复 current 版本指针
  → 启动旧版本
  → 验证 health/metrics
  → 保留失败版本日志
```

## 数据保留

回滚不得删除：

```text
config.yaml
logs/history.jsonl
logs/events.jsonl
```

真实 systemd 和版本目录回滚尚未在目标 Linux staging 验证，当前保持 Blocked。
