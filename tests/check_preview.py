import base64
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, redirect_stdout
from http.client import HTTPConnection
from http.cookies import SimpleCookie
from io import BytesIO, StringIO
import json
import os
from pathlib import Path
import re
import runpy
import secrets
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import unquote, urlencode, urlsplit
from zipfile import ZipFile


SITE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SITE))
from association import database
PYTHON = [sys.executable, "-B", "-X", "utf8", str(SITE / "preview.py")]
COOKIE = "association_session"
COMMAND_FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)


@contextmanager
def serve(directory):
    with subprocess.Popen(
        [*PYTHON, "--port", "0", "--data-dir", str(directory)],
        cwd=SITE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        env={**os.environ, "XIAOYOU_MODE": "offline"},
        text=True, encoding="utf-8", creationflags=COMMAND_FLAGS,
    ) as process:
        try:
            startup = process.stdout.readline().split()
            assert startup, "Preview server did not start"
            address = startup[0]
            yield urlsplit(address).port
        finally:
            process.terminate()
            process.wait(timeout=5)


class Client:
    def __init__(self, port):
        self.port = port
        self.session = ""

    def request(self, path, expected, value=None, **headers):
        if self.session:
            headers["Cookie"] = self.session
        if value is not None:
            headers["Content-Type"] = "application/json"
            value = json.dumps(value).encode()
        connection = HTTPConnection("127.0.0.1", self.port, timeout=8)
        try:
            connection.request("GET" if value is None else "POST", path, value, headers)
            response = connection.getresponse()
            body = response.read()
            statuses = expected if isinstance(expected, tuple) else (expected,)
            assert response.status in statuses, (path, expected, response.status, body[:200])
            metadata = response.headers
            if metadata.get("Content-Type", "").startswith("application/json"):
                body = json.loads(body)
            if cookie := metadata.get("Set-Cookie"):
                assert "HttpOnly" in cookie and "SameSite=Strict" in cookie
                value = SimpleCookie(cookie)[COOKIE].value
                self.session = f"{COOKIE}={value}" if value else ""
            return metadata, body
        finally:
            connection.close()

    def entries(self, kind="post", scope="all"):
        _, body = self.request(f"/api/entries?kind={kind}&scope={scope}", 200)
        return body["entries"]


def register(client, directory, credentials, *, approve=True, **headers):
    details = {"username": credentials["username"], "contact": credentials["username"] + "@example.test"}
    _, sent = client.request("/api/register", 200, {**details, "action": "send-code"}, **headers)
    if "demoCode" in sent:
        assert "Host" not in headers
        code = sent["demoCode"]
    else:
        code = (directory / "test-inbox.txt").read_text(encoding="ascii")
    response = client.request("/api/register", 201, {
        **credentials, **details, "confirmPassword": credentials["password"], "code": code,
    }, **headers)
    assert response[1]["user"]["pending"] is True
    if approve:
        # The shared member fixtures exercise the full site after admission.
        from account_admin import change
        uid = response[1]["user"]["id"]
        with database(directory / "association.sqlite3") as db:
            db.execute("BEGIN IMMEDIATE")
            revision = db.execute("SELECT revision FROM account_access WHERE user_id=?", (uid,)).fetchone()[0]
            change(db, uid, {"revision": revision, "action": "approve"})
    return response


def same_image(received, original):
    from PIL import Image
    with Image.open(BytesIO(received)) as clean, Image.open(BytesIO(original)) as source:
        return (clean.size == source.size and clean.format == source.format
                and clean.convert("RGBA").tobytes() == source.convert("RGBA").tobytes())


def upload(name, data):
    return {"name": name, "data": base64.b64encode(data).decode("ascii")}


def folder_file(path, data=b"contents"):
    return {"path": path, "data": base64.b64encode(data).decode("ascii")}


def account_command(directory, password, *options):
    arguments = [str(SITE / "preview.py"), "--data-dir", str(directory), *options]
    with (
        patch.object(sys, "argv", arguments),
        patch.object(sys, "path", [str(SITE), *sys.path]),
        patch("getpass.getpass", side_effect=[password, password]),
        redirect_stdout(StringIO()),
    ):
        runpy.run_path(arguments[0], run_name="__main__")


def create_account(directory, role, username, password):
    account_command(directory, password, f"--create-{role}", username)


def check_competitions(administrator, member, anonymous):
    path = "/api/admin/competitions"
    signup = {"action": "save", "mode": "signup", "title": "算法赛 <测试>", "body": "线下参赛",
              "deadline": "2099-03-01", "signup_url": "https://example.org/contest"}
    for client, status in ((anonymous, 401), (member, 403)):
        client.request(path, status)
        client.request(path, status, signup)
    administrator.request(path, 400, {**signup, "signup_url": "invalid"})
    administrator.request(path, 400, {**signup, "deadline": "2026-02-30"})
    _, result = administrator.request(path, 200, signup)
    row = next(item for item in result["competitions"] if item["title"] == signup["title"])
    assert row["accepting"]
    guide = "/api/guide/competitions"
    anonymous.request(guide, 401)
    _, active = member.request(guide, 200)
    assert {key: row[key] for key in ("id", "title", "deadline")} in active["competitions"]
    _, html = member.request("/competitions.html", 200)
    assert b"&lt;" in html and signup["signup_url"].encode() in html
    _, state = administrator.request(path, 200, {**signup, "id": row["id"], "deadline": "2020-04-01"})
    assert not next(item for item in state["competitions"] if item["id"] == row["id"])["accepting"]
    assert all(item["id"] != row["id"] for item in member.request(guide, 200)[1]["competitions"])
    _, html = member.request("/competitions.html", 200)
    assert signup["signup_url"].encode() not in html and "报名已截止".encode() in html
    administrator.request(path, 200, {"action": "delete", "id": row["id"]})
    assert "线下参赛".encode() not in member.request("/competitions.html", 200)[1]
    # A deleted seed must not reappear after a restart.
    [original] = administrator.request(path, 200)[1]["competitions"]
    assert original["year"] == 2023 and original["photo"].endswith("events-052.webp")
    administrator.request(path, 200, {"action": "delete", "id": original["id"]})
    record = {"action": "save", "mode": "history", "title": "历史场次", "body": "测试回顾", "year": 2025}
    administrator.request(path, 400, {**record, "year": 8})
    administrator.request(path, 200, record)
    assert "历史场次".encode() in member.request("/competitions.html", 200)[1]


def check_site_content(administrator, member, anonymous, photo):
    endpoint = "/api/admin/site-content"
    count_endpoint = "/api/admin/member-count"
    activity = {
        "kind": "activity", "title": "新活动 <检验>", "body": "<script>alert(1)</script>\n活动第二段",
        "date": "2026-12-10", "attachment": upload("test.webp", photo),
    }
    honor = {"kind": "honor", "title": "新荣誉内容", "body": "荣誉正文"}
    for client, code in ((member, 403), (anonymous, 401)):
        client.request(endpoint, code)
        client.request(endpoint, code, activity)
        client.request(count_endpoint, code, {"count": 118})
        client.request(f"{endpoint}/1", code, {"action": "delete"})
    administrator.request(endpoint, 403, honor, Origin="https://example.test")
    administrator.request(endpoint, 400, {**activity, "date": "2026-02-30"})
    administrator.request(endpoint, 400, {**activity, "attachment": upload("invalid.webp", b"not an image")})
    for page in ("/index.html", "/about.html"):
        _, before = member.request(page, 200)
        assert "100 余名".encode() in before
        if page == "/index.html":
            assert b'home.css?v=' in before and b'home.js?v=' in before
            assert b'href="activities.html#activity-dfs"' in before
            for direction in ("featured", "intro", "contest", "ai"):
                assert before.count(f'data-stories="{direction}"'.encode()) == 1
    for bad_value in (-1, True, 4.5, "118", None, 9_007_199_254_740_992):
        administrator.request(count_endpoint, 400, {"count": bad_value})
    administrator.request(count_endpoint, 200, {"count": 0})
    _, state = administrator.request(endpoint, 200)
    assert state["member_count"] == 0
    administrator.request(count_endpoint, 200, {"count": 118})
    for page in ("/index.html", "/about.html"):
        _, updated = member.request(page, 200)
        assert "118 名".encode() in updated and "100 余名".encode() not in updated
        assert b"300" in updated
        if page == "/about.html":
            assert "<strong>118 名</strong>".encode() in updated
    _, new_activity = administrator.request(endpoint, 201, activity)
    _, new_honor = administrator.request(endpoint, 201, honor)
    activity_id, honor_id = new_activity["id"], new_honor["id"]
    _, activities = member.request("/activities.html", 200)
    assert f'id="activity-{activity_id}"'.encode() in activities and b"2026-12-10" in activities
    assert b"&lt;script&gt;alert(1)&lt;/script&gt;" in activities and b"<script>alert(1)</script>" not in activities
    assert "新活动 &lt;检验&gt;".encode() in activities and "活动第二段".encode() in activities
    assert "新荣誉内容".encode() not in activities
    _, honors = member.request("/honors.html", 200)
    assert f'id="honor-{honor_id}"'.encode() in honors and "新荣誉内容".encode() in honors
    assert "新活动".encode() not in honors
    image = f"/api/site-images/{activity_id}"
    _, home = member.request("/index.html", 200)
    link = f'href="activities.html#activity-{activity_id}"'.encode()
    assert link in home and f'src="{image}"'.encode() in home
    assert "新活动 &lt;检验&gt;".encode() in home and "新荣誉内容".encode() not in home
    assert b"&lt;script&gt;alert(1)&lt;/script&gt;" in home and b"<script>alert(1)</script>" not in home
    anonymous.request(image, 401)
    headers, fetched = member.request(image, 200)
    assert same_image(fetched, photo) and headers["Content-Type"] == "image/webp" and headers["Cache-Control"] == "no-store"
    _, updated = administrator.request(f"{endpoint}/{activity_id}", 200, {"action": "delete-image", "image_id": 0})
    assert updated["record"]["images"] == []
    member.request(image, 404)
    _, home = member.request("/index.html", 200)
    assert link in home and image.encode() not in home
    _, state = administrator.request(endpoint, 200)
    for record in state["records"]:
        if record["anchor"] == "activity-dfs":
            assert record["images"][0]["id"] == "archive"
            _, updated = administrator.request(f"{endpoint}/{record['id']}", 200,
                                               {"action": "delete-image", "image_id": "archive"})
            assert updated["record"]["images"] == []
            _, article = member.request("/activities.html", 200)
            assert b'id="activity-dfs"' in article and b"assets/dfs-bfs-workshop.webp" not in article
        if record["anchor"] == "activity-dfs" or record["id"] in {activity_id, honor_id}:
            administrator.request(f"{endpoint}/{record['id']}", 200, {"action": "delete"})
    administrator.request(f"{endpoint}/{activity_id}", 404, {"action": "delete"})
    _, home = member.request("/index.html", 200)
    assert link not in home and b"activities.html#activity-dfs" not in home
    member.request(image, 404)
    return image


def check_archive_photo_removal(administrator, member):
    endpoint = "/api/admin/site-content"
    _, state = administrator.request(endpoint, 200)
    group = next(record for record in state["records"] if record["anchor"] == "activity-news")
    anchor, photos, cover = group["anchor"], group["gallery"], group["cover"]
    route = f"{endpoint}/{group['id']}"
    assert len(photos) == 3 and cover in {photo["url"] for photo in photos}
    administrator.request(route, 400, {"action": "delete"})
    member.request(route, 403, {"action": "delete-photo", "url": cover})
    _, changed = administrator.request(route, 200, {"action": "delete-photo", "url": cover})
    remaining = [photo for photo in photos if photo["url"] != cover]
    assert changed["record"]["gallery"] == remaining
    assert changed["record"]["cover"] == remaining[0]["url"]
    assert_archive_group(member, anchor, remaining, remaining[0]["url"])
    member.request("/" + cover, 200)
    administrator.request(route, 404, {"action": "delete-photo", "url": cover})
    with ThreadPoolExecutor(max_workers=2) as executor:
        requests = [executor.submit(administrator.request, route, 200,
                                    {"action": "delete-photo", "url": photo["url"]}) for photo in remaining]
        assert sorted(len(request.result()[1]["record"]["gallery"]) for request in requests) == [0, 1]
    assert_archive_group(member, anchor, [], None)
    return anchor, route, [photo["url"] for photo in photos]


def assert_archive_group(member, anchor, photos, cover):
    _, html = member.request("/activities.html", 200)
    section = html.split(f'id="{anchor}"'.encode(), 1)[1].split(b"</details>", 1)[0]
    assert f"{len(photos)} 张原图".encode() in section
    assert section.count(b"<figure>") == len(photos)
    assert all(f'href="{photo["url"]}"'.encode() in section for photo in photos)
    if cover:
        summary = section.split(b"</summary>", 1)[0]
        assert b'class="archive-cover photo-frame"' in summary and f'src="{cover}"'.encode() in summary
    else:
        assert "暂无原图。".encode() in section and b"archive-cover" not in section and b"assets/" not in section


def check_multiple_attachments(administrator, member, reader, anonymous, post, resource, photo):
    endpoint = "/api/admin/site-content"
    second_photo = (SITE / "assets/carousel/association-members-800.webp").read_bytes()
    pictures = [upload("first.webp", photo), upload("second.webp", second_photo), upload("third.webp", photo)]
    activity = {"kind": "honor", "title": "多图荣誉检查", "body": "正文", "attachments": pictures}
    reader.request(endpoint, 403, activity)
    _, published = administrator.request(endpoint, 201, activity)
    record = published["record"]
    site_images = [image["url"] for image in record["images"]]
    base = f'/api/site-images/{record["id"]}'
    assert site_images == [base, f"{base}/1", f"{base}/2"]
    _, html = member.request("/honors.html", 200)
    assert all(f'href="{url}"'.encode() in html for url in site_images)
    route = f'{endpoint}/{record["id"]}'
    reader.request(route, 403, {"action": "delete-image", "image_id": 0})
    for image_id in (0, 2):
        _, updated = administrator.request(route, 200, {"action": "delete-image", "image_id": image_id})
        member.request(site_images[image_id], 404)
    assert [image["url"] for image in updated["record"]["images"]] == site_images[1:2]
    _, html = member.request("/honors.html", 200)
    assert all((f'href="{url}"'.encode() in html) == (index == 1) for index, url in enumerate(site_images))
    assert same_image(member.request(site_images[1], 200)[1], second_photo)

    batch_post = {**post, "title": "多图帖子", "body": "", "attachment": None, "attachments": pictures}
    for bad in ({**batch_post, "attachments": [None]}, {**batch_post, "attachment": pictures[0]},
                {**batch_post, "attachments": [upload("invalid.gif", photo)]}):
        member.request("/api/entries", 400, bad)
    block = b"RIFF0000WEBP".ljust(4 * 1024 * 1024, b"\0")
    too_large = [upload("a.webp", block), upload("b.webp", block), upload("over.webp", b"RIFF0000WEBP")]
    member.request("/api/entries", 400, {**batch_post, "attachments": too_large})
    _, posted = member.request("/api/entries", 201, batch_post)
    post_id = posted["id"]
    urls = [f"/api/attachments/{post_id}", f"/api/attachments/{post_id}/1", f"/api/attachments/{post_id}/2"]
    tile = next(entry for entry in reader.entries() if entry["id"] == post_id)
    assert tile["attachment"] == {"name": "first.webp", "url": urls[0]}
    assert [(image["id"], image["name"], image["url"]) for image in tile["images"]] == list(zip(
        range(3), (picture["name"] for picture in pictures), urls,
    ))
    assert same_image(reader.request(urls[1], 200)[1], second_photo)
    anonymous.request(urls[1], 401)
    image_search = "/api/entries?kind=post&q=SECOND.webp"
    assert [row["id"] for row in reader.request(image_search, 200)[1]["entries"]] == [post_id]
    # A match on multiple filenames must not duplicate the post or advance the cursor twice.
    images_page = reader.request("/api/entries?kind=post&q=.webp&limit=2", 200)[1]
    assert len(images_page["entries"]) == 2 and images_page["next"] is None
    assert [row["id"] for row in images_page["entries"]].count(post_id) == 1
    moderation = f"/api/admin/entries/{post_id}"
    administrator.request(moderation, 200, {"action": "hide"})
    assert reader.request(image_search, 200)[1]["entries"] == []
    assert member.request(image_search + "&scope=mine", 200)[1]["entries"][0]["id"] == post_id
    reader.request(urls[1], 404)
    assert same_image(member.request(urls[1], 200)[1], second_photo)
    administrator.request(moderation, 200, {"action": "restore"})

    contents = {"课程.txt": b"lesson", "读取.md": b"read", "父/甲/嵌套/项目.bin": b"project", "父/乙/作业.txt": b"homework"}
    bundle = {**resource, "title": "混合资料包", "attachment": {
        "bundle": True, "items": [folder_file(path, data) for path, data in contents.items()],
    }}
    invalid = [
        [folder_file("不支持.exe")],
        [folder_file("空文件.txt", b"")],
        [folder_file("共享.txt"), folder_file("共享.txt/课程.md")],
        [folder_file("目录/题解.md"), folder_file("目录/题解.MD")],
        [folder_file("Folder/题解.md"), folder_file("folder/课程.md")],
        [folder_file("资料/../题解.md")],
    ]
    for files in invalid:
        member.request("/api/entries", 400, {**bundle, "attachment": {"bundle": True, "items": files}})
    _, shared = member.request("/api/entries", 201, bundle)
    bundle_id = shared["id"]
    bundle_url = f"/api/attachments/{bundle_id}"
    headers, package = reader.request(bundle_url, 200)
    assert unquote(headers["Content-Disposition"].split("''", 1)[1]) == "资料包.zip"
    with ZipFile(BytesIO(package)) as archive:
        assert archive.namelist() == list(contents)
        assert {name: archive.read(name) for name in archive.namelist()} == contents
    return (post_id, urls, second_photo), (bundle_id, bundle_url, package), (route, site_images)


def check_batch_accounts(directory, server, password, post):
    create_account(directory, "admin", "demo008", password)
    with server(directory) as port:
        first, last, unrelated = (Client(port) for _ in range(3))
        _, ordinary = register(first, directory, {"username": "DEMO001", "password": password})
        assert ordinary["user"]["role"] == "member"
        user_id = ordinary["user"]["id"]
        _, entry = first.request("/api/entries", 201, post)
        post_id = entry["id"]
        last.request("/api/login", 200, {"username": "demo008", "password": password})
        register(unrelated, directory, {"username": "demo009", "password": password})
        shared = secrets.token_urlsafe(20)
        account_command(directory, shared, "--provision-admins")
        for client in (first, last):
            _, session = client.request("/api/session", 200)
            assert session["user"] is None
        _, untouched = unrelated.request("/api/session", 200)
        assert untouched["user"]["username"] == "demo009" and untouched["user"]["role"] == "member"
        first.request("/api/login", 401, {"username": "demo001", "password": password})
        _, promoted = first.request("/api/login", 200, {"username": "demo001", "password": shared})
        assert promoted["user"] == {"id": user_id, "username": "demo001", "role": "admin"}
        _, endpoint = last.request("/api/login", 200, {"username": "demo008", "password": shared})
        assert endpoint["user"]["role"] == "admin"
        _, pulse = first.request("/api/session/heartbeat", 200, {"monitor": True})
        assert pulse["usage"][str(user_id)]["online"] == 1
        unrelated.request("/api/session/heartbeat", 403, {"monitor": True})
        assert first.entries(scope="mine")[0]["id"] == post_id
        with database(directory / "association.sqlite3") as db:
            rows = db.execute("""
                SELECT member_name(username_box) AS username, role, salt, password FROM users
                WHERE role = 'admin' ORDER BY username
            """).fetchall()
        assert [row[0] for row in rows] == [f"demo{number:03}" for number in range(1, 9)]
        assert all(row[1] == "admin" and len(row[2]) == 16 and len(row[3]) == 33 and row[3][0] == 1 for row in rows)
        assert len({row[2] for row in rows}) == len({row[3] for row in rows}) == 8


def check_other_categories(directory, member, reader, administrator, resource):
    endpoint = "/api/entries"
    post = {"kind": "post", "category": "其他", "title": "交流", "body": "分类检查"}
    member.request(endpoint, 400, {**post, "category": "其他资料"})
    member.request(endpoint, 400, {**resource, "category": "协会日常"})
    post_id = member.request(endpoint, 201, post)[1]["id"]
    old_id = member.request(endpoint, 201, {**resource, "category": "其他资料"})[1]["id"]
    new_id = member.request(endpoint, 201, {**resource, "category": "其他"})[1]["id"]
    # Keep a pre-update row in the disposable database as well as a new submission.
    with database(directory / "association.sqlite3") as db:
        db.execute("UPDATE entries SET category='其他资料' WHERE id=?", (old_id,))

    def matching(kind, category="其他"):
        query = urlencode({"kind": kind, "category": category})
        rows = reader.request(f"{endpoint}?{query}", 200)[1]["entries"]
        assert all(row["category"] == "其他" for row in rows)
        return [row["id"] for row in rows]

    assert matching("post") == [post_id]
    assert matching("resource") == matching("resource", "其他资料") == [new_id, old_id]
    mine = endpoint + "?" + urlencode({"kind": "all", "scope": "mine", "category": "其他",
                                      "order": "oldest", "limit": 2})
    page = member.request(mine, 200)[1]
    assert [row["id"] for row in page["entries"]] == [post_id, old_id] and page["next"] == old_id
    last = member.request(mine + f"&before={old_id}", 200)[1]
    assert [row["id"] for row in last["entries"]] == [new_id] and last["next"] is None
    assert reader.request(mine, 200)[1]["entries"] == []
    assert post_id not in {entry["id"] for entry in reader.entries(scope="projects")}
    administrator.request(f"/api/admin/entries/{old_id}", 200, {"action": "hide"})
    assert matching("resource") == [new_id]
    for entry_id in (post_id, old_id, new_id):
        administrator.request(f"/api/admin/entries/{entry_id}", 200, {"action": "delete"})


def check_preview(directory, server=serve):
    password = secrets.token_urlsafe(16)
    create_account(directory, "admin", "demo002", password)

    with server(directory) as port:
        anonymous = Client(port)
        pages = ("/index.html", "/about.html", "/activities.html", "/competitions.html",
                 "/honors.html", "/featured.html", "/archive.html", "/member.html",
                 "/red-culture.html", "/agi.html")
        topic_assets = ("/assets/carousel/home-particle-hands.webp", "/assets/ai-action-policy-original.png")
        for page in (*pages, "/admin.html"):
            headers, _ = anonymous.request(page, 303)
            assert headers["Location"] == "/login.html?next=" + page[1:]
            _, login_target = anonymous.request(headers["Location"], 200)
            assert f'data-return-page="{page}"'.encode() in login_target
        for invalid in ("//elsewhere.test", "https://elsewhere.test", "not-a-page", "login.html"):
            assert b"data-return-page" not in anonymous.request("/login.html?next=" + invalid, 200)[1]
        headers, login = anonymous.request("/", 200)
        assert headers["Cache-Control"] == "no-store" and login == anonymous.request("/login.html", 200)[1]
        assert b'data-page="login"' in login
        for path in ("styles.css", "script.js", "site-build/community.js", "assets/association-logo-144.png"):
            match = re.search(rb'"(' + re.escape(path.encode()) + rb'\?v=[0-9a-f]{16})"', login)
            assert match, path
            headers, body = anonymous.request("/" + match[1].decode(), 200)
            assert body and headers["Cache-Control"] == "public, max-age=31536000, immutable"
            assert anonymous.request("/" + path + "?v=stale", 200)[0]["Cache-Control"] == "no-cache"
        anonymous.request("/login.html?mode=register", 200)
        headers, _ = anonymous.request("/agi-robot.js", 200)
        assert headers["Content-Type"] == "text/javascript; charset=utf-8"
        anonymous.request("/assets/association-logo.png", 200)
        headers, gate = anonymous.request("/assets/login-gate.webp", 200)
        assert headers["Content-Type"] == "image/webp" and gate[8:12] == b"WEBP"
        anonymous.request("/assets/carousel/association-members-800.webp", 401)
        anonymous.request("/assets/archive/events-026.webp", 401)
        for asset in topic_assets:
            anonymous.request(asset, 401)
        anonymous.request("/api/entries", 401)
        anonymous.request("/api/admin/accounts", 401)
        anonymous.request("/api/guide/chat", 401, {"question": "入会"})
        anonymous.request("/api/guide/status", 401)
        anonymous.request("/preview.py", 404)
        anonymous.request("/site-content-seed.json", 404)
        anonymous.request("/.preview-data/association.sqlite3", 404)
        headers, lost = anonymous.request("/missing/game", 404, Accept="text/html")
        assert headers["Content-Type"].startswith("text/html") and b'/lost.js?v=' in lost
        assert b'class="game" hidden' in lost and b'/assets/xiaoyou.webp' not in lost
        anonymous.request("/assets/xiaoyou.webp", 401)
        anonymous.request("/assets/xiaoyou-poses.webp", 401)
        anonymous.request("/photo-dialog.js", 200)
        anonymous.request("/404.html", 404)
        for asset in ("discover.js", "secret-input.js", "night-sky.js", "discover-panels.js", "discover-art.js",
                      "login-geometry.js", "discover.css", "corner-scenes.js", "lost.css", "lost.js",
                      "home.css", "home.js", "member.css", "admin.css", "training.css", "training.js", "achievements.js", "api-client.js", "guide-events.js",
                      "reconstruct.js", "snake.css", "snake.js", "snake-art.js"):
            anonymous.request("/" + asset, 200)
        for module in ("practice.py", "practice_puzzles.py", "training.py", "vjudge_import.py",
                       "key_manager.py", "secure_db.py", "key_vault.py", "migrate_database.py", "service_secrets.py",
                       "compose.yaml", "Dockerfile", "ops/Caddyfile.compose",
                       ".preview-data/xiaoyou.vault", ".preview-data/association.sqlite3.dpapi"):
            anonymous.request("/" + module, 404)

        member = Client(port)
        credentials = {"username": "test-member", "password": password}
        member.request("/api/register", 403, credentials, Origin="https://example.test")
        member.request("/api/register", 400, credentials)
        _, registration = register(member, directory, {**credentials, "role": "admin"})
        assert registration["user"]["role"] == "member"
        assert member.request("/api/guide/status", 200)[1] == {"online": False, "providers": [], "exhausted": []}
        for text, provider in (("如何入会", "qwen"), ("用 Python 写二分查找", "deepseek")):
            _, answer = member.request("/api/guide/chat", 200, {"question": text})
            assert answer["source"] == "offline" and answer["route"] == provider and answer["text"]
        headers, dashboard = member.request("/", 200)
        assert dashboard == member.request("/member.html", 200)[1] and b'data-page="member"' in dashboard
        assert headers["Cache-Control"] == "no-store"
        assert b'site-build/portal.js?v=' in dashboard
        assert b'member.css?v=' in dashboard and b'training.css?v=' in dashboard and b'training.js?v=' in dashboard
        assert b'data-explorer' not in dashboard and b'#discoveries' not in dashboard
        _, lost = member.request("/missing.html", 404)
        assert b'class="game" hidden' in lost and b'/assets/xiaoyou.webp' in lost
        headers, missing = member.request("/api/missing", 404, Accept="text/html")
        assert headers["Content-Type"].startswith("application/json") and "error" in missing
        for width in (960, 1440, 1920, 2560):
            hero = f"/assets/carousel/home-campus-aerial-{width}.webp"
            anonymous.request(hero, 401)
            headers, image = member.request(hero, 200)
            assert image[8:12] == b"WEBP" and headers["Cache-Control"] == "no-store"
        for page in pages:
            headers, html = member.request(page, 200)
            assert b'data-admin-url' not in html
            assert headers["Cache-Control"] == "no-store"
            if page == "/index.html":
                assert b"data-occasion" in html and b"site-build/community.js" not in html
            if page == "/featured.html":
                assert b"site-build/community.js?v=" in html and b"assets/featured-coding-desk.webp" in html
        headers, _ = member.request("/login.html?mode=register", 303)
        assert headers["Location"] == "/member.html"
        member.request("/assets/carousel/association-members-800.webp", 200)
        member.request("/assets/archive/events-026.webp", 200)
        for asset in topic_assets:
            member.request(asset, 200)
        member.request("/admin.html", 403)
        member.request("/api/admin/accounts", 403)
        member.request("/api/admin/entries", 403)
        anonymous.request("/api/register", 409, {"action": "send-code", "username": "TEST-MEMBER"})
        anonymous.request("/api/login", 401, {**credentials, "password": secrets.token_urlsafe(16)})

        photo = (SITE / "assets/carousel/association-members-480.webp").read_bytes()
        post = {
            "kind": "post", "category": "项目实践", "title": "图文回归检查", "body": "测试内容",
            "attachment": upload("photo.webp", photo),
        }
        _, posted = member.request("/api/entries", 201, post)
        post_id = posted["id"]
        resource = {
            "kind": "resource", "category": "算法训练", "title": "共享文件检查",
            "attachment": upload("练习.txt", b"study material"),
        }
        folder_contents = {"算法资料/训练/题解.md": "本周练习".encode("utf-8"), "算法资料/占位.txt": b""}
        folder = {**resource, "title": "共享文件夹检查", "attachment": {
            "files": [folder_file(path, data) for path, data in folder_contents.items()],
        }}
        anonymous.request("/api/entries", 401, folder)
        _, folder_shared = member.request("/api/entries", 201, folder)
        folder_id = folder_shared["id"]
        invalid_folders = [
            [], [folder_file("根目录/../题解.md")], [folder_file("/资料/题解.md")],
            [folder_file("C:/资料/题解.md")], [folder_file("资料/子目录\\题解.md")],
            [folder_file("资料//题解.md")], [folder_file("资料/控制\x00.txt")], [folder_file("资料/控制\x80.txt")],
            [folder_file("资料/无效\ud800.txt")], [folder_file("资料/题解.md.")],
            [folder_file("资料/题解.md"), folder_file("资料/题解.md")],
            [folder_file("资料/A.md"), folder_file("资料/a.MD")],
            [folder_file("资料/子目录"), folder_file("资料/子目录/题解.md")],
            [folder_file("资料/题解.md"), folder_file("其他资料/题解.md")],
            [{"path": "资料/题解.md", "data": "!"}],
            [folder_file("资料/题解.md", b"x" * (8 * 1024 * 1024))],
        ]
        for files in invalid_folders:
            member.request("/api/entries", 400, {**folder, "attachment": {"files": files}})
        member.request("/api/entries", 400, {**post, "attachment": folder["attachment"]})
        _, shared = member.request("/api/entries", 201, resource)
        resource_id = shared["id"]
        member.request("/api/entries", 400, {**post, "attachment": upload("invalid.svg", b"example")})
        member.request("/api/entries", 400, {**post, "attachment": upload("invalid.png", b"example")})
        member.request(f"/api/admin/entries/{post_id}", 403, {"action": "feature"})

        reader = Client(port)
        register(reader, directory, {"username": "test-reader", "password": password})
        assert reader.entries()[0]["id"] == post_id
        assert [entry["id"] for entry in reader.entries("resource")] == [resource_id, folder_id]
        assert reader.entries(scope="mine") == []
        assert member.entries(scope="mine")[0]["id"] == post_id
        assert reader.entries(scope="featured") == []
        assert [entry["id"] for entry in reader.entries(scope="projects")] == [post_id]
        reader.request("/api/entries?kind=resource&scope=projects", 400)
        photo_path, resource_path = f"/api/attachments/{post_id}", f"/api/attachments/{resource_id}"
        headers, image = reader.request(photo_path, 200)
        assert same_image(image, photo) and headers["Content-Type"] == "image/webp"
        headers, material = reader.request(resource_path, 200)
        assert material == b"study material" and headers["Content-Disposition"].startswith("attachment;")
        folder_path = f"/api/attachments/{folder_id}"
        headers, package_data = reader.request(folder_path, 200)
        assert unquote(headers["Content-Disposition"].split("''", 1)[1]) == "算法资料.zip"
        with ZipFile(BytesIO(package_data)) as archive:
            assert archive.namelist() == list(folder_contents)
            assert {name: archive.read(name) for name in archive.namelist()} == folder_contents
        anonymous.request(photo_path, 401)
        anonymous.request(folder_path, 401)

        administrator = Client(port)
        _, admin = administrator.request("/api/login", 200, {"username": "demo002", "password": password})
        assert admin["user"]["role"] == "admin"
        _, admin_html = administrator.request("/admin.html", 200)
        assert b'id="account-admin"' in admin_html
        assert b'admin.css?v=' in admin_html
        # Direct links can target any module. Only the requested module is revealed at startup.
        sections = re.findall(rb'<section id="([^"]+)" data-admin-section [^>]*hidden>', admin_html)
        assert len(sections) == 5 and all(b'href="#' + section + b'"' in admin_html for section in sections)
        assert b'training.css?v=' in admin_html and b'training.js?v=' in admin_html
        _, directory_data = administrator.request("/api/admin/accounts", 200)
        assert directory_data["currentId"] == admin["user"]["id"]
        assert {row["role"] for row in directory_data["accounts"]} == {"admin", "member"}
        for page in pages:
            if page != "/member.html":
                _, html = administrator.request(page, 200)
                assert html.count(b'data-admin-url="admin.html"') == 1
        # Only project posts belong in the works tab, even when a newer discussion exists.
        _, discussion = reader.request("/api/entries", 201, {
            "kind": "post", "category": "学习交流", "title": "交流记录", "body": "讨论算法",
        })
        works = reader.request("/api/entries?kind=post&scope=projects&limit=1", 200)[1]
        assert [item["id"] for item in works["entries"]] == [post_id] and works["next"] is None
        by_author = reader.request("/api/entries?kind=post&q=TEST-MEMBER&limit=1", 200)[1]
        assert [item["id"] for item in by_author["entries"]] == [post_id]
        category = urlencode({"category": "项目实践", "q": "测试内容"})
        matched = reader.request("/api/entries?kind=post&" + category, 200)[1]
        assert [item["id"] for item in matched["entries"]] == [post_id]
        assert reader.request("/api/entries?kind=post&scope=mine&" + category, 200)[1]["entries"] == []
        assert not reader.request("/api/entries?kind=post&q=%25", 200)[1]["entries"]
        reader.request("/api/entries?order=invalid", 400)
        reader.request("/api/entries?category=invalid", 400)
        ascending = "/api/entries?kind=post&order=oldest&limit=1"
        oldest = reader.request(ascending, 200)[1]
        assert oldest["next"] == post_id
        newer = reader.request(ascending + f"&before={post_id}", 200)[1]
        assert [item["id"] for item in newer["entries"]] == [discussion["id"]]
        assert newer["next"] is None
        administrator.request(f"/api/admin/entries/{discussion['id']}", 200, {"action": "delete"})
        check_other_categories(directory, member, reader, administrator, resource)
        check_competitions(administrator, member, anonymous)
        first = member.request("/api/entries?kind=all&scope=mine&limit=2", 200)[1]
        assert len(first["entries"]) == 2 and first["next"] == first["entries"][-1]["id"]
        last = member.request(f'/api/entries?kind=all&scope=mine&limit=2&before={first["next"]}', 200)[1]
        assert len(last["entries"]) == 1 and last["next"] is None
        assert [item["id"] for item in first["entries"] + last["entries"]] == sorted(
            [post_id, resource_id, folder_id], reverse=True)
        member.request("/api/entries?kind=all", 400)
        member.request("/api/entries?limit=0", 400)
        member.request("/api/entries?before=bad", 400)
        removed_site_image = check_site_content(administrator, member, anonymous, photo)
        _, entries = administrator.request("/api/admin/entries", 200)
        assert {entry["id"] for entry in entries["entries"]} == {post_id, resource_id, folder_id}
        moderation = f"/api/admin/entries/{post_id}"
        administrator.request(f"/api/admin/entries/{resource_id}", 404, {"action": "feature"})
        folder_moderation = f"/api/admin/entries/{folder_id}"
        administrator.request(folder_moderation, 200, {"action": "hide"})
        reader.request(folder_path, 404)
        member.request(folder_path, 200)
        administrator.request(folder_moderation, 200, {"action": "restore"})
        reader.request(folder_path, 200)
        administrator.request(moderation, 200, {"action": "feature"})
        assert reader.entries(scope="featured")[0]["id"] == post_id
        administrator.request(moderation, 200, {"action": "unfeature"})
        assert reader.entries(scope="featured") == []
        administrator.request(moderation, 200, {"action": "feature"})
        administrator.request(moderation, 200, {"action": "hide"})
        assert reader.entries(scope="featured") == [] and reader.entries() == []
        assert reader.entries(scope="projects") == []
        assert member.entries(scope="mine")[0]["hidden"]
        reader.request(photo_path, 404)
        member.request(photo_path, 200)
        administrator.request(moderation, 200, {"action": "restore"})
        assert reader.entries()[0]["id"] == post_id
        assert reader.entries(scope="featured") == []
        administrator.request(moderation, 200, {"action": "feature"})
        anchor, gallery_route, removed_photos = check_archive_photo_removal(administrator, member)
        (batch_id, batch_images, second_photo), (bundle_id, bundle_url, package), (site_route, site_images) = (
            check_multiple_attachments(administrator, member, reader, anonymous, post, resource, photo)
        )
        expired = member.session
        member.request("/api/logout", 200, {})
        anonymous.session = expired
        anonymous.request("/api/entries", 401)

    with server(directory) as port:
        member.port = reader.port = administrator.port = port
        [restored] = administrator.request("/api/admin/competitions", 200)[1]["competitions"]
        assert restored["title"] == "历史场次" and restored["year"] == 2025 and not restored["accepting"]
        member.request("/api/login", 200, credentials)
        assert member.entries(scope="featured")[0]["id"] == post_id
        assert same_image(reader.request(batch_images[1], 200)[1], second_photo)
        assert reader.request(bundle_url, 200)[1] == package
        assert same_image(reader.request(site_images[1], 200)[1], second_photo)
        for url in (site_images[0], site_images[2]):
            reader.request(url, 404)
        administrator.request(site_route, 200, {"action": "delete"})
        reader.request(site_images[1], 404)
        for entry_id in (batch_id, bundle_id):
            administrator.request(f"/api/admin/entries/{entry_id}", 200, {"action": "delete"})
        reader.request(batch_images[1], 404)
        with database(directory / "association.sqlite3") as db:
            assert db.execute("SELECT count(*) FROM entry_images WHERE entry_id = ?", (batch_id,)).fetchone()[0] == 0
            assert db.execute("SELECT count(*) FROM site_content_images").fetchone()[0] == 0
        assert reader.entries("resource")[0]["id"] == resource_id
        _, material = reader.request(resource_path, 200)
        assert material == b"study material"
        _, saved_package = reader.request(folder_path, 200)
        assert saved_package == package_data
        assert_archive_group(member, anchor, [], None)
        for url in removed_photos:
            administrator.request(gallery_route, 404, {"action": "delete-photo", "url": url})
        administrator.request(gallery_route, 400, {"action": "delete"})
        for page, absent in (("/activities.html", ("新活动", "图遍历练习（示例）")),
                             ("/honors.html", ("新荣誉内容", "多图荣誉检查"))):
            _, html = member.request(page, 200)
            assert not any(text.encode() in html for text in absent)
        _, home = member.request("/index.html", 200)
        assert "118 名".encode() in home
        member.request(removed_site_image, 404)
        for entry_id in (post_id, resource_id):
            administrator.request(f"/api/admin/entries/{entry_id}", 200, {"action": "delete"})
            for client in (administrator, member, reader):
                client.request(f"/api/attachments/{entry_id}", 404)
            administrator.request(f"/api/admin/entries/{entry_id}", 404, {"action": "restore"})
        assert member.entries(scope="mine") == [] and reader.entries(scope="featured") == []
        assert [entry["id"] for entry in member.entries("resource", scope="mine")] == [folder_id]
        _, replacement = member.request("/api/entries", 201, resource)
        assert replacement["id"] > resource_id
        member.request(resource_path, 404)
        _, remaining = administrator.request("/api/admin/entries", 200)
        assert {entry["id"] for entry in remaining["entries"]} == {folder_id, replacement["id"]}
    check_batch_accounts(directory, server, password, post)
    print("Accounts, attachment batches and legacy downloads, image order and access, single-photo deletion, "
          "gallery counts and concurrency, restart persistence, moderation, member count, login returns, "
          "competition management and pagination passed.")


if __name__ == "__main__":
    with TemporaryDirectory(dir=SITE.parent, prefix=".association-test-") as name:
        directory = Path(name).resolve()
        assert directory.parent == SITE.parent
        check_preview(directory)
