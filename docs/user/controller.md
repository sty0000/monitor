# Monitor 与 ClusterWatch 本机整合指南

## 打开本机模拟看板

在项目根目录使用 Python 3.10 或更高版本，安装根目录的 `requirements.txt` 后运行以下命令。

```powershell
python -B -m controller --demo
```

打开 [桌面](http://127.0.0.1:18896/) 或 [手机布局](http://127.0.0.1:18896/mobile)。停止时按 Ctrl+C。演示包含训练中、旧版、完成、疑似卡住和离线节点。仅在内存中更新模拟数据，禁用全部 POST 请求，不读生产节点清单、不连接服务器、不发送通知。

## 节点清单与接入顺序

正式接入时参考 [controller.nodes.example.yaml](../../deploy/controller.nodes.example.yaml) 建立本机忽略的 `controller.nodes.yaml`。每个节点使用稳定且唯一的 `name`。保留原 SSH 别名有助于沿用节点名称。先核对隧道与 SSH 别名确实指向同一台机器。旧版没有启动标识时，程序无法自动验证主机身份。

| 配置 | 实际行为 |
| --- | --- |
| 仅 `base_url` | 经 HTTP 读取 Agent 的 `/api/health` 与 `/api/status`。未提供日志时仅展示可用 GPU 和进程信息 |
| `base_url` 与 `ssh_alias` | API 缺少任务列表时由 SSH 补充任务和主机字段。超时、连接失败、节点错误或采样过期时允许整机 SSH 回退，页面标明来源与降级原因 |
| 仅 `ssh_alias` | 通过本机 OpenSSH 的已有别名执行一次只读 Linux 探针，目标需 Python 3.10+、NVIDIA 工具和已有主机密钥记录 |

- 推荐使用指向目标机回环地址的本机 SSH 隧道或受保护的 HTTPS。Controller 不自动创建隧道。Agent 端可设置 `dashboard.auth.require_auth_for_read: true` 并启用认证，清单中使用 `token_env` 引用本机环境变量。兼容旧 Hub 的 `token`，禁止两者混填。
- `ssh_port` 仅用于 SSH 端口覆盖。未配置时按本机 SSH 配置处理。API 单次请求默认 3 秒，最长 5 秒。混合模式 SSH 限时 17 秒，纯 SSH 限时 23 秒。每节点独立退避，正常约 60 秒采一次。
- 认证失败、协议冲突、响应结构错误会明确报错。旧版无版本且无 `ok` 时要求状态中存在有效 `sample`。使用带时区的采样时间。超过 180 秒或快于本机超过 60 秒视为失效。
- SSH 全量回退展示整台主机。只允许指定卡范围的节点应使用纯 API。正常 API 加 SSH 补充时，按 Agent 已配置的 `gpu_ids` 过滤任务 PID。

以下命令会连接清单中的节点，只在实际接入时运行。

```powershell
python -B -m controller --nodes controller.nodes.yaml
```

Controller 固定监听 `127.0.0.1:18897`，包含桌面页、只读布局 `/mobile` 与状态 `/api`。不要将该端口暴露到外网。Windows 状态存放在 `%LOCALAPPDATA%\MonitorController`，与旧 ClusterWatch 的端口、计划、消息队列、密码和历史隔离。变更节点来源后，程序归档旧状态、清空待发报告队列并保留有效节点的计划与人工关机标记。启动默认不自动发布手机服务；需要自动托管 Tailscale Funnel 时可传入 `--publish-phone`，或手动执行 `python -m controller.publish_phone`、查看密码 `python -m controller.phone_access --show-password`、重载手机后端 `controller/reload-phone.ps1 -Apply`。若本机此前由旧版 ClusterWatch 在 `18799` 发布过 Funnel，切换前需先停旧服务并运行 `tailscale funnel off` 再重新发布到 `18899`。手机登录与 Windows 群机器人绑定使用 [可选依赖](../../controller/requirements.txt)，受保护的手机后端仅监听 `127.0.0.1:18899`，绑定机器人会发送测试消息。

## 训练进度和告警

Agent 默认保持 `training.mode: process`，`training.collect_tasks: false`。启用 `collect_tasks` 后，Agent 在原有采样循环中读取 Linux 进程与相关训练日志，复用 SSH 探针的解析器。只向受信任的看板提供该接口。可见数据包括任务名、PID、进度与损失值。单份日志读取上限为末尾 8 MiB，最多返回 25 个任务。日志过短或缺少验证、保存记录时，墙钟 ETA 可能仍待估算。计算 ETA 使用最近 15 至 30 分钟的有效进度。

BasicSR 续训在本轮首次有效验证前，可以借用同目录、同属主且实验配置匹配的既往验证耗时。看板会标明历史样本数。当前进度、训练速度和活动计时只取本轮，得到本轮有效验证样本后就切换到本轮均值。每次采样最多读取 16 MiB 历史日志，每份最多 8 MiB，无法确认完整性的日志不提供历史样本。普通训练步的日志停更超过 180 秒时暂停显示 ETA。只有当前步仍有计划内验证待完成时，才按一次验证均值延长等待。这与停滞告警的阈值分开。

文件探针可按配置检查心跳、checkpoint 与完成标记。没有有效证据时显示未知。仅凭进程消失无法区分正常完成和失败。暂停、验证及日志停滞应结合任务区的状态和更新时间判断。

- 新版 Agent 保留硬件异常、训练异常及恢复的状态机。常驻 Agent 的确认、静默等操作仍通过原 Dashboard 或 Hub 执行。
- Controller 在 GPU 消失或温度读数缺失时保留已有高温告警。恢复需要同卡有效的降温读数。已配置连续降温确认的节点继续使用原有规则。
- 企微告警按含标题最多 1980 个 UTF-8 字节分页，成功一页后才移除该页。单条消息过长时保留首尾并标注省略。待发告警最多 80 条，队列满时会记录新消息未入队。网络超时后重试可能重复投递。
- 识别到 Agent 开启通知且存在有效通道时，Controller 对重叠的高温、低负载、Agent 告警保留展示与事件记录，避免二次推送。未上报通道列表的旧版按已启用处理。Controller 负责连通性、磁盘、内存、独有的日志停滞等事件。确认某条通道最终送达仍需接入后实测。
- 新旧看板进程不能跨进程去重。切换之前应确认只有一个看板启用了相同的推送计划。若退回原看板，停止新 Controller 即可，原程序和节点配置无需改写。

## 本机回归

```powershell
python -B -m pytest tests controller -q
Push-Location integrations/wecom_bridge
python -B -m pytest tests -q
Pop-Location
node controller/test_order.cjs
```

完整测试还需可选依赖、Bridge 的 requirements、Node.js、Playwright 和可用 Chromium。可用 `CHROMIUM_PATH` 指定浏览器。浏览器脚本使用离线响应。Agent 端口、硬件、通知、真实 Linux 安装和服务级回滚需分开验收。
