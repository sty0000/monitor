# 快速开始

Monitor 默认用于单台训练或推理节点。Hub、Prometheus、企业微信 Bridge 和 systemd 均为可选能力。

## 本地启动

```bash
conda create -n monitor python=3.10 -y
conda activate monitor
pip install -r requirements.txt
cp config.minimal.example.yaml config.yaml
```

编辑 `config.yaml`，至少替换 `dashboard.auth.token`，然后启动：

```bash
python -m monitor.dashboard --config config.yaml
```

默认访问地址：

```text
http://127.0.0.1:8090
```

远程 Linux 主机推荐使用 VS Code Remote 或 SSH tunnel，不应直接以无鉴权方式暴露公网端口。

## 基本检查

```bash
python -m monitor.doctor --config config.yaml --skip-network-checks --skip-systemd-checks
python -m monitor.agent --config config.yaml --once
```

## 下一步

- 配置：[`configuration.md`](configuration.md)
- Dashboard：[`dashboard.md`](dashboard.md)
- 通知：[`notifications.md`](notifications.md)
- CLI：[`cli.md`](cli.md)
- 排错：[`troubleshooting.md`](troubleshooting.md)
