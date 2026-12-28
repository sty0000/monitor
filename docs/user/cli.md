# CLI 使用手册

统一 CLI：

```bash
python -m monitor.commands_cli --config config.yaml --json <group> <command>
```

以下本地命令创建临时运行时。`status`、`health`、`events` 查询该进程，`notify disable` 和 `alert silence` 也只对该进程生效。常驻实例的状态和告警操作请使用 Dashboard 或 Hub。多机看板见[本机整合指南](controller.md)。

```bash
python -m monitor.commands_cli --config config.yaml status
python -m monitor.commands_cli --config config.yaml health
python -m monitor.commands_cli --config config.yaml events
python -m monitor.commands_cli --config config.yaml notify disable
python -m monitor.commands_cli --config config.yaml alert silence --mode 1h
python -m monitor.commands_cli --config config.yaml config validate
```

节点：

```bash
python -m monitor.commands_cli --config config.yaml node list --nodes hub.nodes.yaml
```

退出码、JSON 字段和兼容入口见 [`../technical/cli-interface.md`](../technical/cli-interface.md)。
