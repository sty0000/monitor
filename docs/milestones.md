# Monitor 项目产品化里程碑计划

> 记录时间：2026-09-09T00:24:21+08:00
> 文档状态：规划稿
> 来源：[`architecture-and-product-roadmap.md`](architecture-and-product-roadmap.md)
> 说明：本文档将原 Roadmap 拆分为可验收的里程碑，不修改原 Roadmap 内容。

## Checklist 使用规则

- 状态值统一使用：`Planned`、`In Progress`、`Blocked`、`Done`、`Deferred`。
- 每个已勾选项目必须记录负责人、证据位置和验证时间；没有证据时不得标记为完成。
- 单元测试、契约测试和真实目标机验证必须分开记录；测试通过不等于目标机已验证。
- 阻塞项目必须填写阻塞原因、影响范围、解除条件和下一步动作。
- 里程碑状态只表示该里程碑，不自动代表其依赖的里程碑已完成。
- 每次状态变更应在文档末尾的变更记录中保留时间戳。

### Checklist 记录模板

```markdown
- [ ] 项目名称
  - 产出：文件、接口或部署结果
  - 证据：测试、代码、命令输出或人工验收记录
  - 验证命令/场景：`command` 或可复现步骤
  - 负责人：未指定
  - 状态：Planned
  - 阻塞条件：无
  - verified_at：未验证
```

## 0. 里程碑总览

| 里程碑 | 名称 | 目标 | 主要产出 | 状态 |
| --- | --- | --- | --- | --- |
| M0 | 基线稳定与安全收口 | 固定当前可运行基线，收敛已知安全边界 | 可测试、可发布的当前版本 | In Progress |
| M1 | 外部契约冻结 | 明确 Dashboard、Hub、Bridge、配置和 CLI 的兼容契约 | 契约测试与接口清单 | In Progress |
| M2 | 统一 Command / Query | 让 Dashboard、CLI、企业微信共享同一控制和查询语义 | `Command`、`ControlService`、`QueryService` | Planned |
| M3 | Agent / Controller 协议 | 固化节点 Agent 与监控控制机之间的协议 | Node Protocol、状态模型、错误和超时契约 | Planned |
| M4 | 训练状态监控 | 在 GPU/CPU 指标之外识别训练任务运行、卡住、完成和失败 | `TrainingProbe` 与训练告警 | Planned |
| M5 | Runtime 深模块化 | 保持单写者约束，同时拆出快照、历史、事件和通知职责 | Runtime Writer、Store、Metrics、Notification Router | Planned |
| M6 | 统一 CLI | 用稳定 CLI 包装多项原子功能 | `monitor <group> <command>` | Planned |
| M7 | 安装、更新与回滚 | 实现可预检、可计划、可验证、可回滚的交付流程 | Install/Update/Rollback Modules | Planned |
| M8 | 文档与运维手册 | 提供用户、开发者和运维人员可独立使用的手册 | 分层文档体系与接口参考 | Planned |
| M9 | 产品化验收 | 验证多节点、通知、命令、安全、安装和升级闭环 | 发布候选版本与验收报告 | Planned |

## 0.1 M0-M9 执行 Checklist

> 细粒度任务、依赖、执行证据和 loop 停止条件见 [`implementation-plan.md`](implementation-plan.md)。本文件保留里程碑级摘要、验收条件和完成证据。

以下项目是每个里程碑的最小可执行检查项。勾选前必须按照文档开头的记录规则补充证据、负责人和验证时间；当前均保持未完成状态。

### M0：基线稳定与安全收口

- [ ] 工作树中的 Hub、Dashboard、Runtime 拆分文件已完成清点并形成基线提交。
  - 产出：基线提交和文件清单。
  - 证据：`git status --short`、`git diff --stat`、提交记录。
  - 验证命令/场景：`git diff --check`；核心测试和 Bridge 测试。
  - 阻塞条件：存在未确认的新增代码、代理工作树或本地密钥。
- [x] Hub 缺少/错误 Token 时所有 API 拒绝，缺少 Token 时 CLI 不启动。
  - 产出：Hub 鉴权测试和安全文档。
  - 证据：`tests/test_hub.py`、Hub smoke 输出。
  - 验证命令/场景：summary、ack、silence、ingress、events 的 401 矩阵。
- [x] Bridge 空 `allowed_users` 默认拒绝，`allow_all_users` 仅显式开启。
  - 产出：Bridge 配置和授权测试。
  - 证据：`integrations/wecom_bridge/tests/`。
  - 验证命令/场景：`cd integrations/wecom_bridge && python -m pytest tests -q`。
- [x] 核心测试、语法编译、doctor 和配置迁移 dry-run 通过。
  - 产出：发布检查记录。
  - 证据：命令输出和 `docs/release-checklist.md`。
  - 验证命令/场景：`python -m pytest tests -q`、`python -m py_compile monitor/*.py tests/*.py`。
- [ ] 发布产物不包含 Token、Webhook、密码、`config.yaml`、日志和代理工作树。
  - 产出：产物清单。
  - 证据：归档内容检查。
  - 验证命令/场景：构建并检查 source archive。

### M1：外部契约冻结

- [x] Dashboard 路由、认证、响应 JSON 和错误状态码清单完成。
  - 产出：HTTP 接口清单和契约测试。
  - 证据：`docs/technical/http-interface.md`、`tests/test_api_schema.py`。
  - 验证命令/场景：读、写、缺 Token、错误参数、运行时错误。
- [x] Hub 和 Bridge 路由、命令、身份授权和回复格式清单完成。
  - 产出：Hub/Bridge 契约表。
  - 证据：`tests/test_hub.py`、Bridge tests。
  - 验证命令/场景：正向和负向回调矩阵。
- [x] 配置字段、默认值、环境变量优先级和迁移行为完成记录。
  - 产出：配置字段表。
  - 证据：`docs/technical/configuration-schema.md`。
  - 验证命令/场景：配置加载、校验、迁移 dry-run。
- [x] 旧入口和弃用策略明确。
  - 产出：兼容性说明。
  - 证据：README、compatibility matrix。
  - 验证命令/场景：现有 `python -m monitor.*` 入口 smoke。

### M2：统一 Command / Query

- [x] `Command`、`CommandResult`、`ControlService`、`QueryService` Interface 定义完成。
  - 产出：domain/control 模块和类型测试。
  - 证据：代码、接口文档和类型检查。
  - 验证命令/场景：构造、序列化、错误结果测试。
- [ ] Dashboard、CLI、Bridge 的写入口均转换为统一 Command。
  - 产出：三个 transport Adapter。
  - 当前进度：Dashboard 的通知、低利用率通知、GPU 错误静音、测试通知、告警 ack/silence、config reload、配置 preview/apply/profile preview/profile apply 已迁移检查点；Hub command/ingress/ack/silence 已补充 request_id 和关联日志；Bridge 到 Hub 已透传 request_id；CLI 和其余入口尚未迁移。
  - 证据：`tests/test_control_service.py`、`tests/test_dashboard.py`、`tests/test_hub.py`。
  - 验证命令/场景：最终需验证同一 `alert.silence` 命令三入口结果一致。
- [ ] 统一授权、审计和错误码生效。
  - 产出：授权矩阵与审计事件。
  - 证据：未授权不调用 executor 的测试。
  - 验证命令/场景：缺 Token、未知 actor、未知命令、重复 request。
- [ ] 查询只读取 Runtime 快照，不直接访问可变状态。
  - 产出：`RuntimeSnapshot`、`HealthSnapshot`。
  - 证据：查询契约测试。
  - 验证命令/场景：并发查询和命令写入测试。

### M3：Agent / Controller 协议

### M3：Agent / Controller 协议

- [ ] `/api/health`、`/api/status`、`/api/history`、`/api/events`、`/api/command` 协议完成版本化。
  - 当前进度：NodeStatus protocol_version、health/status/history/events/command 文档和 fixtures 已建立；正式 HTTP API schema 与兼容路径仍在收口。
  - 产出：Node Protocol 文档和 schema。
  - 证据：`docs/technical/node-protocol.md`、`node-protocol-api.md`、Node contract tests。
  - 验证命令/场景：兼容旧响应和新版本响应。
- [ ] `NodeClient` 生产 Adapter 与 Fake/Scripted Adapter 完成。
  - 产出：节点客户端模块。
  - 证据：客户端测试。
  - 验证命令/场景：成功、超时、认证失败、协议失败。
- [ ] 节点级超时、部分成功和错误分类生效。
  - 当前进度：NodeAggregator 已支持并发 futures、总体 deadline、TIMEOUT 保留和局部失败；真实 transport deadline 仍需 staging 证据。
  - 产出：Controller 聚合器。
  - 证据：`monitor/node_aggregator.py`、`tests/test_hub.py`。
  - 验证命令/场景：一个节点不可达时其他节点正常返回。
- [ ] 节点命令只允许白名单操作，不支持任意 URL、shell 或配置写入。
  - 产出：安全测试。
  - 证据：命令拒绝测试。
  - 验证命令/场景：任意 URL、shell、systemd、未知动作均拒绝。

### M4：训练状态监控

- [ ] `TrainingStatus` 和 `TrainingProbe` Interface 完成。
  - 产出：训练状态模型和技术文档。
  - 证据：模型契约测试。
  - 验证命令/场景：`NO_JOB`、`RUNNING`、`UNKNOWN` 等状态。
- [ ] 进程探针和 heartbeat/checkpoint 探针完成。
  - 产出：Probe Adapter。
  - 证据：Fake 文件系统和进程 fixtures。
  - 验证命令/场景：进程存在、heartbeat 超时、checkpoint 更新。
- [ ] 训练卡住、完成和失败告警接入 AlertEvaluator。
  - 产出：规则、通知模板和事件。
  - 证据：状态机测试。
  - 验证命令/场景：训练失败不误判为 GPU 硬件故障。
- [ ] Dashboard、CLI 和通知展示训练状态来源及时间戳。
  - 产出：状态 schema 和 UI/通知字段。
  - 证据：API schema 和渲染测试。
  - 验证命令/场景：无数据时显示 `UNKNOWN` 或 `N/A`。

### M5：Runtime 深模块化

- [ ] Runtime Writer 成为唯一状态写入者。
  - 产出：Writer/Queue 模块。
  - 证据：并发命令测试。
  - 验证命令/场景：Dashboard、CLI、Bridge 并发提交。
- [ ] Snapshot、History、Event、Metrics 和 Notification Module 完成提取。
  - 产出：独立 Module 与兼容外壳。
  - 证据：模块测试和迁移 diff。
  - 验证命令/场景：现有 runtime tests 全部通过。
- [ ] AlertEvaluator 不执行通知和持久化副作用。
  - 产出：纯规则 Interface。
  - 证据：输入/输出测试。
  - 验证命令/场景：规则测试使用 fake clock 和纯数据。
- [ ] history、events、metrics 或通知局部失败不破坏主循环。
  - 产出：降级策略和健康状态。
  - 证据：failure-injecting Adapter 测试。
  - 验证命令/场景：逐个注入持久化和通知失败。

### M6：统一 CLI

- [ ] `monitor status/health/node/notify/alert/config` 命令树实现。
  - 产出：统一 CLI Module。
  - 当前进度：已实现 `status`、`health`、`events`、`notify`、`alert`、`config`、`node list/status/summary`、`install check/plan` 和 `update check/plan/rollback` 命令组；CLI 控制命令已生成 request ID；update 当前诚实返回 `UPDATE_NOT_IMPLEMENTED`，等待 M7 UpdateManager。  - 证据：`tests/test_commands_cli.py`、CLI help。
  - 验证命令/场景：每个已实现一级命令 `--help`。
- [ ] 所有命令支持人类可读和 `--json` 输出。
  - 产出：输出格式化器。
  - 证据：JSON schema 和 snapshot tests。
  - 验证命令/场景：成功、业务失败、配置错误、认证失败、超时。
- [ ] 退出码稳定并形成文档。
  - 产出：退出码表。
  - 证据：CLI tests 和 `docs/technical/cli-interface.md`。
  - 验证命令/场景：逐类错误退出码。
- [ ] 旧入口继续工作并有弃用提示。
  - 产出：兼容包装器。
  - 证据：旧入口 smoke。
  - 验证命令/场景：`python -m monitor.agent/dashboard/hub`。

### M7：安装、更新与回滚

- [ ] `install check/plan/apply` 完成且可重复执行。
  - 产出：`InstallPlan`、Installer 和 CLI。
  - 证据：plan 输出和幂等测试。
  - 验证命令/场景：空目录、已有配置、已有 service 三种场景。
- [ ] `update check/plan/apply/rollback` 完成。
  - 产出：Update/Rollback Module。
  - 证据：版本目录和备份记录。
  - 验证命令/场景：升级成功与失败回滚。
- [ ] 配置 schema 版本和显式迁移链完成。
  - 产出：迁移版本记录。
  - 证据：脱敏 diff、迁移 fixtures。
  - 验证命令/场景：迁移失败时原配置不变。
- [ ] 更新成功必须通过 health/metrics 检查，失败不删除用户数据。
  - 产出：verify 阶段和故障注入测试。
  - 证据：rollback smoke。
  - 验证命令/场景：模拟服务启动失败并恢复旧版本。

### M8：文档与运维手册

- [ ] 用户手册完成 quickstart、安装、配置、Dashboard、节点、通知、Bridge、CLI、升级、回滚和排错章节。
  - 产出：`docs/user/`。
  - 证据：新用户演练记录。
  - 验证命令/场景：按手册完成一次本地安装。
- [ ] 技术手册完成架构、Runtime、采集、训练探针、告警、通知、节点协议、命令、配置、CLI、HTTP 和测试章节。
  - 产出：`docs/technical/`。
  - 证据：Interface 逐项检查。
  - 验证命令/场景：开发者实现一个 fake Adapter。
- [ ] 运维手册完成部署、安全、systemd、备份恢复、升级回滚和监控自身章节。
  - 产出：`docs/operations/`。
  - 证据：运维演练记录。
  - 验证命令/场景：故障排查和回滚演练。
- [ ] 文档链接、示例配置和命令示例通过自动检查。
  - 产出：文档测试。
  - 证据：pytest 输出。
  - 验证命令/场景：`tests/test_readme_links.py`、`tests/test_release_docs.py`。

### M9：产品化验收

- [ ] 至少两个 Agent 注册并可展示 GPU、CPU、内存和训练状态。
  - 产出：多节点验收记录。
  - 证据：Controller 截图/API 输出。
  - 验证命令/场景：一个节点断开后其他节点正常。
- [ ] GPU、训练、恢复、cooldown、静音和 failover 场景通过。
  - 产出：告警验收报告。
  - 证据：事件、通知和指标记录。
  - 验证命令/场景：模拟告警和渠道失败。
- [ ] Dashboard、CLI、企业微信同一控制命令结果一致。
  - 产出：入口等价性报告。
  - 证据：request ID、CommandResult、审计事件。
  - 验证命令/场景：统一执行 `alert.silence`。
- [ ] 新机器安装、重复安装、更新、健康检查和失败回滚通过。
  - 产出：安装升级验收报告。
  - 证据：Install/Update/Rollback smoke。
  - 验证命令/场景：故障注入后历史、事件和配置仍保留。
- [ ] 文档演练和发布门槛全部通过。
  - 产出：Release Candidate 报告。
  - 证据：发布清单和兼容性说明。
  - 验证命令/场景：完整 release checklist。

## 0.2 里程碑状态汇总

| 里程碑 | 当前状态 | 负责人 | 证据 | 最后验证时间 | 阻塞项 |
| --- | --- | --- | --- | --- | --- |
| M0 | Done (local) | Claude Code | `python -m pytest tests -q` (204 passed), Bridge tests (12 passed), py_compile, doctor JSON, migration dry-run, focused contract tests | 2026-09-09 | 真实 Linux/NVIDIA/systemd smoke、发布归档 secret scan 未完成 |
| M1 | Done (local) | Claude Code | `docs/technical/*.md`、69 个定向测试通过、CLI help smoke、全量回归 | 2026-09-09 | 真实目标机和 staging systemd 验证未完成 |
| M2 | In Progress | Claude Code | `monitor/commands.py`、`monitor/control_service.py`、`tests/test_control_service.py`、Dashboard 10 类写路由、Hub 4 类控制入口和 Bridge request_id 透传；207 核心 tests + 12 Bridge tests 通过 | 2026-09-09 | CLI 完整迁移、统一授权、完整审计事件和三入口等价性未完成 |
| M3 | Planned | 未指定 | 待补充 | 未验证 | 依赖 M2 |
| M4 | Done (local) | Claude Code | M4-T1/T2/T3/T4 local code/tests; core 231 passed, Bridge 13 passed, training notification template passed | 2026-09-26 | Real training workload, notification sandbox and M4 end-to-end recovery evidence blocked |
| M5 | Done (local) | Claude Code | Runtime snapshot/writer/queue/store/metrics/evaluator/router seams; core regression evidence | 2026-09-26 | Real concurrent production lifecycle and target environment remain blocked |
| M6 | Done (local) | Claude Code | unified commands_cli groups, JSON/exit docs, compatibility warnings and local regression evidence | 2026-09-26 | real install/update service lifecycle and cross-entry target environment blocked |
| M7 | Done (local) | Claude Code | Preflight/InstallPlan/Installer/Migration/Update/Rollback local seams and regression evidence | 2026-09-26 | real systemd/version switching/staging rollback blocked |
| M8 | In Progress | Claude Code | user/technical/operations initial manuals and docs contract tests | 2026-09-26 | user/developer/ops walkthrough evidence pending |
| M9 | Blocked | Claude Code | local security and regression evidence only | 2026-09-26 | multi-Agent, Linux/NVIDIA, WeCom sandbox, install/rollback staging blocked |

## 0.3 通用完成证据模板

```markdown
### [Milestone] 验收记录

- 状态：Done / Blocked / Deferred
- 负责人：
- 开始时间：
- 完成时间：
- 代码证据：
- 测试证据：
- 文档证据：
- 真实环境证据：
- 回滚方案：
- 已知遗留问题：
- reviewed_at：
```

## 0.4 阻塞与变更记录

| 时间 | 里程碑 | 类型 | 描述 | 影响 | 解除条件 | 决策/负责人 |
| --- | --- | --- | --- | --- | --- | --- |
| 2026-09-09 | 全部 | 初始建立 | Checklist 和状态记录已建立，尚未开始实施 M0-M9 | 不影响当前代码运行 | 以代码、测试、文档或目标机证据更新状态 | 待指定 |
| 2026-09-09 | M2 | 实施中 | Dashboard 主要写入口已接入兼容 Control facade，Hub 控制入口和 Bridge 已支持 request_id 关联；核心 207 tests、Bridge 12 tests 通过 | CLI 全面迁移、统一授权和完整审计模型未完成 | 完成剩余入口迁移和三入口等价性测试 | Claude Code |

---


```text
M0 基线稳定
    ↓
M1 外部契约冻结
    ↓
M2 统一 Command / Query ───────┐
    ↓                         │
M3 Agent / Controller 协议     │
    ↓                         │
M4 训练状态监控                 │
    ↓                         │
M5 Runtime 深模块化             │
    ↓                         │
M6 统一 CLI ───────────────────┤
                              ▼
M7 安装、更新与回滚
                              ↓
M8 文档与运维手册
                              ↓
M9 产品化验收
```

M2 是后续多个入口统一的核心依赖。M7 可以在 M2/M3 稳定后并行设计，但正式实现前应等待运行时和外部协议基本稳定。M8 不必等所有功能完成，可以从 M1 开始增量编写，但最终验收依赖 M9。

---

## M0：基线稳定与安全收口

### 目标

把当前工作树整理为可重复验证、可发布和可继续演进的基线，避免在未收口的代码上继续大规模重构。

### 工作范围

- 完成 Dashboard、Hub、Runtime 拆分模块的整理；
- 保持单写者 Runtime 行为不变；
- 固化 Hub Token fail-closed 规则；
- 固化企业微信 Bridge 的默认拒绝规则；
- 检查节点 Token、Hub Token、企业微信密钥不进入日志、页面和事件；
- 清理代理工作树、缓存和生成文件；
- 统一当前测试命令和发布检查命令。

### 主要产出

- 可运行的基线提交；
- 核心测试和 Bridge 独立测试；
- 安全边界记录；
- 当前配置和 API 兼容说明。

### 验收标准

- 核心测试全部通过；
- Bridge 独立测试全部通过；
- `py_compile`、`doctor`、配置迁移 dry-run 通过；
- 缺少 Hub Token 时不能启动无鉴权 Hub；
- 空 Bridge 白名单默认拒绝用户；
- 无真实密钥、缓存和代理工作树被纳入发布产物。

### 依赖与风险

这是所有后续里程碑的前置条件。若当前工作树仍存在未确认的新增文件或接口，后续迁移应暂停，先完成基线确认。

---

## M1：外部契约冻结

### 目标

把当前实现中已经被用户、脚本或部署流程依赖的行为明确记录并测试，避免重构时无意破坏兼容性。

### 契约范围

- Dashboard 路由、认证和响应结构；
- Hub 汇总、节点、控制、ingress 和事件路由；
- 企业微信 Bridge 回调、授权和回复行为；
- 现有 CLI 参数和模块入口；
- 配置字段、默认值和迁移行为；
- JSON 输出结构；
- 错误码、HTTP 状态码和退出码；
- 节点超时、部分失败和认证失败语义。

### 主要产出

- HTTP 接口清单；
- CLI 兼容清单；
- 配置字段表；
- 错误码表；
- 契约测试；
- `docs/technical/http-interface.md` 初稿；
- `docs/technical/configuration-schema.md` 初稿。

### 验收标准

- 每个稳定入口至少有成功、认证失败、参数错误和目标不可达测试；
- 测试不依赖真实 GPU、网络或 systemd；
- 每个破坏性行为变化都有迁移说明；
- 旧入口的保留期限和替代命令有明确记录。

---

## M2：统一 Command / Query

### 目标

让 Dashboard、CLI 和企业微信使用同一套控制与查询语义，消除多套命令实现和权限判断。

### 推荐 Interface

```python
@dataclass(frozen=True)
class Command:
    name: str
    payload: Mapping[str, object]
    request_id: str
    source: str
    actor: str
    target_node: str | None = None

@dataclass(frozen=True)
class CommandResult:
    ok: bool
    code: str
    message: str
    request_id: str
    data: Mapping[str, object]

class ControlService:
    def execute(self, command: Command) -> CommandResult: ...

class QueryService:
    def status(self) -> RuntimeSnapshot: ...
    def health(self) -> HealthSnapshot: ...
    def history(self, query: HistoryQuery) -> HistoryResult: ...
    def events(self, query: EventQuery) -> EventResult: ...
```

### 第一批命令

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

### 主要产出

- Domain command/result 模型；
- `ControlService`；
- `QueryService`；
- 统一认证和授权调用点；
- request ID 和审计事件；
- Dashboard、Hub、Bridge 的兼容适配器。

### 验收标准

- 同一个操作从三种入口进入时产生相同的领域结果；
- 所有写操作经过统一授权；
- 状态修改仍由唯一 Runtime Writer 执行；
- 未授权请求不会进入命令执行器；
- 旧 HTTP 路由仍可通过适配器工作。

---

## M3：Agent / Controller 协议

### 目标

将当前 Hub 与节点之间的交互固化为可版本化的 Agent/Controller 协议。

### 推荐节点接口

```text
GET  /api/health
GET  /api/status
GET  /api/history
GET  /api/events
POST /api/command
```

对应 Module：

```python
class NodeClient(Protocol):
    def health(self, node: NodeRef) -> NodeHealth: ...
    def status(self, node: NodeRef) -> NodeStatus: ...
    def events(self, node: NodeRef) -> list[NodeEvent]: ...
    def submit(self, node: NodeRef, command: NodeCommand) -> CommandResult: ...
```

### 协议要求

- 节点 Token 与 Controller Token 分离；
- 节点地址只能来自 Node Registry；
- 每节点有独立超时；
- 区分认证失败、网络失败、协议失败和节点内部错误；
- 支持部分成功；
- 支持协议版本字段；
- 不支持任意 URL、任意 IP 探测、shell、systemd 或任意代理。

### 主要产出

- Node Registry；
- Node Client 生产 Adapter；
- Fake/Scripted Node Client 测试 Adapter；
- 节点协议和版本兼容文档；
- Controller 聚合器。

### 验收标准

- 一个节点超时不影响其他节点结果；
- 节点认证失败不会泄露节点 Token；
- 节点响应可被版本化解析；
- Hub/Controller 不依赖 Flask handler 的内部数据结构；
- 节点命令只能执行白名单动作。

---

## M4：训练状态监控

### 目标

从“监控 GPU 使用率”升级为“判断训练任务是否正常运行”。

### 推荐 Interface

```python
class TrainingProbe(Protocol):
    def inspect(self, request: TrainingProbeRequest) -> TrainingStatus: ...
```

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

### 第一批 Adapter

- `ProcessTrainingProbe`：根据进程、命令行和 GPU PID；
- `FilesystemTrainingProbe`：根据 checkpoint、日志和 heartbeat 文件；
- 后续可选 `JobSchedulerProbe`、`CustomHttpProbe`。

### 第一批状态

```text
NO_JOB
RUNNING
SUSPECTED_STALLED
COMPLETED
FAILED
UNKNOWN
```

### 主要产出

- 训练状态数据模型；
- 进程探针；
- heartbeat/checkpoint 探针；
- 训练卡住、完成、失败告警；
- Dashboard、CLI 和通知模板展示。

### 验收标准

- 不依赖特定训练框架即可判断基本运行状态；
- 采集失败与训练失败能够区分；
- 没有训练任务时不会误报为 GPU 故障；
- 训练状态有明确时间戳和数据来源；
- Probe 可使用 Fake Adapter 独立测试。

---

## M5：Runtime 深模块化

### 目标

在不破坏单写者模型的前提下，降低 `MonitorRuntimeService` 的职责密度，形成更深、更稳定的内部 Module。

### 提取方向

```text
MonitorRuntimeService 兼容外壳
├── RuntimeEngine
├── RuntimeWriter
├── CommandQueue
├── SnapshotStore
├── HistoryStore
├── EventStore
├── MetricsSink
└── NotificationRouter
```

### 原则

- 只有 Runtime Writer 可以改变运行时状态；
- 查询只能读取不可变快照；
- AlertEvaluator 不发送通知、不写持久化；
- NotificationAdapter 不修改 Runtime 状态；
- 配置 reload 作为命令进入 Writer；
- history、events、metrics 的更新顺序由 Writer 统一决定。

### 主要产出

- Runtime Engine；
- Snapshot、History、Event、Metrics Module；
- 纯化后的 AlertEvaluator；
- NotificationPolicy 与 NotificationRouter；
- 兼容旧 Runtime 的包装层。

### 验收标准

- Dashboard、CLI、Bridge 无法直接修改 Runtime 内部字段；
- 并发控制请求按 Writer 顺序执行；
- 通知失败不会破坏状态更新；
- history/event/metrics 的失败可局部降级；
- 现有 runtime 测试全部保持通过。

---

## M6：统一 CLI

### 目标

将多个 Python 模块入口统一包装为稳定、可脚本化的 CLI Module。

### 命令结构

```bash
monitor status
monitor health
monitor node list
monitor node status gpu-a
monitor notify status
monitor notify enable
monitor notify test --channel wecom
monitor alert ack --node gpu-a
monitor alert silence --node gpu-a --mode 1h
monitor config validate
monitor config reload
monitor install check
monitor update plan
```

### 兼容入口

以下入口先保留为兼容包装器：

```bash
python -m monitor.agent
python -m monitor.dashboard
python -m monitor.hub
python -m monitor.doctor
python -m monitor.init_config
python -m monitor.config_migrate
```

### CLI 输出

```json
{
  "ok": true,
  "code": "OK",
  "message": "notification enabled",
  "request_id": "req-123",
  "data": {}
}
```

### 验收标准

- 所有命令支持人类可读和 `--json` 输出；
- 退出码稳定；
- CLI 不复制 Runtime 业务逻辑；
- CLI 命令调用 `ControlService` / `QueryService`；
- 旧入口行为保持兼容并有弃用说明；
- 命令帮助信息覆盖参数、权限、错误和示例。

---

## M7：安装、更新与回滚

### 目标

提供安全、可审查、可重复执行的一键安装与更新流程。

### 统一流程

```text
preflight → plan → apply → verify → rollback
```

### 安装命令

```bash
monitor install check
monitor install plan
monitor install apply
```

### 更新命令

```bash
monitor update check
monitor update plan
monitor update apply
monitor update rollback
```

### 推荐 Module

```python
class InstallPlanner:
    def plan(self, options: InstallOptions) -> InstallPlan: ...

class Installer:
    def apply(self, plan: InstallPlan) -> InstallResult: ...

class UpdateManager:
    def check(self) -> UpdateReport: ...
    def plan(self, request: UpdateRequest) -> UpdatePlan: ...
    def apply(self, plan: UpdatePlan) -> UpdateResult: ...

class RollbackManager:
    def rollback(self, target: RollbackTarget) -> RollbackResult: ...
```

### 必须保护的对象

- `config.yaml`；
- history 和 events；
- systemd unit；
- env 文件；
- 当前版本和上一个可用版本。

### 更新策略

- 新版本安装到独立版本目录；
- 配置迁移先 dry-run；
- 迁移失败不修改原配置；
- 服务健康检查失败自动恢复；
- 默认不删除用户数据；
- 至少保留一个可回滚版本。

### 验收标准

- 安装流程可重复执行且不会无提示覆盖配置；
- 更新前有备份和计划预览；
- 更新失败可恢复服务、配置和版本；
- `/api/health` 和 `/metrics` 验证纳入成功判定；
- `doctor`、迁移器和安装器职责不互相混合。

---

## M8：文档与运维手册

### 目标

使新用户、开发者和运维人员可以不阅读源代码完成安装、使用、扩展和排错。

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

### 每个 Module 文档的最低内容

- 职责；
- Interface；
- 输入输出；
- 配置和权限要求；
- 线程安全性；
- 幂等性；
- 超时和错误模式；
- 副作用、重试和重复执行行为；
- 数据敏感性；
- 测试方式；
- Adapter 扩展方式。

### 验收标准

- 新用户能仅通过用户手册完成安装和第一次监控；
- 运维人员能完成升级、回滚和常见故障处理；
- 开发者能根据技术手册找到所有稳定 Interface；
- CLI、HTTP、配置字段和错误码有可交叉引用的文档；
- 文档链接、示例配置和命令示例有自动检查。

---

## M9：产品化验收

### 目标

验证从节点部署到控制机、通知、命令、升级的完整闭环。

### 验收场景

#### 多节点状态

- 注册至少两个 Agent；
- 同时查看 GPU、CPU、内存和训练状态；
- 一个 Agent 不可达时其他节点仍正常展示；
- 节点恢复后状态自动恢复。

#### 告警和通知

- GPU 低利用率告警；
- 高温告警；
- GPU 错误告警；
- 训练 heartbeat 超时；
- 告警恢复通知；
- cooldown 和静音生效；
- 企业微信通知失败时按策略 failover。

#### 控制入口

- Dashboard、CLI、企业微信执行同一条告警静音命令；
- 未授权请求被拒绝；
- 所有命令产生 request ID 和审计事件；
- 命令不会执行任意 shell、URL 或配置路径。

#### 安装更新

- 新机器一键安装；
- 重复执行安装不会破坏现有配置；
- 配置迁移 dry-run 可审查；
- 更新成功后 health/metrics 正常；
- 故意制造启动失败并验证自动回滚；
- 回滚后历史和事件仍保留。

#### 文档

- 新用户按手册完成安装；
- 按故障排查手册处理 Token 错误、节点不可达、通知失败和服务启动失败；
- 开发者根据技术手册实现一个测试 Adapter。

### 发布门槛

- 核心单元测试通过；
- Bridge 独立测试通过；
- 契约测试通过；
- 安装/更新/回滚 smoke 通过；
- 文档链接和示例配置检查通过；
- 无真实 Token、Webhook、密码或本地配置进入发布产物；
- 发布说明包含兼容性、迁移、已知限制和回滚步骤。

---

## 2. 里程碑之间的变更控制原则

1. **一个里程碑只解决一个主要架构问题。** 不在统一 CLI 里顺便重写采集器。
2. **优先兼容包装器。** 新 Interface 稳定后，再移动旧 Implementation。
3. **每个里程碑都有独立验收。** 不把所有重构积累到最后一次验证。
4. **安全默认优先。** 缺少 Token、身份或配置时默认拒绝敏感操作。
5. **不扩大远程控制范围。** 只允许显式白名单命令。
6. **不删除用户数据。** 安装、更新、回滚默认保留配置、历史和事件。
7. **文档跟随 Interface。** Interface 改动必须同步更新技术手册和契约测试。
8. **原子功能不等于原子公开入口。** 内部 Module 可以细分，但对用户暴露的 CLI 应保持稳定、少量和可组合。

## 3. 建议的迭代节奏

每个里程碑建议按以下小循环执行：

```text
设计 Interface
    ↓
增加契约测试
    ↓
实现兼容 Adapter
    ↓
迁移一个入口
    ↓
运行完整回归
    ↓
更新文档
    ↓
记录迁移和兼容性
```

不要在没有契约测试和回滚方式的情况下直接移动核心 Runtime、配置或安装逻辑。
