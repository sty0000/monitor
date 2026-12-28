from pathlib import Path

from monitor.node_protocol import PROTOCOL_VERSION
from monitor.protocol_validator import validate_node_payload


def test_node_protocol_fixture_schema(tmp_path: Path) -> None:
    fixture = {
        "protocol_version": PROTOCOL_VERSION,
        "ok": True,
        "ready": True,
        "version": "0.2.0",
    }
    path = tmp_path / "health.json"
    path.write_text(__import__("json").dumps(fixture), encoding="utf-8")

    payload = __import__("json").loads(path.read_text(encoding="utf-8"))
    assert validate_node_payload(payload) is None


def test_node_protocol_fixture_rejects_invalid_json_shape() -> None:
    assert validate_node_payload([]).code == "INVALID_RESPONSE"
    assert validate_node_payload({"protocol_version": PROTOCOL_VERSION, "ok": True}) is None


def test_node_protocol_error_categories_are_stable() -> None:
    assert validate_node_payload({"protocol_version": 99, "ok": True}).code == "PROTOCOL_MISMATCH"
    assert validate_node_payload({"protocol_version": PROTOCOL_VERSION, "ok": 1}).code == "INVALID_RESPONSE"
