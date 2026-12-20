from datetime import datetime, timedelta, timezone
from html import escape
import json

from image_metadata import IMAGE_BATCH_SIZE, images_by_parent


MEMBER_COUNT_FALLBACK = "100 余名"
RECORD_COLUMNS = "id, kind, slug, title, record_date, archive_data, filename"


def initialize(db, seed_path):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS site_settings (
            key TEXT PRIMARY KEY, value INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS competitions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL, body TEXT NOT NULL, year INTEGER NOT NULL,
            deadline TEXT, signup_url TEXT, photo TEXT
        );
        CREATE TABLE IF NOT EXISTS site_content (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            kind TEXT NOT NULL CHECK (kind IN ('activity', 'honor')),
            slug TEXT UNIQUE,
            title TEXT NOT NULL, body TEXT NOT NULL, record_date TEXT,
            archive_data TEXT, filename TEXT, media_type TEXT, attachment BLOB
        );
        CREATE TABLE IF NOT EXISTS site_content_images (
            content_id INTEGER NOT NULL REFERENCES site_content(id) ON DELETE CASCADE,
            position INTEGER NOT NULL CHECK (position > 0),
            filename TEXT NOT NULL, media_type TEXT NOT NULL, attachment BLOB NOT NULL,
            PRIMARY KEY (content_id, position)
        );
    """)
    # A single write transaction publishes the initial archive and its migration marker.
    # Deleting every record must never cause old content to be imported again.
    with db:
        if db.execute("INSERT OR IGNORE INTO site_settings VALUES ('competitions_seeded', 1)").rowcount:
            db.execute("""
                INSERT INTO competitions (title, body, year, photo) VALUES (?, ?, ?, ?)
            """, ("程序设计练习赛（示例）", "演示用赛事记录。", 2023,
                  "assets/archive/events-052.webp"))
        if not db.execute("""
            INSERT INTO site_settings VALUES ('archive_seeded', 1)
            ON CONFLICT (key) DO NOTHING
        """).rowcount:
            return
        seed = json.loads(seed_path.read_text(encoding="utf-8"))
        db.executemany("""
            INSERT INTO site_content (kind, slug, title, body, archive_data)
            VALUES (:kind, :slug, :title, :body, :archive_data)
        """, (
            {**record, "archive_data": json.dumps({
                key: value for key, value in record.items() if key not in {"kind", "slug", "title", "body"}
            }, ensure_ascii=False)}
            for record in seed
        ))


def member_count(db):
    row = db.execute("SELECT value FROM site_settings WHERE key = 'member_count'").fetchone()
    return row["value"] if row else None


def anchor_id(record):
    return record["slug"] or f"{record['kind']}-{record['id']}"


def record_images(record, archive, extra_images):
    record_id, filename = record["id"], record["filename"]
    base = f"/api/site-images/{record_id}"
    images = []
    if filename:
        images.append({"id": 0, "name": filename, "url": base, "alt": record["title"]})
    elif photo := archive.get("photo"):
        images.append({"id": "archive", "name": photo.get("caption") or photo["alt"], **photo})
    images.extend(
        {"id": row["position"], "name": row["filename"], "url": f'{base}/{row["position"]}',
         "alt": row["filename"]} for row in extra_images
    )
    return images


def records_with_images(db, cursor):
    while rows := cursor.fetchmany(IMAGE_BATCH_SIZE):
        archives = [json.loads(row["archive_data"]) if row["archive_data"] else {} for row in rows]
        # Seeded galleries already contain all their image links in archive_data.
        ids = [row["id"] for row, archive in zip(rows, archives) if "gallery" not in archive]
        extras = images_by_parent(db, "site_content_images", ids)
        for row, archive in zip(rows, archives):
            photos = [] if "gallery" in archive else record_images(row, archive, extras.get(row["id"], ()))
            yield row, archive, photos


def admin_records(db, rows):
    for row, archive, photos in records_with_images(db, rows):
        yield {
            **{key: row[key] for key in ("id", "kind", "slug", "title", "record_date")},
            "anchor": anchor_id(row), "gallery": archive.get("gallery"), "cover": archive.get("cover"),
            "images": photos,
        }


def get_admin_record(db, record_id):
    rows = db.execute(f"SELECT {RECORD_COLUMNS} FROM site_content WHERE id = ?", (record_id,))
    return next(admin_records(db, rows))


def admin_data(db):
    rows = db.execute(f"SELECT {RECORD_COLUMNS} FROM site_content ORDER BY id DESC")
    return {
        "member_count": member_count(db),
        "records": list(admin_records(db, rows)),
    }


def image_tag(url, alt="", width=None, height=None):
    dimensions = f' width="{width}" height="{height}"' if width and height else ""
    return f'<img src="{escape(url)}"{dimensions} alt="{escape(alt)}" loading="lazy" decoding="async">'


def original_photo(photo, title=None):
    url = photo["url"]
    image = image_tag(url, photo["alt"], photo.get("width"), photo.get("height"))
    attrs = f' href="{escape(url)}"'
    if title:
        attrs += f' class="record-photo photo-frame" aria-label="查看{escape(title)}照片"'
    else:
        image = f'<span class="photo-frame">{image}</span>'
    if photo.get("note"):
        attrs += f' data-photo-note="{escape(photo["note"])}"'
    return f"<a{attrs}>{image}</a>"


def render_record(record, archive, photos):
    anchor = escape(anchor_id(record))
    title = record["title"]
    body = "".join(f"<p>{escape(line)}</p>" for line in record["body"].splitlines() if line.strip())
    if "gallery" in archive:
        gallery = archive["gallery"]
        cover = (
            f'<span class="archive-cover photo-frame">{image_tag(archive["cover"], width=120, height=80)}</span>'
            if gallery else ""
        )
        figures = "".join(
            f'<figure>{original_photo(photo)}<figcaption>{escape(photo["caption"])}</figcaption></figure>'
            for photo in gallery
        )
        introduction = f'<div class="archive-intro">{body}</div>' if body else ""
        content = f'<div class="archive-media">{figures}</div>' if gallery else '<p class="list-message">暂无原图。</p>'
        return (
            f'<div id="{anchor}" tabindex="-1">{introduction}<details class="archive-group">'
            f'<summary>{cover}<span class="archive-group-title"><strong>{escape(title)}</strong>'
            f'<span class="archive-count">{len(gallery)} 张原图</span></span></summary>'
            f'{content}</details></div>'
        )

    info = record["record_date"] or archive.get("meta")
    metadata = f'<p class="activity-meta">{escape(info)}</p>' if info else ""
    source = f'<p class="record-source">{escape(archive["source"])}</p>' if archive.get("source") else ""
    image = "".join(original_photo(photo, title if len(photos) == 1 else photo["name"]) for photo in photos)
    if len(photos) > 1:
        image = f'<div class="record-photos">{image}</div>'
    return (
        f'<article class="archive-record" id="{anchor}" tabindex="-1">{image}'
        f'<div>{metadata}<h3>{escape(title)}</h3>{body}{source}</div></article>'
    )


def render_records(db, kind):
    rows = db.execute(f"""
        SELECT {RECORD_COLUMNS}, body
        FROM site_content WHERE kind = ? ORDER BY slug IS NOT NULL, CASE WHEN slug IS NULL THEN -id ELSE id END
    """, (kind,))
    articles, groups = [], []
    for row, archive, photos in records_with_images(db, rows):
        section = groups if "gallery" in archive else articles
        section.append(render_record(row, archive, photos))
    if not articles and not groups:
        return '<p class="list-message">暂无发布内容。</p>'
    cards = f'<div class="archive-records">{"".join(articles)}</div>' if articles else ""
    galleries = f'<div class="archive-groups">{"".join(groups)}</div>' if groups else ""
    return cards + galleries


def competitions(db):
    today = datetime.now(timezone(timedelta(hours=8))).date().isoformat()
    rows = db.execute("""
        SELECT *, COALESCE(deadline >= ?, 0) AS accepting FROM competitions
        ORDER BY accepting DESC, CASE WHEN deadline >= ? THEN deadline END, year DESC, deadline DESC, id DESC
    """, (today, today))
    return [{**row, "accepting": bool(row["accepting"])} for row in rows]


def render_competitions(db, template):
    upcoming, history = [], []
    for row in competitions(db):
        title = escape(row["title"])
        body = escape(row["body"])
        year = row["year"]
        original = ""
        if row["photo"]:
            original = original_photo({"url": row["photo"], "alt": row["title"] + "现场合影",
                                       "width": 692, "height": 389}, row["title"])
        if row["accepting"]:
            label = "报名中 · 截止 " + escape(row["deadline"])
            link = f'<a class="button button-primary" href="{escape(row["signup_url"])}" target="_blank" rel="noopener">前往报名 ↗</a>'
        else:
            label = (escape(row["deadline"]) + " · 报名已截止") if row["deadline"] else f"{year} 年"
            link = ""
        target = upcoming if row["accepting"] else history
        target.append(
            f'<article class="archive-record" id="competition-{row["id"]}" tabindex="-1">{original}'
            f'<div><p class="activity-meta">{label}</p><h3>{title}</h3><p class="event-description">{body}</p>{link}</div></article>'
        )
    def content(items, message):
        if not items:
            return f'<p class="event-empty">{message}</p>'
        return '<div class="archive-records">' + "".join(items) + '</div>'
    active = content(upcoming, "暂无报名中的赛事。可以先在 VJudge 集训队练习，等待下一次报名。")
    previous = content(history, "暂无历届赛事记录。")
    # Split the template before inserting administrator-provided text.
    prefix, tail = template.split(b"<!-- COMPETITION_SIGNUP -->", 1)
    return prefix + active.encode() + tail.replace(b"<!-- COMPETITION_HISTORY -->", previous.encode())


# The homepage reuses the published activities and their original anchors. Only
# curated records have a known subject. New posts appear in the recommended set.
HOME_ACTIVITIES = {
    "activity-dfs": "算法训练",
    "activity-number-theory": "编程入门",
    "activity-linear": "专题交流",
    "activity-camp": "机房集训",
    "activity-study": "协会日常",
    "activity-ai": "经验分享",
    "activity-robotics": "项目实践",
}
HOME_DIRECTIONS = {
    "featured": ("activity-dfs", "activity-ai", "activity-robotics"),
    "intro": ("activity-number-theory", "activity-study", "activity-linear"),
    "contest": ("activity-camp", "activity-dfs", "activity-number-theory"),
    "ai": ("activity-robotics", "activity-ai", "activity-camp"),
}


def home_story(record, photos, *, lead):
    url = "activities.html#" + escape(anchor_id(record))
    title = escape(record["title"])
    label = escape(HOME_ACTIVITIES.get(record["slug"]) or record["record_date"] or "协会活动")
    if not lead:
        return (f'<a class="story-row" href="{url}"><span>{label}</span><strong>{title}</strong>'
                '<span aria-hidden="true">›</span></a>')

    image = ""
    if photos:
        photo = photos[0]
        image = f'<span class="photo-frame">{image_tag(photo["url"], photo["alt"])}</span>'
    body = " ".join(record["body"].split())
    description = body.split("。", 1)[0] + "。" if "。" in body else body
    if record["slug"] == "activity-dfs":
        description = "同一座迷宫，先走到底还是逐层找？从栈和队列出发，对比两种搜索方法，再自己试一道题。"
    if len(description) > 72:
        description = description[:71] + "…"
    return (
        f'<a class="story-lead" href="{url}">{image}<div>'
        f'<span class="story-label">{label}　·　活动回顾</span><h3>{title}</h3>'
        f'<p>{escape(description)}</p><span class="home-link">阅读全文 →</span></div></a>'
    )


def render_home(db, template):
    # No attachment blobs or archive galleries are needed for the homepage.
    placeholders = ", ".join("?" for _ in HOME_ACTIVITIES)
    rows = db.execute(f"""
        SELECT {RECORD_COLUMNS}, body FROM site_content
        WHERE kind = 'activity' AND (slug IN ({placeholders}) OR id IN (
            SELECT id FROM site_content WHERE kind = 'activity' AND slug IS NULL ORDER BY id DESC LIMIT 3
        ))
        ORDER BY id DESC
    """, tuple(HOME_ACTIVITIES))
    records = {anchor_id(row): (row, photos) for row, _, photos in records_with_images(db, rows)}
    latest = [key for key, (row, _) in records.items() if row["slug"] is None]
    groups = []
    for direction, slugs in HOME_DIRECTIONS.items():
        keys = [slug for slug in slugs if slug in records]
        if direction == "featured":
            keys = (latest + keys + [k for k in records if k not in latest and k not in keys])[:3]
        cards = "".join(home_story(*records[key], lead=i == 0) for i, key in enumerate(keys))
        if not cards:
            cards = '<p class="story-empty">这个方向暂时没有活动记录。可以先做一道练习，或查看全部活动。</p>'
        hidden = "" if direction == "featured" else " hidden"
        groups.append(f'<div data-stories="{direction}"{hidden}>{cards}</div>')

    if "activity-robotics" in records:
        robot, photos = records["activity-robotics"]
        cover = image_tag(photos[0]["url"]) if photos else ""
        project = (
            '<a class="project-card photo-frame" href="activities.html#activity-robotics" data-reveal>'
            f'{cover}<div class="project-card-copy"><h3>{escape(robot["title"])}</h3>'
            '<p>走近场地，看设备如何运行</p></div></a>'
        )
    else:
        project = (
            '<a class="project-card photo-frame" href="member.html#works" data-reveal>'
            f'{image_tag("assets/featured-coding-desk.webp")}<div class="project-card-copy">'
            '<h3>会员作品</h3><p>分享自己的作品和实现思路</p></div></a>'
        )
    return template.replace(b"<!-- HOME_ACTIVITIES -->", "".join(groups).encode()).replace(
        b"<!-- HOME_PROJECT -->", project.encode()
    )


def render_page(db, path, template, *, is_admin=False):
    if is_admin:
        template = template.replace(b'<nav class="site-nav"', b'<nav class="site-nav" data-admin-url="admin.html"', 1)
    if path == "/index.html":
        template = render_home(db, template)
    if path in {"/index.html", "/about.html"}:
        count = member_count(db)
        member_value = MEMBER_COUNT_FALLBACK if count is None else f"{count} 名"
        note = "现有会员数来源为协会文化墙资料。" if count is None else ""
        if path == "/index.html":
            note = ("现有会员数和" if count is None else "") + "累计培养人数来自协会文化墙资料。"
        return template.replace(b"<!-- CURRENT_MEMBER_COUNT -->", member_value.encode()).replace(
            b"<!-- MEMBER_COUNT_NOTE -->", note.encode()
        )
    if path == "/competitions.html":
        return render_competitions(db, template)
    if path == "/activities.html":
        return template.replace(b"<!-- SITE_ACTIVITIES -->", render_records(db, "activity").encode())
    if path == "/honors.html":
        return template.replace(b"<!-- SITE_HONORS -->", render_records(db, "honor").encode())
    return template
