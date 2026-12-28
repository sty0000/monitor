# 企业微信 Bridge

企业微信自建应用回调由可选 Bridge 处理。Bridge 只验证企业微信协议、识别用户并将受限文本命令转发到 Hub；它不直接运行 shell、systemd 或 Runtime 内部方法。

## 安装

```bash
cd integrations/wecom_bridge
pip install -r requirements.txt
cp config.example.yaml config.yaml
```

运行：

```bash
python -m wecom_bridge.app --config config.yaml --host 127.0.0.1 --port 8100
```

## 授权

```yaml
security:
  allowed_users: ["your-wecom-userid"]
  allow_all_users: false
```

空白名单拒绝所有 sender。只有显式 `allow_all_users: true` 才会允许所有已验证用户。

Bridge 执行顺序：

```text
verify source → decrypt/parse → sender authorization → request ID → HubCommandGateway → Hub ingress → reply
```

未授权 sender 不会调用 Hub。

## 支持命令

Bridge 转发 Hub 的白名单文本命令，例如：

```text
list
gpu-a status
gpu-a summary
gpu-a ack
gpu-a silence 1h
```

详细协议见 [`../integrations/wecom-bridge.md`](../integrations/wecom-bridge.md)。
