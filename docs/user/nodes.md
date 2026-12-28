# 节点与 Hub

Hub 是可选的多节点聚合器。它读取受信任 nodes YAML 中声明的节点，不接受任意 URL 或任意 IP 作为控制目标。

## 启动 Hub

```bash
cp deploy/hub.nodes.example.yaml hub.nodes.yaml
# 替换示例 token 和节点地址
python -m monitor.hub --nodes hub.nodes.yaml --host 127.0.0.1 --port 8099
```

`hub.auth_token` 必填。缺失时 Hub 拒绝启动，所有 Hub API 也不会匿名放行。

## CLI 节点查询

```bash
python -m monitor.commands_cli --config config.yaml node list --nodes hub.nodes.yaml
python -m monitor.commands_cli --config config.yaml node status gpu-a --nodes hub.nodes.yaml
python -m monitor.commands_cli --config config.yaml node summary gpu-a --nodes hub.nodes.yaml
```

Hub 仅支持配置节点和显式 alias。它不支持 shell、systemd、任意 URL 代理、任意 IP 探测或批量配置修改。

## 控制边界

Hub 可转发受限告警控制，例如 ack 和 silence。该操作会改变目标节点的告警状态，因此必须使用 Hub Bearer Token，并应部署在内网、VPN、SSH tunnel 或反向代理保护后。
