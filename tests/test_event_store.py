from pathlib import Path

from monitor.event_store import EventStore


def test_event_store_append_and_recent(tmp_path: Path) -> None:
    path = tmp_path / "events.jsonl"
    store = EventStore(path, [])
    assert store.append({"kind": "command", "extra": {"token": "secret"}}) == ""

    assert store.recent(1)[0]["kind"] == "command"
    assert path.read_text(encoding="utf-8").count("command") == 1
    assert "secret" in path.read_text(encoding="utf-8")
