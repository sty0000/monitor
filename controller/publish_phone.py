"""Start the password-protected phone view and publish only that service via Funnel."""
from __future__ import annotations

import http.client
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

from . import phone_access as phone

REPO_ROOT = Path(__file__).resolve().parent.parent
CLI = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Tailscale" / "tailscale.exe"
TARGET = f"http://127.0.0.1:{phone.PORT}"


def status(*args: str) -> dict:
    output = subprocess.check_output(
        [CLI, *args, "--json"],
        timeout=20,
        stderr=subprocess.PIPE,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    return json.loads(output) or {}


def existing(config: dict, host: str) -> bool:
    if not any(config.values()):
        return False
    addr = host + ":443"
    web = config.get("Web", {})
    if (
        web.get(addr, {}).get("Handlers") == {"/": {"Proxy": TARGET}}
        and config.get("AllowFunnel", {}).get(addr) is True
    ):
        return True
    raise RuntimeError("已有其他 Tailscale 共享配置，已保留原设置并停止发布。")


def verify_local(host: str) -> None:
    for path, expected in (("/", 200), ("/api", 404), ("/stop", 404)):
        conn = http.client.HTTPConnection("127.0.0.1", phone.PORT, timeout=4)
        try:
            conn.request("GET", path, headers={"Host": host})
            response = conn.getresponse()
            body = response.read()
            if response.status != expected or b"<article>" in body:
                raise RuntimeError("本机只读页校验失败。")
            if path == "/" and (b'action="/login"' not in body or b'type="password"' not in body):
                raise RuntimeError("本机没有显示登录页。")
        finally:
            conn.close()


def start_backend(host: str) -> None:
    try:
        verify_local(host)
        return
    except ConnectionRefusedError:
        pass
    exe = Path(sys.executable)
    pythonw = exe.with_name("pythonw.exe")
    runner = pythonw if pythonw.exists() else exe
    process = subprocess.Popen(
        [str(runner), "-EsB", "-m", "controller.phone_access", "--host", host],
        cwd=REPO_ROOT,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    for _ in range(20):
        time.sleep(0.4)
        if process.poll() is not None:
            break
        try:
            verify_local(host)
            return
        except ConnectionRefusedError:
            continue
    raise RuntimeError(f"本机密码页未就绪，请检查 {phone.PORT} 端口。")


class WaitingForLogin(RuntimeError):
    pass


class FunnelApproval(RuntimeError):
    def __init__(self, output: bytes | None) -> None:
        super().__init__("请在电脑上完成 Funnel 首次授权")
        match = re.search(rb"https://login[.]tailscale[.]com/f/funnel[?]node=[a-zA-Z0-9_-]+", output or b"")
        self.link = match.group().decode("ascii") if match else ""


def enable_funnel(background: bool) -> None:
    command = [CLI, "funnel", "--bg", "--https=443", TARGET]
    if not background:
        print("本机密码页已通过检查。若 Tailscale 提示授权，请在浏览器确认 Funnel 设置。", flush=True)
        subprocess.run(command, check=True)
        return
    try:
        result = subprocess.run(
            command,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=25,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired as exc:
        raise FunnelApproval(exc.output) from None
    if result.returncode:
        approval = FunnelApproval(result.stdout)
        if approval.link:
            raise approval
        result.check_returncode()


def publish(*, background: bool = False) -> str:
    state = status("status")
    if state.get("BackendState") != "Running":
        raise WaitingForLogin("请从电脑右下角 Tailscale 图标登录并连接")
    host = state["Self"]["DNSName"].rstrip(".").lower()
    phone.initialize()
    phone.application(host, phone.read_password())
    active = existing(status("funnel", "status"), host)
    if not phone.mobile.snapshot().get("hosts"):
        raise RuntimeError("请先启动电脑看板。")
    start_backend(host)
    if not active:
        enable_funnel(background)
        if not existing(status("funnel", "status"), host):
            raise RuntimeError("未能确认 Funnel 路由。")
    return f"https://{host}/"


def on_startup(stop, report) -> None:
    while not stop.is_set():
        try:
            url = publish(background=True)
        except WaitingForLogin as exc:
            report(str(exc) + "，连接后自动发布")
        except FunnelApproval as exc:
            report(str(exc) if exc.link else "等待 Funnel 授权，请运行 python -m controller.publish_phone 查看提示", exc.link)
        except RuntimeError as exc:
            report(str(exc))
        except (ValueError, KeyError, OSError, subprocess.SubprocessError, http.client.HTTPException):
            report("暂时无法发布，稍后自动重试")
        else:
            report("已配置只读访问", url)
            return
        stop.wait(60)


def main() -> None:
    url = publish()
    print(f"只读页已配置。请在手机浏览器打开 {url}")
    print("查看访问密码请运行：python -m controller.phone_access --show-password")


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, ValueError, OSError, subprocess.SubprocessError) as exc:
        sys.exit(str(exc))
