from __future__ import annotations

import argparse
import warnings
from pathlib import Path
from typing import Any
import uuid

from flask import Flask, Response, jsonify, request

from .config import ConfigError
from .commands import COMMAND_TIMEOUT_MESSAGES, Command, CommandResult
from .config_edit import apply_config_update, apply_profile_update, editable_fields_payload, preview_config_update, preview_profile_update
from .control_service import RuntimeControlService
from .dashboard_page import render_dashboard_page
from .runtime_service import MonitorRuntimeService


def _ensure_auth(runtime: MonitorRuntimeService, write: bool) -> Response | None:
    if runtime.is_authorized(request.headers.get("Authorization"), write=write):
        return None
    return jsonify({"ok": False, "error": "unauthorized"}), 401, {"WWW-Authenticate": "Bearer"}


def create_app(runtime: MonitorRuntimeService) -> Flask:
    app = Flask(__name__)
    control = RuntimeControlService(runtime)

    def _command_error(result: CommandResult, status: int) -> Any:
        if result.code in COMMAND_TIMEOUT_MESSAGES:
            status = 504
        return jsonify({"ok": False, "error": result.message, "code": result.code}), status

    def _command(name: str, payload: dict[str, object] | None = None, **_: object) -> Command:
        return Command(
            name=name,
            payload=payload or {},
            request_id=str(request.headers.get("X-Request-ID") or uuid.uuid4()),
            source="dashboard",
            actor="dashboard",
        )

    @app.get("/")
    def index() -> str:
        return render_dashboard_page()

    @app.get("/favicon.ico")
    def favicon() -> Response:
        return Response(status=204)

    @app.get("/api/status")
    def status() -> Any:
        auth_error = _ensure_auth(runtime, write=False)
        if auth_error is not None:
            return auth_error
        payload = runtime.get_status()
        payload["training"] = payload.get("sample", {}).get("training") if isinstance(payload.get("sample"), dict) else None
        return jsonify(payload)


    @app.get("/api/history")
    def history() -> Any:
        auth_error = _ensure_auth(runtime, write=False)
        if auth_error is not None:
            return auth_error
        try:
            limit = int(request.args.get("limit", str(runtime.config.history.query_default_limit)))
        except ValueError:
            limit = runtime.config.history.query_default_limit
        try:
            gpu = int(request.args["gpu"]) if "gpu" in request.args else None
        except ValueError:
            return jsonify({"ok": False, "error": "gpu must be an integer"}), 400
        try:
            bucket_seconds = int(request.args["bucket"]) if "bucket" in request.args else None
        except ValueError:
            return jsonify({"ok": False, "error": "bucket must be an integer number of seconds"}), 400
        since = request.args.get("since", request.args.get("from", ""))
        try:
            return jsonify(
                runtime.get_history(
                    limit=limit,
                    since=since,
                    gpu=gpu,
                    state=request.args.get("state", ""),
                    bucket_seconds=bucket_seconds,
                    metric=request.args.get("metric", "utilization_gpu"),
                    agg=request.args.get("agg", "avg"),
                )
            )
        except ValueError as exc:
            return jsonify({"ok": False, "error": str(exc)}), 400

    @app.get("/api/health")
    def health() -> Any:
        auth_error = _ensure_auth(runtime, write=False)
        if auth_error is not None:
            return auth_error
        return jsonify(runtime.get_health())

    @app.get("/metrics")
    def metrics() -> Any:
        auth_error = _ensure_auth(runtime, write=False)
        if auth_error is not None:
            return auth_error
        return Response(runtime.get_metrics_payload(), mimetype="text/plain; version=0.0.4; charset=utf-8")

    @app.post("/api/notify")
    def set_notify() -> Any:
        auth_error = _ensure_auth(runtime, write=True)
        if auth_error is not None:
            return auth_error
        payload = request.get_json(silent=True) or {}
        command = _command(name="notify.enable" if bool(payload.get("enabled", True)) else "notify.disable")
        result = control.execute(command)
        if result.code in COMMAND_TIMEOUT_MESSAGES:
            return _command_error(result, 504)
        return jsonify({"ok": result.ok, "notify_enabled": result.data.get("enabled", False), "code": result.code})

    @app.post("/api/low-usage-notify")
    def set_low_usage_notify() -> Any:
        auth_error = _ensure_auth(runtime, write=True)
        if auth_error is not None:
            return auth_error
        payload = request.get_json(silent=True) or {}
        command = _command(name="notify.low_usage.enable" if bool(payload.get("enabled", True)) else "notify.low_usage.disable")
        result = control.execute(command)
        if result.code in COMMAND_TIMEOUT_MESSAGES:
            return _command_error(result, 504)
        return jsonify({"ok": result.ok, "low_usage_notify_enabled": result.data.get("enabled", False), "code": result.code})

    @app.post("/api/gpu-error-mute")
    def set_gpu_error_mute() -> Any:
        auth_error = _ensure_auth(runtime, write=True)
        if auth_error is not None:
            return auth_error
        payload = request.get_json(silent=True) or {}
        command = _command(
            name="gpu_error.mute",
            payload={"gpu_id": payload.get("gpu_id"), "muted": payload.get("muted", True)},
            source="dashboard",
            actor="dashboard",
        )
        result = control.execute(command)
        if not result.ok:
            return _command_error(result, 400)
        muted_gpu_error_ids = result.data.get("muted_gpu_error_ids", [])
        return jsonify({"ok": True, "gpu_id": int(payload["gpu_id"]), "muted": bool(payload.get("muted", True)), "muted_gpu_error_ids": muted_gpu_error_ids})

    @app.post("/api/test-notify")
    def test_notify() -> Any:
        auth_error = _ensure_auth(runtime, write=True)
        if auth_error is not None:
            return auth_error
        payload = request.get_json(silent=True) or {}
        command = _command(name="notify.test", payload={"channel": payload.get("channel")}, source="dashboard", actor="dashboard")
        result = control.execute(command)
        if not result.ok:
            return _command_error(result, 500)
        return jsonify({"ok": True, "sent": result.data.get("sent"), "channel": payload.get("channel")})


    @app.post("/api/acknowledge-alert")
    def acknowledge_alert() -> Any:
        auth_error = _ensure_auth(runtime, write=True)
        if auth_error is not None:
            return auth_error
        payload = request.get_json(silent=True) or {}
        command = _command(
            name="alert.acknowledge",
            payload={"alert_key": str(payload.get("alert_key") or ""), "silence_minutes": payload.get("silence_minutes") or 0},
            source="dashboard",
            actor="dashboard",
        )
        result = control.execute(command)
        return jsonify(result.data) if result.ok else _command_error(result, 400)

    @app.post("/api/alert-silence")
    def alert_silence() -> Any:
        auth_error = _ensure_auth(runtime, write=True)
        if auth_error is not None:
            return auth_error
        payload = request.get_json(silent=True) or {}
        command = _command(
            name="alert.silence",
            payload={"alert_key": str(payload.get("alert_key") or ""), "mode": str(payload.get("mode") or "")},
            source="dashboard",
            actor="dashboard",
        )
        result = control.execute(command)
        return jsonify(result.data) if result.ok else _command_error(result, 400)

    @app.post("/api/reload-config")
    def reload_config() -> Any:
        auth_error = _ensure_auth(runtime, write=True)
        if auth_error is not None:
            return auth_error
        result = control.execute(_command("config.reload"))
        return jsonify(result.data) if result.ok else _command_error(result, 500)

    @app.get("/api/config/editable")
    def config_editable() -> Any:
        auth_error = _ensure_auth(runtime, write=True)
        if auth_error is not None:
            return auth_error
        return jsonify(editable_fields_payload())

    @app.post("/api/config/preview")
    def config_preview() -> Any:
        auth_error = _ensure_auth(runtime, write=True)
        if auth_error is not None:
            return auth_error
        payload = request.get_json(silent=True) or {}
        command = _command(name="config.preview", payload=payload, source="dashboard", actor="dashboard")
        result = control.execute(command)
        if result.code != "UNMIGRATED_COMMAND":
            return jsonify(result.data if result.ok else {"ok": False, "error": result.message, "code": result.code}), 200 if result.ok else 400
        try:
            result = preview_config_update(runtime.config_path, payload)
        except ConfigError as exc:
            return jsonify({"ok": False, "error": str(exc)}), 400
        return jsonify(result), 200 if result.get("ok") else 400

    @app.post("/api/config/apply")
    def config_apply() -> Any:
        auth_error = _ensure_auth(runtime, write=True)
        if auth_error is not None:
            return auth_error
        payload = request.get_json(silent=True) or {}
        command = _command(name="config.apply", payload=payload, source="dashboard", actor="dashboard")
        result = control.execute(command)
        if result.code != "UNMIGRATED_COMMAND":
            return jsonify(result.data if result.ok else {"ok": False, "error": result.message, "code": result.code}), 200 if result.ok else 400
        try:
            result = apply_config_update(runtime.config_path, payload, runtime.reload_config)
        except ConfigError as exc:
            return jsonify({"ok": False, "error": str(exc)}), 400
        return jsonify(result), 200 if result.get("ok") else 400

    @app.post("/api/config/profile-preview")
    def config_profile_preview() -> Any:
        auth_error = _ensure_auth(runtime, write=True)
        if auth_error is not None:
            return auth_error
        payload = request.get_json(silent=True) or {}
        command = _command(name="config.profile_preview", payload=payload, source="dashboard", actor="dashboard")
        result = control.execute(command)
        if result.code != "UNMIGRATED_COMMAND":
            return jsonify(result.data if result.ok else {"ok": False, "error": result.message, "code": result.code}), 200 if result.ok else 400
        try:
            result = preview_profile_update(runtime.config_path, str(payload.get("profile") or ""))
        except ConfigError as exc:
            return jsonify({"ok": False, "error": str(exc)}), 400
        return jsonify(result), 200 if result.get("ok") else 400

    @app.post("/api/config/profile-apply")
    def config_profile_apply() -> Any:
        auth_error = _ensure_auth(runtime, write=True)
        if auth_error is not None:
            return auth_error
        payload = request.get_json(silent=True) or {}
        command = _command(name="config.profile_apply", payload=payload, source="dashboard", actor="dashboard")
        result = control.execute(command)
        if result.code != "UNMIGRATED_COMMAND":
            return jsonify(result.data if result.ok else {"ok": False, "error": result.message, "code": result.code}), 200 if result.ok else 400
        try:
            result = apply_profile_update(runtime.config_path, str(payload.get("profile") or ""), runtime.reload_config)
        except ConfigError as exc:
            return jsonify({"ok": False, "error": str(exc)}), 400
        return jsonify(result), 200 if result.get("ok") else 400

    return app


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="GPU monitor dashboard web UI")
    parser.add_argument("--config", type=Path, default=Path("config.yaml"), help="Path to YAML config file")
    parser.add_argument("--host", default=None, help="Bind host (overrides config)")
    parser.add_argument("--port", type=int, default=None, help="Bind port (overrides config)")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    warnings.warn("monitor.dashboard is a compatibility entrypoint; use monitor.commands_cli for new scripts", DeprecationWarning, stacklevel=2)
    from .service import run_dashboard

    args = parse_args() if argv is None else parse_args(argv)
    return run_dashboard(args.config, host=args.host, port=args.port)


if __name__ == "__main__":
    raise SystemExit(main())
