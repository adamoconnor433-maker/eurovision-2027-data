#!/usr/bin/env python3
"""Keeps news.json, the short articles of the Eurovision 2027 fan app.

    python3 news.py todo [--backlog]       facts in data.json that have no article yet, and the newest articles
    python3 news.py add FILE [--backlog]   checks one article and saves it; writes nothing if anything looks wrong
    python3 news.py remove ID              takes one article away

An article in FILE has every key in KEYS plus two that are checked and never saved:
"facts": [{"claim": ..., "source": URL}] and "official": the address of the broadcaster's or organiser's own page, or "".
An article with an id that exists replaces the old one.
"""
import datetime as dt
import json
import os
import re
import sys
import unicodedata
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "news.json")
KEYS = "id date title summary topic sure result contest countries artists body heads sources".split()
TOPICS = ("Artist", "Song", "National final", "Taking part", "Burgas 2027", "Junior Eurovision", "Eurovision Asia", "Eurovision")
SEASON, KEEP = dt.date(2026, 9, 1), 200
PRIVATE = re.compile(r"\b(the user|user's|the owner|hub owner|macbook|laptop)\b|claude\.ai|[\w.+-]+@[\w-]+\.\w+", re.I)
WEAK = re.compile(r"(^|\.)(wikipedia|wikidata|fandom|facebook|instagram|tiktok|x|twitter|reddit|threads|bsky|youtube)\.(org|com|net|app)$")
MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()


def stop(why):
    print("STOPPED, nothing written:", why)
    sys.exit(1)


def slug(s):
    s = unicodedata.normalize("NFKD", re.sub("['\u2018\u2019\u02bc`]", "", s)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


def base(country):
    return re.sub(r"\s*\(.*\)\s*$", "", country or "").strip()


def load(name, empty=None):
    path = os.path.join(HERE, name)
    if empty is not None and not os.path.exists(path):
        return empty
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def today():
    return dt.datetime.now(dt.timezone.utc).date()


def day(text):
    """A date at the start of a text: 2026-12-01, "1 Dec 2026" or "1 Dec". Anything vaguer gives None."""
    try:
        m = re.match(r"(\d{4}-\d\d-\d\d)", text or "")
        if m:
            return dt.date.fromisoformat(m[1])
        m = re.match(r"(\d{1,2}) ([A-Z][a-z]{2})\b(?: (\d{4}))?", text or "")
        if m and m[2].lower() in MONTHS:
            month = MONTHS.index(m[2].lower()) + 1
            return dt.date(int(m[3] or (2026 if month > 6 else 2027)), month, int(m[1]))
    except ValueError:
        pass
    return None


def links(text):
    """Source addresses in the data, without the site whose rules ask automated readers to stay away."""
    found = re.findall(r"https?://[^\s;,)]+", text or "")
    return [u for u in dict.fromkeys(found) if not re.search(r"//(www\.|junior\.)?eurovision\.com|/calendar/?$", u)][:4]


def facts():
    """(day, country, what the data says, links) for everything in data.json with a certain day."""
    d, out = load("data.json"), []
    for e in d["entries"]:
        m = re.search(r"\bon (\d{1,2} [A-Z][a-z]{2}(?: \d{4})?)|\bannounced(?: on)? (\d{1,2} [A-Z][a-z]{2})", e.get("how") or "")
        when = day(m[1] or m[2]) if m else None
        if not when:
            m = re.search(r"/(\d{4})/(\d\d)/(\d\d)/", e.get("source") or "")
            when = dt.date(int(m[1]), int(m[2]), int(m[3])) if m else None
        if when and e.get("tag") == "CONFIRMED":
            out.append((when, base(e["country"]), "Act chosen: " + " / ".join(filter(None, (e.get("artist"), e.get("title")))) + ". " + (e.get("how") or ""), links(e.get("source"))))
    for x in d["countryx"]:
        if x.get("participation") == "Withdrawn":
            status = next((c.get("status") or "" for c in d["countries"] if c["id"] == x["id"]), "")
            m = re.search(r"\b(?:on|On) (\d{1,2} [A-Z][a-z]{2})\b", status) or re.search(r"\b(?:said|decided|confirmed) on (\d{1,2} [A-Z][a-z]{2})\b", x.get("part_note") or "")
            if m and day(m[1]):
                out.append((day(m[1]), base(x["country"]), "Not taking part. " + status + " " + (x.get("part_note") or ""), links(x.get("part_source"))))
    groups = {}
    for s in d["songs"]:
        when = day(s.get("announced"))
        if when and s.get("tag") != "RUMOUR":
            groups.setdefault((when, base(s["country"]), re.sub(r"\s*\(.*", "", s.get("stage") or "")), []).append(s)
    for (when, country, stage), rows in groups.items():
        names = ", ".join(r["artist"] for r in rows)
        out.append((when, country, f"{len(rows)} act(s) named for {stage}: {names}", links(" ".join(r.get("source") or "" for r in rows))))
    for c in d["calendar"]:
        when, text = day(c.get("end_date") or c["date"]), c["event"]
        if when and c.get("exact") == "Yes" and c.get("tag") != "RUMOUR" and re.search(r"announc|reveal|releas|named|finalists|\bopens?\b|draw|final|night|heat", text, re.I):
            out.append((when, base(c["country"]), text, links(c.get("source"))))
    return out


def near(article, country, when):
    return country in article["countries"] and abs((dt.date.fromisoformat(article["date"]) - when).days) <= 1


def todo(backlog):
    news = load("news.json", [])
    since = SEASON if backlog else today() - dt.timedelta(days=5)
    rows = [f for f in facts() if since <= f[0] <= today() and not any(near(a, f[1], f[0]) for a in news)]
    print("FACTS WITHOUT AN ARTICLE:" if rows else "NO FACT IN data.json IS WAITING FOR AN ARTICLE")
    for when, country, what, where in sorted(rows, key=lambda r: r[0], reverse=True):
        print(json.dumps({"date": str(when), "country": country, "fact": what[:600], "links": where}, ensure_ascii=False))
    print("NEWEST ARTICLES, do not write these again:")
    for a in news[:30]:
        print(f"{a['date']} {a['id']}: {a['title']}" + ("" if a.get("heads") else "  (SHORT: still in the old form)"))


def text(where, value, low, high):
    if not isinstance(value, str) or not low <= len(value.strip()) <= high or value != value.strip():
        stop(f"{where} must be text of {low} to {high} characters without spaces around it")
    if re.search(r"<[a-z/!]|https?://|NOT FOUND|\n|\*\*", value) or PRIVATE.search(value):
        stop(f"{where} has a link, a tag, a line break, markup, NOT FOUND or something private in it")
    for q in re.findall(r"[\u201c\"]([^\u201c\u201d\"]+)[\u201d\"]", value):
        if len(q.split()) > 10:
            stop(f"{where} quotes more than ten words: say it in your own words")


def items(where, value, low, high, keys=None):
    if not isinstance(value, list) or not low <= len(value) <= high:
        stop(f"{where} must have {low} to {high} items")
    for v in value:
        if keys and (not isinstance(v, dict) or set(v) != set(keys.split())):
            stop(f"every item in {where} needs exactly: {keys}")


def host(url):
    u = urllib.parse.urlsplit(url if isinstance(url, str) else "")
    if u.scheme != "https" or not u.hostname or "@" in u.netloc or PRIVATE.search(url):
        stop(f"not a public https address: {url}")
    h = re.sub(r"^www\.", "", u.hostname.lower())
    if h.endswith("eurovision.com"):
        stop("eurovision.com asks automated readers to stay away: use another source")
    return h


def save(news):
    news.sort(key=lambda a: (a["date"], a["id"]), reverse=True)
    with open(OUT + ".tmp", "w", encoding="utf-8") as f:
        json.dump(news[:KEEP], f, ensure_ascii=False, indent=1)
        f.write("\n")
    os.replace(OUT + ".tmp", OUT)


def add(path, backlog):
    with open(path, encoding="utf-8") as f:
        new = json.load(f)
    if not isinstance(new, dict) or set(new) != set(KEYS) | {"facts", "official"}:
        stop("the article must be one object with exactly these keys: " + " ".join(KEYS) + " facts official")
    news, data = load("news.json", []), load("data.json")
    old = next((a for a in news if a["id"] == new["id"]), None)

    when = day(new["date"])
    if not when or str(when) != new["date"]:
        stop("date must look like 2026-12-28 and be the day it happened")
    if when > today() or when < (SEASON if backlog or old else today() - dt.timedelta(days=7)):
        stop("date is in the future or too long ago")
    if not isinstance(new["id"], str) or not re.fullmatch(re.escape(new["date"]) + r"-[a-z0-9]+(-[a-z0-9]+){1,9}", new["id"]):
        stop(f"id must be {new['date']}- and two to ten plain words, such as {new['date']}-montenegro-opens-submissions")
    text("title", new["title"], 12, 90)
    text("summary", new["summary"], 50, 220)
    items("body", new["body"], 3, 9)
    for p in new["body"]:
        text("body", p, 40, 700)
    items("heads", new["heads"], len(new["body"]), len(new["body"]))
    for h in new["heads"]:
        if h != "":
            text("heads", h, 4, 48)
    named = [h.lower() for h in new["heads"] if h]
    if new["heads"][0] or len(set(named)) != len(named) or len(named) < (2 if len(new["body"]) > 4 else 1):
        stop("heads has one item for each paragraph: \"\" for the first one and wherever no new part starts, and at least one heading (two when there are more than four paragraphs), each different")
    if new["topic"] not in TOPICS:
        stop("topic must be one of: " + ", ".join(TOPICS))
    if new["sure"] not in ("confirmed", "reported"):
        stop("sure must be confirmed or reported")
    if not isinstance(new["result"], bool):
        stop("result must be true when the article tells who won, went through or went out, otherwise false")

    contests = {f"{c['series']}-{c['year']}" for c in load("contests.json", {}).get("contests", [])} | {"esc-2027", "jesc-2026", "asia-2026"}
    if new["contest"] and new["contest"] not in contests and not re.fullmatch(r"(esc|jesc|asia)-(19|20)\d\d", new["contest"]):
        stop("contest must be empty or an id such as jesc-2026")
    names = {base(c["country"]) for c in data["countries"]}
    items("countries", new["countries"], 0 if new["contest"] or new["topic"] == "Burgas 2027" else 1, 8)
    for c in new["countries"]:
        if c not in names and new["topic"] not in ("Eurovision Asia", "Junior Eurovision", "Eurovision"):
            stop(f"{c!r} is not a country in data.json. Names: {', '.join(sorted(names))}")
    items("artists", new["artists"], 0, 12, "name country")
    acts = {(base(r["country"]), slug(r.get("artist") or "")) for r in data["songs"] + data["entries"]}
    for a in new["artists"]:
        if a["country"] not in new["countries"]:
            stop(f"{a['name']}: the country must also be in countries")
        if (a["country"], slug(a["name"])) not in acts and not new["contest"]:
            stop(f"{a['name']} is not an act of {a['country']} in data.json: copy the name exactly, or leave them out of artists")

    items("sources", new["sources"], 1, 8, "name url about")
    for s in new["sources"]:
        text("sources.name", s["name"], 2, 60)
        text("sources.about", s["about"], 8, 90)
    urls = [s["url"] for s in new["sources"]]
    hosts = {host(u) for u in urls}
    if len(set(urls)) != len(urls):
        stop("a source is listed twice")
    strong = {h for h in hosts if not WEAK.search(h)}
    if not strong:
        stop("at least one source must be something other than Wikipedia and social media")
    if new["official"] and new["official"] not in urls:
        stop("official must be one of the sources, or empty")
    if new["sure"] == "confirmed" and len(strong) < 2 and not new["official"]:
        stop("confirmed needs two different sites, or the broadcaster's or organiser's own page in official. Otherwise use reported")
    items("facts", new["facts"], 2, 60, "claim source")
    for f in new["facts"]:
        text("facts.claim", f["claim"], 5, 400)
        if f["source"] not in urls:
            stop(f"a fact names a source that is not in sources: {f['source']}")
    unused = set(urls) - {f["source"] for f in new["facts"]}
    if unused:
        stop(f"no fact rests on this source, so remove it: {sorted(unused)[0]}")

    if not old:
        for a in news:
            same = set(a["title"].lower().split()) & set(new["title"].lower().split())
            if a["topic"] == new["topic"] and set(a["countries"]) & set(new["countries"]) and near(a, (list(set(a["countries"]) & set(new["countries"])))[0], when) and len(same) >= 4:
                stop(f"this looks like {a['id']}. To correct or extend that one, use its id")
    save([a for a in news if a["id"] != new["id"]] + [{k: new[k] for k in KEYS}])
    print(f"{'UPDATED' if old else 'SAVED'} {new['id']}: {new['title']}")


args = [a for a in sys.argv[1:] if a != "--backlog"]
late = "--backlog" in sys.argv
if args == ["todo"]:
    todo(late)
elif len(args) == 2 and args[0] == "add":
    add(args[1], late)
elif len(args) == 2 and args[0] == "remove":
    left = [a for a in load("news.json", []) if a["id"] != args[1]]
    if len(left) == len(load("news.json", [])):
        stop("there is no article with that id")
    save(left)
    print("REMOVED", args[1])
else:
    print(__doc__)
    sys.exit(2)
