from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


class BridgeConfigError(ValueError):
    pass


@dataclass(frozen=True)
class WeComConfig:
    corp_id: str
    token: str
    encoding_aes_key: str


@dataclass(frozen=True)
class HubConfig:
    url: str
    token: str = ""
    timeout_seconds: float = 3.0


@dataclass(frozen=True)
class SecurityConfig:
    allowed_users: list[str] = field(default_factory=list)
    allow_all_users: bool = False
    max_body_bytes: int = 65536


@dataclass(frozen=True)
class BridgeConfig:
    wecom: WeComConfig
    hub: HubConfig
    security: SecurityConfig = field(default_factory=SecurityConfig)


def load_config(path: Path) -> BridgeConfig:
    raw: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    wecom = raw.get("wecom", {})
    hub = raw.get("hub", {})
    security = raw.get("security", {})
    allowed_users_raw = security.get("allowed_users", [])
    if not isinstance(allowed_users_raw, list):
        raise BridgeConfigError("security.allowed_users must be a list")
    config = BridgeConfig(
        wecom=WeComConfig(
            corp_id=str(wecom.get("corp_id") or ""),
            token=str(wecom.get("token") or ""),
            encoding_aes_key=str(wecom.get("encoding_aes_key") or ""),
        ),
        hub=HubConfig(
            url=str(hub.get("url") or ""),
            token=str(hub.get("token") or ""),
            timeout_seconds=float(hub.get("timeout_seconds", 3)),
        ),
        security=SecurityConfig(
            allowed_users=[str(item).strip() for item in allowed_users_raw],
            allow_all_users=security.get("allow_all_users", False),
            max_body_bytes=int(security.get("max_body_bytes", 65536)),
        ),
    )
    return validate_config(config)


def validate_config(config: BridgeConfig) -> BridgeConfig:
    if not config.wecom.corp_id:
        raise BridgeConfigError("wecom.corp_id is required")
    if not config.wecom.token:
        raise BridgeConfigError("wecom.token is required")
    if not config.wecom.encoding_aes_key:
        raise BridgeConfigError("wecom.encoding_aes_key is required")
    if not config.hub.url:
        raise BridgeConfigError("hub.url is required")
    if config.hub.timeout_seconds <= 0:
        raise BridgeConfigError("hub.timeout_seconds must be > 0")
    if not isinstance(config.security.allow_all_users, bool):
        raise BridgeConfigError("security.allow_all_users must be a boolean")
    if any(not user for user in config.security.allowed_users):
        raise BridgeConfigError("security.allowed_users cannot contain empty user IDs")
    if config.security.max_body_bytes <= 0:
        raise BridgeConfigError("security.max_body_bytes must be > 0")
    return config
