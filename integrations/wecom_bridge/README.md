# 可选企业微信自建应用 Bridge

这是 GPU Training Monitor 的可选企业微信自建应用回调 bridge。主项目不内置企业微信 XML/AES 协议处理；bridge 作为独立服务接收企业微信回调，解密后转发到 Hub 的 `/api/hub/ingress/wecom`。

## 安装

```bash
cd integrations/wecom_bridge
pip install -r requirements.txt
cp config.example.yaml config.yaml
```

编辑 `config.yaml`：

```yaml
wecom:
  corp_id: "wwxxxxxxxxxxxx"
  token: "企业微信回调 Token"
  encoding_aes_key: "企业微信 EncodingAESKey"

hub:
  url: "http://127.0.0.1:8099/api/hub/ingress/wecom"
  token: "Hub Bearer Token"
  timeout_seconds: 3

security:
  # Empty allowlists deny every sender by default.
  allowed_users: ["your-wecom-userid"]
  allow_all_users: false
  max_body_bytes: 65536
```

## 运行

```bash
python -m wecom_bridge.app --config config.yaml --host 127.0.0.1 --port 8100
```

企业微信自建应用后台配置：

```text
URL: https://your-domain.example.com/wecom/callback
Token: 与 config.yaml 中 wecom.token 一致
EncodingAESKey: 与 config.yaml 中 wecom.encoding_aes_key 一致
```

## 安全边界

- bridge 只做企业微信协议适配，不执行 monitor 命令。
- 命令执行由 Hub `/api/hub/ingress/wecom` 负责。
- bridge 到 Hub 使用 `hub.token` Bearer 鉴权。
- `allowed_users` 是企业微信用户 ID 白名单；空列表表示拒绝所有发送者。
- `allow_all_users: true` 是唯一允许所有已验证企业微信用户的显式开关；开启后会忽略 `allowed_users`，仅适合确认可接受全员控制权限的部署。
- 不要把 `config.yaml`、Token、EncodingAESKey 或 Hub token 提交到 Git。

## 后续扩展

飞书、Telegram、Slack 可以实现类似 bridge：把平台消息归一化为 `source/sender/group/message_id/text`，再转发到对应 Hub ingress。