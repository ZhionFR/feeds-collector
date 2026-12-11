#!/usr/bin/env python3
"""Lit les flux RSS/Atom du digest et écrit feeds.json (bibliothèque standard uniquement)."""
import html
import json
import os
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo

FEEDS = [
    ("France", "franceinfo", "https://www.francetvinfo.fr/titres.rss"),
    ("France", "Le Monde", "https://www.lemonde.fr/rss/une.xml"),
    ("France", "Le Figaro", "https://www.lefigaro.fr/rss/figaro_actualites.xml"),
    ("France", "Libération", "https://www.liberation.fr/arc/outboundfeeds/rss-all/collection/accueil-une/?outputType=xml"),
    ("France", "Le Parisien", "https://www.leparisien.fr/arc/outboundfeeds/rss/all/?outputType=xml"),
    ("Europe", "Euronews", "https://fr.euronews.com/rss"),
    ("Europe", "Politico Europe", "https://www.politico.eu/feed/"),
    ("Monde", "France 24", "https://www.france24.com/fr/rss"),
    ("Monde", "BBC World", "https://feeds.bbci.co.uk/news/world/rss.xml"),
    ("Monde", "Al Jazeera", "https://www.aljazeera.com/xml/rss/all.xml"),
]

WINDOW_HOURS = 30      # marge sur les 24 h demandées, le prompt filtre ensuite
UNDATED_KEEP = 5       # items sans date conservés : les N premiers du flux
MAX_ITEMS = 40         # par source
SUMMARY_MAX = 300      # caractères de chapô conservés
UA = "Mozilla/5.0 (compatible; digest-rss-reader/1.0)"


def strip(text):
    text = re.sub(r"<[^>]+>", " ", text or "")
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def parse_date(s):
    if not s:
        return None
    s = s.strip()
    try:
        d = parsedate_to_datetime(s)
    except (TypeError, ValueError):
        try:
            d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        except ValueError:
            return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.astimezone(timezone.utc)


def local(tag):
    return tag.rsplit("}", 1)[-1]


def child_text(el, *names):
    for c in el:
        if local(c.tag) in names and (c.text or "").strip():
            return c.text
    return ""


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/rss+xml, application/xml, text/xml, */*"})
    with urllib.request.urlopen(req, timeout=25) as r:
        return r.read()


def read_feed(scale, name, url, now):
    out = {"source": name, "scale_hint": scale, "status": "ok", "items": []}
    try:
        root = ET.fromstring(fetch(url))
    except Exception as e:  # réseau, HTTP, XML invalide
        out["status"] = f"erreur: {type(e).__name__}: {e}"[:200]
        return out
    entries = [e for e in root.iter() if local(e.tag) in ("item", "entry")][:MAX_ITEMS]
    cutoff = now - timedelta(hours=WINDOW_HOURS)
    for rank, e in enumerate(entries, start=1):
        d = parse_date(child_text(e, "pubDate", "published", "updated", "date"))
        if d is not None and d < cutoff:
            continue
        if d is None and rank > UNDATED_KEEP:
            continue
        out["items"].append({
            "rank": rank,
            "title": strip(child_text(e, "title")),
            "summary": strip(child_text(e, "description", "summary", "encoded", "content"))[:SUMMARY_MAX],
            "published_utc": d.isoformat() if d else None,
        })
    if not out["items"]:
        out["status"] = "vide ou sans élément récent"
    return out


def main():
    now = datetime.now(timezone.utc)
    feeds = FEEDS
    if os.environ.get("FEEDS_OVERRIDE"):  # tests : "scale|nom|url;scale|nom|url"
        feeds = [tuple(x.split("|", 2)) for x in os.environ["FEEDS_OVERRIDE"].split(";")]
    data = {
        "generated_utc": now.isoformat(timespec="seconds"),
        "generated_paris": now.astimezone(ZoneInfo("Europe/Paris")).isoformat(timespec="seconds"),
        "sources": [read_feed(s, n, u, now) for s, n, u in feeds],
    }
    path = sys.argv[1] if len(sys.argv) > 1 else "feeds.json"
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    ok = sum(1 for s in data["sources"] if s["status"] == "ok")
    print(f"{ok}/{len(data['sources'])} sources lues -> {path}")


if __name__ == "__main__":
    main()