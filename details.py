#!/usr/bin/env python3
"""results.json: every vote, running order, video and Apple Music link of the contests.

    python3 details.py            looks for detailed results of contests in contests.json that are not in results.json yet

The votes come from the open dataset github.com/EurovisionAPI/dataset. A contest is only saved when every place and
every total is the same as in contests.json and all votes add up. Nothing is guessed: what is not certain is left out.
"""
import datetime as dt
import difflib
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "results.json")
RELEASE = "https://github.com/EurovisionAPI/dataset/releases/latest/download/"
FIX = {"Czech Republic": "Czechia", "Macedonia": "North Macedonia", "FYR Macedonia": "North Macedonia", "Bosnia & Herzegovina": "Bosnia and Herzegovina",
       "The Netherlands": "Netherlands", "Türkiye": "Turkey", "Serbia & Montenegro": "Serbia and Montenegro"}
NIGHT = {"final": "F", "semifinal1": "S1", "semifinal2": "S2", "semifinal": "S"}
FILES = {"esc": "senior.json", "jesc": "junior.json"}
OFFICIAL = {"eurovision song contest", "junior eurovision song contest", "eurovision asia", "eurovision song contest asia"}


class Bad(Exception):
    pass


def norm(s):
    for a, b in (("ø", "o"), ("ł", "l"), ("đ", "d"), ("ı", "i"), ("ß", "ss"), ("æ", "ae"), ("œ", "oe"), ("&", " and "), ("’", ""), ("'", ""), ("ε", "e")):
        s = s.lower().replace(a, b)
    return re.sub(r"[^a-z0-9а-яёіїєґ]+", " ", "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))).strip()


def get(url, tries=3):
    for t in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code in (400, 401, 403, 404):
                return None
        except Exception:
            pass
        time.sleep(5 * (t + 1))
    return None


def shows(c, x, name):
    """The nights of one contest, checked against contests.json. Raises Bad when anything differs."""
    who = {k["Id"]: k for k in x["Contestants"]}
    twice = {k for k in {e["c"] for e in c["entries"]} if sum(e["c"] == k for e in c["entries"]) > 1}
    out = []
    for r in x["Rounds"]:
        n, rows = NIGHT[r["Name"]], []
        voters = sorted({name(v) for p in r["Performances"] for s in p["Scores"] or [] for v in s["Votes"] or {}}, key=lambda v: (v == "Rest of the World", v))
        for p in r["Performances"]:
            k = who[p["ContestantId"]]
            country = name(k["Country"])
            mine = [e for e in c["entries"] if e["c"] == country and (country not in twice or norm(e["s"]) == norm(k["Song"]))]
            if len(mine) != 1:
                raise Bad(f"{country}: song not found")
            e, s = mine[0], {s["Name"]: s for s in p["Scores"] or []}
            place, total = (e.get("p"), e.get("pt")) if n == "F" else (e.get("sp"), e.get("spt"))
            if (p["Place"], s["total"]["Points"] if "total" in s else None) != (place, total):
                raise Bad(f"{n} {country}: place or points differ from contests.json")
            row = {"c": country, "o": p["Running"]}
            if country in twice:
                row["s"] = e["s"]
            if place is not None:
                row["p"] = place
            if total is not None:
                row["pt"] = total
            jury, crowd = s.get("jury"), s.get("public") or s.get("online")
            for q in s.values():
                if q["Votes"] and sum(q["Votes"].values()) != q["Points"]:
                    raise Bad(f"{n} {country}: the votes do not add up")
            listed = lambda q: [{name(a): b for a, b in q["Votes"].items()}.get(v, -1) for v in voters]
            if jury and crowd:
                if jury["Points"] + crowd["Points"] != total:
                    raise Bad(f"{n} {country}: juries and audience do not make the total")
                row["jp"], row["ap"] = jury["Points"], crowd["Points"]
                if voters:
                    row["j"], row["a"] = listed(jury), listed(crowd)
            elif voters:
                row["x"] = listed(s["total"])
            rows.append(row)
        # Dates in the dataset are in universal time, like the start times.
        out.append({"k": f"{c['series']}-{c['year']}", "n": n, "d": r["Date"][:10], "v": voters, "e": sorted(rows, key=lambda a: a["o"] or 0)})
    want = {"F": sum(e.get("f") == 1 and not e.get("dq") for e in c["entries"])}
    for s in out:
        if s["n"] == "F" and len(s["e"]) != want["F"]:
            raise Bad("the final has a different number of songs")
    if [s["n"] for s in out].count("F") != 1:
        raise Bad("no final")
    return sorted(out, key=lambda s: (s["n"] == "F", s["n"]))


def performance(title, author, c, e, nights):
    """The night a video shows, or None when it is not certainly this song on the stage of this contest. Second: how sure and good it is."""
    t, a, y = norm(title), norm(author), str(c["year"])
    # Words inside the song or the name of the artist say nothing about the video.
    rest = t
    for w in (norm(e["s"]), norm(e["a"])):
        if w:
            rest = re.sub(rf"\b{re.escape(w)}\b", " ", rest)
    if re.search(r"\b(karaoke|lyrics?|lyric video|cover|reaction|instrumental|rehearsal|official (music )?video|music video|videoclip|visuali[sz]er|preview|postcard|snippet|recap|backstage|interview|behind|acoustic|studio|remix|national final|winner s? ?reprise|reprise|jury show)\b", rest):
        return None
    official = a in OFFICIAL
    if author.endswith(" - Topic"):
        return None
    # The list of videos belongs to this song, so on the contest's own channel the country is enough.
    if not said(title, e) and not (f" {norm(e['c'])} " in f" {t} " and (official or bare(t, e, y) or "eurovision songs with live orchestra" in t)):
        return None
    junior = "junior" in t or "jesc" in t
    if (c["series"] == "jesc") != (junior or a == "junior eurovision song contest"):
        return None
    night = re.search(r"\b(grand final|semi final|semifinal|sf ?[12]|semi [12])\b", t)
    years = re.findall(r"(?<!\d)(?:19[5-9]\d|20[0-4]\d)(?!\d)", t)
    if years and y not in years or not years and not (official and (night or c["series"] != "esc" and re.search(r"\blive\b", t))) and f"esc {y[2:]}" not in t:
        return None
    if re.search(r"\b(national (final|selection)|preselection|melodi grand prix|dansk melodi|mgp|melfest|melodifestivalen|sanremo|benidorm|eesti laul|eestilaul|uuden musiikin|umk|supernova|vidbir|dora (19|20)\d\d|festivali i|festival da cancao|festival da can|pabandom|a dal|eurosong|you decide|songvakeppnin|pesma za|beosong|beovizija|etapa|unser|selectia|selectie|krajowe|deutsche finale|vorentscheid|destination eurovision|winner s performance|winners performance|superfinal|audition|promo|teaser|ema \d+|evropesma|a song for europe|making your mind up|songs? for europe)\b", rest):
        return None
    contest = official or "eurovision" in t or " esc " in f" {t} "
    if not contest:
        return None
    first = re.search(r"\b(first semi final|semi final 1|1st semi final|semi final one|semifinal 1|semi 1|sf ?1)\b", t)
    second = re.search(r"\b(second semi final|semi final 2|2nd semi final|semi final two|semifinal 2|semi 2|sf ?2)\b", t)
    semi = re.search(r"\b(semi final|semifinal)\b", t)
    grand = re.search(r"\bgrand final\b", t)
    if first or second:
        n = "S1" if first else "S2"
    elif semi:
        n = next((s for s in ("S1", "S2", "S") if s in nights and s != "F"), None) if sum(s != "F" for s in nights) == 1 or e.get("sf") is None else e["sf"]
    elif grand:
        n = "F"
    else:
        n = None
    # Without a night in the title, "live" on the contest's own channel is enough when the song sang only once.
    sang = [s for s in nights if s in e["_nights"]]
    if not sang:
        return None
    if n is None:
        live = re.search(r"\b(live|remastered|hd remaster|4k)\b", t) or c["year"] < 2009 or c["series"] == "jesc" and official and len(sang) == 1
        if not live or not official and not re.search(r"\b(eurovision|esc)\b", t):
            return None
        # "L": live at the contest, but the title does not say which of its two nights.
        n, sure = (sang[0], 2) if len(sang) == 1 else ("L", 1)
    else:
        sure = 3
    if n != "L" and n not in sang:
        return None
    return n, (sure >= 2, n == "F", official, sure)


def bare(t, e, year):
    """Whether a title is nothing but the contest, the year and the country, as in "Eurovision 1984 - France"."""
    left = f" {t} ".replace(f" {norm(e['c'])} ", " ")
    words = [w for w in left.split() if w not in ("eurovision", "song", "contest", "esc", "hd", "hq", "wmv", "mpg", "stereo", "final", "live", "the", "at", "in", "from", year, year[2:])]
    return not words and re.search(r"\b(eurovision|esc)\b", t) is not None


def said(title, e):
    """Whether a title names this song or this artist."""
    t, song, artist = f" {norm(title)} ", norm(e["s"]), norm(e["a"])
    if song and f" {song} " in t:
        return True
    words = [w for w in artist.split() if len(w) > 2]
    return bool(words) and all(f" {w} " in t for w in words)


def video(c, e, found):
    """found: [(id, title, channel)] -> (id, night or None)."""
    best = None
    for i, title, author in found:
        if not title:
            continue
        r = performance(title, author, c, e, e["_all"])
        if r and (best is None or r[1] > best[2]):
            best = (i, r[0], r[1])
    if best:
        return best[0], best[1]
    # Not on the contest's stage: the song itself, best from the contest or the artist.
    rest = [(norm(a) in OFFICIAL, a.endswith(" - Topic") or norm(e["a"]) == norm(a), -n, i) for n, (i, t, a) in enumerate(found)
            if t and said(t, e) and not re.search(r"\b(karaoke|instrumental|cover|reaction|ki|ai|remix|extended|interview)\b", norm(t))]
    return (max(rest)[3], None) if rest else None


def apple(e, results, year):
    """The Apple Music address of this song by this artist, or None."""
    def plain(s):
        return norm(re.sub(r"[(\[].*?[)\]]| - .*$", "", s))
    song, artist, best = plain(e["s"]) or norm(e["s"]), norm(e["a"]), None
    words = {w for w in artist.split() if w not in ("and", "the", "feat", "ft", "with", "x")}
    for r in results or []:
        u, name, by = r.get("trackViewUrl") or "", r.get("trackName") or "", norm(r.get("artistName") or "")
        host = urllib.parse.urlparse(u).hostname
        if host != "music.apple.com" or plain(name) != song and norm(name) != norm(e["s"]):
            continue
        theirs = {w for w in by.split() if w not in ("and", "the", "feat", "ft", "with", "x")}
        low = f"{name} {r.get('collectionName') or ''}".lower()
        # Names are spelled a little differently from place to place. All words of the shorter name must be in the longer one.
        few, many = sorted((words, theirs), key=len)
        near = bool(few) and all(difflib.get_close_matches(w, many, 1, 0.8) for w in few)
        same = bool(few) and few <= many or near and any(len(w) > 3 for w in few & many) or difflib.SequenceMatcher(None, by, artist).ratio() >= 0.85
        if not same and not (f"eurovision {year}" in low and any(difflib.get_close_matches(w, theirs | set(norm(name).split()) - set(song.split()), 1, 0.8) for w in words if len(w) > 3)):
            continue
        if re.search(r"karaoke|tribute|made famous|instrumental|originally performed|emulation|chiptune|8-bit|cover version|remix|sped up|slowed", re.sub(re.escape(e["s"].lower()), "", low)):
            continue
        extra = bool(re.search(r"remix|\bmix\b|acoustic|live|version|edit|sped|slowed|acapella|a cappella|symphonic|orchestr", re.sub(re.escape(e["s"].lower()), "", low)))
        rank = (not extra, norm(name) == norm(e["s"]))
        if best is None or rank > best[0]:
            best = (rank, "https://music.apple.com" + urllib.parse.urlparse(u).path + ("?i=" + m[1] if (m := re.search(r"[?&]i=(\d+)", u)) else ""))
    return best and best[1]


def prepare(c, nights):
    names = [s["n"] for s in nights] or sorted({e["sf"] for e in c["entries"] if e.get("sf")}) + ["F"]
    for e in c["entries"]:
        e["_all"] = names
        e["_nights"] = [s["n"] for s in nights if any(r["c"] == e["c"] and r.get("s", e["s"]) == e["s"] for r in s["e"])] if nights else [n for n in names if n == "F" and e.get("f") or n == e.get("sf")]


def key(c, e):
    return e["c"] if sum(o["c"] == e["c"] for o in c["entries"]) == 1 else f"{e['c']}|{e['s']}"


def ids(k):
    return [m[1] for u in (k or {}).get("VideoUrls") or [] if (m := re.search(r"(?:embed/|v=|youtu\.be/)([\w-]{11})", u))]


def links(c, x, name):
    out = {}
    for e in c["entries"]:
        ks = [k for k in (x or {}).get("Contestants", []) if name(k["Country"]) == e["c"]]
        k = ks[0] if len(ks) == 1 else next((k for k in ks if norm(k["Song"]) == norm(e["s"])), None)
        found = []
        for i in ids(k):
            d = get("https://www.youtube.com/oembed?format=json&url=" + urllib.parse.quote("https://www.youtube.com/watch?v=" + i, safe=""))
            found.append((i, d and d.get("title"), d and d.get("author_name") or ""))
            time.sleep(0.3)
        a = None
        for term in (e["a"] + " " + e["s"], f"{e['s']} Eurovision {c['year']}"):
            d = None if a else get("https://itunes.apple.com/search?" + urllib.parse.urlencode({"term": term, "entity": "song", "country": "IE", "limit": 15}))
            a = a or apple(e, d and d.get("results"), c["year"])
            time.sleep(3.1)
        link(out, c, e, video(c, e, found), a)
    return out


def link(out, c, e, v, a):
    row = {}
    if v:
        row["y"] = v[0]
        if v[1]:
            row["n"] = v[1]
    if a:
        row["a"] = a
    if row:
        out[key(c, e)] = row


def write(book, path=OUT):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(book, f, ensure_ascii=False, separators=(",", ":"))
        f.write("\n")
    os.replace(tmp, path)


def main():
    book = json.load(open(OUT, encoding="utf-8")) if os.path.exists(OUT) else {"checked": "", "shows": [], "links": {}}
    done = {s["k"] for s in book["shows"]}
    todo = [c for c in json.load(open(os.path.join(HERE, "contests.json"), encoding="utf-8"))["contests"] if c["series"] in FILES and c["year"] >= 2027 and f"{c['series']}-{c['year']}" not in done]
    if not todo:
        print("NOTHING TO DO")
        return
    codes = get(RELEASE + "countries.json")
    if not codes:
        print("WAIT: the dataset could not be read")
        return
    name = lambda k: "Rest of the World" if k == "WLD" else FIX.get(codes.get(k, k), codes.get(k, k))
    for c in todo:
        label = f"{c['series']} {c['year']}"
        x = next((x for x in get(RELEASE + FILES[c["series"]]) or [] if x["Year"] == c["year"] and any(p["Scores"] for r in x["Rounds"] for p in r["Performances"] or [])), None)
        if not x:
            print(f"WAIT {label}: the dataset has no votes yet")
            continue
        try:
            nights = shows(c, x, name)
        except (Bad, KeyError, TypeError) as err:
            print(f"REFUSED {label}: {err}")
            continue
        prepare(c, nights)
        book["shows"] += nights
        book["links"][f"{c['series']}-{c['year']}"] = links(c, x, name)
        book["checked"] = dt.date.today().isoformat()
        write(book)
        print(f"SAVED {label}: {len(nights)} nights, {len(book['links'][label.replace(' ', '-')])} songs with links")


if __name__ == "__main__":
    main()
