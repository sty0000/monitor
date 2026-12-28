# 企业微信自建应用 Bridge（可选）

GPU Training Monitor 主项目不内置企业微信自建应用回调协议。主项目只提供 Hub 命令入口：

```text
POST /api/hub/ingress/wecom
```

企业微信的 URL 验证、签名校验、AES 解密、XML 被动回复由可选 bridge 完成。

## 架构

```text
企业微信自建应用
        ↓ GET/POST 回调
integrations/wecom_bridge
        ↓ 标准 JSON + Bearer Token
monitor Hub /api/hub/ingress/wecom
        ↓
目标 monitor 实例
```

Bridge 不读取 `hub.nodes.yaml`，不保存节点 token，也不执行 shell/systemd/config edit。所有命令仍由 Hub 的白名单命令核心处理。

## 安装

```bash
cd integrations/wecom_bridge
pip install -r requirements.txt
cp config.example.yaml config.yaml
```

## 配置

```yaml
wecom:
  corp_id: "wwxxxxxxxxxxxx"
  token: "CHANGE_ME_CALLBACK_TOKEN"
  encoding_aes_key: "CHANGE_ME_ENCODING_AES_KEY"

hub:
  url: "http://127.0.0.1:8099/api/hub/ingress/wecom"
  token: "CHANGE_ME_HUB_TOKEN"
  timeout_seconds: 3

security:
  # Empty allowlists deny every sender by default.
  allowed_users: ["your-wecom-userid"]
  allow_all_users: false
  max_body_bytes: 65536
```

字段说明：

- `wecom.token`：企业微信回调 Token。
- `wecom.encoding_aes_key`：企业微信 EncodingAESKey。
- `hub.token`：bridge 调用 Hub 的 Bearer Token。
- `security.allowed_users`：企业微信用户 ID 白名单；空列表表示拒绝所有发送者。
- `security.allow_all_users`：默认 `false`；只有显式设置为 `true` 才允许所有已验证的企业微信用户，且此时白名单不会参与授权。

## 运行

```bash
python -m wecom_bridge.app --config config.yaml --host 127.0.0.1 --port 8100
```

企业微信后台配置：

```text
URL: https://your-domain.example.com/wecom/callback
Token: 与 config.yaml 中 wecom.token 一致
EncodingAESKey: 与 config.yaml 中 wecom.encoding_aes_key 一致
```

## 支持命令

Bridge 不解析业务命令，只把文本转发给 Hub。当前 Hub 支持：

```text
help
list
<target> status
<target> summary
<target> ack
<target> silence 1h|today|permanent|clear
```

## 为其他平台保留接口

飞书、Telegram、Slack 可按同样方式实现独立 bridge：

1. 平台 adapter 验证签名或 token。
2. 解析平台消息。
3. 归一化为 `source/sender/group/message_id/text`。
4. 调用 Hub 对应 ingress。
5. 把 Hub 返回的 `reply` 按平台协议回复。

## 安全注意

- 不要提交 bridge `config.yaml`。
- 不要把 Hub 暴露到公网；公网入口应只到 bridge 或反向代理。
- 不要在日志中输出 Token、EncodingAESKey、Hub token 或原始密文。
- 对所有命令（包括 `status`、`ack`、`silence`）都应配置 `allowed_users`；空白名单默认拒绝。
- `allow_all_users: true` 会允许所有已验证企业微信用户发送包括告警控制在内的 Hub 命令，只应作为明确审查过的 opt-in 使用。