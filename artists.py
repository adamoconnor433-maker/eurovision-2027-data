#!/usr/bin/env python3
"""Keeps artists.json, the longer stories of confirmed Eurovision 2027 artists.

    python3 artists.py todo         which countries need a story, from data.json
    python3 artists.py add FILE     checks one story and saves it; writes nothing if anything looks wrong

A story in FILE has every key in KEYS plus "facts": [{"claim": ..., "source": URL}], which is checked and never saved.
"""
import datetime as dt
import json
import os
import re
import sys
import unicodedata
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "artists.json")
KEYS = "id artist name song checked intro story moments eurovision songs sources".split()
PRIVATE = re.compile(r"\b(the user|user's|the owner|hub owner|macbook|laptop)\b|claude\.ai|[\w.+-]+@[\w-]+\.\w+", re.I)
WEAK = re.compile(r"(^|\.)(wikipedia|wikidata|fandom|facebook|instagram|tiktok|x|twitter|reddit)\.(org|com)$")


def stop(why):
    print("STOPPED, nothing written:", why)
    sys.exit(1)


def slug(s):
    s = unicodedata.normalize("NFKD", re.sub("['\u2018\u2019\u02bc`]", "", s)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


def known(s):
    s = (s or "").strip()
    return "" if not s or s == "-" or s.upper().startswith("NOT FOUND") else s


def load(name, empty=None):
    path = os.path.join(HERE, name)
    if empty is not None and not os.path.exists(path):
        return empty
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def todo():
    """id -> (why, artist, song) for every confirmed act without an up-to-date story."""
    data, stories = load("data.json"), {s["id"]: s for s in load("artists.json", [])}
    confirmed = {c["id"] for c in data["countries"] if c.get("artist_confirmed") == "Yes" and c.get("tag") == "CONFIRMED"}
    jobs = {}
    for e in data["entries"]:
        artist, song = known(e.get("artist")), known(e.get("title"))
        if e["id"] not in confirmed or e.get("tag") != "CONFIRMED" or not artist:
            continue
        s = stories.get(e["id"])
        if s is None:
            jobs[e["id"]] = ("NEW", artist, song)
        elif slug(artist) not in (slug(s["artist"]), slug(s["name"])):
            jobs[e["id"]] = ("NEW ARTIST", artist, song)
        elif song and slug(song) != slug(s["song"]):
            jobs[e["id"]] = ("SONG NOW NAMED", artist, song)
    return jobs


def text(where, value, low, high):
    if not isinstance(value, str) or not low <= len(value.strip()) <= high:
        stop(f"{where} must be text of {low} to {high} characters")
    if re.search(r"<[a-z/!]|https?://|NOT FOUND|\n", value) or PRIVATE.search(value):
        stop(f"{where} has a link, a tag, a line break, NOT FOUND or something private in it")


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
    return u.hostname.lower()


def check_song(s):
    """Keeps the Apple Music link only when Apple says it is this song by this artist."""
    if not s["apple"]:
        return
    m = re.search(r"[?&]i=(\d+)", s["apple"])
    if host(s["apple"]) != "music.apple.com" or not m:
        stop(f"{s['title']}: the Apple Music link must be on music.apple.com and end in ?i=NUMBER")
    try:
        with urllib.request.urlopen(f"https://itunes.apple.com/lookup?country=ie&id={m[1]}", timeout=20) as r:
            found = json.load(r)["results"]
    except Exception as e:
        print(f"NOTE: could not ask Apple about {s['title']} ({type(e).__name__}), so its link is left out")
        s["apple"] = ""
        return
    if not found:
        stop(f"{s['title']}: Apple knows no song with that number")
    t = found[0]
    names = set(slug(s["by"]).split("-")) - {"and", "the", "feat", "dj"}
    if slug(s["title"]) not in slug(t.get("trackName", "")) or not names & set(slug(t.get("artistName", "") + " " + t.get("trackName", "")).split("-")):
        stop(f"{s['title']} by {s['by']}: Apple says that link is {t.get('trackName')} by {t.get('artistName')}")


def add(path):
    with open(path, encoding="utf-8") as f:
        new = json.load(f)
    if not isinstance(new, dict) or set(new) != set(KEYS) | {"facts"}:
        stop("the story must be one object with exactly these keys: " + " ".join(KEYS) + " facts")
    jobs = todo()
    if new["id"] not in jobs:
        stop(f"{new['id']} does not need a story now")
    why, artist, song = jobs[new["id"]]
    if new["artist"] != artist or new["song"] != song:
        stop(f"artist must be exactly {artist!r} and song exactly {song!r}")
    today = dt.datetime.now(dt.timezone.utc).date()
    if new["checked"] not in {str(today + dt.timedelta(days=d)) for d in (0, 1)}:
        stop(f"checked must be today, {today}")

    text("name", new["name"], 1, 60)
    text("intro", new["intro"], 60, 260)
    items("story", new["story"], 2, 5)
    for p in new["story"]:
        text("story", p, 60, 520)
    items("moments", new["moments"], 3, 8, "when what")
    for m in new["moments"]:
        text("moments.when", m["when"], 4, 8)
        text("moments.what", m["what"], 8, 140)
    items("eurovision", new["eurovision"], 1, 5)
    for p in new["eurovision"]:
        text("eurovision", p, 20, 260)
    items("songs", new["songs"], 2, 6, "title by year why apple")
    for s in new["songs"]:
        for k, high in (("title", 80), ("by", 90), ("why", 80)):
            text("songs." + k, s[k], 1, high)
        if not re.fullmatch(r"(19|20)\d\d", str(s["year"])) or not isinstance(s["year"], str):
            stop(f"{s['title']}: year must be text like \"2024\"")

    items("sources", new["sources"], 3, 10, "name url")
    hosts = {host(s["url"]) for s in new["sources"]}
    for s in new["sources"]:
        text("sources.name", s["name"], 2, 60)
    if len({h for h in hosts if not WEAK.search(h)}) < 2:
        stop("at least two sources must be something other than Wikipedia and social media")
    items("facts", new["facts"], 10, 80, "claim source")
    urls = {s["url"] for s in new["sources"]}
    for f in new["facts"]:
        text("facts.claim", f["claim"], 5, 400)
        if f["source"] not in urls:
            stop(f"a fact names a source that is not in sources: {f['source']}")
    unused = urls - {f["source"] for f in new["facts"]}
    if unused:
        stop(f"no fact rests on this source, so remove it: {sorted(unused)[0]}")
    for s in new["songs"]:
        check_song(s)

    stories = {s["id"]: s for s in load("artists.json", [])}
    stories[new["id"]] = {k: new[k] for k in KEYS}
    with open(OUT + ".tmp", "w", encoding="utf-8") as f:
        json.dump([stories[i] for i in sorted(stories)], f, ensure_ascii=False, indent=1)
        f.write("\n")
    os.replace(OUT + ".tmp", OUT)
    print(f"SAVED {new['id']}: {new['name']} ({why})")


if sys.argv[1:] == ["todo"]:
    jobs = todo()
    for i, (why, artist, song) in sorted(jobs.items()):
        print(json.dumps({"id": i, "why": why, "artist": artist, "song": song}, ensure_ascii=False))
    if not jobs:
        print("NOTHING TO DO")
elif len(sys.argv) == 3 and sys.argv[1] == "add":
    add(sys.argv[2])
else:
    print(__doc__)
    sys.exit(2)
