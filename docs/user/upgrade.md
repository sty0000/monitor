# 安装、升级与回滚

## 当前能力

当前提供安全的初始化、诊断和配置迁移基础：

```bash
python -m monitor.init_config --check-python-env
python -m monitor.init_config --dry-run
python -m monitor.doctor --config config.yaml --skip-network-checks --skip-systemd-checks
python -m monitor.config_migrate --old config.yaml --example config.example.yaml --dry-run
```

统一 CLI 的 `install check/plan` 用于校验与预览。`install apply --apply` 只备份配置，返回 `CONFIG_BACKUP_READY`。`update check/plan` 只预览，`update rollback` 缺少服务级目标时返回 `ROLLBACK_NOT_IMPLEMENTED`。本地文件切换、检查失败后恢复原版本均由测试覆盖，Linux 服务升级尚待目标环境验收。跨版本接入见[本机看板](controller.md)。

## 数据保留

不要默认删除：

```text
config.yaml
logs/
history
events
```

配置修改和迁移前应先 preview/dry-run，并保留生成的备份。systemd 安装、更新和真实 rollback 必须在 Linux staging 或目标机上验证；Windows 本地测试和 WSL 用户态验证不能代替真实 systemd 生命周期证据。
