from __future__ import annotations

import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path

import yaml


@dataclass(frozen=True)
class HubNode:
    name: str
    base_url: str
    token: str = field(default="", repr=False)
    timeout_seconds: float = 3.0
    aliases: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class NodeError:
    code: str
    message: str


@dataclass(frozen=True)
class NodeStatus:
    protocol_version: int
    node: HubNode
    reachable: bool
    health: dict[str, object] | None = None
    status: dict[str, object] | None = None
    error: NodeError | None = None


def load_hub_auth_token(path: Path) -> str:
    if not path.exists():
        return ""
    with path.open("r", encoding="utf-8") as handle:
        raw = yaml.safe_load(handle) or {}
    hub = raw.get("hub", {}) if isinstance(raw, dict) else {}
    return str(hub.get("auth_token") or "").strip()


def load_nodes(path: Path) -> list[HubNode]:
    with path.open("r", encoding="utf-8") as handle:
        raw = yaml.safe_load(handle) or {}
    return parse_nodes(raw.get("nodes", []) if isinstance(raw, dict) else raw)


def parse_nodes(nodes: object) -> list[HubNode]:
    if not isinstance(nodes, list):
        raise ValueError("nodes must be a list")
    result: list[HubNode] = []
    for item in nodes:
        if not isinstance(item, dict):
            continue
        base_url = str(item.get("base_url") or item.get("url") or "").rstrip("/")
        if not base_url:
            continue
        try:
            parsed = urllib.parse.urlsplit(base_url)
            valid = (parsed.scheme in {"http", "https"} and parsed.hostname and parsed.port != 0
                     and parsed.username is None and not parsed.query and not parsed.fragment
                     and not any(ch.isspace() for ch in base_url))
        except ValueError:
            valid = False
        if not valid:
            raise ValueError("invalid node URL: expected http(s) URL without credentials, query or fragment")
        name = str(item.get("name") or base_url)
        try:
            timeout_seconds = float(item.get("timeout_seconds", 3))
        except (TypeError, ValueError) as exc:
            raise ValueError(f"invalid timeout for node {name}") from exc
        if not 0 < timeout_seconds <= 300:
            raise ValueError(f"timeout for node {name} must be between 0 and 300 seconds")
        aliases_raw = item.get("aliases") or []
        aliases = tuple(str(alias) for alias in aliases_raw if str(alias).strip()) if isinstance(aliases_raw, list) else ()
        result.append(
            HubNode(
                name=name,
                base_url=base_url,
                token=str(item.get("token") or ""),
                timeout_seconds=timeout_seconds,
                aliases=aliases,
            )
        )
    return result


def resolve_node(nodes: list[HubNode], target: str) -> HubNode | None:
    needle = target.strip().lower()
    if not needle:
        return None
    for node in nodes:
        if node.name.lower() == needle or needle in {alias.lower() for alias in node.aliases}:
            return node
        parsed = urllib.parse.urlparse(node.base_url)
        if parsed.hostname and parsed.hostname.lower() == needle:
            return node
    return None
