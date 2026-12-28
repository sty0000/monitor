from pathlib import Path

from monitor.history_store import HistoryStore


def test_history_store_append_query_and_aggregate(tmp_path: Path) -> None:
    store = HistoryStore(tmp_path / "history.jsonl", [])
    store.append({"timestamp": "2026-01-01T00:00:00+00:00", "gpus": [{"index": 0, "utilization_gpu": 20}]})
    store.append({"timestamp": "2026-01-01T00:00:10+00:00", "gpus": [{"index": 0, "utilization_gpu": 40}]})

    result = store.query(limit=2, bucket_seconds=60, metric="utilization_gpu", agg="avg")

    assert len(result["points"]) == 2
    assert result["aggregate"]
