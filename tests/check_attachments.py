"""Binary envelope and SQLCipher download tests using synthetic data only."""
from io import BytesIO
import json
import os
from pathlib import Path
import secrets
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase, main
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from association import SiteConfig, SiteRequest, database, initialize, insert_user
from attachments import FILE_LIMIT, IMAGE_LIMIT, read_attachment, read_images, unpack
from request_errors import RequestError
import entries


def wire(info, *parts):
    header = json.dumps(info, ensure_ascii=False).encode()
    return bytearray(len(header).to_bytes(4, "big") + header + b"".join(parts))


class Binary(TestCase):
    def test_order_and_views(self):
        from PIL import Image
        photos = []
        for color in ("red", "blue"):
            encoded = BytesIO()
            Image.new("RGB", (2, 2), color).save(encoded, "GIF")
            photos.append(encoded.getvalue())
        raw = wire({"attachments": [{"name": f"{i}.gif", "data": len(p)}
                                     for i, p in enumerate(photos)]}, *photos)
        request = unpack(raw)
        self.assertIs(request["attachments"][0]["data"].obj, raw)
        first, extra = read_images(request)
        for actual, expected in zip((first[2], extra[0][2]), photos):
            with Image.open(BytesIO(actual)) as image, Image.open(BytesIO(expected)) as original:
                self.assertEqual(image.convert("RGB").tobytes(), original.convert("RGB").tobytes())

    def test_folder_and_security_checks(self):
        def archive(filename):
            parts = [{"path": "示例/a.txt", "data": 1}, {"path": filename, "data": 2}]
            value = unpack(wire({"attachment": {"files": parts}}, b"abc"))
            return read_attachment(value["attachment"], "resource")[2]

        with ZipFile(BytesIO(archive("示例/b.txt"))) as z:
            self.assertEqual(z.read("示例/a.txt"), b"a")
            self.assertEqual(z.read("示例/b.txt"), b"bc")
        for invalid in ["示例/../b.txt", "示例/A.txt"]:
            with self.assertRaises(RequestError):
                archive(invalid)

    def test_size_and_framing(self):
        for field in [True, -1, 3, 0, None, "a"]:
            with self.assertRaises(RequestError):
                unpack(wire({"attachment": {"name": "x.txt", "data": field}}, b"x"))
        with self.assertRaises(RequestError):
            unpack(wire({"attachment": {"name": "x.txt", "data": FILE_LIMIT + 1}}, bytes(FILE_LIMIT + 1)))
        with self.assertRaises(RequestError):
            read_images(unpack(wire({"attachments": [{"name": "x.gif", "data": IMAGE_LIMIT + 1}]},
                                    b"GIF89a" + bytes(IMAGE_LIMIT - 5))))

    def test_stream_closes_and_releases_snapshot(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, ASSOCIATION_DB_KEY=secrets.token_hex(32), XIAOYOU_MODE="offline"))
        os.environ.pop("ASSOCIATION_DB_KEY_FILE", None)
        path = folder / "association.sqlite3"
        initialize(path)
        cfg = SiteConfig(path, "http://localhost")
        headers = {"Host": "localhost"}
        req = SiteRequest(cfg, "GET", "/api/attachments/1", headers)
        data = secrets.token_bytes(192 * 1024)
        with database(path) as db:
            user = insert_user(db, "test_reader", secrets.token_urlsafe(20), "member")
            headers["Cookie"] = req.make_session(db, user).split(";", 1)[0]
            entries.publish(db, {"kind": "resource", "category": "课程资料", "title": "分段读取",
                                 "attachment": {"name": "abc.txt", "data": memoryview(data)}}, user)
        req.prepare()
        result = req.dispatch()
        self.assertEqual(result.data, b"")
        self.assertEqual(int(result.headers["Content-Length"]), len(data))
        self.assertEqual(next(result.stream), data[:65536])
        with database(path) as db:
            db.execute("DELETE FROM entries WHERE id=1")
        result.stream.close()
        self.assertEqual(req.dispatch().status, 404)
        with database(path) as db:
            self.assertEqual(db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0], 0)


if __name__ == "__main__":
    main()
