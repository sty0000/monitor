# Monitor 技术架构

## 目标

Monitor 是轻量 GPU/训练节点状态监控工具。默认形态是单节点采集与 Dashboard；Hub、Bridge、Prometheus 和 systemd 是可选生产集成。

系统不提供任意远程 shell、systemd 控制、任意 URL 代理或批量配置写入。

## 运行时数据流

```text
GPUCollector / optional telemetry adapters
    → MonitorRuntimeService single writer
    → state_machine evaluation
    → snapshot / history / events / metrics
    → NotificationService / Hub mirror
```

`MonitorRuntimeService` 是当前兼容 Runtime 外壳。运行时命令经队列进入唯一 writer；Dashboard 与 CLI 不应直接写运行时字段。

## 外部入口

```text
Dashboard HTTP → RuntimeControlService / RuntimeQueryService
Unified CLI    → RuntimeControlService / RuntimeQueryService
Hub HTTP      → HubControlService → restricted node commands
WeCom Bridge  → HubCommandGateway → Hub ingress
```

写命令携带 `request_id`、`source` 和 `actor`。Runtime 审计事件保存这三项、命令摘要和结果 code，并递归脱敏敏感字段。

## 当前模块

| 模块 | 职责 |
| --- | --- |
| `collector.py` | NVIDIA/DCGM/NVML/进程/内存采集与降级 |
| `state_machine.py` | 告警、恢复、冷却和状态决策 |
| `runtime_service.py` | 生命周期、单 writer、历史、事件、指标和通知编排 |
| `commands.py` | Command/CommandResult 与稳定错误码 |
| `control_service.py` | Runtime/Hub 控制和查询 facade |
| `dashboard.py` | Flask HTTP adapter 和页面 |
| `hub_*.py` | 节点注册、客户端、聚合、受限控制、事件和页面 |
| `notification_*.py` | 通知策略、渠道和 failover |
| `config*.py` | 配置读取、校验、编辑和迁移 |
| `init_config.py` / `doctor.py` | 初始化、部署检查和诊断 |

## 不变量

- 一次运行时只能有一个状态 writer。
- 查询接口只能读取快照或持久化数据。
- 无 request ID、source 或 actor 的统一控制命令被拒绝。
- 通知、历史、事件和指标失败可局部降级，不能让采集循环直接退出。
- Token、Authorization、密码、secret 和 webhook 字段不能进入事件或公开响应。
- Hub 节点仅来自配置，且只允许 HTTP/HTTPS URL。

## 迁移状态

M2 正在收口 Command/Query。M3-M9 的细粒度任务和阻塞状态见 [`../implementation-plan.md`](../implementation-plan.md)。
