# 运维部署拓扑

## 默认单节点

```text
Browser / SSH tunnel
    → Dashboard (127.0.0.1)
    → MonitorRuntimeService
    → GPUCollector / notifications
```

默认保持 Dashboard 绑定 loopback，并通过 SSH tunnel 或受保护反向代理访问。

## 可选多节点

```text
Agent A ─┐
Agent B ─┼→ Hub / Controller → Dashboard / CLI / Bridge
Agent C ─┘
```

Hub 节点仅来自 nodes YAML，Hub token 与节点 token 分离。Hub 不执行 shell、systemd、任意 URL 或批量配置。

## 数据保留

保留：

```text
config.yaml
logs/history.jsonl
logs/events.jsonl
```

更新、卸载和 rollback 不应默认删除这些文件。

## 验证

```bash
python -m monitor.doctor --config config.yaml --skip-network-checks --skip-systemd-checks
python -m monitor.commands_cli --config config.yaml health
```

真实 systemd、DCGM、多节点和外部通知验证必须记录为目标环境证据，不能用 Windows 或不完整 WSL 替代。
