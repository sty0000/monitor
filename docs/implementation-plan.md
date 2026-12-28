# M2-M9 执行推进计划

> 状态：Active  
> 维护规则：本文件是 M2-M9 的唯一细粒度执行清单。每轮 loop 仅执行一个依赖满足的任务；完成后同时更新本文件、`modernization-spec.md` 和 `milestones.md`。  
> 证据规则：本地测试、WSL 验证和真实目标机验证分开记录；未取得真实环境证据不得标记目标机任务完成。

## 全局边界

- 保持轻量、单机优先和可选生产集成；不得增加任意 shell、任意 URL、批量配置、完整 RBAC、重前端或本地 TSDB。
- 仅在任务列出的文件范围内修改；接口变化必须有兼容包装器、测试和文档。
- `Blocked` 任务必须写明解除条件；不得以本地模拟代替真实 Linux/NVIDIA/DCGM/systemd/企业微信验收。
- 仅 M2-M9 所有任务完成，或真实环境任务获得用户批准的 `Deferred`，才允许结束 loop。

## 依赖图

```text
M2 Command/Query ─┬─ M3 Node Protocol ─ M4 Training Probes
                 ├─ M5 Runtime Deepening ─ M6 CLI
                 └─ M6 CLI ─ M7 Install/Update/Rollback
M1 ─ M8 Documentation (incremental)
M2-M8 ─ M9 Product Acceptance
```

## M2 — Command/Query 收口

状态：`Blocked`

| ID | 任务 | 文件范围 | 验证 | 状态 |
| --- | --- | --- | --- | --- |
| M2-T1 | 冻结 Command/CommandResult、错误码和 request ID 规则 | `monitor/commands.py`, `control_service.py` | `tests/test_control_service.py` (4 passed) | Done |
| M2-T2 | 迁移 Dashboard 所有写入口并保留旧 HTTP response | `dashboard.py`, dashboard tests | Dashboard command/authorization tests | Done |
| M2-T3 | 迁移 Hub command/ingress/ack/silence 到统一 executor | `hub_app.py`, `hub_command.py`, Hub tests | Hub control route tests (22 passed) | Done |
| M2-T4 | Bridge 以统一 Command 转发并透传 request ID | `integrations/wecom_bridge/` | Bridge app/client tests (13 passed) | Done |
| M2-T5 | 统一授权和脱敏审计事件 | control/runtime/event modules | unauthorized/no-side-effect tests; runtime event redaction and command audit (31 passed) | Done |
| M2-T6 | 四入口 command 等价性 | control/dashboard/hub/bridge/CLI tests | notify/alert success+failure matrix | Blocked — Dashboard/CLI act on a local Runtime while Hub/Bridge act on configured remote nodes; a shared two-Agent integration environment is required to compare the same target and actor semantics. |

完成定义：T1-T6 通过；旧 HTTP 路径兼容；请求、结果、审计使用相同 request ID；无权限请求无副作用。

## M3 — Agent/Controller Node Protocol

状态：`Done (local)`

| ID | 任务 | 文件范围 | 验证 | 状态 |
| --- | --- | --- | --- | --- |
| M3-T1 | 定义 NodeRef/NodeStatus/NodeError 与协议版本 | `monitor/nodes/` or protocol modules | `hub_nodes.py` NodeStatus/NodeError + `node_protocol.py` serialization/version fixtures; Hub/Node contract evidence | Done (local) |
| M3-T2 | 收敛 Node Registry/NodeClient/Protocol validator/Aggregator | `hub_nodes.py`, `hub_client.py`, `hub_protocol.py`, `hub_summary.py` | NodeRegistry/HttpNodeClient/ScriptedNodeClient/NodeAggregator/protocol validator; local contract evidence | Done (local) |
| M3-T3 | 明确 health/status/history/events/command 的 schema 和错误 | Hub/API docs/tests | node protocol docs/fixtures/error/command contracts; local evidence | Done (local) |
| M3-T4 | 部分成功、总体 deadline 与安全 URL 白名单 | node/hub tests | concurrent DeadlineNodeAggregator + one-node-down/SSRF tests; real transport remains blocked | Done (local) |

完成定义：协议 fixture 稳定；生产/Fake adapter contract 一致；旧 summary alias 兼容；局部失败与敏感信息保护已验证。

## M4 — Training Status Probes

状态：`Done (local)`

| ID | 任务 | 文件范围 | 验证 | 状态 |
| --- | --- | --- | --- | --- |
| M4-T1 | 定义 TrainingStatus/TrainingProbe | collection/domain modules | `training_probe.py`, model tests | Done (local) |
| M4-T2 | ProcessTrainingProbe | process fixtures | process/no-job/running tests | Done (local) |
| M4-T3 | FilesystemTrainingProbe | file fixtures | heartbeat/checkpoint/completion/stall tests | Done (local) |
| M4-T4 | 接入 collection/runtime/API/CLI/notification | collector/runtime/dashboard/CLI | training notification template + training context test (1 passed); full core tests (231 passed), Bridge (13 passed) | Done (local) |

完成定义：两种 probe 可替换；探针失败与 GPU 硬件错误分离；状态经 API、CLI、通知可见。

## M5 — Runtime 深模块化

状态：`Done (local)`

| ID | 任务 | 文件范围 | 验证 | 状态 |
| --- | --- | --- | --- | --- |
| M5-T1 | 冻结 MonitorRuntimeService contract | runtime tests | lifecycle/snapshot/runtime contract tests (31 focused, core 257 passed) | Done (local) |
| M5-T2 | 提取 RuntimeEngine/Writer/Queue | runtime modules | RuntimeEngine/writer/queue seams + parallel writer contract; focused/core tests passing | Done (local) |
| M5-T3 | 提取 immutable SnapshotStore | runtime snapshot module | SnapshotStore wired into RuntimeQueryService; 30 focused tests passed | Done (local) |
| M5-T4 | 提取 History/Event/Metrics Store/Sink | existing runtime_* modules | Store/Sink wired into RuntimeService; Store/Sink/runtime tests and full core evidence | Done (local) |
| M5-T5 | 纯化 AlertEvaluator 与 NotificationRouter | state/notification modules | AlertEvaluator + NotificationRouter seams; compatibility with NotificationService, core/Bridge tests passing | Done (local) |

完成定义：只有 writer 改变状态；查询读取不可变快照；存储/通知局部失败不停止循环；旧数据和旧 Runtime contract 兼容。

## M6 — Unified CLI 收口

状态：`In Progress`

| ID | 任务 | 文件范围 | 验证 | 状态 |
| --- | --- | --- | --- | --- |
| M6-T1 | 完成 status/health/events/node/notify/alert/config | `commands_cli.py` | command groups plus request IDs for node/config controls; CLI tests/help passing | Done (local) |
| M6-T2 | 接入 M7 install/update service | CLI/install modules | CLI install/update plan services wired; dry-run defaults and explicit rollback boundary; 11 tests passed | Done (local) |
| M6-T3 | 固定 JSON 输出和退出码 | CLI/tests/docs | JSON/code/request ID/exit-code contract, legacy help smoke, core tests | Done (local) |
| M6-T4 | 保留旧入口兼容并加弃用说明 | old entry modules/docs | agent/dashboard/hub/doctor compatibility warnings and smoke tests | Done (local) |

完成定义：规定命令真实可用；输出/退出码稳定；旧入口兼容；CLI 仅调用 Control/Query/install services。

## M7 — Install/Update/Rollback

状态：`Planned`

| ID | 任务 | 文件范围 | 验证 | 状态 |
| --- | --- | --- | --- | --- |
| M7-T1 | 提取只读 PreflightChecker 与 InstallPlan | doctor/init_config/install modules | CLI/check/plan + doctor JSON + migration dry-run + docs tests passed; systemd warning expected | Done (local) |
| M7-T2 | InstallPlanner/Installer 幂等与备份 | install/init_config tests | dry-run/explicit backup/target dir/second apply protection; 5 installer/plan tests passed | Done (local) |
| M7-T3 | 版本化 MigrationService | config_migrate/config tests | schema version preview + config migration regression (31 passed) | Done (local) |
| M7-T4 | UpdatePlan/UpdateManager/RollbackManager | install modules | UpdateManager/ReleaseSwitcher + BackupManager seams; 4 update/rollback tests passed | In Progress |
| M7-T5 | Linux/systemd staging 验证 | real environment | install/update/rollback smoke | Blocked |

完成定义：check/plan/apply/verify/rollback 可审查、可恢复且保留用户数据；真实 systemd 任务需要目标环境证据或正式 Deferred。

## M8 — Documentation

状态：`Done (local)`

| ID | 任务 | 文件范围 | 验证 | 状态 |
| --- | --- | --- | --- | --- |
| M8-T1 | 用户手册 | `docs/user/` | quickstart/configuration/dashboard/nodes/wecom/installation/upgrade/rollback initial guides; docs tests (7 passed) | Done (local) |
| M8-T2 | 技术手册 | `docs/technical/` | architecture/runtime/collection/control/testing/node protocol initial docs | Done (local) |
| M8-T3 | 运维手册 | `docs/operations/` | deployment/security/rollback initial operations guides; docs tests (7 passed) | Done (local) |
| M8-T4 | 文档 contract tests/README sync | docs/tests | existing docs link/release tests (7 passed); user/technical/operations docs present | Done (local) |

完成定义：三层手册完整；所有已完成公开 Interface 包含调用、错误、权限、超时和兼容说明；示例和链接验证通过。

## M9 — Product Acceptance

状态：`Blocked`

| ID | 任务 | 验证 | 状态 |
| --- | --- | --- | --- |
| M9-T1 | 多 Agent/部分失败/指标与训练状态 | two-agent Controller acceptance | Blocked |
| M9-T2 | 告警、恢复、failover、三入口等价性 | controlled alert acceptance | Blocked — requires M2-T6 shared-target multi-Agent environment plus real notifier/Bridge acceptance evidence |
| M9-T3 | 安全负向矩阵 | no-token/illegal command/URL/path | Dashboard/Hub/config/control negative matrix (72 passed), Bridge negative matrix (13 passed) | Done (local) |
| M9-T4 | fresh/repeat install/update/rollback | disposable Linux staging | Blocked |
| M9-T5 | 用户/开发者/运维演练与 RC 报告 | release checklist | Blocked — requires real user, adapter and operations walkthrough evidence plus release candidate environment |

完成定义：M2-M8 均完成或正式 Deferred；真实环境限制明确；Release Candidate 报告包含环境、命令、结果、兼容性、迁移和回滚证据。

## 循环执行协议

每轮：

1. 读取本文件、`milestones.md`、`modernization-spec.md` 和当前状态。
2. 选择最早一个依赖满足的 `Planned`/`In Progress` 任务；只做该任务。
3. 修改代码、测试和文档；运行最小验证及相关回归。
4. 更新本文件状态/证据，更新 spec 实施记录，更新 milestones 摘要。
5. 失败时修复或 `Blocked`；不得跳过证据。
6. 每完成一个里程碑运行 full pytest、Bridge pytest、py_compile、doctor、migration 和文档检查。
7. 仅 M2-M9 全部满足完成定义时，写最终结果报告并停止 loop。

## 真实环境阻塞

WSL2 preflight evidence (2026-09-26): Ubuntu-22.04/WSL2, systemd `running`, Python 3.10.12 and `nvidia-smi` RTX 5070 Ti/driver 617.14 are available; DCGM is absent and `python3 -m pip` is unavailable. WSL project dependency installation and pytest remain Blocked until the WSL Python package environment is repaired. WSL does not replace real DCGM, systemd lifecycle, multi-Agent, WeCom sandbox or 24-hour evidence.


以下不能以 Windows 或不完整 WSL 模拟替代：DCGM、真实 systemd 生命周期、企业微信 sandbox、至少两 Agent、24 小时运行、真实升级回滚。它们必须记录为 `Blocked`，直到提供目标环境或用户书面批准 `Deferred`。
