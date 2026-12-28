"""Optional login for an existing HTTPS reverse proxy. Bind to loopback only."""
import argparse
import asyncio
import logging
import os
from pathlib import Path
import re
import secrets
import time
from collections import deque

from tornado import web

from . import mobile

KEY = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "MonitorController" / "phone.dpapi"
COOKIE = "__Host-monitorcontroller"
DAYS = 7
PORT = 18899
LOGIN = """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="apple-mobile-web-app-capable" content="yes"><title>训练看板</title>
<style>
body{margin:0;background:#091421;color:#eef4ff;font:16px/1.6 system-ui}
main{margin:16vh auto 24px;max-width:360px;padding:24px}
small{color:#62dfbe;letter-spacing:.12em}p{color:#baccdf}
input,button{font:inherit;box-sizing:border-box;width:100%;border:1px solid #364d65;
padding:14px;border-radius:12px;background:#142337;color:white;margin:8px 0}
button{background:#62dfbe;color:#091421;font-weight:bold;border:0}
</style><main><small>MONITOR · CLUSTERWATCH</small><h1>训练看板</h1>
<form method="post" action="/login">
<input type="hidden" autocomplete="username" name="username" value="viewer">
<label>访问密码<input name="password" type="password" autocomplete="current-password"
autocapitalize="none" required maxlength="128"></label><button>查看训练进度</button></form>
<p role="status">MESSAGE</p></main></html>"""
SIGN_OUT = """<form action="/logout" method="post">
<button style="background:#142337;border:0;color:#baccdf;font-size:16px;padding:12px 20px;border-radius:12px">退出登录</button>
</form></body>"""


def initialize():
    import win32crypt
    KEY.parent.mkdir(parents=True, exist_ok=True)
    if not KEY.exists():
        alphabet = "23456789abcdefghjkmnpqrstuvwxyz"
        password = "".join(secrets.choice(alphabet) for _ in range(24))
        data = win32crypt.CryptProtectData(password.encode(), "MonitorController phone", None, None, None, 1)
        with KEY.open("xb") as f:
            f.write(data)
    read_password()


def read_password():
    import win32crypt
    password = win32crypt.CryptUnprotectData(KEY.read_bytes(), None, None, None, 1)[1]
    if len(password) != 24:
        raise ValueError("Invalid local password file")
    return password


class TemporaryCopy:
    """Keep a clipboard revision number, never the password or previous contents."""
    def __init__(self, clipboard, hwnd):
        self.clip = clipboard
        self.hwnd = hwnd
        self.revision = None

    def copy(self):
        password = read_password().decode("ascii")
        clip = self.clip
        exclude = clip.RegisterClipboardFormat("ExcludeClipboardContentFromMonitorProcessing")
        clip.OpenClipboard(self.hwnd)
        try:
            clip.EmptyClipboard()
            self.revision = None
            try:
                # Exclude the item from Windows clipboard history and cloud sync.
                clip.SetClipboardData(exclude, b"\x01\x00\x00\x00")
                clip.SetClipboardText(password, clip.CF_UNICODETEXT)
                self.revision = clip.GetClipboardSequenceNumber()
                if not self.revision:
                    raise RuntimeError("Clipboard revision unavailable")
            except Exception:
                clip.EmptyClipboard()
                self.revision = None
                raise
        finally:
            clip.CloseClipboard()

    def clear(self):
        if self.revision is None:
            return False
        clip = self.clip
        clip.OpenClipboard(self.hwnd)
        try:
            # Compare while holding the clipboard open, so newer copies survive.
            unchanged = clip.GetClipboardSequenceNumber() == self.revision
            if unchanged:
                clip.EmptyClipboard()
            self.revision = None
            return unchanged
        finally:
            clip.CloseClipboard()


def show_password():
    import tkinter as tk
    from tkinter import ttk
    import win32clipboard
    root = tk.Tk()
    root.title("Monitor Controller · 手机访问密码")
    root.resizable(False, False)
    box = ttk.Frame(root, padding=(24, 18))
    box.pack()
    ttk.Label(box, text="手机看板访问密码", font=("Microsoft YaHei UI", 12, "bold")).pack()
    mask = "•" * 24
    label = ttk.Label(box, font=("Consolas", 20), text=mask)
    label.pack(pady=12)
    actions = ttk.Frame(box)
    actions.pack()
    message = tk.StringVar(value="复制后 30 秒或关闭窗口时清除密码")
    ttk.Label(box, textvariable=message).pack(pady=(12, 0))
    clip = TemporaryCopy(win32clipboard, root.winfo_id())
    timer = None
    hide_timer = None

    def hide():
        nonlocal hide_timer
        label.configure(text=mask)
        reveal_button.configure(text="显示密码 60 秒")
        hide_timer = None

    def reveal():
        nonlocal hide_timer
        if hide_timer is not None:
            root.after_cancel(hide_timer)
            hide()
            return
        try:
            label.configure(text=read_password().decode("ascii"))
        except Exception:
            message.set("无法读取密码，请检查当前 Windows 账户")
            return
        reveal_button.configure(text="隐藏密码")
        hide_timer = root.after(60000, hide)

    def clear(closing=False):
        nonlocal timer
        if timer is not None:
            root.after_cancel(timer)
            timer = None
        try:
            cleared = clip.clear()
        except Exception:
            message.set("剪贴板正忙，正在重试清除")
            timer = root.after(500, clear, closing)
            return
        if closing:
            root.destroy()
        else:
            message.set("已清除剪贴板中的密码" if cleared else "已保留你后来复制的内容")

    def copy():
        nonlocal timer
        try:
            clip.copy()
        except Exception:
            message.set("复制失败，请稍后重试")
            return
        if timer is not None:
            root.after_cancel(timer)
        timer = root.after(30000, clear)
        message.set("已复制到本机，30 秒后或关闭窗口时清除")

    def close():
        root.withdraw()
        clear(closing=True)

    ttk.Button(actions, text="复制密码", command=copy, width=16).pack(side="left", padx=5)
    reveal_button = ttk.Button(actions, text="显示密码 60 秒", command=reveal, width=16)
    reveal_button.pack(side="left", padx=5)
    root.protocol("WM_DELETE_WINDOW", close)
    root.after(180000, close)
    root.mainloop()


PHONE_CSP = ("default-src 'none'; style-src 'unsafe-inline'; "
             "frame-ancestors 'none'; base-uri 'none'; form-action 'self'")


class Phone(web.RequestHandler):
    def set_default_headers(self):
        self.set_header("Cache-Control", "private, no-store")
        self.set_header("X-Content-Type-Options", "nosniff")
        self.set_header("X-Robots-Tag", "noindex, nofollow")
        self.set_header("Referrer-Policy", "same-origin")
        self.set_header("Content-Security-Policy", PHONE_CSP)

    def prepare(self):
        if self.request.host.lower() != self.settings["public_host"]:
            raise web.HTTPError(403)
        if self.request.method == "POST":
            if self.request.headers.get("Origin") != "https://" + self.settings["public_host"]:
                raise web.HTTPError(403)
            if self.request.headers.get("Content-Type", "").split(";")[0] != "application/x-www-form-urlencoded":
                raise web.HTTPError(415)

    def login(self, message="仅限本人查看 · 登录有效期最长 7 天", status=200):
        self.set_status(status)
        self.finish(LOGIN.replace("MESSAGE", message))

    async def get(self):
        if self.request.path != "/":
            raise web.HTTPError(405)
        if self.get_signed_cookie(COOKIE, max_age_days=DAYS, min_version=2) != b"viewer":
            return self.login()
        try:
            data = await asyncio.to_thread(mobile.snapshot)
            page = mobile.render(data)
        except Exception:
            self.set_status(503)
            self.finish('<meta charset="utf-8"><meta http-equiv="refresh" content="60">电脑看板暂时不可用，稍后自动重试。')
            return
        self.set_header("Content-Security-Policy", PHONE_CSP + "; " + mobile.ORDER_CSP)
        self.finish(page.replace("</body>", SIGN_OUT))

    def post(self):
        if self.request.path == "/logout":
            self.clear_cookie(COOKIE, path="/", secure=True, httponly=True, samesite="Strict")
        elif self.request.path == "/login":
            failed = self.settings["failed"]
            now = time.monotonic()
            while failed and now - failed[0] >= 60:
                failed.popleft()
            if len(failed) >= 12:
                self.set_header("Retry-After", "60")
                return self.login("尝试次数过多，请稍候一分钟再试。", 429)
            supplied = self.get_body_argument("password", "", strip=False).encode()
            if not secrets.compare_digest(supplied, self.settings["password"]):
                failed.append(now)
                return self.login("密码不正确，请重新输入。", 401)
            self.set_signed_cookie(COOKIE, b"viewer", expires_days=DAYS, secure=True,
                                   httponly=True, samesite="Strict", path="/")
        else:
            raise web.HTTPError(405)
        self.redirect("/", status=303)


def application(host, password):
    if not re.fullmatch(r"[a-z0-9-]+[.][a-z0-9-]+[.]ts[.]net(?::(?:8443|10000))?", host):
        raise ValueError("Expected the computer's Tailscale DNS name")
    if not password:
        raise ValueError("Missing password")
    return web.Application([(r"/(?:login|logout)?", Phone)], public_host=host,
                           password=password, failed=deque(), cookie_secret=secrets.token_bytes(32),
                           log_function=lambda handler: None)


async def serve(host):
    app = application(host, read_password())
    app.listen(PORT, address="127.0.0.1", max_header_size=16384, max_body_size=2048,
               body_timeout=10, idle_connection_timeout=30)
    await asyncio.Event().wait()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--init", action="store_true")
    group.add_argument("--show-password", action="store_true")
    group.add_argument("--host")
    args = parser.parse_args()
    if args.init:
        initialize()
    elif args.show_password:
        show_password()
    else:
        logging.getLogger("tornado").addHandler(logging.NullHandler())
        asyncio.run(serve(args.host))
