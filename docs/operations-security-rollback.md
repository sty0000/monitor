# 安全与回滚运维手册

## Secret

禁止记录或发布：

```text
Dashboard token
Hub token
Node token
Webhook URL
SMTP password
Authorization header
Bridge encryption key
```

事件和命令审计应仅保留 request ID、source、actor、命令摘要和结果 code。

## 回滚

当前本地可验证的回滚工具：

```text
RollbackManager.restore_file
```

规则：

- 默认 `dry_run=True`；
- backup 不存在时拒绝；
- 明确 apply 后才复制 backup；
- 不删除配置、history、events 或 logs。

完整 systemd/service/env release rollback 仍是 M7 目标环境任务。

## 发布前检查

```bash
python -m pytest tests -q
cd integrations/wecom_bridge && python -m pytest tests -q
python -m py_compile monitor/*.py tests/*.py
python -m monitor.config_migrate --old config.example.yaml --example config.example.yaml --dry-run
```

更多发布步骤见 [`release-checklist.md`](release-checklist.md)。
