from __future__ import annotations

import logging
from typing import Any, Callable

from .hub_client import post_json
from .hub_nodes import HubNode, resolve_node
from .hub_protocol import _parse_command_text

LOGGER = logging.getLogger("gpu-monitor")
SILENCE_MODES = {"1h", "today", "permanent", "clear"}
SummaryProvider = Callable[[HubNode], dict[str, Any]]
PostJson = Callable[[HubNode, str, dict[str, Any]], tuple[bool, Any]]


def _format_summary(row: dict[str, Any]) -> str:
    alert = row.get("active_alert") or "none"
    errors = row.get("collector_errors") or {}
    gpus = ",".join(str(item) for item in row.get("gpu_ids") or []) or "-"
    return f"{row.get('name')} {row.get('monitor_state') or '-'} ok={bool(row.get('ok'))} gpus={gpus} alert={alert} errors={','.join(errors) if errors else 'none'}"


def execute_hub_command(
    nodes: list[HubNode],
    text: str,
    *,
    sender: str = "",
    source: str = "",
    summary_provider: SummaryProvider | None = None,
    post_json_func: PostJson = post_json,
) -> dict[str, Any]:
    parsed = _parse_command_text(text)
    if not parsed.get("ok"):
        return parsed
    action = str(parsed["action"])
    if action == "help":
        return {"ok": True, "action": "help", "message": "Commands: list | <target> status | <target> summary | <target> ack | <target> silence 1h|today|permanent|clear"}
    if action == "list":
        return {"ok": True, "action": "list", "nodes": [node.name for node in nodes]}

    target = str(parsed["target"])
    node = resolve_node(nodes, target)
    if node is None:
        return {"ok": False, "error": "target not found", "target": target}

    result: dict[str, Any]
    if action in {"status", "summary"}:
        if summary_provider is None:
            raise RuntimeError("summary_provider is required for status and summary commands")
        row = summary_provider(node)
        result = {"ok": bool(row.get("ok")), "target": node.name, "action": action, "summary": row, "message": _format_summary(row)}
    elif action == "ack":
        ok, data = post_json_func(node, "/api/acknowledge-alert", {})
        result = {"ok": ok, "target": node.name, "action": action, "result": data}
    elif action == "silence":
        args = parsed.get("args") or []
        mode = str(args[0]).lower() if args else "1h"
        if mode not in SILENCE_MODES:
            result = {"ok": False, "error": "silence mode must be one of 1h, today, permanent, clear", "target": node.name, "action": action}
        else:
            ok, data = post_json_func(node, "/api/alert-silence", {"mode": mode})
            result = {"ok": ok, "target": node.name, "action": action, "mode": mode, "result": data}
    else:
        result = {"ok": False, "error": "unsupported action", "target": node.name, "action": action}

    LOGGER.info(
        "hub command executed",
        extra={"event_type": "hub_command", "source": source, "sender": sender, "target": target, "action": action, "ok": result.get("ok")},
    )
    return result
