"""Bounded administrative pages. The caller owns the authenticated read transaction."""
import re
import time
from unicodedata import normalize

from account_admin import ONLINE_SECONDS, session_counts_sql
from request_errors import RequestError


PAGE_SIZE = 10
VIEWS = {"all": "1", "post": "kind='post'", "resource": "kind='resource'",
         "featured": "featured=1 AND hidden=0", "hidden": "hidden=1"}


def option(query, name, choices):
    values = query.get(name, [""])
    if len(values) != 1 or values[0] not in choices:
        raise RequestError(400, "管理列表筛选条件无效。")
    return values[0]


def pagination(query, total):
    page = query.get("page", ["1"])
    if len(page) != 1 or not re.fullmatch(r"[1-9][0-9]{0,8}", page[0]):
        raise RequestError(400, "页码无效。")
    pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
    return {"page": min(int(page[0]), pages), "pages": pages, "total": total}


def searching(db, query):
    text = query.get("q", [""])[0]
    if len(text) > 160:
        raise RequestError(400, "搜索词最多 160 个字符。")
    terms = normalize("NFKC", text).lower().split()
    if not terms:
        return False

    def matches(*fields):
        haystack = normalize("NFKC", " ".join(str(f) for f in fields if f is not None)).lower()
        return all(term in haystack for term in terms)

    db.create_function("admin_matches", -1, matches)
    return True


def publications(db, query):
    view = option(query, "view", ("", *VIEWS)) or "all"
    # Only scan text and decrypt authors when the user actually searches.
    source = "FROM entries"
    search = searching(db, query)
    if search:
        source += """
            JOIN users u ON u.id=entries.owner_id
            WHERE admin_matches(title, body, member_name(u.username_box),
                CASE category WHEN '其他资料' THEN '其他' ELSE category END,
                CASE kind WHEN 'post' THEN '帖子' ELSE '资料' END, filename,
                (SELECT group_concat(i.filename, ' ') FROM entry_images i WHERE i.entry_id=entries.id))
        """
    aggregates = ", ".join(f'count(*) FILTER (WHERE {cond}) AS "{key}"' for key, cond in VIEWS.items())
    counts = dict(db.execute(f"SELECT {aggregates} {source}").fetchone())
    meta = pagination(query, counts[view])
    clause = " AND " if search else " WHERE "
    ids = db.execute(f"""SELECT entries.id {source} {clause} {VIEWS[view]}
                         ORDER BY entries.id DESC LIMIT ? OFFSET ?""",
                     (PAGE_SIZE, (meta["page"] - 1) * PAGE_SIZE))
    return [r[0] for r in ids], {**meta, "counts": counts}


def accounts(db, current_id, query):
    now = int(time.time())
    role = option(query, "role", ("", "admin", "member", "pending"))
    state = option(query, "status", ("", "blocked", "restricted", "active"))
    online = option(query, "online", ("", "0", "1"))
    params = {"now": now, "cutoff": now - ONLINE_SECONDS, "role": role, "status": state}
    scope = f"""
        WITH activity AS ({session_counts_sql()}), directory AS (
            SELECT u.id, u.username_box, u.role, a.revision,
                   EXISTS(SELECT 1 FROM pending_members p WHERE p.user_id=u.id) AS pending,
                   CASE WHEN a.blocked THEN 'blocked' WHEN a.restricted_until > :now THEN 'restricted'
                        ELSE 'active' END AS status,
                   CASE WHEN a.restricted_until > :now THEN a.restricted_until END AS restrictedUntil,
                   coalesce(s.total, 0) AS sessions, coalesce(s.online, 0) AS online
            FROM users u JOIN account_access a ON a.user_id=u.id
            LEFT JOIN activity s ON u.id=s.user_id
        )
    """
    filters = ["1"]
    if online == "1":
        filters.append("online > 0")
    if role == "pending":
        filters.append("pending=1")
    elif role:
        filters.append("role=:role")
    if state:
        filters.append("status=:status")
    if searching(db, query):
        filters.append("admin_matches(member_name(username_box), '#' || id)")
    condition = " AND ".join(filters)
    stats = dict(db.execute(scope + f"""
        SELECT count(*) AS amount, count(*) FILTER (WHERE role='member') AS members,
               count(*) FILTER (WHERE online>0) AS onlineCount,
               count(*) FILTER (WHERE {condition}) AS total
        FROM directory
    """, params).fetchone())
    meta = pagination(query, stats["total"])
    params.update(size=PAGE_SIZE, offset=(meta["page"] - 1) * PAGE_SIZE)
    # Materialize the selected page before counting posts or decrypting names for display.
    rows = db.execute(scope + f""", selected AS MATERIALIZED (
        SELECT * FROM directory WHERE {condition}
        ORDER BY role='admin' DESC, CASE WHEN role='admin' THEN member_name(username_box) END, id DESC
        LIMIT :size OFFSET :offset
    )
    SELECT id, member_name(username_box) AS username, role, pending, revision, status, restrictedUntil, sessions, online,
           (SELECT count(*) FROM entries WHERE owner_id=d.id AND kind='post') AS posts,
           (SELECT count(*) FROM entries WHERE owner_id=d.id AND kind='resource') AS resources
    FROM selected d
    ORDER BY role='admin' DESC, CASE WHEN role='admin' THEN member_name(username_box) END, id DESC
    """, params)
    return {**meta, **stats, "accounts": [dict(row) for row in rows], "currentId": current_id, "now": now}
