import asyncio
import unittest
import io
import subprocess
import sys
from threading import Event
from unittest.mock import Mock, patch

from tornado.testing import AsyncHTTPTestCase

from controller import phone_access as phone
from controller import publish_phone as publish


class TemporaryCopyTest(unittest.TestCase):
    def setUp(self):
        self.clip = Mock()
        self.clip.GetClipboardSequenceNumber.return_value = 8
        self.copy = phone.TemporaryCopy(self.clip, 123)
        password = patch.object(phone, "read_password", return_value=b"test-only")
        password.start()
        self.addCleanup(password.stop)

    def test_copy_and_clear(self):
        self.copy.copy()
        self.clip.RegisterClipboardFormat.assert_called_once_with("ExcludeClipboardContentFromMonitorProcessing")
        self.clip.SetClipboardData.assert_called_once_with(self.clip.RegisterClipboardFormat.return_value, b"\x01\0\0\0")
        self.clip.SetClipboardText.assert_called_once_with("test-only", self.clip.CF_UNICODETEXT)
        self.assertTrue(self.copy.clear())
        self.assertFalse(self.copy.clear())
        self.assertEqual(self.clip.EmptyClipboard.call_count, 2)
        self.assertEqual(self.clip.CloseClipboard.call_count, 2)
        self.clip.GetClipboardData.assert_not_called()

    def test_keep_newer_item(self):
        self.copy.copy()
        self.clip.GetClipboardSequenceNumber.return_value = 9
        self.assertFalse(self.copy.clear())
        self.clip.EmptyClipboard.assert_called_once()

    def test_retry_when_busy(self):
        self.copy.copy()
        self.clip.OpenClipboard.side_effect = [OSError(), None]
        with self.assertRaises(OSError):
            self.copy.clear()
        self.assertTrue(self.copy.clear())

    def test_no_plaintext_when_exclusion_fails(self):
        self.clip.SetClipboardData.side_effect = OSError()
        with self.assertRaises(OSError):
            self.copy.copy()
        self.clip.SetClipboardText.assert_not_called()
        self.clip.CloseClipboard.assert_called_once()


class PublishTest(unittest.TestCase):
    def test_login_after_dashboard_start(self):
        host = "example.tail123.ts.net"
        route = {"Web": {host+":443": {"Handlers": {"/": {"Proxy": publish.TARGET}}}},
                 "AllowFunnel": {host+":443": True}}
        running = {"BackendState": "Running", "Self": {"DNSName": host+"."}}
        stop = Mock()
        stop.is_set.return_value = False
        report = Mock()
        with patch.object(publish, "status", side_effect=[
                {"BackendState": "NeedsLogin"}, running, {}, route, running, route]), \
                patch.object(phone, "initialize"), patch.object(phone, "read_password", return_value=b"test"), \
                patch.object(phone.mobile, "snapshot", return_value={"hosts": ["example"]}), \
                patch.object(publish, "start_backend") as start, patch.object(publish, "enable_funnel") as enable:
            publish.on_startup(stop, report)
            stop.wait.assert_called_once_with(60)
            start.assert_called_once_with(host)
            report.assert_called_with("已配置只读访问", "https://"+host+"/")
            publish.on_startup(stop, report)
            self.assertEqual(start.call_count, 2)
            enable.assert_called_once_with(True)

    def test_stop_while_waiting(self):
        stop = Event()
        with patch.object(publish, "status", return_value={"BackendState": "Stopped"}) as check:
            publish.on_startup(stop, lambda msg: stop.set())
            check.assert_called_once()

    def test_approval_prompt_does_not_expose_output(self):
        link = "https://login.tailscale.com/f/funnel?node=example"
        error = publish.FunnelApproval(("other text " + link + "\nmore text").encode())
        self.assertEqual(error.link, link)
        self.assertFalse(publish.FunnelApproval(b"https://example.com/").link)

    def test_no_route_before_login_page_ready(self):
        state = {"BackendState": "Running", "Self": {"DNSName": "example.tail123.ts.net."}}
        with patch.object(publish, "status", side_effect=[state, {}]), \
                patch.object(phone, "initialize"), patch.object(phone, "read_password", return_value=b"test"), \
                patch.object(phone.mobile, "snapshot", return_value={"hosts": ["example"]}), \
                patch.object(publish, "verify_local", side_effect=RuntimeError("not protected")), \
                patch.object(publish, "enable_funnel") as enable:
            with self.assertRaises(RuntimeError):
                publish.publish(background=True)
            enable.assert_not_called()

    def test_no_login(self):
        with patch.object(publish, "status", return_value={"BackendState": "NeedsLogin"}), \
                patch.object(publish, "start_backend") as start:
            with self.assertRaises(RuntimeError):
                publish.main()
            start.assert_not_called()

    def test_keep_other_routes(self):
        host = "example.tail123.ts.net"
        key = host + ":443"
        self.assertFalse(publish.existing({}, host))
        config = {"Web": {key: {"Handlers": {"/": {"Proxy": publish.TARGET}}}},
                  "AllowFunnel": {key: True}}
        self.assertTrue(publish.existing(config, host))
        config["Web"][key]["Handlers"]["/"]["Proxy"] = "http://127.0.0.1:18897"
        with self.assertRaises(RuntimeError):
            publish.existing(config, host)

    def test_backend_subprocess_flags_import_controller(self):
        proc = subprocess.run(
            [sys.executable, "-EsB", "-c", "import importlib.util; assert importlib.util.find_spec('controller.phone_access')"],
            cwd=publish.REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)


class PhoneAccessTest(AsyncHTTPTestCase):
    host = "example.tail123.ts.net"

    def setUp(self):
        # Avoid the Proactor helper thread during Tornado test teardown on Windows.
        if sys.platform == "win32":
            with patch.object(asyncio, "new_event_loop", asyncio.SelectorEventLoop):
                super().setUp()
        else:
            super().setUp()

    def get_app(self):
        return phone.application(self.host, b"example-test-only")

    def request(self, path="/", *, body=None, cookie=None, **headers):
        h = {"Host": self.host, "Origin": "https://" + self.host, **headers}
        if cookie:
            h["Cookie"] = cookie
        return self.fetch(path, headers=h, method="POST" if body is not None else "GET",
                          body=body, follow_redirects=False)

    def test_readonly(self):
        with patch.object(phone.mobile, "snapshot") as fetch:
            response = self.request()
            self.assertIn(b'type="password"', response.body)
            self.assertNotIn(b'node-order-script', response.body)
            self.assertEqual(response.headers["Content-Security-Policy"], phone.PHONE_CSP)
            self.assertNotIn(b"<article>", response.body)
            self.assertEqual(self.request(Host="other.example").code, 403)
            self.assertEqual(self.request("/login", body="password=wrong").code, 401)
            self.assertEqual(self.request("/login", body="password=example-test-only",
                                          Origin="https://other.example").code, 403)
            self.assertEqual(self.request(cookie=phone.COOKIE + "=invalid").code, 200)
            fetch.assert_not_called()

    def test_isolated_controller(self):
        self.assertEqual(phone.PORT, 18899)
        self.assertEqual(phone.KEY.parent.name, "MonitorController")
        self.assertNotEqual(phone.COOKIE, "__Host-clusterwatch")
        response = io.BytesIO(b'{"hosts":[]}')
        response.status = 200
        with patch.object(phone.mobile.http.client, "HTTPConnection") as connect:
            conn = connect.return_value
            conn.getresponse.return_value = response
            self.assertEqual(phone.mobile.snapshot(), {"hosts": []})
            connect.assert_called_once_with("127.0.0.1", 18897, timeout=5)
            conn.request.assert_called_once_with("GET", "/api")
            conn.close.assert_called_once()

    def test_authorized(self):
        response = self.request("/login", body="password=example-test-only")
        self.assertEqual(response.code, 303)
        header = response.headers["Set-Cookie"]
        for flag in ("Secure", "HttpOnly", "SameSite=Strict", "Path=/"):
            self.assertIn(flag, header)
        cookie = header.split(";")[0]
        data = {"hosts": ["ServerA"], "updated": 1, "nodes": {
            "ServerA": {"seen": 1, "tasks": [{"name": "<script>", "step": 1, "target": 2}]}}}
        with patch.object(phone.mobile, "snapshot", return_value=data):
            response = self.request(cookie=cookie)
            self.assertIn(b"<article>", response.body)
            self.assertIn(b"<progress", response.body)
            self.assertNotIn(b"<script>", response.body)
            self.assertEqual(response.body.count(b'<script id="node-order-script">'), 1)
            self.assertIn(b'id="orderOpen"', response.body)
            self.assertEqual(response.headers["Content-Security-Policy"],
                             phone.PHONE_CSP + "; " + phone.mobile.ORDER_CSP)
            self.assertNotIn(b"fetch(", response.body)
            self.assertIn("no-store", response.headers["Cache-Control"])
            for path in ("/api", "/stop", "/plans", "/send", "/preview", "/bind"):
                self.assertEqual(self.request(path, cookie=cookie).code, 404)
                self.assertEqual(self.request(path, cookie=cookie, body="").code, 404)
            logout = self.request("/logout", cookie=cookie, body="")
            self.assertEqual(logout.code, 303)
            self.assertIn("expires=", logout.headers["Set-Cookie"].lower())

    def test_throttling(self):
        for _ in range(12):
            self.assertEqual(self.request("/login", body="password=x").code, 401)
        self.assertEqual(self.request("/login", body="password=x").code, 429)


if __name__ == "__main__":
    unittest.main()
