import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import secrets
from pathlib import Path
import socket
import subprocess
import sys
import sysconfig
from tempfile import TemporaryDirectory
from threading import Event, Thread
import time
from urllib.parse import urlsplit

from check_preview import Client, SITE, check_preview, create_account, register, upload


LOOPBACK = "127.0.0.1"
REQUEST_LIMIT = 11_250_348


def local_port():
    with socket.socket() as listener:
        listener.bind((LOOPBACK, 0))
        return listener.getsockname()[1]


@contextmanager
def process_ready(command, env, port, log):
    environment = os.environ.copy()
    environment.pop("ASSOCIATION_TRUSTED_PROXY", None)
    environment.update(env)
    with log.open("w", encoding="utf-8") as output, subprocess.Popen(
        command, cwd=SITE, env=environment,
        stdout=output, stderr=subprocess.STDOUT,
    ) as process:
        try:
            for _ in range(150):
                if process.poll() is not None:
                    break
                try:
                    with socket.create_connection((LOOPBACK, port), timeout=0.1):
                        break
                except (ConnectionRefusedError, TimeoutError):
                    time.sleep(0.1)
            else:
                raise AssertionError("Server startup timed out")
            assert process.poll() is None, log.read_text(encoding="utf-8")
            yield port
        finally:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=10)


def offline_app():
    if os.name == "nt" and "TEST_SITE_PACKAGES" in os.environ:
        import site
        site.addsitedir(os.environ["TEST_SITE_PACKAGES"])
    # The real API and gateway run unchanged. Capture delivery in the isolated test directory.
    import registration
    from association_api import create_app

    def capture(address, code, *, host, sender, password):
        assert host == "smtpdm.aliyun.com" and sender == "club@example.test" and password == "offline"
        assert address.endswith("@example.test")
        inbox = Path(os.environ["ASSOCIATION_DATA_DIR"]) / "test-inbox.txt"
        inbox.write_text(code, encoding="ascii")

    registration.send_email = capture
    return create_app()


@contextmanager
def serve_api(directory, public_origin=None, registration_open=True):
    port = local_port()
    executable = sys.executable
    environment = {
        "ASSOCIATION_DATA_DIR": str(directory),
        "ASSOCIATION_PUBLIC_ORIGIN": public_origin or f"http://{LOOPBACK}:{port}",
        "ASSOCIATION_REGISTRATION_OPEN": str(int(registration_open)),
        "ASSOCIATION_VERIFICATION_SECRET": secrets.token_hex(32),
        "ASSOCIATION_SMTP_FROM": "club@example.test",
        "ASSOCIATION_SMTP_HOST": "smtpdm.aliyun.com",
        "ASSOCIATION_SMTP_PORT": "465",
        "ASSOCIATION_SMTP_USER": "club@example.test",
        "ASSOCIATION_SMTP_PASSWORD": "offline",
        "XIAOYOU_MODE": "offline",
    }
    if os.name == "nt" and sys.prefix != sys.base_prefix:
        # Use the interpreter directly so terminating it also closes SQLite and log handles.
        executable = sys._base_executable
        environment["TEST_SITE_PACKAGES"] = sysconfig.get_path("purelib")
        environment["PYTHONPATH"] = os.pathsep.join(filter(None, [
            sysconfig.get_path("purelib"), os.environ.get("PYTHONPATH"),
        ]))
    with process_ready(
        [executable, "-B", "-X", "utf8", "-m", "uvicorn", "--app-dir", "tests", "check_release:offline_app", "--factory",
         "--host", LOOPBACK, "--port", str(port), "--no-proxy-headers", "--no-access-log"],
        environment, port, directory / "uvicorn.log",
    ):
        yield port


def chunked_limit(port, host, size, expected, path="/api/logout"):
    # A valid empty JSON object padded with whitespace isolates the transport limit.
    def chunks():
        yield b"{}"
        remaining = size - 2
        block = b" " * 65536
        while remaining:
            part = block[:remaining]
            yield part
            remaining -= len(part)

    with_connection = HTTPConnection(LOOPBACK, port, timeout=12)
    try:
        with_connection.request("POST", path, body=chunks(), headers={
            "Host": host, "Content-Type": "application/json",
        }, encode_chunked=True)
        response = with_connection.getresponse()
        assert response.status == expected, response.status
        payload = json.loads(response.read())
        assert ("error" in payload) == (expected >= 400)
    finally:
        with_connection.close()


def binary_transfer(client, host, origin):
    # Include byte values outside UTF-8, several SQLCipher chunks, and a replay.
    data = bytes(range(256)) * 1025
    fields = {"kind": "resource", "title": "跨块上传", "category": "算法训练",
              "attachment": {"name": "资料.txt", "data": len(data)}}
    metadata = json.dumps(fields, ensure_ascii=False).encode()
    body = len(metadata).to_bytes(4, "big") + metadata + data
    headers = {"Host": host, "Origin": origin, "Cookie": client.session,
               "Content-Type": "application/octet-stream", "Idempotency-Key": secrets.token_hex(16)}

    def send(raw, expected):
        conn = HTTPConnection(LOOPBACK, client.port, timeout=10)
        try:
            conn.request("POST", "/api/entries", raw, headers)
            res = conn.getresponse()
            result = json.loads(res.read())
            assert res.status == expected, (res.status, result)
            return result, res.getheader("Idempotency-Replayed")
        finally:
            conn.close()

    send(body[:-1], 400)
    send(body + b"x", 400)
    result, replay = send(body, 201)
    assert not replay and send(body, 201) == (result, "true")
    send(body[:-1] + b"x", 409)
    path = f"/api/attachments/{result['id']}"
    conn = HTTPConnection(LOOPBACK, client.port, timeout=10)
    try:
        conn.request("HEAD", path, headers=headers)
        res = conn.getresponse()
        assert res.status == 200 and int(res.getheader("Content-Length")) == len(data) and not res.read()
        conn.request("GET", path, headers=headers)
        assert conn.getresponse().read(100) == data[:100]  # early cancellation
    finally:
        conn.close()
    assert client.request(path, 200, Host=host)[1] == data
    Client(client.port).request(path, 401, Host=host)


def check_gateway(directory, gateway):
    listen = local_port()
    public_origin = f"https://association.test:{listen}"
    host = urlsplit(public_origin).netloc
    with serve_api(directory, public_origin) as upstream, process_ready(
        [str(gateway)],
        {"ASSOCIATION_GATEWAY_LISTEN": f"{LOOPBACK}:{listen}",
         "ASSOCIATION_UPSTREAM": f"{LOOPBACK}:{upstream}"},
        listen, directory / "gateway.log",
    ):
        client = Client(listen)
        direct = Client(upstream)
        client.request("/api/session", 403)
        client.request("/api/register", 403, {}, Host=host, Origin="https://other.test")
        headers, login = client.request("/", 200, Host=host)
        assert b'data-page="login"' in login and headers["Cache-Control"] == "no-store"
        assert b'site-build/community.js?v=' in login
        client.request("/site-build/portal.js", 200, Host=host)
        client.request("/frontend/portal.js", 404, Host=host)
        client.request("/gateway/src/main.rs", 404, Host=host)
        client.request("/assets/archive/events-026.webp", 401, Host=host)
        credentials = {"username": "release-check", "password": secrets.token_urlsafe(24)}
        assert b'name="contact" type="email"' in login and b'data-simulated' not in login
        assert b'type="tel"' not in login and b'data-registration-only hidden' not in login
        headers, _ = register(client, directory, credentials, Host=host, Origin=public_origin)
        assert "Secure" in headers["Set-Cookie"]
        client.request("/member.html", 200, Host=host)
        client.request("/admin.html", 403, Host=host)
        _, created = client.request("/api/entries", 201, {
            "kind": "resource", "category": "课程资料", "title": "回环检查",
            "attachment": upload("课程.txt", b"file from isolated test"),
        }, Host=host, Origin=public_origin)
        _, entries = client.request("/api/entries?kind=%72esource&scope=mine", 200, Host=host)
        assert entries["entries"][0]["id"] == created["id"]
        headers, contents = client.request(f'/api/attachments/{created["id"]}', 200, Host=host)
        assert contents == b"file from isolated test"
        assert headers["Content-Disposition"].startswith("attachment; filename*=UTF-8''")
        assert headers["Cache-Control"] == "no-store" and "frame-ancestors" in headers["Content-Security-Policy"]
        binary_transfer(client, host, public_origin)
        direct.session = client.session
        _, session = direct.request("/api/session", 200, Host=host)
        assert session["user"]["username"] == credentials["username"]
        headers, _ = client.request("/api/logout", 200, {}, Host=host, Origin=public_origin)
        assert "Max-Age=0" in headers["Set-Cookie"] and "Secure" in headers["Set-Cookie"]
        client.session = direct.session
        client.request("/api/entries", 401, Host=host)
        for count in range(8):
            path = "/api/%6Cogin" if count % 2 else "/api/login"
            client.request(path, 400, {}, Host=host, **{
                "X-Forwarded-For": f"192.0.2.{count + 1}",
                "X-Association-Client-IP": f"192.0.2.{count + 1}",
            })
        headers, _ = client.request("//api/%6Cogin", 429, {}, Host=host)
        assert 1 <= int(headers["Retry-After"]) <= 60
        chunked_limit(upstream, host, REQUEST_LIMIT + 1, 413)
        chunked_limit(listen, host, 8192, 200)
        chunked_limit(listen, host, 8193, 413)
        chunked_limit(listen, host, REQUEST_LIMIT, 401, "/api/entries")
        chunked_limit(listen, host, REQUEST_LIMIT + 1, 413)
        connection = HTTPConnection(LOOPBACK, listen, timeout=8)
        try:
            connection.request("HEAD", "/site-build/portal.js", headers={"Host": host})
            response = connection.getresponse()
            assert response.status == 200 and int(response.headers["Content-Length"]) > 0
            assert response.read() == b""
        finally:
            connection.close()
    approved = {"username": "release-approved", "password": secrets.token_urlsafe(24)}
    create_account(directory, "member", approved["username"], approved["password"])
    with serve_api(directory, public_origin, registration_open=False) as upstream:
        direct = Client(upstream)
        _, login = direct.request("/login.html?mode=register", 200, Host=host)
        assert b"data-registration-only hidden" in login
        direct.request("/api/register", 403, approved, Host=host)
        direct.request("/api/register", 403, {"action": "send-code"}, Host=host)
        _, session = direct.request("/api/login", 200, approved, Host=host)
        assert session["user"]["role"] == "member"
    with process_ready(
        [str(gateway)],
        {"ASSOCIATION_GATEWAY_LISTEN": f"{LOOPBACK}:{listen}",
         "ASSOCIATION_UPSTREAM": f"{LOOPBACK}:{local_port()}"},
        listen, directory / "gateway-unavailable.log",
    ):
        headers, error = Client(listen).request("/api/session", 502, Host=host)
        assert error["error"] and headers["Cache-Control"] == "no-store"
    print("Gateway route/headers, isolated persistence, registration control, rate limits, chunked limits and 502 passed.")


def check_proxy_transport(directory, gateway):
    release = Event()

    class EchoHandler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            if self.path == "/stall":
                release.wait(30)
                return
            data = json.dumps({
                "target": self.path, "headers": {name.lower(): value for name, value in self.headers.items()},
            }).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Connection", "X-Upstream-Only")
            self.send_header("X-Upstream-Only", "discard")
            self.send_header("Set-Cookie", "first=one; Path=/")
            self.send_header("Set-Cookie", "second=two; Path=/")
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length", "0")))
            self.do_GET()

    with ThreadingHTTPServer((LOOPBACK, 0), EchoHandler) as upstream:
        thread = Thread(target=upstream.serve_forever, daemon=True)
        thread.start()
        listen = local_port()
        try:
            with process_ready(
                [str(gateway)],
                {"ASSOCIATION_GATEWAY_LISTEN": f"{LOOPBACK}:{listen}",
                 "ASSOCIATION_UPSTREAM": f"{LOOPBACK}:{upstream.server_port}",
                 "ASSOCIATION_TRUSTED_PROXY": LOOPBACK},
                listen, directory / "gateway-transport.log",
            ):
                def request(method, target, headers=None, body=None, expected=200):
                    connection = HTTPConnection(LOOPBACK, listen, timeout=25)
                    try:
                        connection.request(method, target, headers=headers or {}, body=body)
                        response = connection.getresponse()
                        assert response.status == expected, response.status
                        return response.headers, json.loads(response.read())
                    finally:
                        connection.close()

                target = "/some%2Fpath?q=%20%2b"
                headers, echo = request("GET", target, {
                    "Connection": "X-Hop-Only",
                    "X-Hop-Only": "discard",
                    "Forwarded": "for=203.0.113.9",
                    "X-Forwarded-Host": "other.example",
                    "X-Association-Client-IP": "192.0.2.1",
                    "Cookie": "keep=1",
                })
                assert echo["target"] == target and echo["headers"]["cookie"] == "keep=1"
                assert not {
                    "connection", "x-hop-only", "forwarded", "x-forwarded-host", "x-association-client-ip",
                }.intersection(echo["headers"])
                assert "X-Upstream-Only" not in headers
                assert headers.get_all("Set-Cookie") == ["first=one; Path=/", "second=two; Path=/"]
                for _ in range(8):
                    request("POST", "/api/login", {"X-Association-Client-IP": "192.0.2.1"})
                request("POST", "/api/login", {"X-Association-Client-IP": "192.0.2.1"}, expected=429)
                request("POST", "/api/login", {"X-Association-Client-IP": "192.0.2.2"})
                with ThreadPoolExecutor(max_workers=1) as executor:
                    stall = executor.submit(request, "GET", "/stall", expected=504)
                    connection = HTTPConnection(LOOPBACK, listen, timeout=25)
                    try:
                        # Advertise an incomplete body while leaving the connection open.
                        connection.request("POST", "/api/entries", headers={"Content-Length": "8"}, body=b"{}")
                        response = connection.getresponse()
                        assert response.status == 504 and json.loads(response.read())["error"]
                    finally:
                        connection.close()
                    assert stall.result()[1]["error"]
        finally:
            release.set()
            upstream.shutdown()
            thread.join()
    print("Gateway trusted client address, removed forwarding headers, repeat Set-Cookie and both timeouts passed.")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("gateway", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory(dir=SITE.parent, prefix=".association-release-test-") as name:
        directory = Path(name).resolve()
        check_preview(directory, server=serve_api)
        gateway = args.gateway.resolve(strict=True)
        check_gateway(directory, gateway)
        check_proxy_transport(directory, gateway)


if __name__ == "__main__":
    main()
