# 故障排查

## 配置错误

```bash
python -m monitor.commands_cli --config config.yaml config validate
python -m monitor.config_migrate --old config.yaml --example config.example.yaml --dry-run
```

## 无 GPU 数据

```bash
nvidia-smi
python -m monitor.agent --config config.yaml --once
```

如果 DCGM/NVML 不可用，基础采集应回退到 `nvidia-smi`。

## Hub 认证失败

确认：

```text
hub.auth_token 已配置
Authorization: Bearer <token>
```

Hub 不接受空 token，也不接受任意节点 URL。

## 训练状态未知

检查 `training.mode`、heartbeat/checkpoint/completion 路径和对应访问权限。未知训练框架或文件不可读时，训练状态应为 `UNKNOWN`，不应被误判为 GPU 硬件错误。

## 收集诊断

```bash
python -m monitor.doctor --config config.yaml --skip-network-checks --skip-systemd-checks
```

不要将 token、webhook 或完整配置粘贴到日志或 issue。
