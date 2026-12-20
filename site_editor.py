"""Administrator edits for the public pages, independent of member publications."""
from datetime import date
import json
import re
from urllib.parse import urlsplit

from attachments import read_images
from request_errors import RequestError
import site_content


def publish_site_content(db, value):
    kind, title, body, record_date = (value.get(field) for field in ("kind", "title", "body", "date"))
    if kind not in ("activity", "honor"):
        raise RequestError(400, "请选择活动回顾或荣誉成果。")
    if not isinstance(title, str) or not 1 <= len(title.strip()) <= 80:
        raise RequestError(400, "标题需为 1–80 个字符。")
    if not isinstance(body, str) or not 1 <= len(body.strip()) <= 4000:
        raise RequestError(400, "正文需为 1–4,000 个字符。")
    try:
        title.encode("utf-8")
        body.encode("utf-8")
    except UnicodeEncodeError as error:
        raise RequestError(400, "内容包含不支持的字符。") from error
    if record_date not in (None, ""):
        try:
            if not isinstance(record_date, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", record_date):
                raise ValueError
            date.fromisoformat(record_date)
        except ValueError as error:
            raise RequestError(400, "请选择有效日期。") from error
    (filename, media_type, image), more_images = read_images(value)
    result = db.execute("""
        INSERT INTO site_content (kind, title, body, record_date, filename, media_type, attachment)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """, (kind, title.strip(), body.strip(), record_date or None, filename, media_type, image))
    record_id = result.lastrowid
    db.executemany("""
        INSERT INTO site_content_images (content_id, position, filename, media_type, attachment)
        VALUES (?, ?, ?, ?, ?)
    """, ((record_id, position, *image) for position, image in enumerate(more_images, start=1)))
    return {"id": record_id, "record": site_content.get_admin_record(db, record_id)}


def remove_site_content(db, record_id, value):
    db.execute("BEGIN IMMEDIATE")
    row = db.execute("SELECT archive_data, filename FROM site_content WHERE id = ?", (record_id,)).fetchone()
    if row is None:
        raise RequestError(404, "没有找到可操作的官网内容。")
    archive = json.loads(row["archive_data"]) if row["archive_data"] else {}
    action = value.get("action")
    if action == "delete":
        if "gallery" in archive:
            raise RequestError(400, "请展开图集并逐项删除原图。")
        db.execute("DELETE FROM site_content WHERE id = ?", (record_id,))
        return {"id": record_id}
    if action == "delete-photo" and "gallery" in archive:
        url = value.get("url")
        photos = [photo for photo in archive["gallery"] if photo["url"] != url]
        if len(photos) == len(archive["gallery"]):
            raise RequestError(404, "没有找到这张原图。")
        archive["gallery"] = photos
        if archive.get("cover") == url:
            archive["cover"] = photos[0]["url"] if photos else None
    elif action == "delete-image" and "gallery" not in archive:
        image_id = value.get("image_id")
        if image_id == "archive" and archive.get("photo"):
            del archive["photo"]
        elif type(image_id) is int and image_id == 0 and row["filename"]:
            db.execute("UPDATE site_content SET filename = NULL, media_type = NULL, attachment = NULL WHERE id = ?",
                       (record_id,))
        elif type(image_id) is int and 0 < image_id < 2**63:
            result = db.execute("DELETE FROM site_content_images WHERE content_id = ? AND position = ?",
                                (record_id, image_id))
            if not result.rowcount:
                raise RequestError(404, "没有找到这张配图。")
        else:
            raise RequestError(404, "没有找到这张配图。")
    else:
        raise RequestError(400, "请选择有效的管理操作。")
    if row["archive_data"] is not None:
        db.execute("UPDATE site_content SET archive_data = ? WHERE id = ?",
                   (json.dumps(archive, ensure_ascii=False), record_id))
    return {"id": record_id, "record": site_content.get_admin_record(db, record_id)}


def change_competition(db, value):
    record_id = value.get("id")
    if record_id is not None and (type(record_id) is not int or not 0 < record_id < 2**63):
        raise RequestError(400, "赛事编号无效。")
    action = value.get("action")
    if action == "delete" and record_id:
        changed = db.execute("DELETE FROM competitions WHERE id = ?", (record_id,))
    elif action == "save":
        def text(name, limit):
            raw = value.get(name)
            if not isinstance(raw, str) or not 1 <= len(raw.strip()) <= limit:
                raise RequestError(400, f"请填写完整的赛事信息，字段最多 {limit} 个字符。")
            try:
                raw.encode()
            except UnicodeEncodeError as error:
                raise RequestError(400, "赛事内容包含不支持的字符。") from error
            return raw.strip()

        title, body = text("title", 80), text("body", 2000)
        deadline = signup_url = None
        if value.get("mode") == "signup":
            deadline = text("deadline", 10)
            try:
                parsed_date = date.fromisoformat(deadline)
                if parsed_date.isoformat() != deadline:
                    raise ValueError
            except ValueError as error:
                raise RequestError(400, "请选择有效的报名截止日期。") from error
            year = parsed_date.year
            signup_url = text("signup_url", 1024)
            try:
                url = urlsplit(signup_url)
                if (url.scheme != "https" or not url.hostname or url.username is not None
                        or url.port == 0 or "\\" in signup_url or any(ord(c) < 33 for c in signup_url)):
                    raise ValueError
            except ValueError as error:
                raise RequestError(400, "请填写完整的 HTTPS 报名链接。") from error
        elif value.get("mode") == "history":
            year = value.get("year")
            if type(year) is not int or not 1000 <= year <= 9999:
                raise RequestError(400, "请填写四位赛事年份。")
        else:
            raise RequestError(400, "请选择赛事类型。")
        fields = (title, body, year, deadline, signup_url)
        if record_id:
            changed = db.execute("""
                UPDATE competitions SET title=?, body=?, year=?, deadline=?, signup_url=? WHERE id=?
            """, (*fields, record_id))
        else:
            changed = db.execute("""
                INSERT INTO competitions (title, body, year, deadline, signup_url) VALUES (?, ?, ?, ?, ?)
            """, fields)
    else:
        raise RequestError(400, "请选择有效的赛事操作。")
    if not changed.rowcount:
        raise RequestError(404, "此赛事已删除，请刷新列表。")
    return {"competitions": site_content.competitions(db)}


def save_member_count(db, value):
    count = value.get("count")
    if type(count) is not int or not 0 <= count <= 9_007_199_254_740_991:
        raise RequestError(400, "人数需为可保存的非负整数。")
    db.execute("""
        INSERT INTO site_settings (key, value) VALUES ('member_count', ?)
        ON CONFLICT (key) DO UPDATE SET value = excluded.value
    """, (count,))
    return {"member_count": count}
