from __future__ import annotations

from typing import Any

from .commands import COMMAND_TIMEOUT_MESSAGES, Command, CommandCode, CommandResult

from .runtime_service import MonitorRuntimeService, RuntimeCommandTimeout
from .snapshot_store import SnapshotStore



class RuntimeControlService:
    """M2 command facade over the existing single-writer runtime."""

    def __init__(self, runtime: MonitorRuntimeService) -> None:
        self.runtime = runtime

    def _record(self, command: Command, result: CommandResult) -> CommandResult:
        self.runtime._append_event(
            "command",
            result.message,
            {
                "request_id": command.request_id,
                "source": command.source,
                "actor": command.actor,
                "command": command.name,
                "code": result.code,
                "ok": result.ok,
            },
        )
        return result

    def execute(self, command: Command) -> CommandResult:
        if not command.request_id:
            return self._record(command, CommandResult(False, CommandCode.INVALID_COMMAND, "request_id is required", command.request_id))
        if not command.source or not command.actor:
            return self._record(command, CommandResult(False, CommandCode.UNAUTHORIZED, "source and actor are required", command.request_id))
        try:
            data: Any
            if command.name == "notify.enable":
                data = {"enabled": self.runtime.set_notify_enabled(True)}
            elif command.name == "notify.disable":
                data = {"enabled": self.runtime.set_notify_enabled(False)}
            elif command.name == "notify.low_usage.enable":
                data = {"enabled": self.runtime.set_low_usage_notify_enabled(True)}
            elif command.name == "notify.low_usage.disable":
                data = {"enabled": self.runtime.set_low_usage_notify_enabled(False)}
            elif command.name == "notify.test":
                data = {"sent": self.runtime.send_test_notification(command.payload.get("channel"))}
            elif command.name == "gpu_error.mute":
                data = {"muted_gpu_error_ids": self.runtime.set_gpu_error_muted(int(command.payload["gpu_id"]), bool(command.payload.get("muted", True)))}
            elif command.name == "alert.acknowledge":
                data = self.runtime.acknowledge_alert(
                    str(command.payload.get("alert_key") or ""),
                    float(command.payload.get("silence_minutes") or 0),
                )
            elif command.name == "alert.silence":
                data = self.runtime.silence_alert(
                    str(command.payload.get("alert_key") or ""),
                    str(command.payload.get("mode") or ""),
                )
            elif command.name == "config.reload":
                data = self.runtime.reload_config()
            elif command.name == "config.preview":
                return CommandResult(False, "UNMIGRATED_COMMAND", "config.preview remains on the compatibility path", command.request_id)
            elif command.name == "config.apply":
                return CommandResult(False, "UNMIGRATED_COMMAND", "config.apply remains on the compatibility path", command.request_id)
            elif command.name in {"config.profile_preview", "config.profile_apply"}:
                return CommandResult(False, "UNMIGRATED_COMMAND", f"{command.name} remains on the compatibility path", command.request_id)
            else:
                return self._record(command, CommandResult(False, "UNKNOWN_COMMAND", f"unknown command: {command.name}", command.request_id))
            if isinstance(data, dict) and data.get("ok") is False:
                return self._record(command, CommandResult(False, "COMMAND_REJECTED", str(data.get("error") or command.name), command.request_id, data))
            return self._record(command, CommandResult(True, "OK", f"command completed: {command.name}", command.request_id, data))
        except RuntimeCommandTimeout as exc:
            return self._record(command, CommandResult(False, exc.code, str(exc), command.request_id))
        except (KeyError, TypeError, ValueError) as exc:
            return self._record(command, CommandResult(False, "INVALID_COMMAND", str(exc), command.request_id))
        except Exception as exc:  # noqa: BLE001
            return self._record(command, CommandResult(False, "COMMAND_FAILED", str(exc), command.request_id))


class HubControlService:
    """Command facade for the existing whitelisted Hub command core."""

    def __init__(self, executor: Any) -> None:
        self.executor = executor

    def execute(self, command: Command) -> CommandResult:
        if not command.request_id:
            return CommandResult(False, CommandCode.INVALID_COMMAND, "request_id is required", command.request_id)
        if not command.source or not command.actor:
            return CommandResult(False, CommandCode.UNAUTHORIZED, "source and actor are required", command.request_id)
        if command.name != "hub.text_command":
            return CommandResult(False, "UNKNOWN_COMMAND", f"unknown command: {command.name}", command.request_id)
        result = self.executor(
            str(command.payload.get("text") or ""),
            sender=command.actor,
            source=command.source,
        )
        node_result = result.get("result")
        if not result.get("ok") and isinstance(node_result, dict):
            code = node_result.get("code")
            if isinstance(code, str) and code in COMMAND_TIMEOUT_MESSAGES:
                return CommandResult(False, code, COMMAND_TIMEOUT_MESSAGES[code], command.request_id, result)
        return CommandResult(
            bool(result.get("ok")),
            "OK" if result.get("ok") else "COMMAND_FAILED",
            str(result.get("message") or (f"hub {result.get('action')} ok" if result.get("ok") else result.get("error")) or "hub command completed"),
            command.request_id,
            result,
        )


class RuntimeQueryService:
    def __init__(self, runtime: MonitorRuntimeService) -> None:
        self.runtime = runtime
        self.snapshots = SnapshotStore(runtime.get_snapshot)


    def status(self, node: str | None = None) -> dict[str, Any]:
        return self.snapshots.read().value

    def health(self, node: str | None = None) -> dict[str, Any]:
        return self.runtime.get_health()

    def history(self, query: dict[str, object] | None = None) -> dict[str, Any]:
        params = query or {}
        return self.runtime.get_history(
            since=str(params.get("since", "")), state=str(params.get("state", "")),
            gpu=int(params["gpu"]) if params.get("gpu") is not None else None,
            limit=int(params.get("limit", self.runtime.config.history.query_default_limit)),
            metric=str(params.get("metric", "utilization_gpu")),
            bucket_seconds=int(params["bucket_seconds"]) if params.get("bucket_seconds") is not None else None,
            agg=str(params.get("agg", "avg")),
        )

    def events(self, query: dict[str, object] | None = None) -> dict[str, Any]:
        limit = max(1, int((query or {}).get("limit", 100)))
        return {"ok": True, "events": self.runtime.get_snapshot()["events"][:limit]}
