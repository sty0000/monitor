# Dashboard、CLI 与排错

## Dashboard

Dashboard 提供状态、健康、GPU 快照、进程、历史趋势、事件和受限控制。

写 API 需要 Bearer Token：

```http
Authorization: Bearer <token>
```

Dashboard 控制包含通知开关、GPU 错误静音、测试通知、ack、silence 和配置 reload。API 契约见 [`../technical/http-interface.md`](../technical/http-interface.md)。

确认或静默请求在排队期间遇到告警切换或同名告警复发时会被拒绝。命令返回 `TIMEOUT` 表示排队超时且已取消。返回 `OUTCOME_UNKNOWN` 表示执行结果未知，先刷新状态再决定是否重试。

启用通知升级后，主通道和升级通道分别判断冷却时间。主通道发送失败或仍在冷却时，到期的升级通道仍可发送。全局最小间隔、通知开关、确认和静默规则对两者都有效。

## CLI

初始统一 CLI：

```bash
python -m monitor.commands_cli --config config.yaml status
python -m monitor.commands_cli --config config.yaml health
python -m monitor.commands_cli --config config.yaml events
python -m monitor.commands_cli --config config.yaml --json alert silence --mode 1h
```

节点命令需要一个受保护的 Hub nodes YAML：

```bash
python -m monitor.commands_cli --config config.yaml node list --nodes hub.nodes.yaml
```

## 常见问题

### Dashboard 无法访问

确认 Dashboard 正在运行，并检查：

```bash
python -m monitor.doctor --config config.yaml --skip-network-checks --skip-systemd-checks
```

默认只监听 `127.0.0.1`。远程访问请使用 SSH tunnel 或受保护的反向代理。

### 没有 GPU 数据

先执行：

```bash
nvidia-smi
python -m monitor.agent --config config.yaml --once
```

DCGM 或 NVML 缺失时，Monitor 应回退到 `nvidia-smi` 基础采集。

### 通知没有发送

检查 `notify.control.enabled`、启用的渠道配置和 health/event 输出。不要将 token 或 webhook 粘贴到 issue 中。

### 配置更新失败

使用 Dashboard preview 或 config migration dry-run。配置 apply 会备份并在 reload 失败时恢复原文件。
