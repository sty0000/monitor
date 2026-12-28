# 配置与通知

## 配置文件

真实配置为本地 `config.yaml`，不应提交到 Git。可从以下示例开始：

```text
config.minimal.example.yaml
config.example.yaml
```

关键字段：

- `dashboard.host`：默认 `127.0.0.1`。
- `dashboard.auth.token`：Dashboard 写操作 Bearer Token。
- `threshold.*`：低利用率、无进程和温度阈值。
- `notify.control.enabled`：通知总开关。
- `notify.strategy.order`：通知渠道 failover 顺序。

修改前可执行：

```bash
python -m monitor.config_migrate --old config.yaml --example config.example.yaml --dry-run
```

详细字段和环境变量优先级见 [`../technical/configuration-schema.md`](../technical/configuration-schema.md)。

## 通知

支持企业微信、飞书、钉钉、Telegram、Webhook 和 SMTP。默认采用 failover 策略。渠道失败会进入 health/event，不应使采集循环退出。

统一 CLI 初始命令：

```bash
python -m monitor.commands_cli --config config.yaml notify enable
python -m monitor.commands_cli --config config.yaml notify disable
python -m monitor.commands_cli --config config.yaml notify test --channel wecom
```

不要在命令行历史、截图、日志或文档中写入 webhook URL、Token 或密码。
