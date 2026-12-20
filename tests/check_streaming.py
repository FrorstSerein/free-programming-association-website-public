"""Local-only streaming, receipts and TLS integration with synthetic data."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, closing
from dataclasses import replace
from http.client import HTTPConnection, HTTPSConnection
from http.server import BaseHTTPRequestHandler
from io import BytesIO
import json
import os
from pathlib import Path
import secrets
import ssl
import sys
import tempfile
from threading import Event, Thread
import time
import unittest
from unittest.mock import patch

from check_preview import Client, SITE, register
from check_release import local_port, process_ready
from check_xiaoyou import QuietPreview, server
from association import SiteConfig, database, initialize
from preview import preview_verification
import xiaoyou


def frame(content="", finish=None, reasoning=None):
    choice = {"delta": {"content": content, "reasoning_content": reasoning}, "finish_reason": finish}
    return b"data: " + json.dumps({"choices": [choice]}, ensure_ascii=False).encode() + b"\n\n"


class Provider(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.requests.append(body)
        self.send_response(self.server.code)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        if self.server.code == 402:
            return
        self.wfile.write(b": keep-alive\n\n" + frame(reasoning="private reasoning") + frame("第一段🌱"))
        self.wfile.flush()
        if not self.server.release.wait(6):
            self.server.late = True
        if not self.server.interrupt:
            self.wfile.write(frame("第二段", "stop") + b"data: [DONE]\n\n")


class StreamTests(unittest.TestCase):
    def setUp(self):
        stack = self.enterContext(ExitStack())
        self.home = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.db = self.home / "association.sqlite3"
        stack.enter_context(patch.dict(os.environ, XIAOYOU_MODE="auto", DASHSCOPE_WORKSPACE_ID="",
                                         no_proxy="127.0.0.1,localhost", ASSOCIATION_DB_KEY=secrets.token_hex(32)))
        for name in ("DASHSCOPE_API_KEY", "DEEPSEEK_API_KEY", "ASSOCIATION_DB_KEY"):
            os.environ.pop(name + "_FILE", None)
        stack.enter_context(patch.object(xiaoyou, "_recent", {}))
        stack.enter_context(patch.object(xiaoyou, "_quota", {}))
        initialize(self.db)
        self.site = stack.enter_context(server(QuietPreview))
        self.origin = f"http://127.0.0.1:{self.site.server_port}"
        self.site.site_config = SiteConfig(self.db, self.origin, True, preview_verification())
        self.client = Client(self.site.server_port)
        register(self.client, self.home, {"username": "stream-test", "password": secrets.token_urlsafe(24)})
        self.stubs = {}
        urls = {}
        for name, provider in xiaoyou.PROVIDERS.items():
            os.environ[provider.key_name] = secrets.token_hex(24)
            stub = stack.enter_context(server(Provider))
            stub.release = Event()
            stack.callback(stub.release.set)
            stub.requests, stub.interrupt, stub.code, stub.late = [], False, 200, False
            self.stubs[name] = stub
            urls[name] = replace(provider, url=f"http://127.0.0.1:{stub.server_port}/chat/completions")
        stack.enter_context(patch.dict(xiaoyou.PROVIDERS, urls))

    def request(self, conn, origin, question="你好"):
        conn.request("POST", "/api/guide/chat", json.dumps({"question": question}), {
            "Origin": origin, "Cookie": self.client.session, "Content-Type": "application/json",
            "Accept": "text/event-stream",
        })
        res = conn.getresponse()
        self.assertEqual(res.status, 200)
        self.assertIn("text/event-stream", res.headers["Content-Type"])
        self.assertIsNone(res.headers.get("Content-Length"))
        return res

    def prove_first_delta(self, conn, origin, name="qwen", question="你好"):
        stub = self.stubs[name]
        res = self.request(conn, origin, question)
        initial = b""
        try:
            while b"event: delta" not in initial or not initial.endswith(b"\n\n"):
                line = res.readline()
                self.assertTrue(line, "stream ended without a first delta")
                initial += line
            self.assertIn("第一段🌱", initial.decode())
            self.assertNotIn("第二段", initial.decode())
            self.assertFalse(stub.late, "proxy buffered the stream")
        finally:
            stub.release.set()
        data = initial + res.read()
        self.assertIn("第二段", data.decode())
        self.assertNotIn(b"private reasoning", data)
        self.assertIn(b"event: done", data)
        self.assertTrue(stub.requests[0]["stream"])
        return data.decode()

    def test_preview_first_delta_quota_and_context(self):
        self.stubs["qwen"].code = 402
        with closing(HTTPConnection("127.0.0.1", self.site.server_port, timeout=4)) as conn:
            data = self.prove_first_delta(conn, self.origin, "deepseek")
        self.assertIn('"route":"deepseek"', data)
        self.assertIn('"exhausted":["qwen"]', data)
        self.assertEqual(self.stubs["qwen"].requests[0]["messages"], self.stubs["deepseek"].requests[0]["messages"])

    def test_offline_and_both_quotas(self):
        for stub in self.stubs.values():
            stub.code = 402
        for _ in range(2):
            with closing(HTTPConnection("127.0.0.1", self.site.server_port, timeout=3)) as conn:
                data = self.request(conn, self.origin).read().decode()
                self.assertIn('"exhausted":["qwen","deepseek"]', data)
                self.assertIn('"reason":"quota"', data)
                self.assertIn("event: done", data)
                self.assertIn("你好", data)
        self.assertEqual([len(s.requests) for s in self.stubs.values()], [1, 1])
        Client(self.site.server_port).request("/api/guide/chat", 401, {"question": "你好"}, Accept="text/event-stream")
        self.client.request("/api/guide/chat", 400, {"question": ""}, Accept="text/event-stream")

    def test_early_close_returns_all_provider_slots(self):
        for _ in range(5):
            stream = xiaoyou.event_stream(xiaoyou.prepare({"question": "你好"}, None), 1, self.home)
            with closing(stream):
                self.assertIn(b"event: start", next(stream))
                self.assertIn(b"event: delta", next(stream))
        self.stubs["qwen"].release.set()
        self.assertEqual(len(self.stubs["qwen"].requests), 5)

    def test_interrupt_no_second_model_and_release_slot(self):
        stub = self.stubs["deepseek"]
        stub.interrupt = True
        stub.release.set()
        for _ in range(5):
            with closing(HTTPConnection("127.0.0.1", self.site.server_port, timeout=3)) as conn:
                data = self.request(conn, self.origin, "用 Python 写一个二分查找").read()
                self.assertIn(b"event: interrupted", data)
                self.assertNotIn(b"event: done", data)
                self.assertNotIn(b"private reasoning", data)
        self.assertFalse(self.stubs["qwen"].requests)

    def test_split_secret_reasoning_and_truncation(self):
        key = secrets.token_hex(16)
        for data in [frame(key[:5]) + frame(key[5:]), frame("<thi") + frame("nk>"), frame("ok")]:
            output = []
            with self.assertRaises(ValueError):
                for chunk in xiaoyou.checked_deltas(BytesIO(data), [key], time.monotonic()+1):
                    output.append(chunk)
            self.assertTrue(key not in "".join(output))
            self.assertNotIn("<think>", "".join(output))

    def test_health_and_idempotent_write(self):
        for path in ("/health/live", "/health/ready"):
            self.client.request(path, 200)
        key = secrets.token_hex(16)
        post = {"kind": "post", "category": "学习交流", "title": "回环发帖", "body": "仅应发布一次"}
        def publish(_):
            client = Client(self.site.server_port)
            client.session = self.client.session
            return client.request("/api/entries", 201, post, **{"Idempotency-Key": key})
        with ThreadPoolExecutor(3) as pool:
            results = list(pool.map(publish, range(3)))
        self.assertEqual(len({item["id"] for _, item in results}), 1)
        self.assertEqual(sum(bool(h.get("Idempotency-Replayed")) for h, _ in results), 2)
        self.client.request("/api/entries", 409, {**post, "title": "不同内容"}, **{"Idempotency-Key": key})
        Client(self.site.server_port).request("/api/entries", 401, post, **{"Idempotency-Key": key})
        with database(self.db) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM entries").fetchone()[0], 1)
        with patch.dict(os.environ, ASSOCIATION_DB_KEY_FILE="missing"):
            self.client.request("/health/ready", 503)
            self.client.request("/health/live", 200)

    def test_secret_files_only(self):
        for provider in xiaoyou.PROVIDERS.values():
            del os.environ[provider.key_name]
            file = self.home / provider.key_name
            file.write_text(secrets.token_hex(20) if provider.model.startswith("qwen") else "", encoding="ascii")
            os.environ[provider.key_name+"_FILE"] = str(file)
        self.assertEqual(self.client.request("/api/guide/status", 200)[1]["providers"], ["qwen"])
        file.unlink()
        self.assertTrue(self.client.request("/api/guide/status", 200)[1]["locked"])

    @unittest.skipUnless(os.environ.get("TEST_GATEWAY") and os.environ.get("TEST_CADDY"), "requires local gateway and Caddy")
    def test_https_caddy_rust_fastapi_early_delta(self):
        import uvicorn
        from association_api import create_app
        listen, api, tls = local_port(), local_port(), local_port()
        origin = f"https://localhost:{tls}"
        os.environ.update(ASSOCIATION_DATA_DIR=str(self.home), ASSOCIATION_PUBLIC_ORIGIN=origin,
                          ASSOCIATION_REGISTRATION_OPEN="0")
        app = uvicorn.Server(uvicorn.Config(create_app(), host="127.0.0.1", port=api,
                                           proxy_headers=False, log_level="error"))
        worker = Thread(target=app.run, daemon=True)
        worker.start()
        try:
            for _ in range(100):
                if app.started:
                    break
                time.sleep(.05)
            self.assertTrue(app.started)
            self.scan_proxy(listen, api, tls, origin)
        finally:
            app.should_exit = True
            worker.join(5)

    def scan_proxy(self, listen, api, tls, origin):
        with process_ready([os.environ["TEST_GATEWAY"]], {
            "ASSOCIATION_GATEWAY_LISTEN": f"127.0.0.1:{listen}",
            "ASSOCIATION_UPSTREAM": f"127.0.0.1:{api}", "ASSOCIATION_TRUSTED_PROXY": "127.0.0.1",
        }, listen, self.home/"proxy.log"):
            config = (SITE/"ops"/"Caddyfile.local").read_text(encoding="utf-8")
            path = self.home/"Caddyfile"
            path.write_text(config.replace("localhost:8443", f"localhost:{tls}").replace(
                "127.0.0.1:8871", f"127.0.0.1:{listen}"), encoding="utf-8")
            with process_ready([os.environ["TEST_CADDY"], "run", "--adapter", "caddyfile", "--config", str(path)], {
                "XDG_DATA_HOME": str(self.home/"tls"), "XDG_CONFIG_HOME": str(self.home/"config"),
                "APPDATA": str(self.home/"tls"), "LOCALAPPDATA": str(self.home/"config")
            }, tls, self.home/"edge.log"):
                for _ in range(80):
                    ca = next(self.home.rglob("root.crt"), None)
                    if ca:
                        break
                    time.sleep(.05)
                self.assertTrue(ca, "local CA missing")
                ctx = ssl.create_default_context(cafile=str(ca))
                with closing(HTTPSConnection("localhost", tls, context=ctx, timeout=4)) as conn:
                    self.prove_first_delta(conn, origin)


if __name__ == "__main__":
    unittest.main(verbosity=2)
