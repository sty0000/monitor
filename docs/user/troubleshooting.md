# 故障排查

## 诊断报告

`python -m monitor.doctor --json` 在配置、service、环境文件或历史记录无法读取时仍会输出其他可完成的检查。配置缺失会给出警告，配置不可读或格式错误会报告错误。历史文件刚好轮转时可在下次采样后重试。

`service_execstart` 检查模块名，解释器和配置项只报告路径检查结果。诊断报告省略启动参数和 HTTP 错误正文。分享报告前仍需核对主机信息、用户名和目录路径。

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
