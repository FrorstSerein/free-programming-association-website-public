"""Member and moderator feeds. The caller authenticates and owns the transaction."""
import re
import time

import admin_pages
from attachments import read_attachment, read_images
from upload_guard import check_storage
from image_metadata import images_by_parent
from request_errors import RequestError
import training


POST_CATEGORIES = {"学习交流", "竞赛经验", "项目实践", "协会日常", "其他"}
RESOURCE_CATEGORIES = {"课程资料", "算法训练", "项目参考", "其他"}
ENTRY_COLUMNS = """
    entries.id, kind, category, title, body, created_at, owner_id,
    member_name(username_box) AS author, filename, hidden, featured
"""


def entry_category(kind, category):
    # Old resource rows and cached editors still use the former label.
    return "其他" if kind == "resource" and category == "其他资料" else category


def entry_payload(row, more):
    entry = dict(row)
    entry["category"] = entry_category(entry["kind"], entry["category"])
    filename = entry.pop("filename")
    entry["attachment"] = {"name": filename, "url": f"/api/attachments/{entry['id']}"} if filename else None
    if entry["kind"] == "post":
        entry["images"] = [{"id": 0, **entry["attachment"]}] if filename else []
        entry["images"].extend(
            {"id": image["position"], "name": image["filename"],
             "url": f"/api/attachments/{entry['id']}/{image['position']}"} for image in more
        )
    entry["hidden"] = bool(entry["hidden"])
    entry["featured"] = bool(entry["featured"])
    return entry


def serialize_entries(db, rows):
    ids = [row["id"] for row in rows if row["kind"] == "post"]
    photos = images_by_parent(db, "entry_images", ids)
    return [entry_payload(row, photos.get(row["id"], ())) for row in rows]


def list_entries(db, path, query, user):
    if path == "/api/admin/entries" and "page" in query:
        ids, meta = admin_pages.publications(db, query)
        if not ids:
            return {"entries": [], **meta}
        placeholders = ",".join("?" for _ in ids)
        rows = db.execute(f"""SELECT {ENTRY_COLUMNS} FROM entries JOIN users ON users.id = owner_id
                              WHERE entries.id IN ({placeholders}) ORDER BY entries.id DESC""", ids).fetchall()
        return {"entries": serialize_entries(db, rows), **meta}
    filters = []
    parameters = []
    oldest_first = False
    if path != "/api/admin/entries":
        kind = query.get("kind", ["post"])[0]
        scope = query.get("scope", ["all"])[0]
        if scope not in {"all", "mine", "featured", "projects"} or (scope == "projects" and kind != "post"):
            raise RequestError(400, "内容筛选条件无效。")
        if kind in {"post", "resource"}:
            filters.append("kind = ?")
            parameters.append(kind)
        elif kind != "all" or scope != "mine":
            raise RequestError(400, "内容筛选条件无效。")
        if scope == "mine":
            filters.append("owner_id = ?")
            parameters.append(user["id"])
        else:
            filters.append("hidden = 0")
        if scope == "featured":
            filters.append("featured = 1")
        elif scope == "projects":
            filters.append("category = ?")
            parameters.append("项目实践")
        category = query.get("category", [""])[0]
        if category:
            if category == "其他资料":
                filters.append("kind = 'resource'")
                category = "其他"
            if category not in POST_CATEGORIES | RESOURCE_CATEGORIES:
                raise RequestError(400, "内容分类无效。")
            if category == "其他":
                filters.append("category IN ('其他', '其他资料')")
            else:
                filters.append("category = ?")
                parameters.append(category)
        search = query.get("q", [""])[0].strip()
        if len(search) > 80:
            raise RequestError(400, "搜索词最多 80 个字符。")
        if search:
            # Additional photos live in a separate table. Keep one row per post for cursor paging.
            filters.append("""(instr(lower(title),lower(?)) OR instr(lower(body),lower(?))
                               OR instr(lower(member_name(username_box)),lower(?)) OR instr(lower(entries.filename),lower(?))
                               OR EXISTS (SELECT 1 FROM entry_images i
                                          WHERE i.entry_id = entries.id AND instr(lower(i.filename),lower(?))))""")
            parameters.extend([search] * 5)
        order = query.get("order", ["newest"])[0]
        if order not in {"oldest", "newest"}:
            raise RequestError(400, "排序方式无效。")
        oldest_first = order == "oldest"
    # The portal opts in to cursor paging. Keep the complete list for administrative search.
    size = query.get("limit", [None])[0]
    limit = None
    if size is not None:
        if not re.fullmatch(r"[1-9][0-9]?", size):
            raise RequestError(400, "分页大小无效。")
        limit = int(size)
    if "before" in query:
        before = query["before"][0]
        if not re.fullmatch(r"[1-9][0-9]{0,18}", before) or int(before) >= 2**63:
            raise RequestError(400, "分页位置无效。")
        filters.append("entries.id > ?" if oldest_first else "entries.id < ?")
        parameters.append(int(before))
    where = f"WHERE {' AND '.join(filters)}" if filters else ""
    rows = db.execute(f"""
        SELECT {ENTRY_COLUMNS} FROM entries JOIN users ON users.id = owner_id
        {where} ORDER BY entries.id {"ASC" if oldest_first else "DESC"} LIMIT ?
    """, [*parameters, limit + 1 if limit else -1]).fetchall()
    more = bool(limit and len(rows) > limit)
    rows = rows[:limit]
    result = {"entries": serialize_entries(db, rows)}
    if limit:
        result["next"] = rows[-1]["id"] if more else None
    return result


def publish(db, value, user):
    kind, category = value.get("kind"), value.get("category")
    if kind not in ("post", "resource"):
        raise RequestError(400, "请选择发布类型。")
    category = entry_category(kind, category)
    categories = POST_CATEGORIES if kind == "post" else RESOURCE_CATEGORIES
    if not isinstance(category, str) or category not in categories:
        raise RequestError(400, "请选择内容分类。")
    title, body = value.get("title"), value.get("body", "")
    if not isinstance(title, str) or not 1 <= len(title.strip()) <= 80:
        raise RequestError(400, "标题需为 1–80 个字符。")
    if not isinstance(body, str) or len(body.strip()) > 4000:
        raise RequestError(400, "正文最多 4,000 个字符。")
    try:
        title.encode("utf-8")
        body.encode("utf-8")
    except UnicodeEncodeError as error:
        raise RequestError(400, "内容包含不支持的字符。") from error
    if kind == "post":
        (filename, media_type, attachment), more_images = read_images(value)
    else:
        if "attachments" in value:
            raise RequestError(400, "资料文件格式无效。")
        filename, media_type, attachment = read_attachment(value.get("attachment"), kind)
        more_images = []
    if kind == "post" and not body.strip() and not attachment:
        raise RequestError(400, "请填写正文或添加一张图片。")
    check_storage(db, user["id"], len(attachment or b"") + sum(len(img[2]) for img in more_images))
    # Keep attachment URLs unique even when the entry with the largest ID was deleted.
    entry_id = db.execute("""
        UPDATE entry_sequence SET last_id = MAX(last_id, COALESCE((SELECT MAX(id) FROM entries), 0)) + 1
        WHERE id = 1 RETURNING last_id
    """).fetchone()["last_id"]
    created_at = int(time.time())
    db.execute("""
        INSERT INTO entries (id, owner_id, kind, category, title, body, created_at, filename, media_type, attachment)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (entry_id, user["id"], kind, category, title.strip(), body.strip(),
          created_at, filename, media_type, attachment))
    db.executemany("""
        INSERT INTO entry_images (entry_id, position, filename, media_type, attachment) VALUES (?, ?, ?, ?, ?)
    """, ((entry_id, position, *image) for position, image in enumerate(more_images, start=1)))
    result = {"id": entry_id}
    if training.record_publication(db, user["id"], kind, created_at):
        result["achievementPending"] = True
    return result


def moderate(db, entry_id, value):
    action = value.get("action")
    changes = {
        "feature": "featured = 1",
        "unfeature": "featured = 0",
        "hide": "hidden = 1, featured = 0",
        "restore": "hidden = 0",
    }
    if action == "delete":
        result = db.execute("DELETE FROM entries WHERE id = ?", (entry_id,))
        if not result.rowcount:
            raise RequestError(404, "没有找到可操作的内容。")
        db.execute("UPDATE entry_sequence SET last_id = MAX(last_id, ?) WHERE id = 1", (entry_id,))
        return {"id": entry_id}
    if not isinstance(action, str) or action not in changes:
        raise RequestError(400, "请选择有效的管理操作。")
    constraint = " AND kind = 'post' AND hidden = 0" if action == "feature" else ""
    result = db.execute(f"UPDATE entries SET {changes[action]} WHERE id = ?{constraint}", (entry_id,))
    if not result.rowcount:
        raise RequestError(404, "没有找到可操作的内容。")
    return {"id": entry_id}
