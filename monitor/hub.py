from __future__ import annotations

import argparse
import warnings
from pathlib import Path
from typing import Any

from flask import Flask

from .hub_app import create_hub_app
from .hub_client import _request_json, fetch_json, post_json
from .hub_command import SILENCE_MODES, _format_summary, execute_hub_command as _execute_hub_command
from .hub_events import MAX_HUB_EVENTS, HubEventStore
from .hub_nodes import HubNode, load_hub_auth_token, load_nodes, resolve_node
from .hub_protocol import (
    ALLOWED_COMMAND_ACTIONS,
    SENSITIVE_EVENT_KEYS,
    _parse_command_text,
    _redact_event_value,
    ingest_hub_events,
    ingress_reply,
    normalize_hub_event,
    normalize_ingress_message,
)
from .hub_summary import collect_nodes as _collect_nodes


def collect_nodes(nodes: list[HubNode]) -> dict[str, Any]:
    return _collect_nodes(nodes)


def summarize_node(node: HubNode) -> dict[str, Any]:
    return collect_nodes([node])["nodes"][0]


def execute_hub_command(nodes: list[HubNode], text: str, *, sender: str = "", source: str = "") -> dict[str, Any]:
    return _execute_hub_command(nodes, text, sender=sender, source=source, summary_provider=summarize_node, post_json_func=post_json)


def create_app(nodes: list[HubNode], auth_token: str = "") -> Flask:
    return create_hub_app(nodes, auth_token=auth_token, collect_nodes=collect_nodes, execute_hub_command=execute_hub_command, post_json=post_json)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run a lightweight multi-instance monitor hub")
    parser.add_argument("--nodes", type=Path, default=Path("hub.nodes.yaml"), help="YAML file with monitor nodes")
    parser.add_argument("--host", default="127.0.0.1", help="Hub listen host")
    parser.add_argument("--port", type=int, default=8099, help="Hub listen port")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    warnings.warn("monitor.hub is a compatibility entrypoint; use monitor.commands_cli for new scripts", DeprecationWarning, stacklevel=2)
    args = parse_args(argv)
    nodes = load_nodes(args.nodes)
    auth_token = load_hub_auth_token(args.nodes)
    if not auth_token:
        raise ValueError("hub.auth_token is required; configure a non-empty Bearer token in the nodes YAML")
    app = create_app(nodes, auth_token=auth_token)
    app.run(host=args.host, port=args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
