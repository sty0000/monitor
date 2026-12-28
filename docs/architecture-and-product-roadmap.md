# Monitor 项目产品化架构与演进方案

> 记录时间：2026-09-09T00:15:49+08:00  
> 文档状态：方案草案（基于当前工作树与现有代码能力整理）  
> 适用范围：监控 Agent、监控控制机、Dashboard、CLI、企业微信 Bridge、安装更新与文档体系

## 1. 项目愿景

本项目的目标是构建一个轻量的多服务器训练状态监控系统：

- 在一台可以访问各服务器的监控机器上集中查看服务器状态；
- 重点监控 GPU、CPU、内存、进程和训练任务状态；
- 根据告警策略通过企业微信等渠道通知用户；
- 可以在监控机器上实时调整通知和告警配置；
- 可以通过企业微信执行预设的安全命令，改变通知或告警状态；
- 支持一键安装、一键更新、配置迁移、健康检查和失败回滚；
- 将单项能力原子化，再由稳定的 CLI、HTTP 和企业微信入口组合使用；
- 提供完整的用户手册、技术手册和运维手册。

项目不应演变为任意远程执行平台、批量配置修改平台或通用多用户权限系统。

## 2. 产品形态：Agent + Controller

建议将系统正式理解为两个运行角色，而不是单纯的“Dashboard + Hub”。

```text
                    ┌──────────────────────┐
                    │   Monitor Controller │
                    │   监控控制机          │
                    │                      │
                    │  Controller Runtime  │
                    │  Node Registry       │
                    │  Aggregator          │
                    │  Notification Router │
                    │  CLI / Dashboard     │
                    │  WeCom Bridge        │
                    └──────────┬───────────┘
                               │ HTTPS / Bearer Token
             ┌─────────────────┼─────────────────┐
             │                 │                 │
             ▼                 ▼                 ▼
       ┌──────────┐      ┌──────────┐      ┌──────────┐
       │ Server A │      │ Server B │      │ Server C │
       │ Monitor  │      │ Monitor  │      │ Monitor  │
       │ Agent    │      │ Agent    │      │ Agent    │
       └──────────┘      └──────────┘      └──────────┘
```

### 2.1 Agent

部署在被监控服务器上，负责：

- 采集 GPU、CPU、内存、磁盘、进程和训练状态；
- 本地计算基础告警状态；
- 提供健康检查、状态查询和受限控制接口；
- 保存本地历史和事件；
- 可选地提供本地通知 fallback。

### 2.2 Controller

部署在监控机器上，负责：

- 管理节点注册信息；
- 周期性拉取节点状态；
- 聚合多节点状态；
- 统一处理通知策略；
- 提供 Dashboard 和统一 CLI；
- 接收企业微信命令；
- 保存全局事件与审计记录；
- 执行安装、升级、迁移和回滚。

### 2.3 默认责任分配

推荐默认采用：

> 节点负责采集和本地状态计算，控制机负责聚合和集中通知。

节点可保留可选的本地通知 fallback，以便控制机暂时不可达时仍能发出关键告警。

```yaml
notification:
  mode: controller_only  # controller_only | local_only | both | fallback
```

## 3. 当前代码基础与主要差距

当前项目已经具备：

- GPU、显存、功耗、温度、进程采集；
- 部分 CPU、系统内存和高级 telemetry；
- 低利用率、无进程、高温、GPU 错误等告警状态机；
- 企业微信、飞书、钉钉、Telegram、Webhook、SMTP 通知适配器；
- Dashboard、Hub、事件和历史记录；
- 单写者 Runtime；
- 配置热重载、配置预览、配置迁移；
- Prometheus 指标；
- `doctor`、`init_config` 和 systemd 初始化流程；
- Hub 节点聚合、受限 `ack` / `silence` 控制；
- 独立企业微信 Bridge。

当前主要差距：

| 目标 | 当前情况 | 后续重点 |
| --- | --- | --- |
| 一台控制机监控多台服务器 | Hub 已具备基础 | 固化 Agent/Controller 协议 |
| 原子化功能 | 采集、状态机、通知等已存在 | 收紧接口，减少 Runtime 直接暴露 |
| CLI 包装模块 | 入口分散在多个模块 | 统一为 `monitor <group> <command>` |
| 统一控制语义 | Dashboard、Hub、Bridge 各有入口 | 建立 `Command`、`ControlService`、`QueryService` |
| 企业微信控制 | Bridge 和 Hub 已存在 | 统一鉴权、解析、审计和命令执行 |
| 一键安装 | `init_config` 已有基础 | 增加 preflight/plan/apply/verify/rollback |
| 一键更新 | 有迁移和发布检查 | 增加版本目录、升级计划和自动回滚 |
| 完整文档 | README 和若干专题文档 | 拆分用户、技术和运维手册 |

## 4. 模块设计原则

### 4.1 原子 Module

单项能力应由一个职责清晰的 Module 提供，例如：

- `TelemetryCollector`：采集统一遥测数据；
- `TrainingProbe`：判断训练任务状态；
- `AlertEvaluator`：根据样本计算告警结果；
- `HistoryStore`：保存和查询历史；
- `EventStore`：保存事件；
- `NotificationAdapter`：发送某一种通知；
- `NodeClient`：访问一个远程节点；
- `ConfigValidator`：校验配置；
- `Installer`：执行安装计划。

原子 Module 的实现可以继续内部组合多个 Adapter，但不应让调用者了解内部硬件命令、HTTP 细节或文件格式。

### 4.2 CLI 包装 Module

用户和脚本应通过稳定的 CLI Module 使用能力，而不是直接导入内部函数或修改 Runtime 字段。

```text
用户 / 脚本
    ↓
CLI Module / HTTP Module / WeCom Module
    ↓
Application Command Module
    ↓
Runtime / Domain Modules
    ↓
Adapters
```

### 4.3 单写者运行时

所有状态写入必须进入唯一 Runtime Writer：

```text
Dashboard ─┐
CLI        ├──> ControlService ──> Runtime Writer
WeCom      ┘
```

查询只读取不可变快照：

```text
Dashboard ─┐
CLI        ├──> QueryService ──> RuntimeSnapshot
WeCom      ┘
```

入口不得直接执行以下操作：

```python
runtime.notify_enabled = True
runtime.silenced_alerts_permanent.add(...)
runtime.state["status"] = "ACTIVE"
```

### 4.4 可测试 Seam

优先让外部依赖位于可替换的 Seam：

| Seam | 生产 Adapter | 测试 Adapter |
| --- | --- | --- |
| 外部命令 | `SubprocessRunner` | fixture runner |
| 文件读取 | `PathTextReader` | mapping reader |
| 时间 | `SystemClock` | fake clock |
| 通知发送 | channel notifier | recording notifier |
| 节点 HTTP | `HttpNodeClient` | scripted node client |
| 历史存储 | JSONL store | memory store |
| 原子写入 | filesystem writer | failure-injecting writer |
| 调度 | thread scheduler | manual scheduler |

## 5. 推荐目标模块树

```text
monitor/
├── domain/
│   ├── models.py
│   ├── events.py
│   ├── commands.py
│   ├── policies.py
│   └── errors.py
│
├── runtime/
│   ├── engine.py
│   ├── writer.py
│   ├── scheduler.py
│   └── snapshots.py
│
├── collection/
│   ├── collector.py
│   ├── gpu.py
│   ├── cpu.py
│   ├── memory.py
│   ├── processes.py
│   └── training.py
│
├── evaluation/
│   ├── evaluator.py
│   ├── state_machine.py
│   └── alert_policy.py
│
├── notification/
│   ├── router.py
│   ├── policy.py
│   ├── message.py
│   └── adapters/
│
├── control/
│   ├── service.py
│   ├── authorization.py
│   ├── command_handlers.py
│   └── query_service.py
│
├── nodes/
│   ├── registry.py
│   ├── client.py
│   ├── protocol.py
│   └── aggregator.py
│
├── config/
│   ├── schema.py
│   ├── loader.py
│   ├── validator.py
│   ├── editor.py
│   ├── migration.py
│   └── redaction.py
│
├── transport/
│   ├── http/
│   ├── wecom/
│   └── cli/
│
├── install/
│   ├── detector.py
│   ├── planner.py
│   ├── installer.py
│   ├── updater.py
│   ├── rollback.py
│   └── doctor.py
│
└── cli/
    ├── main.py
    ├── status.py
    ├── node.py
    ├── notify.py
    ├── alert.py
    ├── config.py
    ├── install.py
    └── update.py
```

这只是目标逻辑结构，不要求一次性创建全部文件。迁移时应优先复用现有实现，使用兼容包装器逐步移动职责。

## 6. 核心 Module Interface

### 6.1 Runtime

```python
class Runtime:
    def start(self) -> None: ...
    def stop(self, timeout: float | None = None) -> None: ...
    def submit(
        self,
        command: Command,
        timeout: float | None = None,
    ) -> CommandResult: ...
    def snapshot(self) -> RuntimeSnapshot: ...
    def health(self) -> HealthSnapshot: ...
```

Interface 不变量：

- `start()` 幂等；
- `stop()` 幂等；
- `submit()` 不允许调用者直接修改状态；
- 超时只代表调用方停止等待，不代表命令一定未执行；
- 状态变化只能由 Runtime Writer 执行；
- `snapshot()` 和 `health()` 返回不可变数据或深拷贝。

### 6.2 TelemetryCollector

```python
class TelemetryCollector(Protocol):
    def collect(self) -> CollectionResult: ...
    def inventory(self) -> InventoryResult: ...
```

建议输出：

```python
@dataclass(frozen=True)
class GpuSample:
    index: int
    uuid: str
    name: str
    utilization_percent: float | None
    memory_used_mb: float | None
    memory_total_mb: float | None
    power_draw_w: float | None
    temperature_c: float | None
    compute_pids: tuple[int, ...]
    device_error: str | None
```

```python
@dataclass(frozen=True)
class CollectionResult:
    timestamp: datetime
    gpus: tuple[GpuSample, ...]
    cpu: CpuSample | None
    memory: MemorySample | None
    processes: tuple[ProcessSample, ...]
    training: TrainingStatus | None
    errors: tuple[CollectionIssue, ...]
```

### 6.3 TrainingProbe

训练状态是项目区别于普通 GPU Dashboard 的重要能力，建议通过 Probe Adapter 扩展：

```python
class TrainingProbe(Protocol):
    def inspect(self, request: TrainingProbeRequest) -> TrainingStatus: ...
```

第一阶段可以实现：

- `ProcessTrainingProbe`：根据进程和 GPU PID 判断训练是否存在；
- `FilesystemTrainingProbe`：根据 checkpoint、日志或 heartbeat 文件判断任务是否推进。

统一输出：

```python
@dataclass(frozen=True)
class TrainingStatus:
    active: bool
    job_id: str | None
    job_name: str | None
    progress: float | None
    last_progress_at: datetime | None
    heartbeat_age_seconds: float | None
    status: str
    details: Mapping[str, object]
```

### 6.4 AlertEvaluator

```python
class AlertEvaluator:
    def evaluate(
        self,
        previous: EvaluationState,
        sample: CollectionResult,
        policy: AlertPolicy,
        now: datetime,
    ) -> EvaluationOutcome: ...
```

它负责 warmup、armed window、低利用率、无进程、高温、GPU 错误、训练 heartbeat 超时、cooldown、恢复通知和告警事件生成，但不直接发通知、不写文件、不调用 Flask。

### 6.5 NotificationRouter

```python
class NotificationRouter:
    def send(
        self,
        message: NotificationMessage,
        route: NotificationRoute,
    ) -> DeliveryReport: ...
```

```python
class NotificationAdapter(Protocol):
    name: str

    def send(self, message: NotificationMessage) -> DeliveryResult: ...
```

通知策略、路由和具体渠道协议应分离：

```text
NotificationPolicy  决定是否发送
NotificationRouter  决定发送到哪些渠道
NotificationAdapter 负责具体协议
```

企业微信出站通知与企业微信入站命令必须是两个不同 Adapter。

### 6.6 NodeClient

```python
class NodeClient(Protocol):
    def health(self, node: NodeRef) -> NodeHealth: ...
    def status(self, node: NodeRef) -> NodeStatus: ...
    def events(self, node: NodeRef) -> list[NodeEvent]: ...
    def submit(self, node: NodeRef, command: NodeCommand) -> CommandResult: ...
```

必须支持：

- 节点级超时；
- 认证失败和网络失败区分；
- 部分节点失败；
- 总体 deadline；
- 节点地址只能来自 Node Registry；
- 不允许任意 URL、任意 IP 探测或任意 HTTP 代理。

### 6.7 ControlService 与 QueryService

```python
@dataclass(frozen=True)
class Command:
    name: str
    payload: Mapping[str, object]
    request_id: str
    source: str
    actor: str
    target_node: str | None = None
```

```python
@dataclass(frozen=True)
class CommandResult:
    ok: bool
    code: str
    message: str
    request_id: str
    data: Mapping[str, object]
```

```python
class ControlService:
    def execute(self, command: Command) -> CommandResult: ...

class QueryService:
    def status(self) -> RuntimeSnapshot: ...
    def health(self) -> HealthSnapshot: ...
    def history(self, query: HistoryQuery) -> HistoryResult: ...
    def events(self, query: EventQuery) -> EventResult: ...
```

建议命令：

```text
notify.enable
notify.disable
notify.test
notify.channel.enable
notify.channel.disable
alert.acknowledge
alert.silence
alert.unsilence
node.refresh
node.test
config.reload
config.preview
config.apply
```

## 7. 统一 CLI 设计

建议最终提供：

```bash
monitor status
monitor health
monitor history
monitor events

monitor node list
monitor node status gpu-a
monitor node health gpu-a
monitor node test gpu-a

monitor notify status
monitor notify enable
monitor notify disable
monitor notify test --channel wecom

monitor alert list
monitor alert ack --node gpu-a
monitor alert silence --node gpu-a --mode 1h
monitor alert silence --node gpu-a --mode permanent
monitor alert silence --node gpu-a --mode clear

monitor config validate
monitor config show
monitor config preview
monitor config apply
monitor config reload
monitor config migrate --dry-run

monitor install check
monitor install plan
monitor install apply

monitor update check
monitor update plan
monitor update apply
monitor update rollback
```

旧入口可以继续保留为兼容包装器：

```bash
python -m monitor.agent
python -m monitor.dashboard
python -m monitor.hub
python -m monitor.doctor
python -m monitor.init_config
```

所有 CLI 命令建议支持：

```bash
--json
--quiet
--verbose
--timeout
```

统一 JSON 输出：

```json
{
  "ok": true,
  "code": "OK",
  "message": "notification enabled",
  "request_id": "req-123",
  "data": {}
}
```

建议退出码：

```text
0  成功
1  业务失败
2  参数或配置错误
3  认证失败
4  节点不可达
5  超时
6  安装或更新失败
10 内部错误
```

## 8. 企业微信命令设计

企业微信只做协议适配和命令入口，不承载核心业务逻辑：

```text
企业微信回调
    ↓
签名验证 / 解密
    ↓
身份提取
    ↓
用户授权
    ↓
命令解析
    ↓
ControlService
    ↓
Runtime 或 NodeClient
    ↓
安全回复文本
```

第一阶段命令：

```text
help
status
health
list
gpu-a status
gpu-a summary
gpu-a ack
gpu-a silence 1h
gpu-a silence today
gpu-a silence clear
notify on
notify off
```

授权配置：

```yaml
security:
  allowed_users: []
  allow_all_users: false
```

授权规则：

- 空白名单拒绝所有用户；
- 白名单用户可以执行允许的命令；
- `allow_all_users: true` 是显式全员放行；
- 签名验证和用户授权是独立步骤；
- 身份缺失、签名失败、未授权用户或未知命令都不能触发 Hub/Runtime。

## 9. 配置设计

建议逐步引入角色字段，而不是一次性替换现有配置结构。

### Controller 配置方向

```yaml
role: controller

controller:
  bind_host: "127.0.0.1"
  port: 8099
  auth_token: "CHANGE_ME"

nodes:
  - name: gpu-a
    url: "http://gpu-a:8093"
    token: "NODE_TOKEN"
    timeout_seconds: 3

notification:
  mode: controller_only
  enabled: true

wecom_bridge:
  enabled: true
```

### Agent 配置方向

```yaml
role: agent

agent:
  bind_host: "127.0.0.1"
  port: 8093
  auth_token: "CHANGE_ME"

collection:
  interval_seconds: 15
  gpu: true
  cpu: true
  memory: true
  processes: true
  training: true
```

Dashboard、CLI 和企业微信只能修改显式白名单字段，例如通知开关、告警开关和 cooldown；不得通过入口修改 Token、Webhook URL、任意路径、服务文件或可执行文件。

## 10. 一键安装、更新和回滚

统一安装/更新协议：

```text
preflight → plan → apply → verify → rollback
```

### 安装

```bash
monitor install check
monitor install plan
monitor install apply
```

`check` 只读检查 Python、依赖、NVIDIA 工具、权限、端口、配置、systemd 和目录可写性。

`plan` 输出目标目录、Python 环境、服务用户、配置文件、服务文件、端口、备份位置、迁移动作和回滚点。

`apply` 执行依赖安装、配置生成、备份、service 生成、启动和健康检查；失败时不删除用户配置、历史或事件。

### 更新

```bash
monitor update check
monitor update plan
monitor update apply
monitor update rollback
```

更新必须：

- 保留用户配置、历史和事件；
- 迁移前执行 dry-run；
- 备份配置、service 和 env；
- 安装到新版本目录；
- 健康检查失败时自动恢复；
- 至少保留一个可用旧版本。

建议目录：

```text
/opt/gpu-monitor/
├── releases/
│   ├── 0.1.0/
│   └── 0.2.0/
├── current -> releases/0.2.0
├── config/config.yaml
├── data/history/
├── data/events/
└── backups/
```

### 版本治理

建议区分：

- 代码版本：`monitor.__version__`；
- 配置 schema 版本：`config.schema_version`；
- 部署包版本：release artifact 版本。

配置迁移应满足：

- 新字段有安全默认值；
- 迁移只做可解释变换；
- 迁移前后有脱敏 diff；
- 旧字段保留有限兼容窗口；
- 迁移失败不修改原配置。

## 11. 文档体系

README 作为入口，不承担所有细节。建议拆为三层。

### 用户手册

```text
docs/user/
├── quickstart.md
├── installation.md
├── configuration.md
├── dashboard.md
├── nodes.md
├── notifications.md
├── wecom.md
├── cli.md
├── upgrade.md
├── rollback.md
└── troubleshooting.md
```

### 技术手册

```text
docs/technical/
├── architecture.md
├── runtime.md
├── collection.md
├── training-probes.md
├── alert-evaluation.md
├── notifications.md
├── node-protocol.md
├── control-commands.md
├── configuration-schema.md
├── cli-interface.md
├── http-interface.md
└── testing.md
```

### 运维手册

```text
docs/operations/
├── deployment-topology.md
├── systemd.md
├── security.md
├── backup-and-restore.md
├── upgrade-and-rollback.md
├── monitoring-the-monitor.md
├── release-checklist.md
└── compatibility-matrix.md
```

每个 Module 文档必须说明：

- 职责；
- Interface；
- 输入输出；
- 配置和权限要求；
- 线程安全性；
- 幂等性；
- 超时和错误模式；
- 副作用与重试行为；
- 数据敏感性；
- 测试方式；
- Adapter 扩展方式。

## 12. 实施阶段

### Phase 0：稳定当前工作树

- 完成 Hub、Dashboard、Runtime 拆分；
- 完成企业微信 Bridge 默认拒绝授权；
- 补齐核心和 Bridge 测试；
- 清理代理工作树和生成文件；
- 提交一个可运行基线。

### Phase 1：冻结外部契约

固定并测试：

- Dashboard API；
- Hub API；
- Bridge 回调；
- CLI 参数；
- 配置字段；
- JSON 响应；
- 错误码；
- 认证规则。

### Phase 2：统一 Command / Query

新增或演进：

```text
Command
CommandResult
ControlService
QueryService
RuntimeSnapshot
HealthSnapshot
```

让 Dashboard、CLI 和 Bridge 共享同一套控制语义。

### Phase 3：纯化 AlertEvaluator

将状态机收敛为：

```text
previous state + sample + policy + now
    → evaluation outcome
```

把通知、历史、日志和持久化移出规则层。

### Phase 4：提取 Runtime Writer

保留现有 `MonitorRuntimeService` 作为兼容外壳，逐步提取：

- Runtime Engine；
- Command Queue；
- Snapshot Store；
- History Store；
- Event Store；
- Metrics Sink；
- Notification Router。

### Phase 5：统一 Node Protocol

固化：

```text
agent health
agent status
agent events
agent command
```

统一认证、版本、错误和超时格式。

### Phase 6：统一 CLI

逐步包装现有：

```text
monitor.agent
monitor.dashboard
monitor.hub
monitor.doctor
monitor.init_config
monitor.config_migrate
```

到统一命令：

```text
monitor status
monitor node
monitor notify
monitor alert
monitor config
monitor install
monitor update
```

### Phase 7：实现安装和更新器

在 `init_config`、`doctor` 和 `config_migrate` 基础上增加：

```text
InstallPlan
InstallExecutor
UpdatePlan
UpdateExecutor
RollbackManager
```

### Phase 8：完善手册和契约测试

根据已经稳定的 Interface 编写用户手册、技术手册、运维手册、错误码表、配置字段表和命令矩阵。

## 13. 第一轮推荐迭代

第一轮不进行全量重写，只完成一个稳定的“多节点查看和控制”基础：

1. 新增统一 `Command` 和 `CommandResult`；
2. 新增 `ControlService`；
3. 新增 `QueryService`；
4. 让 Hub command 使用 `ControlService`；
5. 让 Dashboard 写接口使用 `ControlService`；
6. 让企业微信 Bridge 使用 `ControlService`；
7. 统一 JSON 响应、错误码和 request ID；
8. 增加 `monitor status`、`monitor node list`、`monitor notify status`、`monitor alert silence`；
9. 补充对应 Interface 文档；
10. 保留现有入口作为兼容包装器。

验收标准：

- Dashboard、CLI、企业微信执行同一命令时语义和结果一致；
- 所有写操作经过同一授权路径；
- 所有状态修改仍由单写者 Runtime 执行；
- 一个节点不可达不会影响其他节点；
- 所有命令具有 request ID 和审计事件；
- 旧入口仍可运行；
- 核心测试和 Bridge 测试全部通过。

## 14. 总体结论

项目应沿三条主线演进：

```text
统一数据模型
统一命令模型
统一安装更新协议
```

优先稳定以下 Interface：

```text
CollectionResult
EvaluationOutcome
RuntimeSnapshot
Command
CommandResult
NodeStatus
InstallPlan
UpdatePlan
```

推荐策略是：

> 保留现有能力，先统一 Interface，再逐步重构 Implementation；不进行一次性重写。
