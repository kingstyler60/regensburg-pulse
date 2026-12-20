#!/usr/bin/env python3
"""Sammelt täglich öffentliche Regensburger Fundstücke für Regensburg Pulse.

Quellen:
  * Arctic Shift – öffentliche Beiträge & Antworten aus r/Regensburg
  * AllEvents + Eventbrite – öffentlich ausgezeichnete Veranstaltungen (JSON-LD)
  * Google News RSS – lokale Ankündigungen und Berichte
  * last30days – tägliche Social-Recherche (Reddit + YouTube, ohne Bezahlschlüssel)

Der Collector schreibt ausschließlich web/data/pulse.json. Er verändert keine
externen Inhalte und speichert keine Zugangsdaten.
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Iterable
from urllib.error import HTTPError, URLError
from urllib.parse import quote_plus, urlparse
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) RegensburgPulse/1.0 (+https://github.com/kingstyler60)"
LAST30DAYS_COMMIT = "827d1080b3dfde26158dc8705176d3dfbef8061c"
LAST30DAYS_VERSION = "5.1.0"
LAST30DAYS_QUERIES = ["Regensburg Party", "Regensburg Techno", "Regensburg Konzert"]

EVENT_RE = re.compile(
    r"\b(?:"
    r"party|partys|events?|veranstaltung\w*|konzert\w*|clubnacht\w*|club\w*|rave\w*|techno|"
    r"festival\w*|fest(?:e|en|es)?|wochenmarkt\w*|flohmarkt\w*|kunstmarkt\w*|"
    r"handwerkermarkt\w*|weihnachtsmarkt\w*|adventsmarkt\w*|silvester\w*|"
    r"comedy|kabarett\w*|theater\w*|oper(?:n|nhaus|ette|etten)?|ballett\w*|ausstellung\w*|lesung\w*|"
    r"open.?mic|open.?jam|wake.?rave|watchparty|darts|stadtpuls|gassengeflüster|"
    r"heimspiel\w*|spieltag\w*|bürgerfest\w*|stadtfest\w*|"
    r"volksfest\w*|faschingsball\w*|fasching\w*|karneval\w*|messe\w*|afterwork|ü30|"
    r"studentenparty\w*|wochenend.?tipps?|live.?musik|bühne\w*|workshop\w*|"
    r"gassengeflüster|kollektiv\w*"
    r")\b",
    re.IGNORECASE,
)

SPAM_EVENT_RE = re.compile(
    r"escape game|scavenger hunt|world city trail|crack the codes|stadtabenteuer", re.IGNORECASE
)

LOCAL_HINT_RE = re.compile(
    r"regensburg|\brgb\b|altstadt|dom\b|haidplatz|arnulfsplatz|bismarckplatz|dachauplatz|"
    r"petersweg|jahn|donau|gassen|stadtpuls|stwno|schauer|triebwerk|tanzdirektion|"
    r"schall und rauch|paradies1|mälzerei|bunker|tiki|hauptbahnhof|\bhbf\b|\buni\b|\both\b|"
    r"campus|kneipe|club|kollektiv|whatsapp|instagram|thurn|taxis|adventsmarkt|"
    r"veranstaltung|event|rave|party|techno|konzert|bühne|festival",
    re.IGNORECASE,
)

TAG_RULES: list[tuple[str, re.Pattern[str]]] = [
    ("Techno", re.compile(r"techno|rave|schranz|hardstyle|house|edm", re.I)),
    ("Party", re.compile(r"party|club|disco|nachtleben|ü30|studenten", re.I)),
    ("Konzert", re.compile(r"konzert|live|band|musik|jazz|rock|pop|metal|chor|orchester", re.I)),
    ("Comedy", re.compile(r"comedy|kabarett|open.?mic|impro", re.I)),
    ("Kultur", re.compile(r"theater|ausstellung|lesung|museum|tanz|\boper(?:n|nhaus)?\b|ballett|kino", re.I)),
    ("Silvester", re.compile(r"silvester|neujahr|new.?year", re.I)),
    ("Weihnacht", re.compile(r"weihnacht|advent|christkindl", re.I)),
    ("Fest", re.compile(r"festival|stadtfest|bürgerfest|volksfest|dult|fasching|karneval", re.I)),
    ("Open Air", re.compile(r"open.?air|im freien|donau", re.I)),
    ("Studenten", re.compile(r"uni|oth|student|campus", re.I)),
    ("Queer", re.compile(r"queer|pride|lgbt|lesbisch|schwul", re.I)),
    ("Sport", re.compile(r"sport|fußball|fussball|jahn|darts|spiel|turnier|wrestling", re.I)),
]

REDDIT_SUB = "Regensburg"
NEWS_QUERIES = [
    "Regensburg (Party OR Konzert OR Festival OR Event) when:14d",
    "Regensburg (Veranstaltung OR Bühne OR Kabarett OR Comedy OR Ausstellung) when:14d",
    "Regensburg (Wochenende OR Tipps OR Szene OR Nachtleben) when:14d",
    "Regensburg (Techno OR Rave OR Club OR Live-Musik) when:30d",
]

CHANNELS = [
    {
        "name": "Stadtpuls",
        "url": "https://www.stadtpuls.app/",
        "description": "Regensburger Event-App – wird in der Community empfohlen.",
    },
    {
        "name": "Regensburg ❤️ · WhatsApp-Kanal",
        "url": "https://whatsapp.com/channel/0029VbAZLzD9Bb686BkvDo1m",
        "description": "Veranstaltungstipps und Nachrichten, betrieben von Regensburg-Podcast.",
    },
    {
        "name": "Schauer Kollektiv · Instagram",
        "url": "https://www.instagram.com/schauer____/",
        "description": "Lokales Kollektiv mit Techno- und Clubnächten.",
    },
    {
        "name": "Stadtpuls · Instagram",
        "url": "https://www.instagram.com/stadtpuls.regensburg/",
        "description": "Event-Hinweise der Stadtpuls-Redaktion.",
    },
]


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def parse_datetime(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    raw = value.strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def clean_text(value: Any, limit: int | None = None) -> str:
    if value is None:
        return ""
    text = str(value)
    for _ in range(2):
        text = html.unescape(text)
    text = re.sub(r"<script\b[^>]*>[\s\S]*?</script>", " ", text, flags=re.I)
    text = re.sub(r"<style\b[^>]*>[\s\S]*?</style>", " ", text, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\[([^\]]+)\]\((?:https?://)[^)]+\)", r"\1", text)
    text = text.replace("\u200b", " ").replace("\xa0", " ")
    text = re.sub(r"\s+", " ", text).strip()
    if limit and len(text) > limit:
        cut = text[:limit]
        if " " in cut:
            cut = cut.rsplit(" ", 1)[0]
        text = cut.rstrip(" ,;:") + " …"
    return text


def norm(value: str) -> str:
    return re.sub(r"[^a-z0-9äöüß]+", " ", clean_text(value).lower()).strip()


def digest(value: str) -> str:
    return hashlib.sha1(value.encode("utf-8")).hexdigest()[:18]


def canonical_url(url: str) -> str:
    if not url:
        return ""
    try:
        u = urlparse(url.strip())
        host = u.netloc.lower().removeprefix("www.").removeprefix("old.").removeprefix("m.")
        if host == "reddit.com":
            host = "reddit.com"
        path = u.path.rstrip("/")
        return f"https://{host}{path}"
    except Exception:
        return url.strip()


def tags_for(text: str, max_tags: int = 3) -> list[str]:
    return [label for label, pattern in TAG_RULES if pattern.search(text)][:max_tags]


def classify(text: str, default: str = "community") -> str:
    lower = clean_text(text).lower()
    if re.search(r"konzert|jazz|bigband|orchester|philharmonie|chor\b|sänger|musical|live.?musik|kammermusik|klavier|streichquartett|metal|rock|punk|indie|\bpop\b|\bdj\b", lower):
        return "concert"
    if re.search(r"techno|rave|party|club|disco|nachtleben|schranz|hardstyle|silvester|new.?year|x.?mas|weihnachtsfeier", lower):
        return "party"
    if re.search(r"theater|kabarett|comedy|lesung|ausstellung|museum|tanz|\boper(?:n|nhaus)?\b|ballett|kino|/film|festival|fest|dult|markt|weihnacht|silvester|show", lower):
        return "culture"
    return default


def fetch_text(url: str, *, timeout: int = 25, retries: int = 2) -> str:
    last_error: Exception | None = None
    for attempt in range(retries):
        try:
            req = Request(
                url,
                headers={
                    "User-Agent": UA,
                    "Accept": "application/json, application/rss+xml, application/xml, text/html;q=0.9, */*;q=0.5",
                    "Accept-Language": "de-DE,de;q=0.9,en;q=0.6",
                },
            )
            with urlopen(req, timeout=timeout) as response:
                raw = response.read()
                charset = response.headers.get_content_charset() or "utf-8"
                return raw.decode(charset, errors="replace")
        except Exception as exc:  # noqa: BLE001 - collector reports partial failures
            last_error = exc
            if attempt + 1 < retries:
                time.sleep(1.2 * (attempt + 1))
    raise RuntimeError(f"{type(last_error).__name__}: {last_error}")


def fetch_json(url: str, **kwargs: Any) -> Any:
    return json.loads(fetch_text(url, **kwargs))


def engagement_points(engagement: dict[str, Any] | None) -> int:
    if not isinstance(engagement, dict):
        return 0
    for key in ("score", "points", "likes", "views"):
        value = engagement.get(key)
        if isinstance(value, (int, float)):
            return int(value)
    return 0


# ---------------------------------------------------------------------------
# Reddit über den öffentlichen Arctic-Shift-Archivdienst
# ---------------------------------------------------------------------------


def _flatten_comments(rows: Any) -> Iterable[dict[str, Any]]:
    if isinstance(rows, dict):
        rows = rows.get("children", [])
    if not isinstance(rows, list):
        return
    for row in rows:
        if not isinstance(row, dict):
            continue
        if row.get("kind") == "t1" and isinstance(row.get("data"), dict):
            comment = row["data"]
            yield comment
            replies = comment.get("replies")
            if isinstance(replies, dict):
                yield from _flatten_comments(replies.get("data", {}).get("children", []))
            elif isinstance(replies, list):
                yield from _flatten_comments(replies)
        elif isinstance(row.get("data"), dict) and isinstance(row["data"].get("children"), list):
            yield from _flatten_comments(row["data"]["children"])


def collect_reddit(now: datetime) -> dict[str, Any]:
    since = int((now - timedelta(days=30)).timestamp())
    api = "https://arctic-shift.photon-reddit.com/api"
    try:
        payload = fetch_json(f"{api}/posts/search?subreddit={REDDIT_SUB}&limit=100&sort=desc&after={since}")
    except Exception as exc:  # noqa: BLE001
        return {"source": "reddit", "ok": False, "detail": f"Arctic Shift nicht erreichbar: {exc}", "items": []}

    posts = [p for p in payload.get("data", []) if isinstance(p, dict)]
    items: list[dict[str, Any]] = []
    relevant_threads: list[dict[str, Any]] = []
    for post in posts:
        title = clean_text(post.get("title"))
        body = clean_text(post.get("selftext"))
        if not title or body in {"[removed]", "[deleted]"}:
            continue
        combined = f"{title} {body}"
        if not EVENT_RE.search(combined):
            continue
        permalink = post.get("permalink") or ""
        url = "https://www.reddit.com" + permalink if str(permalink).startswith("/") else str(permalink)
        if not url.startswith("http"):
            url = f"https://www.reddit.com/r/{REDDIT_SUB}/comments/{post.get('id')}/"
        category = classify(combined, default="community")
        excerpt = body if len(body) >= 35 else f"Diskussion in r/{REDDIT_SUB}"
        created = datetime.fromtimestamp(float(post.get("created_utc") or 0), tz=timezone.utc)
        items.append(
            {
                "id": "post-" + digest(canonical_url(url) or title),
                "kind": "post",
                "category": category,
                "title": title,
                "excerpt": clean_text(excerpt, 460),
                "url": url,
                "source": "reddit",
                "sourceLabel": f"r/{REDDIT_SUB}",
                "publishedAt": iso(created),
                "engagement": {
                    "points": int(post.get("score") or 0),
                    "comments": int(post.get("num_comments") or 0),
                },
                "tags": tags_for(combined),
            }
        )
        if int(post.get("num_comments") or 0) > 0:
            relevant_threads.append(post)

    comment_count = 0
    comment_failures = 0
    for post in relevant_threads[:24]:
        post_id = str(post.get("id") or "")
        if not post_id:
            continue
        try:
            tree = fetch_json(f"{api}/comments/tree?link_id=t3_{post_id}&limit=200", timeout=25, retries=3)
        except Exception:  # noqa: BLE001 - a missing thread must not break the feed
            comment_failures += 1
            time.sleep(0.6)
            continue
        time.sleep(0.45)
        rows = _flatten_comments(tree.get("data", []))
        kept: list[dict[str, Any]] = []
        for comment in rows:
            body = clean_text(comment.get("body"))
            author = str(comment.get("author") or "")
            if (
                len(body) < 30
                or author in {"[deleted]", "AutoModerator", "Removed"}
                or body in {"[removed]", "[deleted]"}
                or (body.startswith("http") and len(body) < 200)
                or not LOCAL_HINT_RE.search(body)
            ):
                continue
            if int(comment.get("score") or 0) < 0 or not EVENT_RE.search(body):
                continue
            kept.append(comment)
        kept.sort(key=lambda c: int(c.get("score") or 0), reverse=True)
        post_title = clean_text(post.get("title"))
        for comment in kept[:8]:
            body = clean_text(comment.get("body"))
            permalink = comment.get("permalink") or ""
            url = "https://www.reddit.com" + permalink if str(permalink).startswith("/") else ""
            if not url:
                url = f"https://www.reddit.com/r/{REDDIT_SUB}/comments/{post_id}/"
            created = datetime.fromtimestamp(float(comment.get("created_utc") or 0), tz=timezone.utc)
            items.append(
                {
                    "id": "comment-" + digest(url or body[:120]),
                    "kind": "comment",
                    "category": "community",
                    "title": f"Tipp zu „{clean_text(post_title, 72)}“",
                    "excerpt": clean_text(body, 520),
                    "url": url,
                    "source": "reddit",
                    "sourceLabel": f"r/{REDDIT_SUB} · Community-Antwort",
                    "publishedAt": iso(created),
                    "engagement": {"points": int(comment.get("score") or 0), "comments": 0},
                    "tags": tags_for(body),
                    "author": author,
                    "context": post_title,
                }
            )
            comment_count += 1

    items.sort(key=lambda x: x["publishedAt"], reverse=True)
    return {
        "source": "reddit",
        "ok": True,
        "detail": (
            f"{len(posts)} Beiträge im 30-Tage-Fenster · {len(items) - comment_count} Themen + {comment_count} Community-Tipps"
            + (f" · {comment_failures} Antwortzweige gerade nicht abrufbar" if comment_failures else "")
        ),
        "items": items,
    }


# ---------------------------------------------------------------------------
# Eventportale (öffentliche schema.org-Daten)
# ---------------------------------------------------------------------------


def _walk_json(value: Any) -> Iterable[dict[str, Any]]:
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _walk_json(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk_json(child)


def _jsonld_events(markup: str) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for match in re.finditer(
        r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>([\s\S]*?)</script>', markup, flags=re.I
    ):
        try:
            parsed = json.loads(match.group(1).strip())
        except Exception:  # noqa: BLE001
            continue
        for node in _walk_json(parsed):
            kind = node.get("@type")
            kinds = kind if isinstance(kind, list) else [kind]
            if any(str(k).lower() == "event" for k in kinds):
                events.append(node)
    return events


def _venue_of(event: dict[str, Any]) -> str:
    location = event.get("location")
    if isinstance(location, list):
        location = location[0] if location else None
    if isinstance(location, dict):
        name = clean_text(location.get("name"))
        address = location.get("address")
        if isinstance(address, dict):
            address = ", ".join(
                str(address.get(k))
                for k in ("streetAddress", "postalCode", "addressLocality")
                if address.get(k)
            )
        address_text = clean_text(address)
        if name and address_text and norm(name) not in norm(address_text):
            return f"{name}, {address_text}"
        return name or address_text
    if isinstance(location, str):
        return clean_text(location)
    return ""


def _portal_events(name: str, url: str, now: datetime, venue: str) -> tuple[list[dict[str, Any]], str | None]:
    try:
        markup = fetch_text(url, timeout=30)
    except Exception as exc:  # noqa: BLE001
        return [], str(exc)
    raw_events = _jsonld_events(markup)
    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    earliest = now - timedelta(hours=6)
    latest = now + timedelta(days=45)
    for event in raw_events:
        title = clean_text(event.get("name"))
        start_raw = event.get("startDate") or ""
        start = parse_datetime(start_raw)
        if not title or start is None:
            continue
        end = parse_datetime(event.get("endDate")) or start
        # Reine Datumsangaben gelten bis Tagesende.
        if len(str(start_raw).strip()) == 10:
            end = max(end, start + timedelta(hours=23, minutes=59))
        if end < earliest or start > latest or end - start > timedelta(days=60):
            continue
        description = clean_text(event.get("description"))
        venue_text = _venue_of(event) or venue
        event_url = str(event.get("url") or url)
        if SPAM_EVENT_RE.search(f"{title} {description}"):
            continue
        base_title = re.sub(r"\s*(?:[|–—-]\s*|\s+in\s+)regensburg\s*$", "", title, flags=re.I).strip()
        key = norm(base_title) + "|" + str(start)[:10]
        if key in seen:
            continue
        seen.add(key)
        combined = f"{title} {description} {venue_text}"
        items.append(
            {
                "id": "event-" + digest(key),
                "kind": "event",
                "category": classify(title, default="culture"),
                "title": base_title or title,
                "excerpt": clean_text(description, 420)
                or f"Termin im Eventportal {name}. Weitere Angaben beim Veranstalter.",
                "url": event_url,
                "source": "events",
                "sourceLabel": name,
                "publishedAt": None,
                "eventStart": iso(start) if start is not None else None,
                "eventEnd": iso(end) if end is not None else None,
                "dateOnly": len(str(start_raw).strip()) == 10,
                "venue": venue_text,
                "engagement": {},
                "tags": tags_for(combined),
            }
        )
    return items, None


def collect_events(now: datetime) -> dict[str, Any]:
    subresults = [
        _portal_events("AllEvents", "https://allevents.in/regensburg", now, "Regensburg"),
        _portal_events(
            "Eventbrite",
            "https://www.eventbrite.de/d/germany--regensburg/all-events/",
            now,
            "Regensburg",
        ),
    ]
    merged: dict[str, dict[str, Any]] = {}
    counts: dict[str, int] = {}
    failures: list[str] = []
    for (items, error), name in zip(subresults, ("AllEvents", "Eventbrite")):
        counts[name] = len(items)
        if error:
            failures.append(f"{name} derzeit nicht erreichbar")
        for item in items:
            key = item["id"].removeprefix("event-")
            current = merged.get(key)
            if current is None:
                merged[key] = item
                continue
            labels = [part.strip() for part in current.get("sourceLabel", "").split("·")]
            if name not in labels:
                labels.append(name)
            current["sourceLabel"] = " · ".join(dict.fromkeys(labels))
            if len(item.get("excerpt", "")) > len(current.get("excerpt", "")):
                current["excerpt"] = item["excerpt"]
            if item.get("venue") and not current.get("venue"):
                current["venue"] = item["venue"]
    events = sorted(merged.values(), key=lambda item: item.get("eventStart") or "")
    ok = bool(merged) or len(failures) < 2
    detail = " · ".join(f"{name}: {counts[name]} Termine" for name in ("AllEvents", "Eventbrite"))
    if failures:
        detail += " · " + "; ".join(failures)
    return {"source": "events", "ok": ok, "detail": detail, "events": events}


# ---------------------------------------------------------------------------
# Google News RSS
# ---------------------------------------------------------------------------


def collect_news(now: datetime) -> dict[str, Any]:
    items_by_url: dict[str, dict[str, Any]] = {}
    failed = 0
    for query in NEWS_QUERIES:
        url = (
            "https://news.google.com/rss/search?q="
            + quote_plus(query)
            + "&hl=de&gl=DE&ceid=DE:de"
        )
        try:
            xml = fetch_text(url, timeout=25)
            root = ET.fromstring(xml)
        except Exception:  # noqa: BLE001
            failed += 1
            continue
        for entry in root.findall(".//item"):
            title = clean_text(entry.findtext("title"))
            link = (entry.findtext("link") or "").strip()
            publisher = clean_text(entry.findtext("source"))
            if title.endswith(" - " + publisher) and publisher:
                title = title[: -(len(publisher) + 3)].rstrip()
            description = clean_text(entry.findtext("description"))
            if publisher and description.endswith(publisher):
                description = description[: -len(publisher)].rstrip(" -–|:")
            if description.lower().startswith(title.lower()):
                description = description[len(title) :].lstrip(" -–|:")
            pub_raw = entry.findtext("pubDate") or ""
            try:
                published = parsedate_to_datetime(pub_raw)
                if published.tzinfo is None:
                    published = published.replace(tzinfo=timezone.utc)
                published = published.astimezone(timezone.utc)
            except Exception:  # noqa: BLE001
                continue
            if published < now - timedelta(days=30) or not title or not link:
                continue
            combined = f"{title} {description}"
            if "regensburg" not in combined.lower() and "oberpfalz" not in combined.lower():
                continue
            if not EVENT_RE.search(combined):
                continue
            canon = canonical_url(link)
            if canon in items_by_url:
                continue
            items_by_url[canon] = {
                "id": "news-" + digest(canon),
                "kind": "news",
                "category": classify(combined, default="news"),
                "title": clean_text(title, 180),
                "excerpt": clean_text(description or f"Meldung von {publisher}.", 360),
                "url": link,
                "source": "news",
                "sourceLabel": publisher or "Google News",
                "publishedAt": iso(published),
                "engagement": {},
                "tags": tags_for(combined),
            }
    items = sorted(items_by_url.values(), key=lambda x: x["publishedAt"], reverse=True)
    ok = failed < len(NEWS_QUERIES)
    detail = f"{len(NEWS_QUERIES) - failed}/{len(NEWS_QUERIES)} Suchanfragen · {len(items)} aktuelle Meldungen"
    return {"source": "news", "ok": ok, "detail": detail if ok else "Google News nicht erreichbar", "items": items}


# ---------------------------------------------------------------------------
# last30days – die tägliche Social-Recherche
# ---------------------------------------------------------------------------


def find_last30days_root() -> Path | None:
    candidates = []
    if os.environ.get("LAST30DAYS_ROOT"):
        candidates.append(Path(os.environ["LAST30DAYS_ROOT"]))
    candidates.extend(
        [
            ROOT / ".runtime" / "last30days",
            ROOT.parent / "fahrerradar-regensburg-main" / ".research" / "last30days-skill",
        ]
    )
    for candidate in candidates:
        if (candidate / "skills" / "last30days" / "scripts" / "last30days.py").exists():
            return candidate.resolve()
    return None


def collect_last30days(now: datetime, runtime_dir: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    root = find_last30days_root()
    base = {"source": "last30days", "ok": False, "detail": "", "items": [], "runs": []}
    if root is None:
        base["detail"] = "Skill-Engine nicht gefunden – die übrigen Quellen laufen weiter"
        return base, []
    engine = root / "skills" / "last30days" / "scripts" / "last30days.py"
    out_dir = runtime_dir / "last30days-out"
    cache_dir = runtime_dir / "last30days-cache"
    config_dir = runtime_dir / "last30days-config"
    for directory in (out_dir, cache_dir, config_dir):
        directory.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env.update(
        {
            "LAST30DAYS_CONFIG_DIR": str(config_dir),
            "LAST30DAYS_NO_STAR_PROMPT": "1",
            "FROM_BROWSER": "off",
            "LAST30DAYS_LIBRARY_CONTEXT": "off",
            "LAST30DAYS_AUTO_CAPTURE": "off",
            "PYTHONIOENCODING": "utf-8",
        }
    )
    results: dict[str, dict[str, Any]] = {}
    runs: list[dict[str, Any]] = []
    for index, query in enumerate(LAST30DAYS_QUERIES):
        output = out_dir / f"brief-{index}.json"
        command = [
            sys.executable,
            str(engine),
            query,
            "--search",
            "reddit,youtube",
            "--dedicated-subreddits",
            REDDIT_SUB,
            "--quick",
            "--no-browser-cookies",
            "--emit=json",
            "--research-only",
            "--save-dir",
            str(cache_dir),
            "--output",
            str(output),
        ]
        run_info: dict[str, Any] = {"query": query, "ok": False, "resultCount": 0, "relevantCount": 0}
        try:
            completed = subprocess.run(
                command,
                cwd=str(root),
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=180,
                check=False,
            )
            if completed.returncode != 0 or not output.exists():
                run_info["error"] = clean_text(completed.stderr[-240:]) or f"Exit {completed.returncode}"
                runs.append(run_info)
                continue
            data = json.loads(output.read_text(encoding="utf-8"))
            raw_results = data.get("results") if isinstance(data.get("results"), list) else []
            relevant = 0
            for result in raw_results:
                if not isinstance(result, dict):
                    continue
                published = parse_datetime(str(result.get("published_at") or "")[:10] + "T12:00:00+00:00")
                if published is None or published < now - timedelta(days=30):
                    continue
                title = clean_text(result.get("title"))
                summary = clean_text(result.get("summary"))
                combined = f"{title} {summary}"
                if not title or "regensburg" not in combined.lower() or not EVENT_RE.search(combined):
                    continue
                url = str(result.get("url") or "")
                if not url.startswith("http"):
                    continue
                relevant += 1
                canon = canonical_url(url)
                via = str(result.get("source") or "")
                if canon not in results:
                    engagement = result.get("engagement") if isinstance(result.get("engagement"), dict) else {}
                    category = classify(combined, default="community")
                    results[canon] = {
                        "id": ("video-" if via == "youtube" else "post-") + digest(canon),
                        "kind": "video" if via == "youtube" else "post",
                        "category": category,
                        "title": clean_text(title, 180),
                        "excerpt": clean_text(summary or "Von last30days gefunden.", 460),
                        "url": url,
                        "source": "last30days",
                        "sourceLabel": f"last30days · {'YouTube' if via == 'youtube' else 'Reddit'}",
                        "publishedAt": iso(published),
                        "engagement": {
                            "points": int(engagement.get("score") or engagement.get("likes") or 0),
                            "comments": int(engagement.get("num_comments") or engagement.get("comments") or 0),
                            "views": int(engagement.get("views") or 0),
                        },
                        "tags": tags_for(combined),
                        "query": query,
                    }
            run_info.update(ok=True, resultCount=len(raw_results), relevantCount=relevant)
            runs.append(run_info)
        except subprocess.TimeoutExpired:
            run_info["error"] = "Zeitüberschreitung"
            runs.append(run_info)
        except Exception as exc:  # noqa: BLE001
            run_info["error"] = clean_text(str(exc), 160)
            runs.append(run_info)
    ok_runs = sum(1 for run in runs if run["ok"])
    items = sorted(results.values(), key=lambda x: x.get("publishedAt") or "", reverse=True)
    base.update(
        ok=ok_runs > 0,
        items=items,
        runs=runs,
        detail=(
            f"{ok_runs}/{len(LAST30DAYS_QUERIES)} Suchläufe erfolgreich · {len(items)} frische, passende Treffer"
            if ok_runs
            else "last30days lieferte gerade keine verwertbaren Treffer – übrige Quellen bleiben aktiv"
        ),
    )
    return base, runs


# ---------------------------------------------------------------------------
# Zusammenführen, Vorjahres-/Vorwerte erhalten und schreiben
# ---------------------------------------------------------------------------


def merge_feed_items(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Dedupliziert nach Ziel-URL; last30days-Überschneidungen werden markiert."""
    by_url: dict[str, dict[str, Any]] = {}
    for item in items:
        key = canonical_url(item.get("url", "")) or item.get("id", "")
        current = by_url.get(key)
        if current is None:
            by_url[key] = dict(item)
            continue
        # Reddit-Post aus dem direkten Collector hat den vollständigen Kontext.
        current_labels = {part.strip() for part in str(current.get("sourceLabel", "")).split("·")}
        for label in {part.strip() for part in str(item.get("sourceLabel", "")).split("·")}:
            if label and label not in current_labels:
                current_labels.add(label)
        current["sourceLabel"] = " · ".join(sorted(current_labels))
        current["alsoIn"] = sorted(set(current.get("alsoIn", [])) | ({item.get("sourceLabel", "")} - {""}))
        if len(str(item.get("excerpt", ""))) > len(str(current.get("excerpt", ""))):
            current["excerpt"] = item["excerpt"]
        if item.get("source") == "reddit" and current.get("source") != "reddit":
            current["source"] = "reddit"
            current["kind"] = "post"
    return list(by_url.values())


def load_previous(path: Path) -> tuple[dict[str, Any], dict[str, str]]:
    if not path.exists():
        return {}, {}
    try:
        old = json.loads(path.read_text(encoding="utf-8"))
        seen: dict[str, str] = {}
        for item in list(old.get("items", [])) + list(old.get("events", [])):
            if isinstance(item, dict) and item.get("id") and item.get("firstSeenAt"):
                seen[item["id"]] = item["firstSeenAt"]
        return old, seen
    except Exception:  # noqa: BLE001
        return {}, {}


def enrich_first_seen(items: list[dict[str, Any]], seen: dict[str, str], stamp: str, now: datetime) -> None:
    for item in items:
        item["firstSeenAt"] = seen.get(item["id"], stamp)
        first_seen = parse_datetime(item["firstSeenAt"])
        # „Neu“ bedeutet: in den letzten 30 Stunden erstmals im Radar aufgetaucht.
        # So bleibt die Markierung auch bei einem zusätzlichen Lauf am selben Tag stabil.
        item["isNew"] = bool(first_seen and now - first_seen <= timedelta(hours=30))


def write_data(web_dir: Path, payload: dict[str, Any]) -> None:
    target = web_dir / "data" / "pulse.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_suffix(".json.tmp")
    temp.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    json.loads(temp.read_text(encoding="utf-8"))
    temp.replace(target)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--web-dir", default=str(ROOT / "web"), help="Pfad zum web-Ordner")
    parser.add_argument("--runtime", default=str(ROOT / ".runtime"), help="Zwischenablage für last30days")
    args = parser.parse_args()
    web_dir = Path(args.web_dir).resolve()
    runtime_dir = Path(args.runtime).resolve()
    runtime_dir.mkdir(parents=True, exist_ok=True)
    now = utcnow()
    stamp = iso(now)
    print(f"[Pulse] Sammle öffentliche Fundstücke für Regensburg · {stamp}", flush=True)

    previous, seen = load_previous(web_dir / "data" / "pulse.json")
    previous_items = [item for item in previous.get("items", []) if isinstance(item, dict) and item.get("id")]
    previous_events = [item for item in previous.get("events", []) if isinstance(item, dict) and item.get("id")]

    reddit = collect_reddit(now)
    print(f"[Pulse] Reddit: {reddit['detail']}", flush=True)
    events_result = collect_events(now)
    print(f"[Pulse] Events: {events_result['detail']}", flush=True)
    news = collect_news(now)
    print(f"[Pulse] News: {news['detail']}", flush=True)
    last30days, runs = collect_last30days(now, runtime_dir)
    print(f"[Pulse] last30days: {last30days['detail']}", flush=True)

    statuses: list[dict[str, Any]] = []
    raw_items: list[dict[str, Any]] = []
    for result in (reddit, news, last30days):
        statuses.append(
            {
                "id": result["source"],
                "ok": bool(result["ok"]),
                "detail": result["detail"],
                "count": len(result.get("items", [])),
            }
        )
        if result["ok"]:
            collected = result.get("items", [])
            if result["source"] == "reddit":
                # Ein vorübergehend gedrosselter Kommentarabruf darf bereits
                # gefundene Community-Tipps nicht aus dem täglichen Stand werfen.
                new_keys = {item.get("id") for item in collected}
                preserved = [
                    item
                    for item in previous_items
                    if item.get("source") == "reddit"
                    and item.get("id") not in new_keys
                    and (parse_datetime(item.get("publishedAt")) or now) >= now - timedelta(days=30)
                ]
                collected = collected + preserved
            raw_items.extend(collected)
        else:
            raw_items.extend(item for item in previous_items if item.get("source") == result["source"])
    if events_result["ok"]:
        events = events_result["events"]
    else:
        events = previous_events
    statuses.insert(
        1,
        {
            "id": "events",
            "ok": bool(events_result["ok"]),
            "detail": events_result["detail"],
            "count": len(events_result.get("events", [])),
        },
    )
    if events_result["ok"] and not events_result.get("events"):
        statuses[1]["detail"] += " · zur Zeit keine passenden Termine gefunden"

    items = merge_feed_items(raw_items)
    items = [item for item in items if (parse_datetime(item.get("publishedAt")) or now) >= now - timedelta(days=45)]
    items.sort(key=lambda item: item.get("publishedAt") or "", reverse=True)
    events.sort(key=lambda item: item.get("eventStart") or "")
    items = items[:110]
    events = events[:70]

    enrich_first_seen(items, seen, stamp, now)
    enrich_first_seen(events, seen, stamp, now)
    ok_sources = sum(1 for status in statuses if status["ok"])
    new_count = sum(1 for item in items + events if item.get("isNew"))
    payload = {
        "schemaVersion": 1,
        "city": "Regensburg",
        "generatedAt": stamp,
        "windowDays": 30,
        "stats": {
            "items": len(items),
            "events": len(events),
            "new": new_count,
            "sourcesOk": ok_sources,
            "sourcesTotal": len(statuses),
        },
        "sources": statuses,
        "last30days": {
            "engine": f"last30days {LAST30DAYS_VERSION}",
            "commit": LAST30DAYS_COMMIT,
            "queries": LAST30DAYS_QUERIES,
            "runs": runs,
        },
        "items": items,
        "events": events,
        "channels": CHANNELS,
    }
    write_data(web_dir, payload)
    print(
        f"[Pulse] Gespeichert: {len(items)} Fundstücke + {len(events)} Termine · "
        f"{new_count} neu seit dem letzten Lauf · {ok_sources}/{len(statuses)} Quellen OK",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
