"""Account-scoped training totals and first-time achievement notifications."""
import secrets
import time

from secure_db import upgrade_fields


class TrainingError(Exception):
    def __init__(self, message, status=400):
        self.status = status
        super().__init__(message)


# Only the training badges use the counters from confirmed group runs.
VJ_BADGES = {
    "first": ("Hello World！", "在集训题单首次提交答案", "submissions", 1),
    "vj-first": ("初次 AC", "集训题单通过 1 题", "solved", 1),
    "streak": ("势如破竹", "集训题单通过 3 道不同的题", "solved", 3),
    "explore": ("四面开花", "集训题单尝试 4 道不同的题", "attempted", 4),
    "ten": ("积少成多", "集训题单累计提交 10 次", "submissions", 10),
    "vj-try": ("勇于挑战", "集训题单尝试 10 题", "attempted", 10),
    "vj-ten": ("渐入佳境", "集训题单通过 10 题", "solved", 10),
    "vj-fifty": ("独当一面", "集训题单通过 50 题", "solved", 50),
    "vj-persist": ("百炼成钢", "集训题单累计提交 100 次", "submissions", 100),
}
PUBLICATION_BADGES = {
    "post": ("迈出第一步！", "首次在会员论坛发布帖子"),
    "resource": ("有用的分享", "首次发布资料"),
}
BADGES = {**VJ_BADGES, **PUBLICATION_BADGES}


def initialize(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS vjudge_accounts (
            user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
            handle BLOB NOT NULL UNIQUE, updated_at INTEGER NOT NULL, handle_box BLOB NOT NULL
        );
        CREATE TABLE IF NOT EXISTS vjudge_runs (
            run_id TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES vjudge_accounts(user_id) ON DELETE CASCADE,
            problem TEXT NOT NULL, accepted INTEGER NOT NULL, verdict TEXT
        );
        CREATE INDEX IF NOT EXISTS runs_by_member ON vjudge_runs(user_id,problem,accepted);
        CREATE TABLE IF NOT EXISTS achievements (
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            badge TEXT NOT NULL, earned_at INTEGER NOT NULL, shown_at INTEGER,
            lease TEXT, lease_until INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY(user_id,badge)
        );
    """)
    db.execute("BEGIN IMMEDIATE")
    upgrade_fields(db, "vjudge_accounts", "handle", "judge")
    # Older imports only kept pass/fail. Don't invent a specific reason for those failures.
    if "verdict" not in {row[1] for row in db.execute("PRAGMA table_info(vjudge_runs)")}:
        db.execute("ALTER TABLE vjudge_runs ADD COLUMN verdict TEXT")
    # Commit the migration marker and the corrected notification queue together.
    if db.execute("INSERT OR IGNORE INTO site_settings VALUES ('vjudge_only_achievements', 1)").rowcount:
        _migrate_badges(db)
    if db.execute("INSERT OR IGNORE INTO site_settings VALUES ('publication_achievements', 1)").rowcount:
        # Credit existing authors at their first retained submission without replaying old events.
        db.execute("""
            INSERT OR IGNORE INTO achievements(user_id,badge,earned_at,shown_at)
            SELECT owner_id,kind,min(created_at),min(created_at) FROM entries
            WHERE kind IN ('post','resource') GROUP BY owner_id,kind
        """)


def practice_stats(db, uid):
    return dict(db.execute("""
        SELECT coalesce(sum(attempted),0) attempted, coalesce(sum(solved),0) solved,
               coalesce(sum(submissions),0) submissions, coalesce(max(best),0) best,
               count(CASE WHEN solved>0 THEN 1 END) topics
        FROM practice WHERE user_id=?
    """, (uid,)).fetchone())


VJ_TOTALS = """count(DISTINCT r.problem) attempted,
               count(DISTINCT CASE WHEN r.accepted THEN r.problem END) solved,
               count(r.run_id) submissions"""


def vjudge_stats(db, uid):
    row = db.execute(f"""
        SELECT judge_name(v.handle_box) AS handle,v.updated_at, {VJ_TOTALS}
        FROM vjudge_accounts v LEFT JOIN vjudge_runs r ON r.user_id=v.user_id
        WHERE v.user_id=? GROUP BY v.user_id
    """, (uid,)).fetchone()
    return dict(row) if row else None


def roster(db):
    # Include accounts without any imported attempts; unknown is different from zero.
    rows = db.execute(f"""
        SELECT member_name(u.username_box) AS username, judge_name(v.handle_box) AS handle,v.updated_at, {VJ_TOTALS}
        FROM users u LEFT JOIN vjudge_accounts v ON u.id=v.user_id
        LEFT JOIN vjudge_runs r ON r.user_id=u.id
        GROUP BY u.id ORDER BY v.updated_at DESC,username COLLATE NOCASE
    """)
    return {"members": [dict(row) for row in rows]}


def _earned_codes(stats):
    return [code for code, (_, _, counter, goal) in VJ_BADGES.items() if stats[counter] >= goal]


def _grant_badges(db, uid, codes):
    now = int(time.time())
    db.executemany("""
        INSERT OR IGNORE INTO achievements(user_id,badge,earned_at) VALUES (?,?,?)
    """, [(uid, code, now) for code in codes])


def _migrate_badges(db):
    # These three codes used to describe practice goals. Re-award them only for group runs.
    db.execute("""
        DELETE FROM achievements
        WHERE badge NOT IN ('post','resource') AND (badge IN ('streak','explore','ten')
           OR NOT EXISTS (SELECT 1 FROM vjudge_runs r WHERE r.user_id=achievements.user_id))
    """)
    for stats in db.execute(f"SELECT r.user_id, {VJ_TOTALS} FROM vjudge_runs r GROUP BY r.user_id"):
        uid = stats["user_id"]
        codes = _earned_codes(stats)
        # Keep timestamps and active leases only for awards justified by the remaining history.
        placeholders = ",".join("?" for _ in codes)
        db.execute(f"DELETE FROM achievements WHERE user_id=? AND badge NOT IN ('post','resource',{placeholders})",
                   (uid, *codes))
        _grant_badges(db, uid, codes)


def unlock_vjudge(db, uid):
    stats = vjudge_stats(db, uid)
    if stats:
        _grant_badges(db, uid, _earned_codes(stats))


def record_publication(db, uid, kind, created_at):
    """Run in the entry transaction, after every attachment has been written."""
    return db.execute("""
        INSERT INTO achievements(user_id,badge,earned_at) VALUES (?,?,?)
        ON CONFLICT(user_id,badge) DO NOTHING
    """, (uid, kind, created_at)).rowcount == 1


def overview(db, uid, *, is_admin=False):
    stats = vjudge_stats(db, uid)
    earned = dict(db.execute("SELECT badge, earned_at FROM achievements WHERE user_id=?", (uid,)))
    badges = [
        {"code": code, "title": title, "detail": detail, "source": "vjudge",
         "current": min(stats[counter], goal) if stats else None,
         "goal": goal, "earned": earned.get(code)}
        for code, (title, detail, counter, goal) in VJ_BADGES.items()
        if is_admin or code in earned
    ]
    badges.extend(
        {"code": code, "title": title, "detail": detail, "source": "community",
         "current": int(code in earned), "goal": 1, "earned": earned.get(code)}
        for code, (title, detail) in PUBLICATION_BADGES.items()
        if is_admin or code in earned
    )
    return {"practice": practice_stats(db, uid), "vjudge": stats, "badges": badges, "showAll": is_admin}


def next_badge(db, uid, now):
    # A lease on the first award blocks the whole queue, including on other tabs.
    row = db.execute("""
        SELECT badge, lease_until FROM achievements WHERE user_id=? AND shown_at IS NULL
        ORDER BY earned_at,rowid LIMIT 1
    """, (uid,)).fetchone()
    return row["badge"] if row and row["lease_until"] <= now else None


def pending(db, uid):
    return next_badge(db, uid, int(time.time())) is not None


def notification(db, uid, value):
    """The caller holds BEGIN IMMEDIATE. A closed tab cannot consume an unseen award."""
    action = value.get("action")
    now = int(time.time())
    if action == "claim":
        code = next_badge(db, uid, now)
        if not code:
            return {}
        lease = secrets.token_urlsafe(20)
        result = db.execute("""
            UPDATE achievements SET lease=?, lease_until=?
            WHERE user_id=? AND badge=? AND lease_until<=?
        """, (lease, now + 15, uid, code, now))
        if result.rowcount:
            title, detail = BADGES[code][:2]
            return {"lease": lease, "title": title, "detail": detail}
        return {}
    lease = value.get("lease")
    if action not in ("shown", "release") or not isinstance(lease, str) or not 1 <= len(lease) <= 64:
        raise TrainingError("成就通知参数无效。")
    db.execute("""
        UPDATE achievements SET shown_at=?, lease=NULL, lease_until=0
        WHERE user_id=? AND lease=? AND shown_at IS NULL
    """, (now if action == "shown" else None, uid, lease))
    return {"pending": pending(db, uid)}
