from __future__ import annotations

import argparse
import json
import uuid
from pathlib import Path
from typing import Any

import yaml

from .commands import Command
from .control_service import HubControlService, RuntimeControlService, RuntimeQueryService
from .hub import execute_hub_command
from .hub_nodes import load_nodes
from .install_plan import InstallPlanner, PreflightChecker
from .installer import Installer
from .service import load_runtime
from .update_manager import UpdateManager, UpdatePlan


EXIT_SUCCESS = 0
EXIT_BUSINESS_FAILURE = 1
EXIT_ARGUMENT_OR_CONFIG = 2
EXIT_AUTH_FAILURE = 3
EXIT_NODE_UNREACHABLE = 4
EXIT_TIMEOUT = 5
EXIT_INSTALL_OR_UPDATE = 6
EXIT_INTERNAL = 10


def exit_code(result: dict[str, Any]) -> int:
    if result.get("ok"):
        return EXIT_SUCCESS
    code = str(result.get("code") or "")
    return {
        "INVALID_ARGUMENT": EXIT_ARGUMENT_OR_CONFIG,
        "INVALID_COMMAND": EXIT_ARGUMENT_OR_CONFIG,
        "UNAUTHORIZED": EXIT_AUTH_FAILURE,
        "AUTH_FAILED": EXIT_AUTH_FAILURE,
        "NODE_UNREACHABLE": EXIT_NODE_UNREACHABLE,
        "UNREACHABLE": EXIT_NODE_UNREACHABLE,
        "TIMEOUT": EXIT_TIMEOUT,
        "UPDATE_NOT_IMPLEMENTED": EXIT_INSTALL_OR_UPDATE,
    }.get(code, EXIT_BUSINESS_FAILURE)


def _print(data: Any, as_json: bool) -> None:
    if as_json:
        print(json.dumps(data, ensure_ascii=False, indent=2, default=str))
    else:
        print(data)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Unified GPU monitor CLI")
    parser.add_argument("--config", type=Path, default=Path("config.yaml"), help="Path to YAML config file")
    parser.add_argument("--json", action="store_true", help="Render structured JSON")
    commands = parser.add_subparsers(dest="group", required=True)

    commands.add_parser("status")
    commands.add_parser("health")

    notify = commands.add_parser("notify")
    notify.add_argument("action", choices=["enable", "disable", "test"])
    notify.add_argument("--channel", default=None)

    alert = commands.add_parser("alert")
    alert.add_argument("action", choices=["ack", "silence"])
    alert.add_argument("--alert-key", default="")
    alert.add_argument("--mode", default="1h")

    config = commands.add_parser("config")
    config.add_argument("action", choices=["validate", "reload"])

    commands.add_parser("events")

    install = commands.add_parser("install")
    install.add_argument("action", choices=["check", "plan", "apply"])
    install.add_argument("--apply", action="store_true", help="Create a configuration backup only, without deploying services")

    update = commands.add_parser("update")
    update.add_argument("action", choices=["check", "plan", "rollback"])
    update.add_argument("--version", default=None)

    node = commands.add_parser("node")
    node.add_argument("action", choices=["list", "status", "summary"])
    node.add_argument("target", nargs="?")
    node.add_argument("--nodes", type=Path, default=Path("hub.nodes.yaml"), help="Hub nodes YAML path")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.group == "install":
        preflight = PreflightChecker().check(args.config)
        if args.action == "check" or not preflight["ok"]:
            _print(preflight, args.json)
            return EXIT_SUCCESS if preflight["ok"] else EXIT_INSTALL_OR_UPDATE
        plan = InstallPlanner().plan(Path.cwd(), args.config)
        if args.action == "apply":
            result = Installer().apply(plan, dry_run=not args.apply)
            code = "CONFIG_BACKUP_READY" if result.ok else "CONFIG_BACKUP_FAILED"
            _print({"ok": result.ok, "code": code if args.apply else "PLAN_ONLY", "message": result.message, "backup_path": str(result.backup_path) if result.backup_path else None}, args.json)
            return EXIT_SUCCESS if result.ok else EXIT_INSTALL_OR_UPDATE
        _print(plan.to_dict(), args.json)
        return EXIT_SUCCESS
    if args.group == "update":
        plan = UpdatePlan("current", args.version or "target", (), ("health",), "")
        manager = UpdateManager(lambda: False)
        if args.action == "rollback":
            _print({"ok": False, "code": "ROLLBACK_NOT_IMPLEMENTED", "message": "release rollback requires a versioned deployment target", "data": {}}, args.json)
            return EXIT_INSTALL_OR_UPDATE
        result = manager.apply(plan, dry_run=True)
        _print({"ok": result.ok, "code": result.code, "message": result.message, "data": {"target_version": plan.target_version, "rollback_available": result.rollback_available}}, args.json)
        return EXIT_SUCCESS if result.ok else EXIT_INSTALL_OR_UPDATE
    if args.group == "node":
        try:
            nodes = load_nodes(args.nodes)
        except (OSError, yaml.YAMLError, TypeError, ValueError, AttributeError):
            _print({"ok": False, "code": "INVALID_ARGUMENT", "message": "could not read node configuration"}, args.json)
            return EXIT_ARGUMENT_OR_CONFIG
        if args.action == "list":
            _print({"ok": True, "nodes": [node.name for node in nodes]}, args.json)
            return 0
        if not args.target:
            _print({"ok": False, "code": "INVALID_ARGUMENT", "message": "target is required"}, args.json)
            return EXIT_ARGUMENT_OR_CONFIG
        hub_control = HubControlService(lambda text, sender, source: execute_hub_command(nodes, text, sender=sender, source=source))
        result = hub_control.execute(Command(name="hub.text_command", payload={"text": f"{args.target} {args.action}"}, source="cli", actor="cli", request_id=str(uuid.uuid4())))
        _print({"ok": result.ok, "code": result.code, "message": result.message, "request_id": result.request_id, "data": result.data}, args.json)
        return exit_code({"ok": result.ok, "code": result.code})
    if args.group == "config" and args.action == "validate":
        valid = PreflightChecker().check(args.config)["ok"]
        _print({"ok": valid, "message": "configuration valid" if valid else "configuration invalid", "config": str(args.config)}, args.json)
        return EXIT_SUCCESS if valid else EXIT_ARGUMENT_OR_CONFIG
    _, runtime = load_runtime(args.config)
    query = RuntimeQueryService(runtime)
    control = RuntimeControlService(runtime)
    if args.group == "status":
        _print(query.status(), args.json)
        return 0
    if args.group == "health":
        _print(query.health(), args.json)
        return 0
    if args.group == "events":
        _print(query.events(), args.json)
        return 0
    if args.group == "config":
        result = control.execute(Command(name="config.reload", source="cli", actor="cli", request_id=str(uuid.uuid4())))
    elif args.group == "notify":
        name = f"notify.{args.action}" if args.action != "test" else "notify.test"
        result = control.execute(Command(name=name, payload={"channel": args.channel}, source="cli", actor="cli", request_id=str(uuid.uuid4())))
    else:
        name = "alert.acknowledge" if args.action == "ack" else "alert.silence"
        result = control.execute(Command(name=name, payload={"alert_key": args.alert_key, "mode": args.mode}, source="cli", actor="cli", request_id=str(uuid.uuid4())))
    _print({"ok": result.ok, "code": result.code, "message": result.message, "request_id": result.request_id, "data": result.data}, args.json)
    return 0 if result.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
