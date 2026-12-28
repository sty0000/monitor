# 安装指南

## 前置条件

- Python 3.10+
- NVIDIA 节点需要 `nvidia-smi`
- 可选：DCGM、Prometheus、systemd

项目不会自动安装 NVIDIA driver、CUDA、DCGM 或系统包。

## 预检

```bash
python -m monitor.commands_cli --config config.yaml --json install check
python -m monitor.init_config --check-python-env
```

## 计划

```bash
python -m monitor.commands_cli --config config.yaml --json install plan
```

计划会列出配置路径、目标目录、动作和已有配置警告。已有配置默认保留。

## 初始化

当前兼容安装入口：

```bash
python -m monitor.init_config
python -m monitor.init_config --dry-run
```

systemd 安装是可选生产能力，必须先在 staging 或目标 Linux 主机执行 doctor 和 dry-run。详细安全边界见 [`../operations-deployment.md`](../operations-deployment.md)。
