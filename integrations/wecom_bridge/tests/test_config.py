from __future__ import annotations

from pathlib import Path

import pytest

from wecom_bridge.config import BridgeConfigError, load_config


def test_load_config_reads_bridge_config(tmp_path: Path) -> None:
    path = tmp_path / "config.yaml"
    path.write_text(
        """
wecom:
  corp_id: "ww"
  token: "callback-token"
  encoding_aes_key: "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
hub:
  url: "http://127.0.0.1:8099/api/hub/ingress/wecom"
  token: "hub-token"
  timeout_seconds: 2
security:
  allowed_users: ["sunny"]
  max_body_bytes: 1024
""",
        encoding="utf-8",
    )

    config = load_config(path)

    assert config.wecom.corp_id == "ww"
    assert config.hub.token == "hub-token"
    assert config.security.allowed_users == ["sunny"]
    assert config.security.allow_all_users is False
    assert config.security.max_body_bytes == 1024


def test_load_config_defaults_to_deny_all_users(tmp_path: Path) -> None:
    path = tmp_path / "config.yaml"
    path.write_text(
        """
wecom:
  corp_id: "ww"
  token: "callback-token"
  encoding_aes_key: "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
hub:
  url: "http://127.0.0.1:8099/api/hub/ingress/wecom"
""",
        encoding="utf-8",
    )

    config = load_config(path)

    assert config.security.allowed_users == []
    assert config.security.allow_all_users is False


def test_load_config_allows_explicit_all_users_opt_in(tmp_path: Path) -> None:
    path = tmp_path / "config.yaml"
    path.write_text(
        """
wecom:
  corp_id: "ww"
  token: "callback-token"
  encoding_aes_key: "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
hub:
  url: "http://127.0.0.1:8099/api/hub/ingress/wecom"
security:
  allow_all_users: true
""",
        encoding="utf-8",
    )

    assert load_config(path).security.allow_all_users is True


def test_load_config_rejects_invalid_user_authorization_config(tmp_path: Path) -> None:
    path = tmp_path / "config.yaml"
    path.write_text(
        """
wecom:
  corp_id: "ww"
  token: "callback-token"
  encoding_aes_key: "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
hub:
  url: "http://127.0.0.1:8099/api/hub/ingress/wecom"
security:
  allowed_users: [" "]
  allow_all_users: "false"
""",
        encoding="utf-8",
    )

    with pytest.raises(BridgeConfigError, match="allow_all_users"):
        load_config(path)


    path = tmp_path / "config.yaml"
    path.write_text(
        """
wecom:
  corp_id: "ww"
  token: "callback-token"
  encoding_aes_key: "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
hub:
  url: ""
""",
        encoding="utf-8",
    )

    with pytest.raises(BridgeConfigError, match="hub.url"):
        load_config(path)
