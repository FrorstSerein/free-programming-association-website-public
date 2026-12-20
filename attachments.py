"""File validation, bounded binary upload envelopes and encrypted BLOB reads."""
import base64
import binascii
from contextlib import ExitStack
from io import BytesIO
import json
from pathlib import Path
import re
from unicodedata import category as unicode_category, normalize
from urllib.parse import quote
from zipfile import ZIP_STORED, ZipFile

from request_errors import RequestError
import secure_db
import upload_guard


IMAGE_LIMIT = 4 * 1024 * 1024
FILE_LIMIT = 8 * 1024 * 1024
REQUEST_LIMIT = (FILE_LIMIT + 2) // 3 * 4 + 65536
IMAGE_TYPES = {
    ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
    ".webp": "image/webp", ".gif": "image/gif",
}
RESOURCE_TYPES = {
    ".pdf", ".docx", ".pptx", ".xlsx", ".zip", ".txt", ".md", ".csv",
    ".py", ".c", ".cpp", ".h", ".java", ".json", *IMAGE_TYPES,
}
METADATA_LIMIT = 64 * 1024
BINARY_LIMIT = FILE_LIMIT + METADATA_LIMIT + 4
DOWNLOAD = re.compile(r"/api/(attachments|site-images)/([0-9]{1,19})(?:/([1-9][0-9]{0,18}))?")


def unpack(body):
    """Four-byte big-endian JSON length, UTF-8 metadata, then files in list order."""
    view = memoryview(body)
    end = 4 + int.from_bytes(view[:4], "big")
    if not 4 < end <= min(len(view), METADATA_LIMIT + 4) or len(view) - end > FILE_LIMIT:
        raise RequestError(413, "文件或附加信息过大。")
    try:
        value = json.loads(bytes(view[4:end]).decode("utf8"))
        if not isinstance(value, dict) or ("attachment" in value) == ("attachments" in value):
            raise ValueError
        single = value.get("attachment")
        if "attachments" in value:
            items = value["attachments"]
        elif isinstance(single, dict):
            items = single.get("items", single.get("files", [single]))
        else:
            raise ValueError
        if not isinstance(items, list) or not items:
            raise ValueError
        for item in items:
            if not isinstance(item, dict):
                raise ValueError
            size = item.get("data")
            if type(size) is not int or size < 0 or end + size > len(view):
                raise ValueError
            item["data"] = view[end:end + size]
            end += size
        if end != len(view):
            raise ValueError
        return value
    except (ValueError, RecursionError) as error:
        raise RequestError(400, "附件数据不完整或格式无效。") from error


def file_bytes(encoded):
    if isinstance(encoded, memoryview):
        return encoded
    try:
        if isinstance(encoded, str):
            return base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error):
        pass
    raise RequestError(400, "无法读取文件，请重新选择。")


def image_matches(suffix, data):
    if suffix in {".jpg", ".jpeg"}:
        return data.startswith(b"\xff\xd8\xff")
    if suffix == ".png":
        return data.startswith(b"\x89PNG\r\n\x1a\n")
    if suffix == ".gif":
        return data.startswith((b"GIF87a", b"GIF89a"))
    return data.startswith(b"RIFF") and data[8:12] == b"WEBP"


def read_package(files, *, bundle=False):
    if not isinstance(files, list) or not files:
        raise RequestError(400, "请先选择要上传的文件或文件夹。")
    if len(files) > upload_guard.MAX_FILES:
        raise RequestError(400, "每个资料包最多包含 512 个文件。")
    root = None
    paths = {}
    archive = BytesIO()
    archive_size = 22  # ZIP end-of-central-directory record.
    with ZipFile(archive, "w", compression=ZIP_STORED) as package:
        for item in files:
            if not isinstance(item, dict) or not isinstance(item.get("path"), str):
                raise RequestError(400, "无法读取文件夹内的路径。")
            path = item["path"]
            parts = upload_guard.safe_path(path)
            if ((not bundle and len(parts) < 2) or len(parts[0]) > (160 if len(parts) == 1 else 156) or
                    any(not part or part.endswith((".", " ")) for part in parts) or
                    any(char in '<>:"\\|?*' or unicode_category(char) in {"Cc", "Cs"} for char in path)):
                raise RequestError(400, "文件夹内含有不支持的文件路径。")
            if bundle and len(parts) == 1 and Path(parts[-1]).suffix.lower() not in RESOURCE_TYPES:
                raise RequestError(400, "资料包内含有不支持的文件格式。")
            if bundle and any(re.fullmatch(r"CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³]", part.split(".", 1)[0].rstrip(), re.I)
                              for part in parts):
                raise RequestError(400, "资料包内含有不支持的文件路径。")
            path_length = len(path.encode("utf-8"))
            if path_length > 65535:
                raise RequestError(400, "文件夹内的文件路径太长。")
            if root is None:
                root = parts[0]
            if not bundle and parts[0] != root:
                raise RequestError(400, "每次只能上传一个文件夹。")

            directory = paths
            for part in parts[:-1]:
                key = normalize("NFC", part).casefold() if bundle else part.casefold()
                name, children = directory.setdefault(key, (part, {}))
                if children is None or (bundle and part != name):
                    raise RequestError(400, "文件夹内有重复或冲突的路径。")
                directory = children
            key = normalize("NFC", parts[-1]).casefold() if bundle else parts[-1].casefold()
            if key in directory:
                raise RequestError(400, "文件夹内有重复或冲突的路径。")
            directory[key] = (parts[-1], None)

            data = upload_guard.resource(path, file_bytes(item.get("data")), FILE_LIMIT)
            if bundle and len(parts) == 1 and not data:
                raise RequestError(400, "单独上传的资料文件不能为空。")
            # A stored ZIP entry adds two headers and two copies of its path.
            archive_size += 76 + 2 * path_length + len(data)
            if archive_size > FILE_LIMIT:
                raise RequestError(400, "文件夹打包后的大小上限为 8 MB。")
            package.writestr(path, data)

    if archive.tell() > FILE_LIMIT:
        raise RequestError(400, "文件夹打包后的大小上限为 8 MB。")
    return ("资料包.zip" if bundle else f"{root}.zip"), None, archive.getvalue()


def read_attachment(value, kind):
    if value is None and kind == "post":
        return None, None, None
    if not isinstance(value, dict):
        raise RequestError(400, "请先选择要上传的文件。")
    if kind == "resource":
        if "bundle" in value or "items" in value:
            if value.get("bundle") is not True or "files" in value:
                raise RequestError(400, "资料包格式无效。")
            return read_package(value.get("items"), bundle=True)
        if "files" in value:
            return read_package(value["files"])
    filename, encoded = value.get("name"), value.get("data")
    if not isinstance(filename, str) or not re.fullmatch(r"[^\x00-\x1f\x7f/\\:]{1,160}", filename):
        raise RequestError(400, "文件名包含不支持的字符，或长度超过 160 个字符。")
    suffix = Path(filename).suffix.lower()
    allowed = IMAGE_TYPES if kind == "post" else RESOURCE_TYPES
    if suffix not in allowed:
        raise RequestError(400, "当前不支持这种文件格式。")
    data = file_bytes(encoded)
    try:
        filename.encode("utf-8")
    except UnicodeEncodeError as error:
        raise RequestError(400, "文件名含有无效字符。") from error
    limit = IMAGE_LIMIT if kind == "post" else FILE_LIMIT
    if not data or len(data) > limit:
        raise RequestError(400, f"文件不能为空，大小上限为 {limit // (1024 * 1024)} MB。")
    media_type = None
    upload_guard.safe_path(filename)
    if kind == "post":
        if not image_matches(suffix, bytes(data[:12])):
            raise RequestError(400, "图片内容与文件格式不符。")
        media_type = IMAGE_TYPES[suffix]
        data = upload_guard.image_bytes(suffix, data, limit)
    else:
        data = upload_guard.resource(filename, data, limit)
    return filename, media_type, data


def read_images(value):
    if "attachments" not in value:
        return read_attachment(value.get("attachment"), "post"), []
    raw = value["attachments"]
    if not isinstance(raw, list) or value.get("attachment") is not None:
        raise RequestError(400, "图片列表格式无效。")
    if len(raw) > 32:
        raise RequestError(400, "单次最多上传 32 张图片。")
    images = []
    total = 0
    for item in raw:
        if not isinstance(item, dict):
            raise RequestError(400, "图片列表格式无效。")
        image = read_attachment(item, "post")
        total += len(image[2])
        if total > FILE_LIMIT:
            raise RequestError(400, "同批图片总大小上限为 8 MB。")
        images.append(image)
    return (images[0], images[1:]) if images else ((None, None, None), [])


class Download:
    """One reader owns the SQLCipher snapshot, including the authorization check."""

    def __init__(self, blob, resources, row):
        self.blob = blob
        self.resources = resources
        self.size = len(blob)
        self.media_type = row["media_type"] or "application/octet-stream"
        self.disposition = None
        if not row["media_type"]:
            self.disposition = "attachment; filename*=UTF-8''" + quote(row["filename"], safe="")

    def __iter__(self):
        return self

    def __next__(self):
        chunk = self.blob.read(64 * 1024)
        if not chunk:
            self.close()
            raise StopIteration
        return chunk

    def close(self):
        self.resources.close()


def open_download(path, session_user, match):
    family, item, position = match.groups()
    if int(item) >= 2**63 or (position and int(position) >= 2**63):
        raise RequestError(404, "没有找到该文件。")
    site = family == "site-images"
    parent, child, key = (("site_content", "site_content_images", "content_id") if site
                          else ("entries", "entry_images", "entry_id"))
    table = child if position else parent
    fields = "" if site else ", p.hidden, p.owner_id"
    source = (f"{parent} p JOIN {child} a ON a.{key}=p.id WHERE p.id=? AND a.position=?"
              if position else f"{parent} a JOIN {parent} p ON p.id=a.id WHERE p.id=?")
    with ExitStack() as stack:
        db = secure_db.connect(path, stream_reader=True)
        stack.callback(db.close)
        db.execute("BEGIN")
        user = session_user(db)
        if not user:
            raise RequestError(401, "请先登录。")
        if not site and user.get("pending"):
            raise RequestError(403, "入会审核通过后可以下载会员附件。")
        row = db.execute(f"""SELECT a.rowid AS rid, a.filename, a.media_type, length(a.attachment) AS size
                             {fields} FROM {source}""", (item, position) if position else (item,)).fetchone()
        if not row or not row["size"] or (not site and row["hidden"] and
                user["role"] != "admin" and row["owner_id"] != user["id"]):
            raise RequestError(404, "没有找到这个附件。")
        blob = db.open_blob(table, "attachment", row["rid"], True)
        stack.callback(blob.close)
        result = Download(blob, stack, row)
        result.resources = stack.pop_all()
        return result
