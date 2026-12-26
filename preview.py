import argparse
import secrets
from getpass import getpass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from registration import Verification
from association import (
    RequestError, SITE, SiteConfig, SiteRequest, database, initialize, insert_user,
    provision_admins, validate_account,
)


HOST = "127.0.0.1"
# A browser cancelling a request can abort the socket on Windows (WSAECONNABORTED).
CLIENT_DISCONNECTS = (BrokenPipeError, ConnectionResetError, ConnectionAbortedError)


def preview_verification():
    # Only the standalone loopback demo has a simulated inbox. No outbound requests.
    def local_inbox(destination, code, batch):
        return code

    return Verification(secrets.token_bytes(32), local_inbox, simulated=True)


class PreviewHandler(BaseHTTPRequestHandler):
    def discard_rejected_body(self):
        # Closing with unread data can reset the connection on Windows and lose a 403/413.
        length = self.headers.get("Content-Length", "")
        if (self.command != "POST" or self.headers.get("Transfer-Encoding")
                or not length.isascii() or not length.isdigit() or len(length) > 6):
            return
        size = int(length)
        if 0 < size <= 128 * 1024:
            self.connection.settimeout(.25)
            try:
                self.rfile.read(size)
            except (TimeoutError, *CLIENT_DISCONNECTS):
                pass

    def handle_request(self):
        request = SiteRequest(self.server.site_config, self.command, self.path, self.headers)
        body = b""
        try:
            request.prepare()
            if self.command == "POST":
                size = request.declared_size()
                if size is None or self.headers.get("Transfer-Encoding"):
                    raise RequestError(400, "请求内容无效。")
                body = self.rfile.read(size)
            result = request.dispatch(body)
        except RequestError as error:
            result = request.error_response(error)
            self.discard_rejected_body()
        except CLIENT_DISCONNECTS:
            return

        try:
            self.send_response(result.status)
            for name, value in result.headers.items():
                self.send_header(name, value)
            self.end_headers()
            if result.stream is not None:
                self.close_connection = True
                for chunk in result.stream:
                    self.wfile.write(chunk)
                    self.wfile.flush()
            elif self.command != "HEAD" and result.data:
                self.wfile.write(result.data)
        except CLIENT_DISCONNECTS:
            pass
        finally:
            if result.stream is not None:
                result.stream.close()

    do_GET = do_HEAD = do_POST = handle_request


def main():
    parser = argparse.ArgumentParser(description="自由编程协会本地预览")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--data-dir", type=Path, default=SITE / ".preview-data")
    create = parser.add_mutually_exclusive_group()
    create.add_argument("--create-admin", metavar="USERNAME")
    create.add_argument("--create-member", metavar="USERNAME")
    create.add_argument("--provision-admins", action="store_true", help="Activate or reset demo001–demo008")
    args = parser.parse_args()
    db_path = args.data_dir.resolve() / "association.sqlite3"
    if args.provision_admins:
        try:
            password = getpass("Shared administrator password: ")
            if password != getpass("Repeat password: "):
                raise RequestError(400, "两次输入的密码不一致。")
            validate_account("demo001", password)
            initialize(db_path)
            provision_admins(db_path, password)
        except RequestError as error:
            parser.exit(1, f"{error}\n")
        print("Provisioned 8 administrator accounts: demo001–demo008")
        return

    initialize(db_path)
    username = args.create_admin or args.create_member
    if username:
        role = "admin" if args.create_admin else "member"
        account_label = "administrator" if args.create_admin else "member"
        try:
            password = getpass(f"{account_label.capitalize()} password: ")
            if password != getpass("Repeat password: "):
                raise RequestError(400, "两次输入的密码不一致。")
            validate_account(username, password)
            with database(db_path) as db:
                import security_controls
                user = insert_user(db, username, password, role)
                security_controls.log(db, "本机开通账号", target=user["id"])
        except RequestError as error:
            parser.exit(1, f"{error}\n")
        print(f"Created {account_label}: {username}")
        return

    with ThreadingHTTPServer((HOST, args.port), PreviewHandler) as server:
        host = HOST if server.server_port == 80 else f"{HOST}:{server.server_port}"
        server.site_config = SiteConfig(db_path, f"http://{host}", True, preview_verification())
        print(f"http://{HOST}:{server.server_port}/  (Ctrl+C to stop)", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
