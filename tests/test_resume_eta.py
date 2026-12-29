"""Regression coverage for BasicSR runs resumed into separate stdout logs."""
from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from controller import sources, watch
from monitor import task_probe as probe


PLAN = dict(kind="basic", val_every=80000, combined=True, unit=8, final_val=True)
HEADER = """  name: test-experiment
  model_type: Restoration
  num_gpu: 2
  manual_seed: 42
  datasets:[
    val:[
      name: VinValFixed
    ]
  ]
  train:[
    total_iter: 800000
    accum_iter: 8
  ]
  val:[
    val_freq: 80000
    save_img: False
  ]
  logger:[
    save_checkpoint_freq: 80000
  ]
  dist_params:[
    port: 40001
  ]
"""


def log(path, day, start, events, header=HEADER):
    at = datetime(2026, 12, day)
    lines = [header, f"{at},000 INFO: Start training from epoch: 1, iter: {start}\n"]
    for step, duration in events:
        at += timedelta(seconds=20)
        lines.append(f"{at},000 INFO: [epoch: 1, iter: {step:,}, lr:(0)] l_pix: 0.1\n")
        if duration:
            at += timedelta(seconds=duration)
            lines.append(f"{at},000 INFO: Validation VinValFixed, # l1: 0.1\n")
    path.write_text("".join(lines), encoding="utf-8")
    return path, at.timestamp()


def resumed(tmp_path):
    return log(tmp_path / "resume-20261229T020000Z.log", 29, 425600,
               [(425600 + i * 8, None) for i in range(61)])


def test_resume_uses_only_overhead_and_records_origin(tmp_path, monkeypatch):
    log(tmp_path / "run.log", 16, 0, [(80000, 600)])
    log(tmp_path / "resume-20261219T030024Z.log", 19, 80000,
        [(160000, 620), (240000, 630), (320000, 640), (400000, 660)])
    path, now = resumed(tmp_path)
    result = probe.latest(path, PLAN, now)
    assert result["validation_avg_seconds"] == 630
    assert result["validation_history_samples"] == result["validation_samples"] == 5
    assert result["validation_at_step"] == 0
    assert not {"validation_events", "validation_last_step", "validation_last_at"} & result.keys()
    task = sources._task(dict(result, name="run", plan=PLAN, target=800000))
    watch.track(task, {}, int(now), "boot")
    assert task["validation_seconds"] is None
    assert task["seconds_per_update"] == 20
    assert task["wall_eta_seconds"] == task["compute_eta_seconds"] + 6 * 630
    assert not task.get("eta_incomplete")
    monkeypatch.setattr(watch, "DATA", tmp_path)
    watch.append_eta_history({"node": {"tasks": [task]}}, now)
    item = json.loads(next(tmp_path.glob("eta-*.jsonl")).read_text(encoding="utf-8"))
    assert item["validation_history_samples"] == 5
    assert item["wall_finish_local"] and str(tmp_path) not in str(item)


@pytest.mark.parametrize("header", [
    HEADER.replace("test-experiment", "other"),
    HEADER.replace("VinValFixed", "different-validation-set"),
    HEADER.replace("save_img: False", "save_img: True"),
    HEADER.replace("manual_seed: 42", "manual_seed: 77"),
    "",
])
def test_unrelated_history_stays_unknown(tmp_path, header):
    log(tmp_path / "run.log", 16, 0, [(80000, 600)], header)
    path, now = resumed(tmp_path)
    task = dict(probe.latest(path, PLAN, now), plan=PLAN, target=800000)
    watch.forecast(task, now, 2.5)
    assert task["wall_eta_seconds"] is None
    assert task["eta_incomplete"] == ["validation"]


def test_rollback_ignores_later_steps_duplicates_and_future_runs(tmp_path):
    log(tmp_path / "run.log", 16, 0, [(80000, 600), (160000, 650), (480000, 500)])
    log(tmp_path / "resume-20261220T010000Z.log", 20, 80000,
        [(160000, 620), (160008, 987), (480000, 700)])
    log(tmp_path / "resume-20261230T010000Z.log", 30, 0, [(240000, 1000)])
    path, now = resumed(tmp_path)
    result = probe.latest(path, PLAN, now)
    assert result["validation_history_samples"] == 2
    assert result["validation_avg_seconds"] == 610


@pytest.mark.parametrize("mixed", ["current", "archived"])
@pytest.mark.parametrize("restart", [True, False])
def test_ambiguous_log_cannot_supply_history(tmp_path, mixed, restart):
    old, _ = log(tmp_path / "run.log", 16, 0, [(80000, 600)])
    current, now = resumed(tmp_path)
    selected = current if mixed == "current" else old
    day = 29 if mixed == "current" else 16
    with selected.open("a", encoding="utf-8") as f:
        if restart:
            f.write(HEADER.replace("test-experiment", "unrelated"))
            f.write(f"2026-12-{day} 04:00:00,000 INFO: Start training from epoch: 0, iter: 0\n")
        f.write(f"2026-12-{day} 04:01:00,000 INFO: [epoch: 0, iter: 8, lr:(0)] l_pix: 0.2\n")
    result = probe.latest(current, PLAN, now)
    assert result["step"] == (8 if mixed == "current" else 426080)
    assert "validation_avg_seconds" not in result


def test_current_measurements_replace_history_and_fresh_run_never_inherits(tmp_path):
    log(tmp_path / "run.log", 16, 0, [(80000, 600)])
    path = tmp_path / "resume-20261229T020000Z.log"
    _, now = log(path, 29, 0, [(8, None)])
    assert "validation_avg_seconds" not in probe.latest(path, PLAN, now)
    _, now = log(path, 29, 425600, [(480000, 711)])
    info = probe.latest(path, PLAN, now)
    assert info["validation_samples"] == info["validation_at_step"] == 1
    assert info["validation_avg_seconds"] == 711
    assert "validation_history_samples" not in info


LIMIT = 8 * 1024 * 1024


def pad(path, size):
    assert path.stat().st_size < size
    with path.open("r+b") as stream:
        stream.seek(size - 1)
        stream.write(b"\n")


def track_reads(monkeypatch, before_read=None, short_read=None):
    reads = defaultdict(list)
    original = Path.open

    def tracked(path, mode="r", *args, **kwargs):
        stream = original(path, mode, *args, **kwargs)
        if "r" in mode and path.suffix == ".log":
            assert mode == "rb" and kwargs.get("buffering") == 0
            read = stream.read

            def bounded(count=-1):
                assert 0 <= count <= LIMIT
                offset = stream.tell()
                if before_read:
                    before_read(path, offset)
                raw = read(count - 1 if path == short_read and offset else count)
                reads[path].append((offset, len(raw)))
                return raw

            stream.read = bounded
        return stream

    monkeypatch.setattr(Path, "open", tracked)
    return reads


@pytest.mark.parametrize("extra", [0, 1])
@pytest.mark.parametrize("active", [True, False])
def test_log_byte_limit_includes_header(tmp_path, monkeypatch, active, extra):
    old, _ = log(tmp_path / "run.log", 16, 0, [(80000, 600)])
    current, now = resumed(tmp_path)
    pad(current if active else old, LIMIT + extra)
    reads = track_reads(monkeypatch)
    result = probe.latest(current, PLAN, now)
    assert result["step"] == 426080
    assert reads[current] == [(extra if active else 0, min(current.stat().st_size, LIMIT))]
    assert ("validation_history_samples" in result) == (not extra)
    if active and extra:
        assert old not in reads
    elif not active:
        assert reads[old][0] == (0, 65536)
        assert sum(n for _, n in reads[old]) == (65536 if extra else LIMIT)
        if not extra:
            assert reads[old][1] == (65536, LIMIT - 65536)


@pytest.mark.parametrize("unrelated", [False, True])
def test_history_budget_includes_unrelated_headers(tmp_path, monkeypatch, unrelated):
    old, _ = log(tmp_path / "run.log", 16, 0, [(80000, 600)])
    recent, _ = log(tmp_path / "resume-20261219.log", 19, 80000, [(160000, 620)])
    pad(old, LIMIT)
    pad(recent, LIMIT)
    if unrelated:
        other, _ = log(tmp_path / "resume-unrelated.log", 17, 0, [(80000, 777)],
                       HEADER.replace("test-experiment", "unrelated"))
        pad(other, 65536)
    current, now = resumed(tmp_path)
    reads = track_reads(monkeypatch)
    result = probe.latest(current, PLAN, now)
    total = sum(n for p, items in reads.items() if p != current for _, n in items)
    assert total <= 16 * 1024 * 1024
    if unrelated:
        assert reads[other] == [(0, 65536)]
        assert "validation_history_samples" not in result
    else:
        assert total == 16 * 1024 * 1024
        assert result["validation_history_samples"] == 2
        assert result["validation_avg_seconds"] == 610


@pytest.mark.parametrize("active", [True, False])
def test_growth_cannot_extend_window_or_supply_history(tmp_path, monkeypatch, active):
    old, _ = log(tmp_path / "run.log", 16, 0, [(80000, 600)])
    current, now = resumed(tmp_path)
    selected = current if active else old
    pad(selected, 100000)

    def append(path, offset):
        if path == selected and (active or offset > 0):
            with path.open("ab") as stream:
                stream.write(b"2026-12-29 09:00:00,000 INFO: Start training from epoch: 0, iter: 0\n")

    reads = track_reads(monkeypatch, append)
    result = probe.latest(current, PLAN, now)
    assert selected.stat().st_size > 100000
    assert sum(n for _, n in reads[selected]) == 100000
    assert result["step"] == 426080
    assert "validation_history_samples" not in result


def test_round_shares_history_budget_and_excludes_active_siblings(tmp_path, monkeypatch):
    original, _ = log(tmp_path / "run.log", 16, 0, [(80000, 600)])
    current, now = resumed(tmp_path)
    sibling, _ = log(tmp_path / "resume-live.log", 19, 80000, [(160000, 700)])
    another = tmp_path / "another"
    another.mkdir()
    other, _ = resumed(another)
    archived, _ = log(another / "run.log", 16, 0, [(80000, 999)])
    monkeypatch.setattr(probe, "_HISTORY_BYTES", original.stat().st_size)
    reads = track_reads(monkeypatch)
    scan = probe._LogScan()
    info, session = scan.current(current, PLAN, now)
    scan.current(sibling, PLAN, now)
    scan.current(current, PLAN, now)
    info2, session2 = scan.current(other, PLAN, now)
    scan.inherit(info, PLAN, session)
    scan.inherit(info2, PLAN, session2)
    assert info["validation_avg_seconds"] == 600
    assert "validation_avg_seconds" not in info2
    assert len(reads[current]) == len(reads[sibling]) == len(reads[original]) == 1
    assert archived not in reads


@pytest.mark.parametrize("tail", [
    "progress " + "."*301,
    "2026-12-16 00:20:00,000 INFO: Validation VinValFixed, # l1: 0.1",
])
def test_incomplete_history_tail_never_counts_as_validation(tmp_path, tail):
    archive, _ = log(tmp_path / "run.log", 16, 0, [(80000, 600), (160000, None)])
    with archive.open("a", encoding="utf-8") as stream:
        stream.write(tail)
    path, now = resumed(tmp_path)
    result = probe.latest(path, PLAN, now)
    assert result["validation_avg_seconds"] == 600
    assert result["validation_history_samples"] == 1


@pytest.mark.parametrize("tail", [
    "INFO: Start training from epoch: 2",
    "INFO: resumed mode=auto",
    "2026-12-16 00:20:00,000 INFO: [epoch: 1, iter: 8,",
    "2026-12-16 00:20:00,000 INFO: update=8 loss=0.2",
])
def test_incomplete_restart_or_rollback_prevents_inheritance(tmp_path, tail):
    archive, _ = log(tmp_path / "run.log", 16, 0, [(80000, 600)])
    with archive.open("a", encoding="utf-8") as stream:
        stream.write(tail)
    path, now = resumed(tmp_path)
    assert "validation_history_samples" not in probe.latest(path, PLAN, now)


def test_active_partial_train_line_still_updates_step(tmp_path):
    log(tmp_path / "run.log", 16, 0, [(80000, 600)])
    path, now = resumed(tmp_path)
    with path.open("a", encoding="utf-8") as stream:
        stream.write("2026-12-29 00:21:00,000 INFO: [epoch: 1, iter: 426,088, lr:(0)] l_pix: 0.1")
    result = probe.latest(path, PLAN, now)
    assert result["step"] == 426088
    assert result["validation_history_samples"] == 1


def test_short_read_never_retries_same_archive_in_one_round(tmp_path, monkeypatch):
    archive, _ = log(tmp_path / "run.log", 16, 0, [(80000, 600)])
    pad(archive, LIMIT)
    current, now = resumed(tmp_path)
    reads = track_reads(monkeypatch, short_read=archive)
    scan = probe._LogScan()
    result, session = scan.current(current, PLAN, now)
    for _ in range(2):
        scan.inherit(result, PLAN, session)
        assert "validation_history_samples" not in result
    assert reads[archive] == [(0, 65536), (65536, LIMIT - 65536 - 1)]


def test_json_validation_without_trailing_newline_still_counts(tmp_path):
    path = tmp_path / "updates.jsonl"
    path.write_text(
        '{"time":"2026-12-29T01:00:00","update":80,"loss":0.1}\n'
        '{"time":"2026-12-29T01:10:00","update":80,"val_l1":0.1}', encoding="utf-8")
    result = probe.latest(path, dict(kind="json", val_every=80))
    assert result["validation_samples"] == 1
    assert result["validation_avg_seconds"] == 600
