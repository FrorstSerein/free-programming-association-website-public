"""Account-wide sign-in throttling and a minimal, administrator-only event log."""
import os
import time

from request_errors import RequestError

FAIL_WINDOW = 600
FAIL_LIMIT = 5
COOLDOWN = 60
LOG_CAP = 5000
LOG_TTL = 90 * 86400


def initialize(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS login_failures (
            subject BLOB PRIMARY KEY, started INTEGER NOT NULL, attempts INTEGER NOT NULL,
            retry_at INTEGER NOT NULL
        );
        CREATE INDEX IF NOT EXISTS failure_expiry ON login_failures(started);
        CREATE TABLE IF NOT EXISTS security_events (
            id INTEGER PRIMARY KEY, at INTEGER NOT NULL, actor INTEGER,
            event TEXT NOT NULL, target INTEGER
        );
        CREATE INDEX IF NOT EXISTS events_by_time ON security_events(at);
        CREATE TABLE IF NOT EXISTS guide_usage (
            day INTEGER NOT NULL, user_id INTEGER NOT NULL,
            calls INTEGER NOT NULL, PRIMARY KEY(day,user_id)
        );
        CREATE TABLE IF NOT EXISTS pending_members (
            user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE
        );
    """)


def log(db, event, actor=None, target=None):
    # Only constant event labels and numeric IDs. Never store the request body,
    # contact details, session tokens, credentials or provider messages.
    now = int(time.time())
    row = db.execute("INSERT INTO security_events(at, actor, event, target) VALUES (?,?,?,?)",
                     (now, actor, event, target))
    db.execute("DELETE FROM security_events WHERE id <= ? OR at < ?", (row.lastrowid - LOG_CAP, now - LOG_TTL))


def recent(db):
    events = db.execute("SELECT at,actor,event,target FROM security_events WHERE at>=? ORDER BY id DESC LIMIT 50",
                        (int(time.time()) - LOG_TTL,))
    return {"events": [dict(row) for row in events]}


def allow_login(db, username):
    row = db.execute("SELECT retry_at FROM login_failures WHERE subject=member_tag(?)", (username,)).fetchone()
    if row and row[0] > time.time():
        raise RequestError(429, "登录尝试过多，请稍后再试。")


def failed_login(db, username, row):
    now = int(time.time())
    db.execute("BEGIN IMMEDIATE")
    db.execute("DELETE FROM login_failures WHERE started <= ? AND retry_at <= ?", (now - FAIL_WINDOW, now))
    db.execute("""
        INSERT INTO login_failures VALUES (member_tag(?), ?, 1, 0)
        ON CONFLICT(subject) DO UPDATE SET attempts = attempts + 1,
            retry_at = CASE WHEN attempts + 1 >= ? THEN ? ELSE 0 END
        WHERE retry_at <= ?
    """, (username, now, FAIL_LIMIT, now + COOLDOWN, now))
    limited = db.execute("SELECT retry_at FROM login_failures WHERE subject=member_tag(?)", (username,)).fetchone()[0]
    log(db, "登录频率限制" if limited else "登录失败", target=row["id"] if row else None)
    db.commit()  # Failure accounting must survive the authentication error.


def reserve_model_call(db, user_id):
    """Charge each actual dispatch attempt, including quota failover, before network I/O."""
    personal = int(os.environ.get("XIAOYOU_DAILY_ACCOUNT_LIMIT", "100"))
    site = int(os.environ.get("XIAOYOU_DAILY_SITE_LIMIT", "2000"))
    day = (int(time.time()) + 8 * 3600) // 86400
    db.execute("BEGIN IMMEDIATE")
    db.execute("DELETE FROM guide_usage WHERE day<?", (day,))
    if not db.execute("""SELECT 1 FROM users u JOIN account_access a ON u.id=a.user_id
                         WHERE u.id=? AND NOT a.blocked AND a.restricted_until<=?
                         AND NOT EXISTS(SELECT 1 FROM pending_members p WHERE p.user_id=u.id)""",
                      (user_id, int(time.time()))).fetchone():
        return False
    for subject, limit in ((0, site), (user_id, personal)):
        if limit <= 0 or not db.execute("""
            INSERT INTO guide_usage VALUES (?, ?, 1)
            ON CONFLICT(day,user_id) DO UPDATE SET calls=calls+1 WHERE calls<?
        """, (day, subject, limit)).rowcount:
            db.rollback()
            return False
    db.commit()
    return True


def admin_write(db, actor, path, value, payload):
    action = value.get("action")
    labels = {"block": "拉黑", "restore": "恢复", "restrict": "限制登录", "delete": "删除",
              "logout": "强制下线", "approve": "通过入会审核", "feature": "精选", "unfeature": "取消精选",
              "hide": "隐藏", "save": "保存", "delete-image": "删除配图", "delete-photo": "删除照片",
              "preview": "预览", "confirm": "确认导入"}
    section, _, suffix = path.removeprefix("/api/admin/").partition("/")
    category = {"accounts": "账号", "entries": "发布", "training": "集训", "site-content": "官网内容",
                "competitions": "比赛", "member-count": "会员人数"}.get(section, "管理")
    target = int(suffix) if suffix.isdecimal() else value.get("id", payload.get("id") if isinstance(payload, dict) else None)
    verb = labels.get(action, "更新") if isinstance(action, str) else "更新"
    log(db, category + " · " + verb, actor, target if type(target) is int and 0 < target < 2**63 else None)
