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


def render_page(db, path, template, *, is_admin=False):
    if is_admin:
        template = template.replace(b'<nav class="site-nav"', b'<nav class="site-nav" data-admin-url="admin.html"', 1)
    if path in {"/index.html", "/about.html"}:
        count = member_count(db)
        member_value = MEMBER_COUNT_FALLBACK if count is None else f"{count} 名"
        note = "现有会员数来源为协会文化墙资料。" if count is None else ""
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
