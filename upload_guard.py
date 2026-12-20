"""Bounded content checks before user-provided bytes enter the database."""
from io import BytesIO
from pathlib import PurePosixPath
import re
from stat import S_IFMT, S_IFREG, S_IFDIR
from threading import BoundedSemaphore
from unicodedata import category, normalize
from zipfile import BadZipFile, ZipFile, ZIP_STORED, ZIP_DEFLATED
import zlib

from PIL import Image, ImageOps

from request_errors import RequestError

FORMATS = {".jpeg": "JPEG", ".jpg": "JPEG", ".png": "PNG", ".webp": "WEBP", ".gif": "GIF"}
OFFICE = {".docx": "word/document.xml", ".xlsx": "xl/workbook.xml", ".pptx": "ppt/presentation.xml"}
MAX_PIXELS = 24_000_000
MAX_FRAMES = 120
MAX_FILES = 512
EXPANDED = 48 * 1024 * 1024
MEMBER_STORAGE = 256 * 1024 * 1024
_decode = BoundedSemaphore(1)


def safe_path(name):
    parts = name.split("/")
    if (len(parts) > 32 or len(name) > 1024 or any(c in '<>:"\\|?*' or category(c) in {"Cc", "Cs", "Cf"} for c in name)
            or any(not p or p.endswith((".", " ")) or len(p) > 255 or re.fullmatch(
                r"CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³]", p.split(".", 1)[0].rstrip(), re.I) for p in parts)):
        raise RequestError(400, "资料内含有不支持的文件路径。")
    if any(p.casefold() in {".git", ".ssh", ".env", ".aws", ".preview-data"} or
           p.casefold().startswith(".env.") for p in parts):
        raise RequestError(400, "请移除私有配置或版本库目录。")
    return parts


def image_bytes(suffix, data, limit):
    """Decode every frame, apply orientation and discard metadata and trailing data."""
    fmt = FORMATS[suffix]
    if not _decode.acquire(timeout=3):
        raise RequestError(503, "图片处理繁忙，请稍后重试。")
    try:
        with Image.open(BytesIO(data), formats=[fmt]) as image:
            frames, durations = [], []
            pixels = 0
            for n in range(MAX_FRAMES + 1):
                try:
                    image.seek(n)
                except EOFError:
                    break
                pixels += image.width * image.height
                if n == MAX_FRAMES or pixels > MAX_PIXELS:
                    raise RequestError(400, "图片总像素或动画帧数超过上限。")
                image.load()
                durations.append(max(0, min(655350, int(image.info.get("duration", 0)))))
                frame = ImageOps.exif_transpose(image).convert("RGB" if fmt == "JPEG" else "RGBA")
                frame.info.clear()
                frames.append(frame)
            options = {}
            if fmt == "WEBP":
                options.update(lossless=True, method=2)
            if fmt == "JPEG":
                options.update(quality=95, subsampling=0)
            if len(frames) > 1:
                options.update(save_all=True, append_images=frames[1:], duration=durations)
                if "loop" in image.info:
                    options.update(loop=int(image.info["loop"]))
                if fmt == "GIF":
                    options.update(disposal=2)
            output = BytesIO()
            frames[0].save(output, format=fmt, **options)
            if fmt == "WEBP" and output.tell() > limit:
                output = BytesIO()
                options.update(lossless=False, quality=90)
                frames[0].save(output, format=fmt, **options)
            if output.tell() > limit:
                raise RequestError(400, "安全处理后图片过大，请缩小尺寸后上传。")
            return output.getvalue()
    except RequestError:
        raise
    except Exception as error:
        raise RequestError(400, "图片无法解码或内容与格式不符。") from error
    finally:
        _decode.release()


def inspect_archive(data, suffix):
    # Never extract to disk. Bound the central directory before ZipFile creates entries.
    blob = bytes(data)
    if not blob.startswith(b"PK\x03\x04") or blob.count(b"PK\x01\x02") > MAX_FILES:
        raise RequestError(400, "资料包格式无效或文件数量超限。")
    try:
        with ZipFile(BytesIO(blob)) as archive:
            names, total = set(), 0
            if not 0 < len(archive.filelist) <= MAX_FILES:
                raise ValueError
            for info in archive.infolist():
                if info.orig_filename != info.filename or info.flag_bits & 1:
                    raise ValueError
                path = info.filename.removesuffix("/")
                safe_path(path)
                key = normalize("NFC", path).casefold()
                if key in names or S_IFMT(info.external_attr >> 16) not in (0, S_IFREG, S_IFDIR):
                    raise ValueError
                names.add(key)
                total += info.file_size
                if total > EXPANDED or info.compress_type not in {ZIP_STORED, ZIP_DEFLATED}:
                    raise ValueError
                if info.is_dir():
                    continue
                if key.endswith(("vbaproject.bin", "vbadata.xml")):
                    raise ValueError
                with archive.open(info) as item:
                    prefix = item.read(16)
                    if prefix.startswith((b"MZ", b"\x7fELF", b"PK\x03\x04")):
                        raise ValueError
                    while item.read(65536):
                        pass
                if suffix == ".zip":
                    check_project_file(path, prefix)
            if suffix in OFFICE and not {"[content_types].xml", OFFICE[suffix].lower()} <= names:
                raise ValueError
    except (BadZipFile, ValueError, OSError, RuntimeError, NotImplementedError, EOFError, zlib.error) as error:
        raise RequestError(400, "无法安全读取资料包，请检查文件格式、加密、嵌套和解压大小。") from error


def check_project_file(path, data):
    suffix = PurePosixPath(path).suffix.lower()
    if suffix in {".exe", ".dll", ".msi", ".com", ".scr", ".bat", ".cmd", ".ps1", ".lnk", ".url",
                  ".vbs", ".hta", ".reg", ".iso", ".jar", ".apk", ".pfx", ".key", ".pem",
                  ".dpapi", ".vault", ".sqlite3", ".7z", ".rar", ".gz", ".tar", ".docm", ".xlsm", ".pptm"}:
        raise RequestError(400, "请移除可执行程序、敏感文件或不支持的压缩包。")
    if bytes(data[:4]).startswith((b"MZ", b"\x7fELF", b"PK\x03\x04")):
        raise RequestError(400, "文件格式与内容不符，或包含嵌套压缩包。")


def resource(name, data, limit):
    safe_path(name)
    suffix = PurePosixPath(name).suffix.lower()
    if suffix in FORMATS:
        return image_bytes(suffix, data, limit)
    if suffix in OFFICE or suffix == ".zip":
        inspect_archive(data, suffix)
    else:
        check_project_file(name, data)
        if suffix == ".pdf" and (bytes(data[:5]) != b"%PDF-" or b"%%EOF" not in bytes(data[-1024:])):
            raise RequestError(400, "PDF 文件格式无效。")
    return data


def check_storage(db, user_id, additional):
    if not additional:
        return
    used = db.execute("""
        SELECT coalesce(sum(length(e.attachment)),0) +
               coalesce(sum((SELECT sum(length(i.attachment)) FROM entry_images i WHERE i.entry_id=e.id)),0)
        FROM entries e WHERE owner_id=?
    """, (user_id,)).fetchone()[0]
    if used + additional > MEMBER_STORAGE:
        raise RequestError(413, "该账号的附件存储额度已满，请联系管理员。")
