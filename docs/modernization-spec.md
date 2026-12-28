# Monitor 项目改造方案与具体 Spec

> 记录时间：2026-09-09T12:33:42+08:00
> 文档状态：实施规格草案
> 适用里程碑：M0-M9
> 来源：[`milestones.md`](milestones.md)、[`architecture-and-product-roadmap.md`](architecture-and-product-roadmap.md)

## 1. 文档目的与范围

本文档把里程碑计划转换为面向当前代码库的具体改造方案。它定义：

- 当前实现与目标结构的对应关系；
- 新增或稳定的 Module、Interface、数据模型和协议；
- 迁移顺序、兼容包装器和测试策略；
- 配置、CLI、HTTP、企业微信、安装更新的具体约束；
- 每个里程碑的完成定义和发布门槛。

本文档不是一次性重写计划。推荐保留当前可用的实现，以兼容 Adapter 和包装器逐步迁移。

### 1.1 非目标

本次改造不包含：

- 任意远程 shell、systemd 或 Python 执行；
- 任意 URL 代理、任意 IP 探测或 SSRF 风格的节点访问；
- 面向多租户的完整 RBAC 平台；
- 自动安装 NVIDIA 驱动、CUDA、DCGM 或系统包；
- 强制引入云服务、数据库或重量级消息队列；
- 一次性重写全部 Runtime、Dashboard 或配置系统；
- 删除用户配置、历史、事件或日志数据。

## 2. 当前基线

### 2.1 现有实现映射

| 当前文件/目录 | 当前职责 | 改造后的定位 |
| --- | --- | --- |
| `monitor/service.py` | 加载配置、创建 Runtime、Agent/Dashboard 生命周期 | Composition Root 和兼容入口 |
| `monitor/runtime_service.py` | 单写者循环、命令队列、状态、通知、历史、事件、指标 | 保留兼容外壳，逐步提取 Runtime Module |
| `monitor/collector.py` | GPU、进程、内存、平台和 telemetry 采集 | `TelemetryCollector` 的初始实现 |
| `monitor/state_machine.py` | 告警状态转移和消息决策 | `AlertEvaluator` 的初始实现 |
| `monitor/notification_service.py` | 多渠道发送、failover 和渠道健康 | `NotificationRouter` 的兼容实现 |
| `monitor/notification_policy.py` | 模板、恢复和升级策略 | `NotificationPolicy` 的初始实现 |
| `monitor/dashboard.py` | Flask 页面、查询 API、写 API、配置编辑 | HTTP Adapter，写操作迁移到 `ControlService` |
| `monitor/hub.py` | Hub CLI、节点加载、聚合、受限命令 | Controller 兼容入口 |
| `monitor/hub_*` | Hub 的页面、协议、客户端、节点和事件拆分 | `nodes`、`transport/http` 和聚合 Module 的实现基础 |
| `monitor/config.py` | dataclass 配置、YAML/env、校验、摘要 | 配置 schema/loader/validator 的迁移基础 |
| `monitor/config_edit.py` | 配置白名单编辑、preview/apply | `ConfigService` 的实现基础 |
| `monitor/config_migrate.py` | example 驱动迁移、备份、dry-run、rollback | `MigrationService` 的兼容实现 |
| `monitor/init_config.py` | 环境检测、生成文件、systemd 安装/卸载 | `InstallPlanner`/`Installer` 的实现基础 |
| `monitor/doctor.py` | 依赖、GPU、systemd、API、history 诊断 | `PreflightChecker`/`HealthProbe` 的实现基础 |
| `integrations/wecom_bridge/` | 企业微信协议适配和 Hub 转发 | `WeComTransport`，不承载领域业务逻辑 |

### 2.2 当前已有能力

当前已具备 GPU/系统采集、状态机、告警和恢复、多个通知渠道、Dashboard、Hub、历史/事件、Prometheus、配置编辑/迁移、doctor、systemd 初始化以及企业微信 Bridge。具体完成状态仍以代码和测试证据为准，不因本规格文档自动标记里程碑完成。

### 2.3 当前主要缺口

- Dashboard、Hub、Bridge 尚未完全共享统一的 Command/Query Interface；
- `MonitorRuntimeService` 仍承担过多运行时职责；
- 训练状态尚未形成独立 Probe Interface；
- 节点协议尚未形成带版本的正式契约；
- CLI 入口仍分散在多个 `python -m monitor.*` 模块；
- 安装和配置迁移存在基础，但没有完整的版本化 Update/Rollback Module；
- 用户手册、技术手册和运维手册尚未按稳定 Interface 分层完成。

## 3. 目标部署拓扑

```text
                    Monitor Controller
       ┌──────────────────────────────────────┐
       │ Node Registry / Aggregator           │
       │ Controller Runtime / Notification    │
       │ Dashboard / CLI / WeCom Bridge       │
       └─────────────┬────────────────────────┘
                     │ authenticated HTTP
        ┌────────────┼────────────┐
        ▼            ▼            ▼
      Agent A       Agent B      Agent C
      collect       collect      collect
      evaluate      evaluate     evaluate
```

### 3.1 Agent 责任

- 采集 GPU、CPU、内存、进程和训练状态；
- 执行本地基础规则；
- 提供只读状态和健康接口；
- 通过白名单命令接受有限控制；
- 保存本地历史和事件；
- 可选执行本地通知 fallback。

### 3.2 Controller 责任

- 管理可信 Node Registry；
- 拉取并聚合节点状态；
- 执行集中通知策略；
- 提供 Dashboard、CLI 和企业微信入口；
- 记录全局命令和事件审计；
- 管理安装、升级、迁移和回滚。

### 3.3 单写者不变量

1. 每个 Agent 只有一个 Runtime Writer 改变本地运行时状态。
2. Controller 的聚合器不直接修改 Agent 内部对象。
3. Dashboard、CLI、Bridge 只能构造 Command 或 Query。
4. 查询返回不可变快照，不返回可变内部字典、队列或 deque。
5. 通知 Adapter 不得反向修改告警状态。
6. 配置 reload 必须作为 Command 进入 Writer。

## 4. 目标模块地图

```text
monitor/
├── domain/          # 不依赖 Flask、YAML、subprocess 或具体通知协议
├── runtime/         # 生命周期、队列、Writer、快照
├── collection/      # GPU/CPU/内存/进程/训练采集
├── evaluation/      # 纯规则和告警决策
├── notification/    # 策略、路由、渠道 Adapter
├── control/         # Command、Query、授权、命令处理
├── nodes/           # Registry、NodeClient、聚合器和协议
├── config/          # schema、加载、校验、编辑、迁移、脱敏
├── transport/       # HTTP、CLI、企业微信等外部入口
├── install/         # preflight、计划、安装、更新、回滚
└── cli/             # 稳定的 monitor 命令包装
```

迁移期间允许继续使用当前平铺文件。新目录只有在存在实际替换需求或测试收益时创建，不为抽象而抽象。

## 5. 核心数据模型 Spec

所有跨 Module 的模型优先使用 `@dataclass(frozen=True)` 或等价不可变结构。时间字段使用带时区的 UTC `datetime`；外部 JSON 使用 ISO 8601 字符串。

### 5.1 GPU 和采集模型

```python
@dataclass(frozen=True)
class GpuSample:
    index: int
    uuid: str | None
    name: str
    utilization_percent: float | None
    memory_used_mb: float | None
    memory_total_mb: float | None
    power_draw_w: float | None
    temperature_c: float | None
    compute_pids: tuple[int, ...]
    device_error: str | None
```

约束：

- 指标不可用时使用 `None`，不得用 `0` 伪装；
- `index` 是本次采样索引，不作为跨重启稳定身份；
- `uuid` 可作为稳定设备标识，但不得默认写入通知正文；
- 外部命令、原始 stdout 和凭据不进入模型。

```python
@dataclass(frozen=True)
class CollectionResult:
    schema_version: int
    collected_at: datetime
    gpus: tuple[GpuSample, ...]
    cpu: CpuSample | None
    memory: MemorySample | None
    processes: tuple[ProcessSample, ...]
    training: TrainingStatus | None
    source: str
    errors: tuple[CollectionIssue, ...]
```

### 5.2 训练状态模型

```python
@dataclass(frozen=True)
class TrainingStatus:
    status: Literal["NO_JOB", "RUNNING", "SUSPECTED_STALLED", "COMPLETED", "FAILED", "UNKNOWN"]
    active: bool
    job_id: str | None
    job_name: str | None
    progress: float | None
    last_progress_at: datetime | None
    heartbeat_age_seconds: float | None
    source: str
    details: Mapping[str, object]
```

`details` 只能包含经过清理的业务字段；不得包含完整命令行、Token、Webhook URL 或原始日志大段内容。

### 5.3 Runtime 和节点模型

```python
@dataclass(frozen=True)
class RuntimeSnapshot:
    schema_version: int
    captured_at: datetime
    state: str
    active_alert: str | None
    latest_sample: CollectionResult | None
    notify_enabled: bool
    acknowledged_alerts: tuple[str, ...]
    silenced_alerts: tuple[str, ...]
```

```python
@dataclass(frozen=True)
class HealthSnapshot:
    schema_version: int
    checked_at: datetime
    ok: bool
    version: str
    last_sample_at: datetime | None
    consecutive_failures: int
    collector_errors: tuple[str, ...]
    notifier_health: Mapping[str, str]
```

```python
@dataclass(frozen=True)
class NodeStatus:
    node_id: str
    reachable: bool
    checked_at: datetime
    status: RuntimeSnapshot | None
    health: HealthSnapshot | None
    error_code: str | None
    error_message: str | None
```

节点错误消息必须脱敏，不返回 URL 中的凭据、Authorization header 或原始响应。

### 5.4 Command 和结果

```python
@dataclass(frozen=True)
class Command:
    name: str
    payload: Mapping[str, object]
    request_id: str
    source: Literal["cli", "dashboard", "wecom", "controller", "system"]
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

约束：

- `request_id` 在入口生成并贯穿日志、事件和回复；
- `actor` 只记录稳定身份或脱敏标识；
- Command payload 不允许任意 YAML path、URL 或 shell 字符串；
- 超时表示调用者停止等待，不代表命令一定未执行；
- 可能重复执行的命令必须显式定义幂等性。

### 5.5 安装和更新模型

```python
@dataclass(frozen=True)
class InstallPlan:
    plan_id: str
    target_dir: Path
    config_path: Path
    service_path: Path
    actions: tuple[str, ...]
    backups: tuple[Path, ...]
    warnings: tuple[str, ...]
    requires_confirmation: bool
```

```python
@dataclass(frozen=True)
class UpdatePlan:
    plan_id: str
    current_version: str
    target_version: str
    migration_required: bool
    migration_preview: str
    backup_paths: tuple[Path, ...]
    verify_steps: tuple[str, ...]
    rollback_target: str
```

计划对象必须可序列化、可审查，执行器不得隐式扩大计划范围。

## 6. Module Interface Spec

### 6.1 TelemetryCollector

```python
class TelemetryCollector(Protocol):
    def collect(self) -> CollectionResult: ...
    def inventory(self) -> InventoryResult: ...
```

实现来源：当前 `monitor/collector.py`。内部可使用 `nvidia-smi`、DCGM、NVML、`/proc` 和 `ps`，但这些实现细节不进入上层 Interface。

行为要求：

- 可选采集域失败只生成 `CollectionIssue`；
- 主 GPU 采样失败时返回明确失败，不伪造健康数据；
- 采集超时有上限；
- 采集结果带 source 和 timestamp；
- 生产 Adapter 和 fixture Adapter 可替换。

### 6.2 TrainingProbe

```python
class TrainingProbe(Protocol):
    def inspect(self, request: TrainingProbeRequest) -> TrainingStatus: ...
```

第一批实现：

- `ProcessTrainingProbe`：进程、命令行摘要、GPU PID；
- `FilesystemTrainingProbe`：checkpoint、heartbeat、日志更新时间。

Probe 不得把“没有训练任务”判断为 GPU 硬件错误；采集失败应返回 `UNKNOWN` 或独立 collection error。

### 6.3 AlertEvaluator

```python
class AlertEvaluator(Protocol):
    def evaluate(
        self,
        previous: EvaluationState,
        sample: CollectionResult,
        policy: AlertPolicy,
        now: datetime,
    ) -> EvaluationOutcome: ...
```

Evaluator 只负责纯决策：warmup、arming、低利用率、无进程、高温、GPU error、训练 stalled、cooldown、ack/silence 影响和恢复决策。它不得发送网络通知、写 JSONL 或调用 Flask。

### 6.4 Notification Modules

```python
class NotificationPolicy(Protocol):
    def decide(self, event: AlertEvent, state: NotificationState) -> NotificationDecision: ...

class NotificationRouter(Protocol):
    def deliver(self, message: NotificationMessage, route: NotificationRoute) -> DeliveryReport: ...

class NotificationAdapter(Protocol):
    name: str
    def send(self, message: NotificationMessage) -> DeliveryResult: ...
```

实现来源：

- `monitor/notification_policy.py` → Policy；
- `monitor/notification_service.py` → Router 兼容实现；
- `monitor/notifiers/` → 渠道 Adapter。

规则：单渠道失败可 failover；所有失败必须可观察；通知模块不改变 Runtime 状态；secret 不进入结果、日志或事件正文。

### 6.5 ControlService 和 QueryService

```python
class ControlService(Protocol):
    def execute(self, command: Command) -> CommandResult: ...

class QueryService(Protocol):
    def status(self, node: str | None = None) -> RuntimeSnapshot | NodeStatus: ...
    def health(self, node: str | None = None) -> HealthSnapshot | NodeStatus: ...
    def history(self, query: HistoryQuery) -> HistoryResult: ...
    def events(self, query: EventQuery) -> EventResult: ...
```

第一批命令：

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

Dashboard、CLI、Bridge 只能调用这两个 Module，不直接访问 Runtime 内部字段。

### 6.6 NodeClient

```python
class NodeClient(Protocol):
    def health(self, node: NodeRef) -> NodeStatus: ...
    def status(self, node: NodeRef) -> NodeStatus: ...
    def events(self, node: NodeRef, query: EventQuery) -> EventResult: ...
    def submit(self, node: NodeRef, command: Command) -> CommandResult: ...
```

实现来源：当前 `monitor/hub_client.py`、`hub_protocol.py` 和 `hub_summary.py`。Node Registry 是唯一可信地址来源。

### 6.7 Runtime

```python
class Runtime(Protocol):
    def start(self) -> None: ...
    def stop(self, timeout: float | None = None) -> None: ...
    def submit(self, command: Command, timeout: float | None = None) -> CommandResult: ...
    def snapshot(self) -> RuntimeSnapshot: ...
    def health(self) -> HealthSnapshot: ...
```

初期由 `MonitorRuntimeService` 提供兼容实现。新增 Module 必须先通过该兼容外壳接入，避免同时改变生命周期和业务行为。

## 7. Agent/Controller HTTP Protocol Spec

### 7.1 通用约束

- 所有接口返回 JSON，失败结构至少包含 `ok: false`、`error` 或稳定 `code`；
- 所有受保护接口使用 `Authorization: Bearer <token>`；
- Agent Token 与 Controller/Hub Token 分离；
- 响应包含 `schema_version` 或可由 URL/Accept 版本化；
- 时间统一使用 ISO 8601 UTC；
- 服务端设置请求体、连接和处理超时；
- 不回显凭据和完整上游响应。

### 7.2 查询接口

```text
GET /api/health
GET /api/status
GET /api/history?limit=&since=&gpu=&state=&metric=&agg=
GET /api/events?limit=&since=
```

查询接口的成功响应必须保持与当前 Dashboard API 兼容；新增字段只做向后兼容扩展。节点不可达时 Controller 返回节点级错误，不将整批结果伪装成成功。

### 7.3 控制接口

```text
POST /api/command
```

请求示例：

```json
{
  "name": "alert.silence",
  "payload": {"mode": "1h", "alert_key": "LOW_USAGE_ALERT"},
  "request_id": "req-123"
}
```

服务端必须：

1. 认证；
2. 校验命令白名单和 payload；
3. 生成或保留 request ID；
4. 交给 Runtime Writer；
5. 返回 `CommandResult`；
6. 写入脱敏审计事件。

不允许 arbitrary command、shell、systemd、配置全文写入或任意远程 HTTP。

### 7.4 兼容策略

当前 `/api/acknowledge-alert`、`/api/alert-silence` 等旧写路由先保留，由 HTTP Adapter 转换为统一 Command。新 `/api/command` 稳定后，再在文档中标记旧路由为兼容入口，而不是立即删除。

## 8. Dashboard、CLI 与企业微信入口

### 8.1 CLI 命令树

```bash
monitor status
monitor health
monitor node list
monitor node status <node>
monitor notify status
monitor notify enable|disable
monitor notify test --channel <channel>
monitor alert ack [--node <node>]
monitor alert silence --node <node> --mode 1h|today|permanent|clear
monitor config validate|show|preview|apply|reload
monitor install check|plan|apply
monitor update check|plan|apply|rollback
```

所有命令支持人类可读输出和 `--json`。统一 JSON：

```json
{
  "ok": true,
  "code": "OK",
  "message": "...",
  "request_id": "...",
  "data": {}
}
```

建议退出码：0 成功、1 业务失败、2 参数/配置错误、3 认证失败、4 节点不可达、5 超时、6 安装更新失败、10 内部错误。

当前 `python -m monitor.agent/dashboard/hub/doctor/init_config/config_migrate` 保留为兼容包装器。

### 8.2 企业微信 Bridge

处理顺序固定为：

```text
verify source → decrypt/parse → extract actor → authorize → parse command → ControlService → safe reply
```

配置：

```yaml
security:
  allowed_users: []
  allow_all_users: false
```

语义：

- 空白名单拒绝所有发送者；
- 只有非空身份且命中白名单，或显式 `allow_all_users: true`，才可继续；
- 签名验证成功不等于操作授权；
- 未授权请求不得调用 HubClient；
- Bridge 不直接操作 Runtime；
- 回复不泄露白名单、Token、密文或节点凭据。

### 8.3 Dashboard

Dashboard 路由只做：解析请求、认证、调用 Query/Control、格式化响应。配置编辑继续使用白名单字段和 preview-before-apply；Token、Webhook URL、服务路径、任意文件路径和任意命令不可编辑。

## 9. Runtime 迁移方案

### 阶段 A：兼容外壳

保留 `MonitorRuntimeService` 的公开方法和现有测试。新增内部对象，但由旧方法委托：

```text
MonitorRuntimeService
├── RuntimeEngine
├── RuntimeWriter
├── SnapshotStore
├── HistoryStore
├── EventStore
├── MetricsSink
└── NotificationRouter
```

### 阶段 B：抽取查询

将 status、health、history、events 转换为 QueryService；查询只读取快照或 Store，不再读取正在变更的内部对象。

### 阶段 C：抽取命令

将现有 `RuntimeCommand` 和 `_execute_command` 映射到统一 Command；Dashboard、Hub、CLI、Bridge 逐个迁移到 ControlService。

### 阶段 D：抽取规则和通知

让 state machine 只返回 EvaluationOutcome；由 Writer 按固定顺序：

```text
collect → evaluate → update snapshot → persist event/history → update metrics → schedule notification
```

任一可选持久化或通知 Adapter 失败，只影响对应健康状态和事件，不使主循环退出。

### 阶段 E：删除重复路径

所有入口完成迁移并通过契约测试后，才删除或标记旧的重复命令实现。不得在兼容期删除公开入口。

## 10. 配置和 Schema Migration Spec

### 10.1 配置层次

保留当前 YAML/dataclass 作为第一阶段实现，同时增加：

```yaml
config:
  schema_version: 1
```

代码版本、配置 schema 版本和部署版本分开管理。

### 10.2 配置写入规则

- `preview` 和 `apply` 使用相同校验器；
- apply 前创建备份；
- 写入临时文件并原子替换；
- reload 失败时恢复旧配置；
- secret 不进入 diff、日志和错误；
- 只允许 editable schema 中的字段；
- 未知字段默认保留并产生 warning，除非明确标记为危险。

### 10.3 迁移规则

- 迁移以显式 `from_version → to_version` 为单位；
- 旧字段到新字段必须有确定映射；
- 新字段使用安全默认值；
- 迁移先 dry-run，再 apply；
- 迁移失败不修改原文件；
- 保留旧配置备份和脱敏 diff；
- 不将空白凭据转换成允许匿名。

现有 `monitor/config_migrate.py` 先作为兼容实现，后续在其内部增加版本化 migration steps。

## 11. 安装、更新和回滚 Spec

### 11.1 职责分离

- `doctor`：只读环境和健康检查；
- `config_migrate`：只负责配置/env 迁移和预览；
- `init_config`：当前初始化和 systemd 兼容入口；
- `InstallPlanner`：生成安装计划；
- `Installer`：执行已确认的安装计划；
- `UpdateManager`：检查、计划和执行版本更新；
- `RollbackManager`：恢复明确的备份/版本目标。

### 11.2 流程

```text
preflight → plan → explicit confirmation → apply → verify → commit/rollback
```

### 11.3 安装

```bash
monitor install check
monitor install plan
monitor install apply
```

安装计划必须列出目标目录、Python 环境、服务用户、配置路径、service/env 路径、端口、备份路径、重启动作和回滚点。重复执行不得无提示覆盖 `config.yaml` 或删除历史数据。

### 11.4 更新

```bash
monitor update check
monitor update plan
monitor update apply
monitor update rollback
```

推荐版本目录：

```text
/opt/gpu-monitor/
├── releases/<version>/
├── current -> releases/<version>/
├── config/config.yaml
├── data/history/
├── data/events/
└── backups/<timestamp>/
```

成功条件：迁移成功、服务启动、`/api/health` 正常、`/metrics` 可用。任一步骤失败，恢复旧版本、service/env 和配置；默认保留历史、事件和日志。

## 12. 测试与证据 Spec

### 12.1 测试层次

1. **纯单元测试**：Evaluator、配置校验、命令解析、脱敏、模型。
2. **Module 契约测试**：Collector、Store、NotificationAdapter、NodeClient。
3. **HTTP/CLI 契约测试**：响应、错误码、认证和 JSON schema。
4. **集成测试**：Runtime Writer、Controller 聚合、Bridge 到 ControlService。
5. **故障注入测试**：节点超时、通知失败、Store 写入失败、迁移失败、启动失败。
6. **目标机 smoke**：真实 `nvidia-smi`/DCGM、systemd、health、metrics 和企业微信 sandbox。

### 12.2 证据分级

- L1：代码和静态检查；
- L2：本地单元/契约测试；
- L3：模拟多节点和故障注入；
- L4：目标机或 staging 环境；
- L5：生产前演练和回滚记录。

里程碑不应以 L1/L2 证据声称完成 L4/L5 的目标机要求。

### 12.3 关键测试矩阵

| 场景 | 预期 |
| --- | --- |
| 无效 Hub Token | 401，不调用节点 |
| Bridge 空白名单 | 拒绝，不调用 Hub |
| 节点超时 | 节点级错误，其他节点正常 |
| 通知单渠道失败 | failover 或明确失败，不破坏 Runtime 状态 |
| Store 写入失败 | health 降级，主循环继续 |
| 配置迁移失败 | 原配置不变 |
| 更新 health 失败 | 恢复旧版本 |
| 并发写命令 | 由唯一 Writer 顺序处理 |
| 未知命令 | 拒绝，不产生副作用 |
| 任意 URL/shell payload | 拒绝 |

## 13. 分阶段文件改造计划

### M0-M1

- 复用：`monitor/hub.py`、`hub_app.py`、`config.py`、`tests/`、README 和 release 文档；
- 新增/完善：安全与契约测试、HTTP/配置接口文档；
- 保持：旧入口和现有配置字段。

### M2

- 新增：`monitor/domain/commands.py`、`monitor/control/service.py`、`monitor/control/query_service.py`；
- 适配：`monitor/dashboard.py`、`monitor/hub_command.py`、Bridge `app.py`；
- 测试：三入口等价性、request ID、授权和错误码。

### M3

- 演进：`monitor/hub_client.py`、`hub_protocol.py`、`hub_nodes.py`；
- 新增：Node Registry/Protocol 数据模型和 Fake NodeClient；
- 保持：旧 `/api/summary`、`/api/hub/summary` 兼容。

### M4

- 新增：`monitor/collection/training.py` 或等价 Probe Module；
- 适配：`collector.py`、`state_machine.py`、`runtime_service.py`、Dashboard schema；
- 测试：进程、heartbeat、checkpoint 和 stalled 状态。

### M5

- 提取：`runtime_engine.py`、`runtime_writer.py`、`runtime_snapshots.py`、`history_store.py`、`event_store.py`、`metrics_sink.py`；
- 兼容：`MonitorRuntimeService` 委托旧方法；
- 测试：单写者、局部失败和并发命令。

### M6

- 新增：`monitor/cli/main.py` 和命令组 Module；
- 包装：`agent.py`、`dashboard.py`、`hub.py`、`doctor.py`、`init_config.py`；
- 测试：help、JSON、退出码、旧入口。

### M7

- 演进：`init_config.py`、`config_migrate.py`、`doctor.py`；
- 新增：`monitor/install/plans.py`、`installer.py`、`updater.py`、`rollback.py`；
- 测试：幂等安装、备份、迁移、故障注入和回滚。

### M8-M9

- 新增：`docs/user/`、`docs/technical/`、`docs/operations/`；
- 更新：README、compatibility matrix、release checklist；
- 新增：文档链接、示例、接口和端到端验收记录；
- 发布：版本说明、迁移说明、已知限制和回滚步骤。

### 13.1 分阶段文件改造 Checklist

以下 checklist 与本节的 M0-M9 文件改造计划一一对应。勾选项目时必须在对应里程碑的 `milestones.md` 中补充代码、测试、文档或目标环境证据；没有完成证据时不得标记为完成。

#### M0-M1：基线与契约

- [ ] 清点并确认 `monitor/` 新增/拆分文件、Bridge 文件和文档文件。
  - 相关文件：`monitor/hub_*.py`、`monitor/runtime_*.py`、`integrations/wecom_bridge/`、`docs/`。
  - 完成证据：文件清单、`git status --short`、可运行基线提交。
- [ ] 确认 `monitor/hub.py`、`monitor/hub_app.py` 的鉴权、节点和路由兼容行为。
  - 完成证据：`tests/test_hub.py` 通过，Hub 认证矩阵记录完整。
- [ ] 确认 `monitor/config.py`、示例配置和配置迁移行为一致。
  - 完成证据：`tests/test_config.py`、迁移 dry-run 和配置字段表。
- [ ] 完成 Dashboard、Hub、Bridge、配置和旧 CLI 入口的契约清单。
  - 完成证据：`docs/technical/http-interface.md`、`configuration-schema.md`、兼容性记录。
- [ ] 确认安全敏感信息未进入页面、日志、事件和发布产物。
  - 完成证据：脱敏测试、发布产物扫描和 release checklist。

#### M2：统一 Command / Query

- [ ] 新增 `monitor/domain/commands.py` 或等价 Module，定义 `Command`、`CommandResult` 和稳定错误码。
  - 依赖：M1 契约冻结。
  - 完成证据：模型测试、序列化测试和接口文档。
- [ ] 新增 `monitor/control/service.py` 与 `monitor/control/query_service.py`。
  - 完成证据：Control/Query Module 契约测试。
- [ ] 将至少一个 Dashboard 写路由迁移到 `ControlService`。
  - 相关文件：`monitor/dashboard.py`。
  - 完成证据：旧 HTTP 路由响应兼容，命令由统一 executor 执行。
- [ ] 将至少一个 Hub 命令迁移到 `ControlService`。
  - 相关文件：`monitor/hub_command.py`、`monitor/hub_app.py`。
  - 完成证据：Hub 命令测试和 request ID 审计事件。
- [ ] 将企业微信 Bridge 的一个命令入口迁移到 `ControlService`。
  - 相关文件：`integrations/wecom_bridge/wecom_bridge/app.py`。
  - 完成证据：Bridge 测试确认未授权请求不调用 executor。
- [ ] 验证 Dashboard、Hub、Bridge 对同一命令返回相同 `CommandResult` 语义。
  - 完成证据：三入口等价性测试。

#### M3：Agent / Controller 协议

- [ ] 固化 `monitor/hub_protocol.py` 中的节点响应和错误模型。
  - 完成证据：协议 fixture、版本字段和错误码文档。
- [ ] 将 `monitor/hub_client.py` 收敛为 `NodeClient` 生产 Adapter。
  - 完成证据：成功、超时、认证失败、协议失败测试。
- [ ] 将 `monitor/hub_nodes.py` 收敛为 Node Registry 配置入口。
  - 完成证据：节点名称、alias、URL 和 Token 校验测试。
- [ ] 将 `monitor/hub_summary.py` 收敛为 Controller 聚合器。
  - 完成证据：部分节点失败仍返回其他节点结果的测试。
- [ ] 保留旧 `/api/summary` 和 `/api/hub/summary` 兼容路径。
  - 完成证据：HTTP 契约测试和兼容性文档。
- [ ] 验证节点命令不支持任意 URL、shell、systemd 或配置路径。
  - 完成证据：负向安全测试。

#### M4：训练状态监控

- [ ] 新增训练状态模型和 `TrainingProbe` Interface。
  - 相关位置：`monitor/collection/training.py` 或等价 Module。
  - 完成证据：`TrainingStatus` schema 和模型测试。
- [ ] 新增 `ProcessTrainingProbe`。
  - 完成证据：进程/GPU PID fixture 测试。
- [ ] 新增 `FilesystemTrainingProbe`。
  - 完成证据：heartbeat、checkpoint、日志更新时间 fixture 测试。
- [ ] 将训练状态接入 `CollectionResult` 和 Runtime snapshot。
  - 相关文件：`monitor/collector.py`、`monitor/runtime_service.py`。
  - 完成证据：采集/API schema 测试。
- [ ] 将 stalled/completed/failed 规则接入 `state_machine.py` 或 `AlertEvaluator`。
  - 完成证据：训练告警、恢复和误报边界测试。
- [ ] 更新 Dashboard、CLI、通知模板和训练状态文档。
  - 完成证据：页面/API/消息测试及技术手册。

#### M5：Runtime 深模块化

- [ ] 从 `monitor/runtime_service.py` 提取 Runtime Engine/Writer/Queue 的内部 Seam。
  - 完成证据：Runtime 生命周期和并发命令测试。
- [ ] 提取 Snapshot Store，不让查询入口直接读取可变 Runtime 字段。
  - 完成证据：快照不可变性和并发查询测试。
- [ ] 提取 History Store 和 Event Store。
  - 相关文件：`monitor/runtime_history.py`、`monitor/runtime_events.py` 或新 Store Module。
  - 完成证据：JSONL 加载、坏行、轮转、写入失败和 retention 测试。
- [ ] 提取 Metrics Sink。
  - 相关文件：`monitor/runtime_metrics.py`。
  - 完成证据：Prometheus schema 和 metrics disabled 测试。
- [ ] 将通知发送委托给 Notification Router。
  - 相关文件：`monitor/notification_service.py`、`monitor/notification_policy.py`。
  - 完成证据：failover、重试、恢复和渠道失败测试。
- [ ] 保留 `MonitorRuntimeService` 兼容外壳，确保旧调用者不直接感知内部移动。
  - 完成证据：现有 `tests/test_runtime_service.py` 全部通过。

#### M6：统一 CLI

- [ ] 新增统一 CLI 入口和一级命令组。
  - 相关位置：`monitor/cli/main.py` 或等价入口。
  - 完成证据：`monitor --help` 及各命令 `--help` 测试。
- [ ] 实现 `status`、`health`、`node`、`notify`、`alert`、`config` 命令。
  - 完成证据：命令调用 `QueryService`/`ControlService` 的测试。
- [ ] 实现统一文本输出、`--json` 输出和退出码。
  - 完成证据：输出 schema、snapshot tests 和错误退出码测试。
- [ ] 将 `monitor.agent`、`monitor.dashboard`、`monitor.hub` 等旧入口改为兼容包装器。
  - 完成证据：旧命令 smoke 和弃用说明。
- [ ] 更新 README、CLI 手册和错误码表。
  - 完成证据：文档链接和命令示例检查。

#### M7：安装、更新与回滚

- [ ] 将 `monitor.doctor` 的只读检查能力整理为 Preflight Checker。
  - 完成证据：doctor JSON schema 和无写入测试。
- [ ] 将 `monitor.init_config` 的生成能力整理为 Install Planner/Installer。
  - 完成证据：`InstallPlan`、dry-run、重复执行和覆盖保护测试。
- [ ] 将 `monitor.config_migrate` 整理为独立 Migration Service。
  - 完成证据：schema 版本、脱敏 diff、备份和失败不写入测试。
- [ ] 新增 Update Manager 和 Rollback Manager。
  - 相关位置：`monitor/install/updater.py`、`rollback.py` 或等价 Module。
  - 完成证据：版本目录、备份、健康检查失败回滚测试。
- [ ] 保留 `config.yaml`、history、events 和 logs，禁止更新流程默认删除用户数据。
  - 完成证据：升级/卸载数据保留测试。
- [ ] 增加 `monitor install/update` CLI 包装和安装升级手册。
  - 完成证据：CLI、文档和 release smoke。

#### M8-M9：文档、验收与发布

- [ ] 新增 `docs/user/` 用户手册目录。
  - 完成证据：quickstart、安装、配置、CLI、通知、Bridge、升级、回滚和排错章节。
- [ ] 新增 `docs/technical/` 技术手册目录。
  - 完成证据：架构、Runtime、采集、训练、告警、通知、节点协议、Command/Query、配置和测试章节。
- [ ] 新增 `docs/operations/` 运维手册目录。
  - 完成证据：部署、安全、systemd、备份、升级回滚和监控自身章节。
- [ ] 更新 README、兼容性矩阵和 release checklist。
  - 完成证据：文档测试和示例配置解析。
- [ ] 完成至少两个 Agent 的多节点验收。
  - 完成证据：Controller 输出、节点故障和恢复记录。
- [ ] 完成通知、控制、安全、安装、升级、回滚和文档演练。
  - 完成证据：M9 产品化验收报告。
- [ ] 生成发布说明，包含版本、迁移、已知限制、兼容性和回滚步骤。
  - 完成证据：发布产物检查和 release candidate 记录。

#### 文件改造 Checklist 完成规则

- [ ] 每个文件改造项均标注实际状态：`Planned`、`In Progress`、`Blocked`、`Done` 或 `Deferred`。
- [ ] 每个 `Done` 项均链接到代码、测试、文档或真实环境证据。
- [ ] 每个新增公开 Interface 均有调用方、错误模式、权限、超时和测试说明。
- [ ] 每次跨文件迁移均保留兼容包装器或记录明确的迁移破坏性变更。
- [ ] 完成 M5/M7 等高风险迁移前，已有回滚方案和故障注入测试。
- [ ] 完成 M9 前，所有 M0-M8 的阻塞项已解除或有正式延期决策。

- 当前 M2-M3 回归基线：核心测试 228 passed，企业微信 Bridge 测试 13 passed；M3-T4 的本地 Hub 测试证据保持有效，真实多节点/Linux 环境仍按计划保持 Blocked。
- M4 本地实现闭环已完成：TrainingStatus、两类 Probe、配置模式、CollectionResult、Runtime/API/CLI/Dashboard 展示、completed/stalled/failed 规则和通知模板均有测试证据；真实训练 workload、通知 sandbox 和端到端 recovery 仍 Blocked。
- `GPUCollector.collect_sample` 已将 `ProcessTrainingProbe` 结果写入 `CollectionResult` 的 `training` 字段；Runtime snapshot 通过 sample 暴露训练状态。
- M4-T4 已新增 Dashboard Training Status 卡片，显示 training.status/source；Dashboard tests 24 passed。- 新增 `monitor/training_probes.py`：`ProcessTrainingProbe` 根据 process IDs 识别 RUNNING/NO_JOB；`FilesystemTrainingProbe` 根据 heartbeat/checkpoint mtime 识别 RUNNING/UNKNOWN。
- `tests/test_training_probe.py` 当前 3 passed；尚未接入 CollectionResult、Runtime、告警和通知。
- 新增不可变 `TrainingStatus`、`TrainingProbeRequest` 和 `TrainingProbe` Protocol，状态模型支持 NO_JOB/RUNNING/SUSPECTED_STALLED/COMPLETED/FAILED/UNKNOWN；模型测试 2 passed。



- 新增 `docs/technical/node-protocol-api.md`，冻结 health/status/history/events/command 的现有兼容字段、错误类别、版本与安全规则。
- 新增 `tests/test_node_client_contract.py`，覆盖 HttpNodeClient 对 HTTP auth/timeout/invalid response 错误 payload 的分类、统一 command 返回和 request ID；Node/Hub/Client contract tests 29 passed。
- M3-T4 已完成本地证据：DeadlineNodeAggregator 并发收集、总体 deadline、TIMEOUT 保留、one-node-down/SSRF 测试通过（Hub tests 25 passed）；真实 transport/staging 仍不作为本地 Done 的替代。

至少一个兼容周期内保留：

```bash
python -m monitor.agent
python -m monitor.dashboard
python -m monitor.hub
python -m monitor.doctor
python -m monitor.init_config
python -m monitor.config_migrate
```

旧入口内部转发到新 Module，并输出清晰的弃用提示（如适用）。

### 14.2 HTTP 兼容

- 现有路径保留；
- 新字段只做向后兼容添加；
- 新 Command API 与旧控制路径并存迁移；
- 认证收紧属于有意安全变更，必须在兼容性文档和升级检查中明确。

### 14.3 配置兼容

- 旧字段继续读取；
- 新字段提供安全默认值；
- 缺失授权不恢复匿名放行；
- 迁移必须可预览、可备份、可回滚；
- 未知字段按既有策略保留并警告。

### M9-T3 本地安全验收（2026-09-26）

- Dashboard/Hub/config/control 安全负向矩阵 72 passed，Bridge 安全负向矩阵 13 passed。
- 覆盖缺 token、错误 token、空白 Bridge allowlist、非法 Hub URL、未知命令、非法 payload、request ID/actor 缺失和敏感字段脱敏。
- 真实网络边界、企业微信 sandbox 和多 Agent 安全验收仍 Blocked。


### M0-M1 实施记录（2026-09-09）

- 已完成本地代码和契约收口：Dashboard Bearer 严格解析与 `WWW-Authenticate`、Hub Token fail-closed、节点 URL/timeout 校验、Bridge 默认拒绝、CLI argv 注入和配置端口/有限值校验。
- 已新增技术契约：`docs/technical/http-interface.md`、`docs/technical/configuration-schema.md`、`docs/technical/cli-interface.md`。
- 已验证：Windows 本地核心测试 204 passed、Bridge 测试 12 passed、文档测试 7 passed、`py_compile`、CLI help、doctor JSON 和 migration dry-run。
- WSL2 预检已确认 Ubuntu-22.04、Python 3.10.12、systemd 可用、`nvidia-smi` 可访问 RTX 5070 Ti；由于 WSL 缺少可用的 `python3.10-venv`/`pip` 安装链，本轮 WSL pytest 未完成。
- 未完成证据：真实 Linux/NVIDIA/systemd staging smoke、24 小时 history/event 运行、DCGM、高级 telemetry、发布归档 secret scan 和真实企业微信 sandbox。
- 因此 `milestones.md` 中 M0/M1 标记为 `Done (local)`，不代表真实目标机验收完成。


里程碑只有同时满足以下条件才能标记 `Done`：

1. 代码产出已合并到目标分支或形成明确的可审查变更；
2. 对应 checklist 全部完成或有正式延期决策；
3. 单元/契约/集成测试达到该里程碑要求；
4. 相关 Interface、配置和兼容性文档已更新；
5. 安全边界和数据保留要求已验证；
6. 失败或回滚路径已测试，或明确记录真实环境尚未覆盖；
7. 证据位置和 `verified_at` 已填写。

## 16. 第一轮实施优先级

### Loop 执行契约

M2-M9 的细粒度任务、依赖、状态、测试、真实环境阻塞条件与 loop 停止条件统一维护在 [`implementation-plan.md`](implementation-plan.md)。后续每轮 loop 只执行该计划中一个依赖满足的任务，并在完成后同步更新本规格和 `milestones.md`；不得以本地测试代替计划中明确标记的真实环境证据。

### M3-T2 实施记录（2026-09-26）

- 新增 `monitor/node_client.py`：`HttpNodeClient` 和 `ScriptedNodeClient`。
- `HttpNodeClient` 拉取 `/api/health` 和 `/api/status`，分类 `UNREACHABLE`、`NODE_ERROR` 和 `INVALID_RESPONSE`。
- `NodeStatus` 序列化不包含节点 Token。
- 新增 `NodeAggregator`：按 NodeClient 收集多个版本化 NodeStatus，保留节点顺序并保留单节点 TIMEOUT/不可达错误，不因一个节点失败丢弃其他节点；Hub tests 22 passed。



- 新增 `monitor/commands_cli.py`，提供统一 CLI 的初始命令组：`status`、`health`、`events`、`notify`、`alert` 和 `config`。
- 当前 CLI 通过 `RuntimeQueryService` 和 `RuntimeControlService` 访问既有 Runtime，不复制告警/通知业务逻辑。
- `--json` 提供结构化输出；`config validate` 通过加载配置完成校验，`config reload` 使用 Command facade。
- 已新增 `tests/test_commands_cli.py` 覆盖 status、notify、alert 拒绝、events、config validate 和 node list/target 参数；`install`、`update` 命令组、稳定退出码与旧入口弃用提示仍待 M6 收口。
- 用户手册已补充 `installation.md`、`cli.md`、`troubleshooting.md`、`rollback.md`；文档 tests 7 passed。真实安装/升级/rollback 演练仍由 M7/M9 staging 任务负责并保持 Blocked。

- 新增 `monitor/commands.py`：定义不可变 `Command`、`CommandResult` 以及 `ControlService`/`QueryService` Protocol。
- 新增 `monitor/control_service.py`：以兼容 facade 方式把通知开关、测试通知、告警 ack/silence、配置 reload 映射到现有 `MonitorRuntimeService` 单写者入口；未知命令默认拒绝。
- 新增 `tests/test_control_service.py`：覆盖命令映射、未知命令拒绝和快照查询。
- Dashboard 的配置 preview、config apply、profile preview 和 profile apply 路由均已接入 Command facade 的迁移检查点，并继续调用既有 `config_edit` 实现以保持现有响应兼容；Hub、Bridge 和 CLI 仍待迁移。
- M2-T6 已标记 Blocked：Dashboard/CLI 当前作用于本地 Runtime，而 Hub/Bridge 作用于已配置远程节点；要验证同一目标、同一 actor 和同一 `alert.silence` 的四入口等价性，需要至少两个可控 Agent 的集成环境，不能以当前单进程单元测试伪造完成。
- Hub ack/silence 路由现在接受或生成 `X-Request-ID` 并在响应和结构化日志中回传，为受限远程告警控制提供端到端关联；完整 Hub ControlService 迁移仍待完成。
- M2-T6 已标记 Blocked：Dashboard/CLI 当前作用于本地 Runtime，而 Hub/Bridge 作用于已配置远程节点；要验证同一目标、同一 actor 和同一 `alert.silence` 的四入口等价性，需要至少两个可控 Agent 的集成环境，不能以当前单进程单元测试伪造完成。


建议第一轮只实施 M0、M1 和 M2 的最小闭环：

1. 清理并确认当前工作树基线；
2. 冻结 Dashboard、Hub、Bridge 和配置契约；
3. 新增统一 `Command`、`CommandResult`、`ControlService`、`QueryService`；
4. 迁移一个 Dashboard 写接口、一个 Hub 命令和一个 Bridge 命令；
5. 验证三入口结果、授权、request ID 和单写者行为一致；
6. 更新技术手册和里程碑证据。

在 M2 的 Interface 没有稳定前，不建议同时大规模重构 Runtime、引入训练探针或实现完整更新器。

## 17. 最终验收门槛

最终产品化验收必须证明：

- 两个或以上 Agent 可被 Controller 监控；
- GPU、CPU、内存、进程和训练状态可查询；
- 告警、恢复、cooldown、ack、silence 和 failover 正常；
- Dashboard、CLI、企业微信使用统一命令语义；
- 未授权请求默认拒绝；
- 不存在任意 shell、URL、配置路径或批量危险操作；
- 安装、升级、迁移、健康检查和回滚可重复执行；
- 用户配置、历史、事件和日志不会被默认删除；
- 用户、技术和运维手册均可独立完成对应任务；
- 发布候选版本具备完整测试、兼容性、迁移和回滚记录。
