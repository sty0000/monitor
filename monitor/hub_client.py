from __future__ import annotations

import json
import math
import urllib.error
import urllib.parse
import urllib.request
from http.client import HTTPException
from typing import Any

from .commands import COMMAND_TIMEOUT_MESSAGES, CommandCode
from .hub_nodes import HubNode

MAX_NODE_RESPONSE_BYTES = 2 * 1024 * 1024


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _is_loopback(base_url: str) -> bool:
    host = (urllib.parse.urlsplit(base_url).hostname or "").lower()
    return host in {"127.0.0.1", "localhost", "::1"}


def _finite_number(value: str) -> float:
    result = float(value)
    if not math.isfinite(result):
        raise ValueError("non-finite JSON number")
    return result


def _request_json(node: HubNode, method: str, path: str, payload: dict[str, Any] | None = None) -> tuple[bool, Any]:
    alert_command = method == "POST" and path in {"/api/acknowledge-alert", "/api/alert-silence"}
    data = json.dumps(payload or {}).encode("utf-8") if payload is not None else None
    request = urllib.request.Request(node.base_url + path, data=data, method=method)
    request.add_header("Accept", "application/json")
    if payload is not None:
        request.add_header("Content-Type", "application/json")
    if node.token:
        request.add_unredirected_header("Authorization", f"Bearer {node.token}")
    try:
        handlers: list[Any] = [_NoRedirect]
        if _is_loopback(node.base_url):
            handlers.append(urllib.request.ProxyHandler({}))
        opener = urllib.request.build_opener(*handlers)
        with opener.open(request, timeout=node.timeout_seconds) as response:
            body = response.read(MAX_NODE_RESPONSE_BYTES + 1)
        if len(body) > MAX_NODE_RESPONSE_BYTES:
            return False, {"code": "INVALID_RESPONSE", "error": "node response too large"}
        parsed = json.loads(body.decode("utf-8"), parse_float=_finite_number, parse_constant=_finite_number)
        return True, parsed
    except urllib.error.HTTPError as exc:
        with exc:
            if alert_command and exc.code == 504:
                # Only forward known codes. Never echo node-supplied error text.
                try:
                    body = exc.read(1025)
                    parsed = json.loads(body) if len(body) <= 1024 else None
                    if isinstance(parsed, dict) and parsed.get("ok") is False:
                        code = parsed.get("code")
                        if isinstance(code, str) and code in COMMAND_TIMEOUT_MESSAGES:
                            return False, {"code": code, "error": COMMAND_TIMEOUT_MESSAGES[code]}
                except TimeoutError:
                    code = CommandCode.OUTCOME_UNKNOWN
                    return False, {"code": code, "error": COMMAND_TIMEOUT_MESSAGES[code]}
                except (HTTPException, OSError, ValueError, RecursionError):
                    pass
        code = "AUTH_FAILED" if exc.code in (401, 403) else "NODE_ERROR"
        return False, {"code": code, "error": f"HTTP {exc.code}"}
    except (ValueError, RecursionError):
        return False, {"code": "INVALID_RESPONSE", "error": "invalid node response"}
    except Exception as exc:  # do not include request, response or exception text in the summary
        if isinstance(getattr(exc, "reason", exc), TimeoutError):
            if alert_command:
                code = CommandCode.OUTCOME_UNKNOWN
                return False, {"code": code, "error": COMMAND_TIMEOUT_MESSAGES[code]}
            return False, {"code": "TIMEOUT", "error": "HTTP timeout"}
        return False, {"code": "UNREACHABLE", "error": "node unavailable"}


def fetch_json(node: HubNode, path: str) -> tuple[bool, Any]:
    return _request_json(node, "GET", path)


def post_json(node: HubNode, path: str, payload: dict[str, Any]) -> tuple[bool, Any]:
    return _request_json(node, "POST", path, payload)
