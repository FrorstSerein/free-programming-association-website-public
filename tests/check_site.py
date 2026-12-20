from collections import Counter
from contextlib import closing
from html.parser import HTMLParser
from pathlib import Path
import sqlite3
import sys
from urllib.parse import unquote, urlsplit


SITE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SITE))
import site_content


VOID_ELEMENTS = set("area base br col embed hr img input link meta param source track wbr".split())
ARROW_LABELS = {"gallery-previous": "上一张", "gallery-next": "下一张"}
NAVIGATION = [
    ("首页", "index.html"), ("协会概况", "about.html"), ("协会活动", "activities.html"),
    ("竞赛中心", "competitions.html"), ("项目实践", "about.html#projects"),
    ("党建活动", "red-culture.html"), ("荣誉成果", "honors.html"),
]
TOPIC_PAGES = {"red-culture.html": "党建活动", "agi.html": "AGI 探索"}


class Element:
    def __init__(self, tag, attrs):
        self.tag = tag
        self.attrs = attrs
        self.classes = set((attrs.get("class") or "").split())
        self.content = []

    def descendants(self):
        for child in self.content:
            if isinstance(child, Element):
                yield child
                yield from child.descendants()

    def visible_text(self):
        if "hidden" in self.attrs or "sr-only" in self.classes:
            return ""
        return "".join(child.visible_text() if isinstance(child, Element) else child for child in self.content)


class Page(HTMLParser):
    def __init__(self, markup):
        super().__init__()
        self.root = Element("", {})
        self.open_elements = [self.root]
        self.ids = Counter()
        self.references = []
        self.feed(markup)
        self.close()

    def handle_starttag(self, tag, attributes):
        attrs = dict(attributes)
        element = Element(tag, attrs)
        self.open_elements[-1].content.append(element)
        if tag not in VOID_ELEMENTS:
            self.open_elements.append(element)

        if attrs.get("id"):
            self.ids[attrs["id"]] += 1
        in_navigation = any("site-nav" in item.classes for item in self.open_elements)
        for attr in ("href", "src", "data-src"):
            if attrs.get(attr):
                self.references.append((self.getpos()[0], attrs[attr], in_navigation))
        for attr in ("srcset", "data-srcset"):
            for candidate in (attrs.get(attr) or "").split(","):
                fields = candidate.split()
                if fields:
                    self.references.append((self.getpos()[0], fields[0], in_navigation))

    def handle_endtag(self, tag):
        for index in range(len(self.open_elements) - 1, 0, -1):
            if self.open_elements[index].tag == tag:
                del self.open_elements[index:]
                break

    def handle_data(self, data):
        self.open_elements[-1].content.append(data)


def check_home_galleries(page):
    galleries = [element for element in page.root.descendants() if "data-gallery" in element.attrs]
    if len(galleries) != 2:
        return ["index.html: expected two carousels"]

    errors = []
    for gallery, expected_count in zip(galleries, [4, 4]):
        elements = list(gallery.descendants())
        stages = [element for element in elements if "gallery-stage" in element.classes]
        if len(stages) != 1:
            errors.append("index.html: each carousel must contain one image stage")
            continue
        stage = stages[0]
        stage_id = stage.attrs.get("id")
        context = f"index.html: carousel stage {stage_id or '(no ID)'}"
        if not stage_id or page.ids[stage_id] != 1:
            errors.append(f"{context} must have a unique ID")

        slides = [element for element in stage.descendants() if "gallery-slide" in element.classes]
        current = [slide for slide in slides if "is-current" in slide.classes]
        if len(slides) != expected_count or current != slides[:1]:
            errors.append(f"{context} must have {expected_count} slides and start on the first one")
        else:
            first = slides[0]
            photos = [element for element in first.descendants() if element.tag == "img" and element.attrs.get("src")]
            photo_is_hidden = any(
                "hidden" in element.attrs or element.attrs.get("aria-hidden") == "true"
                for element in (gallery, stage, first, *photos)
            )
            if len(photos) != 1 or photo_is_hidden:
                errors.append(f"{context} must show a photo without JavaScript")

        hero_targets = {1: "agi.html", 2: "competitions.html"} if stage_id == "hero-stage" else {}
        for index, slide in enumerate(slides):
            frames = [child for child in slide.content if isinstance(child, Element) and "photo-frame" in child.classes]
            photos = [child for frame in frames for child in frame.descendants() if child.tag == "img"]
            source_attr = "src" if index == 0 else "data-src"
            if len(frames) != 1 or len(photos) != 1 or not photos[0].attrs.get(source_attr):
                errors.append(f"{context} slide {index + 1} must move its photo with a separate frame")
            elif index and "src" in photos[0].attrs:
                errors.append(f"{context} slide {index + 1} must defer its photo request")
            target = hero_targets.get(index)
            if target and frames:
                link = frames[0]
                if (link.tag != "a" or link.attrs.get("href") != target
                        or not link.attrs.get("aria-label") or "inert" not in slide.attrs):
                    errors.append(f"{context} slide {index + 1} must be a named link to {target} available only on its slide")

        pagination_class = "gallery-pagination" if "gallery" in gallery.classes else "hero-gallery-pagination"
        pagination = [element for element in elements if pagination_class in element.classes]
        if len(pagination) != 1:
            errors.append(f"{context} must have one pagination group")
        else:
            choices = [element for element in pagination[0].descendants() if element.tag == "button"]
            if len(choices) != expected_count or any(
                choice.attrs.get("aria-controls") != stage_id
                or not choice.attrs.get("aria-label")
                or choice.attrs.get("aria-pressed") != ("false" if index else "true")
                for index, choice in enumerate(choices)
            ):
                errors.append(f"{context} needs one named button per photo and an initial selection")
            if "hidden" not in pagination[0].attrs or any(
                element.tag == "img" for element in pagination[0].descendants()
            ):
                errors.append(f"{context} pagination must start hidden and use no photo requests")

        groups = [element for element in elements if "gallery-controls" in element.classes]
        if len(groups) != 1 or groups[0] not in stage.descendants():
            errors.append(f"{context} must contain one controls group inside the image")
            continue
        controls = groups[0]
        if "hidden" not in controls.attrs or controls.attrs.get("role") != "group":
            errors.append(f"{context} controls must start hidden as a group")

        buttons = [element for element in controls.descendants() if element.tag == "button"]
        arrows = [element for element in elements if element.classes.intersection(ARROW_LABELS)]
        if arrows != buttons or len(arrows) != len(ARROW_LABELS):
            errors.append(f"{context} must have one previous and one next arrow")
            continue
        for direction, label in ARROW_LABELS.items():
            matches = [arrow for arrow in arrows if direction in arrow.classes]
            if len(matches) != 1:
                errors.append(f"{context} must have one {label} arrow")
                continue
            arrow = matches[0]
            if "gallery-arrow" not in arrow.classes or arrow.attrs.get("type") != "button":
                errors.append(f"{context} {label} must be a carousel arrow button")
            if arrow.attrs.get("aria-controls") != stage_id or arrow.attrs.get("aria-label") != label:
                errors.append(f"{context} {label} must name its action and control this image stage")
            button_text = "".join(arrow.visible_text().split())
            if any(text in button_text for text in ARROW_LABELS.values()):
                errors.append(f"{context} {label} must use an icon without a visible text label")

    return errors


def check_archive(page, name, expected_counts):
    errors = []
    elements = list(page.root.descendants())
    groups = [element for element in elements if "archive-group" in element.classes]
    counts = []
    for group in groups:
        if group.tag != "details" or "open" in group.attrs:
            errors.append(f"{name}: archive groups must start collapsed")
        summaries = [element for element in group.descendants() if element.tag == "summary"]
        if len(summaries) != 1 or not any("archive-cover" in element.classes for element in summaries[0].descendants()):
            errors.append(f"{name}: each archive group needs a cover")
        media = [element for element in group.descendants() if "archive-media" in element.classes]
        photos = [
            element for section in media for element in section.descendants()
            if element.tag == "a" and element.attrs.get("href") and "hidden" not in element.attrs
        ]
        for link in photos:
            images = [
                image for frame in link.descendants() if "photo-frame" in frame.classes
                for image in frame.descendants() if image.tag == "img"
            ]
            if len(images) != 1 or images[0].attrs.get("src") != link.attrs["href"]:
                errors.append(f"{name}: {link.attrs['href']} must keep the original available as a direct link")
        counts.append(len(photos))
    if counts != expected_counts:
        errors.append(f"{name}: incorrect original-photo counts {counts}")
    return errors


def check_home_content(page):
    errors = []
    main = next(element for element in page.root.descendants() if element.tag == "main")
    sections = [item.attrs.get("id") for item in main.content if isinstance(item, Element) and item.tag == "section"]
    if sections != ["home", "learn", "home-projects", "about", "join", "members"]:
        errors.append(f"index.html: unexpected homepage sections {sections}")
    elements = list(main.descendants())
    directions = [e.attrs["data-direction"] for e in elements if "data-direction" in e.attrs]
    if directions != ["featured", "intro", "contest", "ai"]:
        errors.append("index.html: missing a practice direction")
    if not any("practice-task" in e.classes for e in elements) or not any("data-next-task" in e.attrs for e in elements):
        errors.append("index.html: missing the interactive exercise or its controls")
    if not any(e.attrs.get("href") == "member.html#training" for e in elements):
        errors.append("index.html: no destination for training achievements")
    actions = next(e for e in elements if "hero-actions" in e.classes)
    if [e.attrs.get("href") for e in actions.descendants() if e.tag == "a"] != ["#join", "#exercise"]:
        errors.append("index.html: keep both guide and exercise links on every slide")
    roles = [element for element in elements if "member-roles" in element.classes]
    if not roles or "示例教师甲、示例教师乙" not in roles[0].visible_text():
        errors.append("index.html: confirmed teacher order must appear before other roles")
    roster = next(element for element in elements if element.attrs.get("id") == "member-roster")
    summary = next((child for child in roster.content if isinstance(child, Element)), None)
    if roster.tag != "details" or "open" in roster.attrs or summary is None or summary.tag != "summary":
        errors.append("index.html: member roster must start collapsed with a toggle")
    rows = [
        row for block in roster.descendants() if block.tag == "tbody"
        for row in block.descendants() if row.tag == "tr"
    ]
    if len(rows) != 73:
        errors.append(f"index.html: expected 73 member records, found {len(rows)}")
    if "特别鸣谢 示例志愿者" not in roster.visible_text():
        errors.append("index.html: expected the roster acknowledgment")
    return errors


def check_about_content(page):
    errors = []
    main = next(element for element in page.root.descendants() if element.tag == "main")
    sections = [item.attrs.get("id") for item in main.content if isinstance(item, Element) and item.tag == "section"]
    if sections != ["home", "about-detail", "projects", "join-detail"]:
        errors.append(f"about.html: unexpected overview sections {sections}")
    elements = list(main.descendants())
    projects = next((item for item in elements if item.attrs.get("id") == "projects"), None)
    project_items = [] if projects is None else list(projects.descendants())
    cards = [item for item in project_items if item.tag == "a" and "project-card" in item.classes]
    destinations = [
        (card.attrs.get("href"), title.visible_text())
        for card in cards for title in card.descendants() if title.tag == "h3"
    ]
    if destinations != list(TOPIC_PAGES.items()):
        errors.append("about.html: project cards must link to both topic pages")
    for card in cards:
        images = [item for item in card.content if isinstance(item, Element) and item.tag == "img"]
        if ("photo-frame" not in card.classes or "data-reveal" not in card.attrs
                or len(images) != 1 or images[0].attrs.get("alt") != ""):
            errors.append(f"about.html: {card.attrs.get('href')} project card must reuse the shared reveal and decorative photo")
    return errors


def check_legacy_links(page):
    elements = list(page.root.descendants())
    body = next(element for element in elements if element.tag == "body")
    errors = []
    if body.attrs.get("data-page") != "archive-legacy":
        errors.append("archive.html: expected script entry point for legacy deep links")
    targets = {
        element.attrs["id"]: element.attrs.get("href")
        for section in elements if "data-archive-destinations" in section.attrs
        for element in section.descendants() if element.tag == "a" and element.attrs.get("id")
    }
    for anchor, expected in {
        "activity-repair": "activities.html#activity-ai",
        "join-detail": "about.html#join-detail",
        "members-detail": "index.html#members",
        "member-roster": "index.html#member-roster",
    }.items():
        if targets.get(anchor) != expected:
            errors.append(f"archive.html: #{anchor} must go to {expected}")
    return errors


def check_image_batches(db):
    # Cross a batch boundary with gaps in image positions, as after a photo deletion.
    count = site_content.IMAGE_BATCH_SIZE + 1
    db.executemany(
        "INSERT INTO site_content(id, kind, title, body) VALUES (?, 'activity', '示例', '')",
        ((10000 + i,) for i in range(count)),
    )
    db.executemany("""
        INSERT INTO site_content_images(content_id, position, filename, media_type, attachment)
        VALUES (?, ?, ?, 'image/png', X'00')
    """, ((record_id, pos, f"{record_id}-{pos}.png")
          for record_id in (10000, 10000 + count - 1) for pos in (3, 1)))
    queries = []
    db.set_trace_callback(queries.append)
    try:
        records = site_content.admin_data(db)["records"][:count]
        html = site_content.render_records(db, "activity")
    finally:
        db.set_trace_callback(None)
    assert sum("FROM site_content_images" in sql for sql in queries) <= 4
    assert not any(row["images"] for row in records[1:-1])
    for row in (records[0], records[-1]):
        urls = [f"/api/site-images/{row['id']}/{pos}" for pos in (1, 3)]
        assert [image["url"] for image in row["images"]] == urls
        assert html.index(urls[0]) < html.index(urls[1])


def check_site():
    navigation_pages = [name for _, name in NAVIGATION if "#" not in name]
    website_pages = list(dict.fromkeys([*navigation_pages, *TOPIC_PAGES, "archive.html", "featured.html"]))
    names = [*website_pages, "login.html", "member.html", "admin.html"]
    with closing(sqlite3.connect(":memory:")) as db:
        db.row_factory = sqlite3.Row
        site_content.initialize(db, SITE / "site-content-seed.json")
        records = site_content.admin_data(db)["records"]
        pages = {
            SITE / name: Page(site_content.render_page(db, f"/{name}", (SITE / name).read_bytes()).decode())
            for name in names
        }
        check_image_batches(db)
        # Empty archives must not leave links to deleted activities on the homepage.
        db.execute("DELETE FROM site_content WHERE kind = 'activity'")
        empty = site_content.render_home(db, (SITE / "index.html").read_bytes())
        assert empty.count(b'class="story-empty"') == 4
        assert b'activities.html#activity-' not in empty
        assert b'class="project-card photo-frame" href="member.html#works"' in empty
    home = pages[SITE / "index.html"]
    errors = check_home_galleries(home) + check_home_content(home)
    errors += check_about_content(pages[SITE / "about.html"])
    errors += check_archive(pages[SITE / "activities.html"], "activities.html", [68, 3])
    errors += check_archive(pages[SITE / "honors.html"], "honors.html", [4, 17, 47, 2, 22])
    for record in records:
        if record["gallery"] is None:
            continue
        urls = {photo["url"] for photo in record["gallery"]}
        if len(urls) != len(record["gallery"]) or record["cover"] not in urls:
            errors.append(f"{record['anchor']}: archive photos need unique URLs and a cover from the same group")
    errors += check_legacy_links(pages[SITE / "archive.html"])
    featured = pages[SITE / "featured.html"]
    if not any(element.tag == "body" and element.attrs.get("data-page") == "featured"
               for element in featured.root.descendants()):
        errors.append("featured.html: expected the community script entry point")

    for name in website_pages:
        page = pages[SITE / name]
        nav = [element for element in page.root.descendants() if "site-nav" in element.classes]
        links = [link for bar in nav for link in bar.descendants() if link.tag == "a"]
        if len(nav) != 1 or [(link.visible_text().strip(), link.attrs.get("href")) for link in links] != NAVIGATION:
            errors.append(f"{name}: expected seven distinct navigation destinations in order")
        current_links = [link.attrs["href"] for link in links if link.attrs.get("aria-current") == "page"]
        if current_links != ([name] if name in navigation_pages else []):
            errors.append(f"{name}: current navigation link must match a navigation destination")
        actions = [item for item in page.root.descendants() if "header-portal" in item.classes]
        if [(link.visible_text().strip(), link.attrs.get("href")) for link in actions] != [
            ("会员社区", "member.html#forum"), ("个人中心", "member.html"),
        ]:
            errors.append(f"{name}: expected community and personal center links")
    member_page = pages[SITE / "member.html"]
    if member_page.ids["works"] != 1 or member_page.ids["works-list"] != 1:
        errors.append("member.html: project feed needs a destination and a list")
    member_header = next(element for element in pages[SITE / "member.html"].root.descendants() if element.tag == "header")
    member_navigation = next(element for element in member_header.descendants() if "header-actions" in element.classes)
    member_links = [link for link in member_navigation.descendants() if link.tag == "a"]
    if ([link.attrs.get("href") for link in member_links[:2]] != ["admin.html", "#resources"]
            or "hidden" not in member_links[0].attrs):
        errors.append("member.html: expected a hidden admin entry before resource sharing")
    for name, labels in (("member.html", ["管理端", "资料分享", "会员精选", "退出登录"]),
                         ("admin.html", ["返回首页", "个人中心", "退出登录"])):
        actions = next(element for element in pages[SITE / name].root.descendants() if "header-actions" in element.classes)
        controls = [element for element in actions.descendants() if element.tag in {"a", "button"}]
        if any(not {"button", "button-outline"} <= control.classes for control in controls):
            errors.append(f"{name}: header actions must share the outlined button style")
        actual = ["".join(str(child) for child in control.content).strip() for control in controls]
        if actual != labels:
            errors.append(f"{name}: unexpected header action order {actual}")
    for path, page in pages.items():
        duplicate_ids = [key for key, count in page.ids.items() if count != 1]
        if duplicate_ids:
            errors.append(f"{path.name}: duplicate IDs {duplicate_ids}")

        for line, reference, in_navigation in page.references:
            url = urlsplit(reference)
            if url.scheme or url.netloc:
                continue

            target = SITE / unquote(url.path.lstrip("/")) if url.path else path
            target = target.resolve()
            if not target.is_file():
                errors.append(f"{path.name}:{line}: missing file for {reference}")
            elif not in_navigation and path.name in TOPIC_PAGES and target.name in TOPIC_PAGES and path != target:
                errors.append(f"{path.name}:{line}: topic pages must link to their own content or shared site pages")
            elif url.fragment and target in pages and unquote(url.fragment) not in pages[target].ids:
                errors.append(f"{path.name}:{line}: missing section for {reference}")

    if errors:
        raise SystemExit("\n".join(errors))
    print("Navigation, project cards and links, resource sharing, carousel controls and counts, "
          "163 originals and 73 member records passed.")


if __name__ == "__main__":
    check_site()
