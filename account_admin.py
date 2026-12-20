"""Account access rules, separate from the public association membership count."""
from datetime import datetime, timedelta, timezone
import time


BEIJING = timezone(timedelta(hours=8))
RESTRICTION_HOURS = (1, 24, 72, 168, 720)
ADMIN_NAMES = tuple(f"demo{number:03}" for number in range(1, 9))
LEGACY_ADMINS = tuple(f"demo{number:03}" for number in range(9, 21))
ONLINE_SECONDS = 15


class AccountError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def require_membership(user):
    if user.get("pending"):
        raise AccountError(403, "入会审核通过后可以访问会员社区。")


def restricted_home(data):
    start, end = b'<section class="section members" id="members"', b"</main>"
    if data.count(start) != 1 or data.count(end) != 1 or data.index(start) >= data.index(end):
        raise AccountError(503, "首页暂时不可用。")
    return data.split(start)[0] + """
    <section class="section members" id="members" tabindex="-1" aria-labelledby="review-title">
      <div class="shell home-panel admission">
        <h2 id="review-title">入会申请待审核</h2>
        <p>邮箱已验证。请把用户名<strong data-review-name></strong>告诉协会管理员，通过审核后即可查看成员名录、论坛和内部资料。</p>
        <p>等待期间可以浏览活动、比赛，也可以到「动手试试」练习。</p>
        <div class="review-actions">
          <button class="button button-primary" type="button" data-review-check>查看审核进度</button>
          <button class="button button-outline" type="button" data-review-logout>退出登录</button>
        </div>
        <p role="status" data-review-status></p>
      </div>
    </section>
    """.encode() + end + data.split(end)[1]


def initialize(db):
    # A new revision also protects an old open page from acting on a reused SQLite row ID.
    db.executescript("""
        CREATE TABLE IF NOT EXISTS account_access (
            user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
            blocked INTEGER NOT NULL DEFAULT 0 CHECK (blocked IN (0, 1)),
            restricted_until INTEGER NOT NULL DEFAULT 0 CHECK (restricted_until >= 0),
            revision TEXT NOT NULL DEFAULT (lower(hex(randomblob(16)))),
            CHECK (blocked = 0 OR restricted_until = 0)
        );
        CREATE TRIGGER IF NOT EXISTS initialize_account_access AFTER INSERT ON users
        BEGIN
            INSERT INTO account_access (user_id) VALUES (NEW.id);
        END;
        INSERT OR IGNORE INTO account_access (user_id) SELECT id FROM users;
        CREATE INDEX IF NOT EXISTS sessions_by_user ON sessions(user_id, expires_at);
        CREATE INDEX IF NOT EXISTS entries_by_owner ON entries(owner_id, kind);
    """)
    # Upgrade old databases without resetting anyone's password or published work.
    db.execute("BEGIN IMMEDIATE")
    if "last_seen" not in {column[1] for column in db.execute("PRAGMA table_info(sessions)")}:
        db.execute("ALTER TABLE sessions ADD COLUMN last_seen INTEGER NOT NULL DEFAULT 0")
    marks = ",".join("member_tag(?)" for _ in LEGACY_ADMINS)
    retired = db.execute(f"""
        UPDATE users SET role = 'member' WHERE role = 'admin' AND username IN ({marks}) RETURNING id
    """, LEGACY_ADMINS).fetchall()
    db.executemany("DELETE FROM sessions WHERE user_id = ?", retired)
    db.executemany("UPDATE account_access SET revision = lower(hex(randomblob(16))) WHERE user_id = ?", retired)
    # Older versions allowed multiple member sessions. Preserve the newest one.
    db.execute("""
        DELETE FROM sessions WHERE rowid IN (
            SELECT sid FROM (
                SELECT s.rowid AS sid, row_number() OVER (
                    PARTITION BY s.user_id ORDER BY s.expires_at DESC, s.rowid DESC
                ) AS position
                FROM sessions s JOIN users u ON u.id = s.user_id WHERE u.role = 'member'
            ) WHERE position > 1
        )
    """)


def check_login(db, user_id):
    row = db.execute("SELECT blocked, restricted_until FROM account_access WHERE user_id = ?", (user_id,)).fetchone()
    if not row:
        raise AccountError(403, "账号状态异常，请联系协会管理员。")
    if row["blocked"]:
        raise AccountError(403, "该账号已被拉黑，请联系协会管理员。")
    if row["restricted_until"] > time.time():
        end = datetime.fromtimestamp(row["restricted_until"], BEIJING)
        raise AccountError(403, f"该账号已限制登录，将于 {end:%Y-%m-%d %H:%M:%S}（北京时间）恢复。")


def session_counts_sql(*, current_only=False):
    # Filter before grouping so the collapsed dashboard can use sessions_by_user.
    scope = "AND user_id = :current_id" if current_only else ""
    return f"""
        SELECT user_id, count(*) AS total, sum(last_seen > :cutoff) AS online
        FROM sessions WHERE expires_at > :now {scope} GROUP BY user_id
    """


def presence(db, user, now, *, current_only=False):
    rows = db.execute(session_counts_sql(current_only=current_only), {
        "now": now, "cutoff": now - ONLINE_SECONDS, "current_id": user["id"],
    })
    usage = {row["user_id"]: {"online": row["online"], "sessions": row["total"]} for row in rows}
    return {"user": user, "usage": usage, "window": ONLINE_SECONDS}


def list_accounts(db, current_id):
    now = int(time.time())
    rows = db.execute(f"""
        SELECT u.id, member_name(u.username_box) AS username, u.role, a.revision,
               EXISTS(SELECT 1 FROM pending_members p WHERE p.user_id=u.id) AS pending,
               CASE WHEN a.blocked THEN 'blocked' WHEN a.restricted_until > :now THEN 'restricted'
                    ELSE 'active' END AS status,
               CASE WHEN a.restricted_until > :now THEN a.restricted_until END AS restrictedUntil,
               coalesce(e.posts, 0) AS posts, coalesce(e.resources, 0) AS resources,
               coalesce(s.total, 0) AS sessions, coalesce(s.online, 0) AS online
        FROM users u JOIN account_access a ON a.user_id = u.id
        LEFT JOIN (
            SELECT owner_id, sum(kind = 'post') AS posts, sum(kind = 'resource') AS resources
            FROM entries GROUP BY owner_id
        ) e ON e.owner_id = u.id
        LEFT JOIN ({session_counts_sql()}) s ON s.user_id = u.id
        ORDER BY u.role = 'admin' DESC, CASE WHEN u.role = 'admin' THEN member_name(u.username_box) END, u.id DESC
    """, {"now": now, "cutoff": now - ONLINE_SECONDS})
    return {"accounts": [dict(row) for row in rows], "currentId": current_id, "now": now}


def delete_member(db, row, value):
    if value.get("confirmUsername") != row["username"]:
        raise AccountError(400, "请完整输入要删除的用户名。")
    counts = db.execute("""
        SELECT count(*) FILTER (WHERE kind = 'post') AS posts,
               count(*) FILTER (WHERE kind = 'resource') AS resources,
               coalesce(max(id), 0) AS last_id
        FROM entries WHERE owner_id = ?
    """, (row["id"],)).fetchone()
    if any(type(value.get(key)) is not int or value[key] != counts[key] for key in ("posts", "resources")):
        raise AccountError(409, "该会员的发布数量已变化，请刷新后重新确认删除。")
    # Preserve the high-water mark for attachment URLs, including legacy entry IDs.
    db.execute("UPDATE entry_sequence SET last_id = MAX(last_id, ?) WHERE id = 1", (counts["last_id"],))
    db.execute("DELETE FROM entries WHERE owner_id = ?", (row["id"],))  # also deletes entry_images
    db.execute("DELETE FROM users WHERE id = ?", (row["id"],))  # also deletes account_access


def change(db, target_id, value):
    """Called under the same write transaction that authenticated the administrator."""
    row = db.execute("""
        SELECT u.id, member_name(u.username_box) AS username, u.role, a.revision, a.blocked, a.restricted_until
        FROM users u JOIN account_access a ON a.user_id = u.id WHERE u.id = ?
    """, (target_id,)).fetchone()
    if not row:
        raise AccountError(404, "账号已不存在，请刷新账号列表。")
    if row["role"] != "member":
        raise AccountError(403, "管理员账号仅供查看。")
    if value.get("revision") != row["revision"]:
        raise AccountError(409, "账号状态已变化，请刷新后再操作。")

    action = value.get("action")
    if action == "approve":
        if row["blocked"] or row["restricted_until"] > time.time():
            raise AccountError(409, "请先处理该账号的登录限制。")
        if not db.execute("DELETE FROM pending_members WHERE user_id=?", (target_id,)).rowcount:
            raise AccountError(409, "该账号无需重复审核。")
        db.execute("UPDATE account_access SET revision=lower(hex(randomblob(16))) WHERE user_id=?", (target_id,))
        return
    until = 0
    if action == "restrict":
        hours = value.get("hours")
        if type(hours) is not int or hours not in RESTRICTION_HOURS:
            raise AccountError(400, "请选择有效的限制时长。")
        until = int(time.time()) + hours * 3600
    elif action not in ("block", "restore", "logout", "delete"):
        raise AccountError(400, "请选择有效的账号操作。")
    if row["blocked"] and action in ("restrict", "block"):
        raise AccountError(409, "账号已被拉黑，请先解除拉黑。")
    if action == "restore" and not row["blocked"] and row["restricted_until"] <= time.time():
        raise AccountError(409, "账号当前可以正常登录，请刷新账号列表。")
    if action == "logout" and (row["blocked"] or row["restricted_until"] > time.time()):
        raise AccountError(409, "该账号已禁止登录，请刷新账号列表。")

    if action != "restore":
        db.execute("DELETE FROM sessions WHERE user_id = ?", (target_id,))
    if action == "delete":
        delete_member(db, row, value)
    else:
        db.execute("""
            INSERT OR REPLACE INTO account_access (user_id, blocked, restricted_until)
            VALUES (?, ?, ?)
        """, (target_id, action == "block", until))
