## 最新本地回归基线（2026-09-26）

- 核心测试：254 passed。
- Bridge 测试：13 passed。
- M8 文档测试：7 passed。
- 旧入口 help smoke、py_compile 和本地安全负向矩阵已通过。
- M8-T1/T2/T3/T4 已标记 Done (local)。
- M9-T3 已标记 Done (local)。
- M9-T1/T4 以及真实训练/通知/systemd/DCGM/多 Agent 验收仍 Blocked。


> 记录时间：2026-09-09  
> 报告状态：阶段性完成报告  
> 改造范围：M0-M6 已完成本地实现/部分收口；M7-M9 尚未完成，不将规划内容伪装为已实现。

## 1. 总体结论

本轮完成了 M0-M1 的安全与契约基线，以及 M2 的初始 Command/Query seam、Dashboard/Hub/Bridge request ID 关联和 M6 的统一 CLI 初始命令组。现有核心功能和企业微信 Bridge 测试持续通过。

当前状态：

```text
M0  Done (local)
M1  Done (local)
M2  In Progress
M3  Planned
M4  Planned
M5  Planned
M6  In Progress
M7  Planned
M8  Planned
M9  Planned
```

## 2. 已完成改造

### M0-M1

- Dashboard Bearer Token 使用严格解析和恒时比较；401 提供 `WWW-Authenticate`。
- Hub 空 Token fail-closed，缺少 Hub Token 时 CLI 拒绝启动。
- Hub 节点 URL 限定为 HTTP/HTTPS，拒绝凭据 URL 和非法 timeout。
- Bridge 空白名单默认拒绝，`allow_all_users` 为显式 opt-in。
- 配置端口、timeout、finite value 和关键字段增加校验。
- CLI 入口支持可测试 argv。
- 新增技术契约文档：
  - `docs/technical/http-interface.md`
  - `docs/technical/configuration-schema.md`
  - `docs/technical/cli-interface.md`

### M2

- 新增 `monitor/commands.py`：`Command`、`CommandResult`、`ControlService`、`QueryService`。
- 新增 `RuntimeControlService` 和 `RuntimeQueryService`。
- Dashboard 主要写入口通过兼容 Control facade：
  - 通知开关；
  - 低利用率通知；
  - GPU 错误静音；
  - 测试通知；
  - 告警 ack/silence；
  - config reload；
  - config preview/apply/profile preview/profile apply 检查点。
- Hub command、ingress、ack、silence 支持 request ID 和关联日志。
- Bridge 生成/复用 request ID，并透传到 Hub payload；兼容旧 Hub Adapter。
- 未知命令拒绝，业务失败不再被伪装为成功。

### M6 初始阶段

- 新增 `monitor/commands_cli.py`。
- 当前 CLI 命令组：
  - `status`
  - `health`
  - `events`
  - `notify`
  - `alert`
  - `config`
  - `node`
  - `install`
  - `update`
- 支持 `--json`。
- CLI 控制命令生成 request ID。
- `install check/plan` 明确复用现有 `monitor.init_config`。
- `update` 在 UpdateManager 尚未实现时返回 `UPDATE_NOT_IMPLEMENTED`，不伪装成功。

## 3. 验证结果

核心测试：

```text
207 passed
```

企业微信 Bridge：

```text
12 passed
```

CLI 定向测试：

```text
4 passed
```

Dashboard/Control 定向测试：

```text
27 passed
```

代码质量：

```text
python -m py_compile monitor/*.py tests/*.py
```

已通过 `git diff --check`，未发现差异空白错误。

## 4. 尚未完成

### M2

- CLI、Dashboard、Hub、Bridge 三入口完整语义等价性；
- 统一授权模块；
- 完整审计事件模型；
- 统一退出码；
- 所有入口的 request ID 贯通验证。

### M3

- 正式 Agent/Controller Node Protocol；
- 版本化节点 schema；
- Node Registry 和 NodeClient 完整 Module；
- 节点并发、总超时和部分成功策略。

### M4

- `TrainingProbe`；
- 进程训练探针；
- checkpoint/heartbeat 探针；
- stalled/completed/failed 训练告警。

### M5

- Runtime Writer、SnapshotStore、HistoryStore、EventStore、MetricsSink 独立 Module；
- Runtime 深模块化；
- AlertEvaluator 副作用隔离。

### M6

- `node` CLI 还只有初始实现；
- install/update 只是包装/占位入口；
- 稳定退出码和旧入口弃用策略尚未完成。

### M7

- InstallPlan、UpdatePlan、RollbackManager；
- 版本目录；
- 自动健康检查回滚；
- 配置 schema 版本化迁移链。

### M8

- 完整 `docs/user/`、`docs/technical/`、`docs/operations/` 分层手册尚未完成。

### M9

- 多 Agent 真实验收；
- 真实 Linux/NVIDIA/systemd smoke；
- 24 小时运行记录；
- 发布候选版本、升级和回滚演练尚未完成。

## 5. 环境限制

WSL2 已确认：

- Ubuntu 22.04；
- Python 3.10；
- systemd 可用但状态曾为 degraded；
- `nvidia-smi` 可访问宿主 GPU；
- DCGM 不可用；
- WSL Python `venv/pip` 链路未稳定完成，因此不能将 WSL pytest 作为已完成证据。

Windows 本地测试不能替代真实 Linux/NVIDIA/systemd staging 验证。

## 6. 后续建议

下一阶段优先顺序：

1. 完成 M2 三入口等价性和统一授权；
2. 固化 M3 Node Protocol；
3. 提取 M5 Runtime Writer 和 Store；
4. 完成 M7 Install/Update/Rollback；
5. 最后完成真实目标机 M9 验收。

当前未完成改造不应通过文档状态标记为 Done。
