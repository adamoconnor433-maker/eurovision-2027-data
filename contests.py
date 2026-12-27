#!/usr/bin/env python3
"""Keeps contests.json: contests held since the app was made, and what is known about the next ones.

    python3 contests.py todo         what has to be done now
    python3 contests.py add FILE     checks one finished contest and saves it
    python3 contests.py next FILE    checks what is known about one coming contest and saves it
    python3 contests.py lineup FILE  checks who sings in which semi-final of a coming contest and saves it
    python3 contests.py through FILE checks who went through from a semi-final and saves it

Nothing is written if anything looks wrong.
"""
import datetime as dt
import json
import os
import re
import sys
import unicodedata
import urllib.parse
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "contests.json")
NAMES = {"esc": "Eurovision", "jesc": "Junior Eurovision", "asia": "Eurovision Asia"}
COUNTRIES = """Albania, Andorra, Armenia, Australia, Austria, Azerbaijan, Bangladesh, Belarus, Belgium, Bhutan, Bosnia and
Herzegovina, Bulgaria, Cambodia, Canada, Croatia, Cyprus, Czechia, Denmark, Estonia, Finland, France, Georgia,
Germany, Greece, Hungary, Iceland, Ireland, Israel, Italy, Kazakhstan, Kosovo, Laos, Latvia, Liechtenstein,
Lithuania, Luxembourg, Malaysia, Malta, Moldova, Monaco, Mongolia, Montenegro, Morocco, Nepal, Netherlands,
North Macedonia, Norway, Philippines, Poland, Portugal, Romania, Russia, San Marino, Serbia, Serbia and
Montenegro, Slovakia, Slovenia, South Korea, Spain, Sweden, Switzerland, Thailand, Turkey, Ukraine, United
Kingdom, Vatican City, Vietnam, Wales, Yugoslavia"""
COUNTRIES = {c.strip() for c in COUNTRIES.replace("\n", " ").split(",")}
THROUGH = 10  # countries that go through from each semi-final; change this by hand if the rules change
OPEN = "No host or date has been announced for the next one."


def stop(why):
    print("STOPPED, nothing written:", why)
    sys.exit(1)


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save(book, looked=True):
    if looked:
        book["checked"] = str(today())
    book["contests"].sort(key=lambda c: c["date"])
    tmp = OUT + ".new"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(book, f, ensure_ascii=False, indent=1)
        f.write("\n")
    os.replace(tmp, OUT)


def today():
    return dt.datetime.now(dt.timezone.utc).date()


def day(s):
    if not isinstance(s, str) or not re.fullmatch(r"20\d\d-\d\d-\d\d", s):
        stop(f"not a date like 2027-05-15: {s!r}")
    try:
        return dt.date.fromisoformat(s)
    except ValueError:
        stop(f"no such day: {s}")


def text(where, v, high):
    if not isinstance(v, str) or not 1 <= len(v.strip()) <= high or v != v.strip():
        stop(f"{where} must be text of 1 to {high} characters: {v!r}")
    if re.search(r"<[a-z/!]|https?://|NOT FOUND|TBC|TBA|[\n\[\]]|@|claude\.ai", v):
        stop(f"{where} has a link, a tag, a footnote, TBC or a line break in it: {v!r}")


def country(name, new=()):
    if name not in COUNTRIES and name not in new:
        stop(f"unknown country {name!r}. Use the app's spelling; a country that has never taken part goes in \"new_countries\"")


def host(url):
    u = urllib.parse.urlsplit(url if isinstance(url, str) else "")
    if u.scheme != "https" or not u.hostname or "@" in u.netloc:
        stop(f"not a public https address: {url!r}")
    return re.sub(r"^(www|en|m)\.", "", u.hostname.lower())


def number(where, v, low, high):
    if type(v) is not int or not low <= v <= high:
        stop(f"{where} must be a whole number from {low} to {high}: {v!r}")


def todo():
    book, jobs = load(OUT), 0
    for n in book["next"]:
        if n.get("date") and day(n["date"]) < today():
            jobs += 1
            print(f"RESULTS {n['series']} {n['year']}: {NAMES[n['series']]} {n['year']}, {n['city']}, {n['country']}, final on {n['date']}")
    late = {s: n for n in book["next"] for s in [n["series"]]}
    if (today() - day(book["checked"])).days >= 6:
        jobs += 1
        print("NEXT: look up the coming contests again. Known now:")
        for s in NAMES:
            print("  ", json.dumps(late.get(s, {"series": s}), ensure_ascii=False))
    for n in book["next"]:
        # The draw is about four months before the contest, the running order about six weeks.
        if n["series"] != "esc" or not n.get("date"):
            continue
        left, have = (day(n["date"]) - today()).days, lineup_of(book, n["series"], n["year"])
        if have is None and 4 <= left <= 120:
            jobs += 1
            print(f"LINEUP {n['series']} {n['year']}: which countries sing in which semi-final")
        elif have and 4 <= left <= 60 and not ordered(have):
            jobs += 1
            print(f"ORDER {n['series']} {n['year']}: the running order of both semi-finals. Known now: {json.dumps(have, ensure_ascii=False)}")
        for semi in (1, 2):
            if have and f"Q{semi}" not in have and voted(semi, n["year"]):
                jobs += 1
                print(f"THROUGH {n['series']} {n['year']} semi-final {semi}: which {THROUGH} of these went through: " + ", ".join(sorted(s["c"] for s in have[f"S{semi}"])))
    if not jobs:
        print("NOTHING TO DO")


def voted(semi, year):
    """A semi-final lasts about two hours. Before 100 minutes are over nobody can know the result."""
    for r in load(os.path.join(HERE, "data.json"))["calendar"]:
        if r["country"] == "Contest" and r["date"][:4] == str(year) and re.match(rf"Eurovision semi-final {semi}\b", r["event"]) and r.get("exact") == "Yes" and not r.get("superseded_by"):
            t = re.match(r"(\d\d):(\d\d)", r["time_dublin"])
            start = dt.datetime.combine(day(r["date"]), dt.time(int(t[1]), int(t[2])) if t else dt.time(20), ZoneInfo("Europe/Dublin"))
            return dt.datetime.now(dt.timezone.utc) >= start + dt.timedelta(minutes=100)
    return False


def lineup_of(book, series, year):
    return next((l for l in book.get("lineups", []) if (l["series"], l["year"]) == (series, year)), None)


def ordered(l):
    return all("n" in s for z in ("S1", "S2") for s in l[z])


def lineup(path):
    new, book = load(path), load(OUT)
    keys = {"series", "year", "S1", "S2", "F", "new_countries", "sources", "second"}
    if not isinstance(new, dict) or set(new) != keys:
        stop("the line-up must be one object with exactly these keys: " + " ".join(sorted(keys)))
    due = next((n for n in book["next"] if (n["series"], n["year"]) == (new["series"], new["year"])), None)
    if due is None or not due.get("date") or day(due["date"]) < today():
        stop("this contest is not in the list of coming contests with a date")
    never = new["new_countries"]
    if not isinstance(never, list) or len(never) > 3 or any(not isinstance(c, str) for c in never):
        stop("new_countries must be a list of at most 3 names")
    for c in never:
        text("new_countries", c, 40)
    for z, low, high in (("S1", 10, 22), ("S2", 10, 22), ("F", 1, 8)):
        rows = new[z]
        if not isinstance(rows, list) or not low <= len(rows) <= high:
            stop(f"{z} must have {low} to {high} countries")
        for s in rows:
            if not isinstance(s, dict) or not {"c"} <= set(s) <= ({"c", "h", "n"} if z != "F" else {"c"}):
                stop(f"{z}: a country has a wrong key: {s}")
            country(s["c"], never)
            if "h" in s:
                number(f"{s['c']} half", s["h"], 1, 2)
        for k, what in (("h", "a half"), ("n", "a number")):
            if 0 < sum(k in s for s in rows) < len(rows):
                stop(f"{z}: some countries have {what} and others do not. Leave it out for all until it is known for all")
        if rows and "n" in rows[0]:
            if sorted(s["n"] for s in rows) != list(range(1, len(rows) + 1)):
                stop(f"{z}: the running order must be 1 to {len(rows)}, each once")
            if "h" in rows[0]:
                hs = [s["h"] for s in sorted(rows, key=lambda s: s["n"])]
                if hs != sorted(hs):
                    stop(f"{z}: a country of the second half sings before one of the first")
    names = [s["c"] for z in ("S1", "S2", "F") for s in new[z]]
    if len(set(names)) != len(names):
        stop("a country is in the line-up twice: " + ", ".join(sorted({c for c in names if names.count(c) > 1})))
    if due["country"] and due["country"] not in {s["c"] for s in new["F"]}:
        stop(f"the host, {due['country']}, goes straight to the final")
    data = load(os.path.join(HERE, "data.json"))
    part = {re.sub(r"\s*\(.*\)\s*$", "", x["country"]) for x in data["countryx"] if x.get("participation") == "Taking part"}
    off = sorted(part ^ set(names))
    if new["series"] == "esc" and new["year"] == 2027 and len(off) > 3:
        stop("the line-up does not match the list of countries taking part: " + ", ".join(off[:10]))
    if off:
        print("NOTE: not the same as in data.json:", ", ".join(off))
    old = lineup_of(book, new["series"], new["year"])
    if old:
        for z in ("S1", "S2", "F"):
            moved = sorted({s["c"] for s in old[z]} - {s["c"] for s in new[z]})
            if len(moved) > 2:
                stop(f"{z}: these countries were there before and are not now: " + ", ".join(moved))
        if ordered(old) and not ordered(new):
            stop("the running order is known already, so it cannot be left out")
    urls = new["sources"]
    if not isinstance(urls, list) or not 2 <= len(urls) <= 6 or len({host(u) for u in urls}) < 2:
        stop("sources must be 2 to 6 addresses on at least two different sites")
    second = new["second"]
    if not isinstance(second, dict) or set(second) != {"url", "S1", "S2", "F"} or second["url"] not in urls:
        stop('second must be {"url": one of the sources, "S1": [names], "S2": [names], "F": [names]}')
    for z in ("S1", "S2", "F"):
        mine = [s["c"] for s in sorted(new[z], key=lambda s: s.get("n", 0))]
        numbered = "n" in new[z][0]
        if not isinstance(second[z], list) or (second[z] != mine if numbered else sorted(second[z]) != sorted(mine)):
            stop(f"{z}: the two sites disagree" + (" about the running order (second must list the names in order)" if numbered else ": " + ", ".join(sorted(set(mine) ^ set(second[z]))[:8])))
    kept = {k: new[k] for k in ("series", "year", "S1", "S2", "F")}
    for semi in (1, 2):
        if old and f"Q{semi}" in old:
            if not set(old[f"Q{semi}"]) <= {s["c"] for s in new[f"S{semi}"]}:
                stop(f"S{semi}: a country that went through is missing")
            kept[f"Q{semi}"] = old[f"Q{semi}"]
    if old == kept:
        print("NO CHANGE: this line-up is saved already")
        return
    book["lineups"] = [l for l in book.get("lineups", []) if l is not old] + [kept]
    for u in urls:
        s = {"name": f"{host(u)}: {NAMES[new['series']]} {new['year']}, semi-finals", "url": u}
        if s not in book["sources"]:
            book["sources"].append(s)
    save(book, looked=False)
    print(f"SAVED line-up {new['series']} {new['year']}: {len(new['S1'])} and {len(new['S2'])} in the semi-finals, {len(new['F'])} straight to the final" + (", with the running order" if ordered(kept) else ""))


def through(path):
    new, book = load(path), load(OUT)
    keys = {"series", "year", "semi", "through", "sources", "second"}
    if not isinstance(new, dict) or set(new) != keys:
        stop("needs exactly these keys: " + " ".join(sorted(keys)))
    have, semi = lineup_of(book, new["series"], new["year"]), new["semi"]
    if have is None or type(semi) is not int or semi not in (1, 2):
        stop("this contest has no saved line-up, or semi is not 1 or 2")
    if not voted(semi, new["year"]):
        stop("that semi-final cannot be over yet")
    urls, second = new["sources"], new["second"]
    if not isinstance(urls, list) or not 2 <= len(urls) <= 6 or len({host(u) for u in urls}) < 2:
        stop("sources must be 2 to 6 addresses on at least two different sites")
    if not isinstance(second, dict) or set(second) != {"url", "through"} or second["url"] not in urls:
        stop('second must be {"url": one of the sources, "through": [names]}')
    sang = {s["c"] for s in have[f"S{semi}"]}
    for names in (new["through"], second["through"]):
        if not isinstance(names, list) or any(not isinstance(c, str) for c in names) or len(names) != THROUGH or len(set(names)) != THROUGH:
            stop(f"through must be {THROUGH} different countries")
        if set(names) - sang:
            stop(f"not in semi-final {semi}: " + ", ".join(sorted(set(names) - sang)))
    if set(new["through"]) != set(second["through"]):
        stop("the two sites disagree about: " + ", ".join(sorted(set(new["through"]) ^ set(second["through"]))))
    names = sorted(new["through"])
    if have.get(f"Q{semi}") == names:
        print("NO CHANGE: this result is saved already")
        return
    if f"Q{semi}" in have:
        print("NOTE: this replaces", ", ".join(have[f"Q{semi}"]))
    have[f"Q{semi}"] = names
    for u in urls:
        s = {"name": f"{host(u)}: {NAMES[new['series']]} {new['year']}, semi-final {semi}", "url": u}
        if s not in book["sources"]:
            book["sources"].append(s)
    save(book, looked=False)
    print(f"SAVED semi-final {semi} of {new['series']} {new['year']}: " + ", ".join(names))


def places(where, rows, p, pt):
    """Places run from 1 to the last without a gap, points never rise on the way down, and the sum is what the voting gives."""
    rows = sorted(rows, key=lambda e: e[p])
    if [e[p] for e in rows] != list(range(1, len(rows) + 1)):
        stop(f"{where}: places must run from 1 to {len(rows)}, each once")
    for a, b in zip(rows, rows[1:]):
        if a[pt] < b[pt]:
            stop(f"{where}: {b['c']} is below {a['c']} but has more points")
    total = sum(e[pt] for e in rows)
    if min(total % 58, 58 - total % 58) > 3:
        stop(f"{where}: the points add up to {total}, which is not a multiple of 58. A number is wrong, or the voting has changed. Never adjust a number to fit")
    return total


def add(path):
    new, book = load(path), load(OUT)
    keys = {"series", "year", "date", "city", "country", "entries", "new_countries", "sources", "second"}
    if not isinstance(new, dict) or set(new) != keys:
        stop("the contest must be one object with exactly these keys: " + " ".join(sorted(keys)))
    due = next((n for n in book["next"] if (n["series"], n["year"]) == (new["series"], new["year"])), None)
    if due is None or not due.get("date"):
        stop("this contest is not in the list of coming contests with a date")
    if day(new["date"]) >= today():
        stop("the final has not been held yet")
    if new["date"] != due["date"]:
        stop(f"the date must be {due['date']}. If the final was moved, correct that first with: contests.py next")
    text("city", new["city"], 40)
    never = new["new_countries"]
    if not isinstance(never, list) or len(never) > 3 or any(not isinstance(c, str) for c in never):
        stop("new_countries must be a list of at most 3 names")
    for c in never:
        text("new_countries", c, 40)
    country(new["country"], never)

    entries = new["entries"]
    if not isinstance(entries, list) or not 8 <= len(entries) <= 60:
        stop("entries must have 8 to 60 songs")
    clean = []
    for e in entries:
        if not isinstance(e, dict) or not {"c", "a", "s"} <= set(e) <= set("c a s p pt f dq sf sp spt".split()):
            stop(f"an entry has a wrong key: {e}")
        country(e["c"], never)
        text(e["c"] + " artist", e["a"], 120)
        text(e["c"] + " song", e["s"], 120)
        if e.get("dq") == 1:
            if "p" in e or "pt" in e:
                stop(f"{e['c']}: a disqualified song has no place")
        elif e.get("f") == 1:
            if "p" not in e or "pt" not in e:
                stop(f"{e['c']} was in the final, so it needs p and pt")
            number(e["c"] + " points", e["pt"], 0, 1000)
        elif "p" in e or "pt" in e or e.get("sf") not in ("S", "S1", "S2"):
            stop(f"{e['c']} was not in the final, so it needs sf and no p or pt")
        if "sf" in e:
            if e["sf"] not in ("S", "S1", "S2"):
                stop(f"{e['c']}: sf must be S, S1 or S2")
            if e.get("dq") != 1:
                if ("sp" in e) != ("spt" in e):
                    stop(f"{e['c']} needs both sp and spt, or neither while they are not published")
                if "spt" in e:
                    number(e["c"] + " semi-final points", e["spt"], 0, 1000)
        elif "sp" in e or "spt" in e:
            stop(f"{e['c']} has a semi-final place but no semi-final")
        clean.append(e)
    if len({e["c"] for e in clean}) != len(clean):
        stop("a country is in the list twice")
    final = [e for e in clean if e.get("f") == 1 and e.get("dq") != 1]
    if len(final) < 8:
        stop("a final has at least 8 songs")
    places("Final", final, "p", "pt")
    if final and max(final, key=lambda e: e["pt"])["pt"] != next(e for e in final if e["p"] == 1)["pt"]:
        stop("the winner does not have the most points")
    for z in ("S", "S1", "S2"):
        semi = [e for e in clean if e.get("sf") == z and (e.get("dq") != 1 or "sp" in e)]
        placed = [e for e in semi if "sp" in e]
        if placed and len(placed) != len(semi):
            stop(f"{z}: some countries have a place and others do not")
        if placed:
            places(z, placed, "sp", "spt")
            through = [e["sp"] for e in placed if e.get("f") == 1]
            if through and max(through) != len(through):
                print(f"NOTE: {z}: the countries that went through are not simply the first {len(through)}")

    # The same final, read separately from another site.
    urls = new["sources"]
    if not isinstance(urls, list) or not 2 <= len(urls) <= 6 or len({host(u) for u in urls}) < 2:
        stop("sources must be 2 to 6 addresses on at least two different sites")
    second = new["second"]
    if not isinstance(second, dict) or set(second) != {"url", "final"} or second["url"] not in urls:
        stop('second must be {"url": one of the sources, "final": {"Country": [place, points], ...}}')
    if second["final"] != {e["c"]: [e["p"], e["pt"]] for e in final}:
        mine = {e["c"]: [e["p"], e["pt"]] for e in final}
        off = [c for c in set(mine) | set(second["final"]) if mine.get(c) != second["final"].get(c)]
        stop("the two sites disagree about: " + ", ".join(sorted(off)[:8]))

    book["contests"].append({k: new[k] for k in ("series", "year", "date", "city", "country")} | {"entries": clean})
    book["next"] = [n for n in book["next"] if n is not due] + [
        {"series": new["series"], "year": new["year"] + 1, "city": "", "country": "", "when": "", "date": "", "note": OPEN}]
    book["lineups"] = [l for l in book.get("lineups", []) if (l["series"], l["year"]) != (new["series"], new["year"])]
    for u in urls:
        s = {"name": f"{host(u)}: {NAMES[new['series']]} {new['year']}", "url": u}
        if s not in book["sources"]:
            book["sources"].append(s)
    save(book)
    w = next(e for e in final if e["p"] == 1)
    print(f"SAVED {new['series']} {new['year']}: {len(clean)} songs, won by {w['c']} with {w['pt']} points")


def ahead(path):
    new, book = load(path), load(OUT)
    if new == []:
        save(book)
        print("SAVED: looked today, nothing new")
        return
    keys = {"series", "year", "city", "country", "when", "date", "note", "sources"}
    if not isinstance(new, dict) or set(new) != keys or new["series"] not in NAMES:
        stop("needs exactly these keys: " + " ".join(sorted(keys)) + ". An empty list [] means nothing has changed")
    old = next((n for n in book["next"] if n["series"] == new["series"]), None)
    if old and new["year"] != old["year"]:
        stop(f"the year must stay {old['year']} until that contest has been held")
    if (new["city"] == "") != (new["country"] == ""):
        stop("city and country go together")
    if new["city"]:
        text("city", new["city"], 40)
        country(new["country"], [new["country"]] if new["series"] == "asia" else ())
    elif old and old["city"]:
        stop("a host that was announced is only replaced by another host")
    if new["date"]:
        d = day(new["date"])
        if d.year != new["year"]:
            stop("the date is not in that year")
        if new["when"] != f"{d.day} {d:%B %Y}":
            stop(f"when must be \"{d.day} {d:%B %Y}\"")
    elif new["when"]:
        text("when", new["when"], 40)
    text("note", new["note"], 160)
    if not isinstance(new["sources"], list) or not 1 <= len(new["sources"]) <= 4:
        stop("sources must be 1 to 4 addresses")
    for u in new["sources"]:
        if re.search(r"(^|\.)(fandom|facebook|instagram|tiktok|twitter|x|reddit|youtube)\.com$", host(u)):
            stop("social media is not enough as a source")
    kept = {k: new[k] for k in ("series", "year", "city", "country", "when", "date", "note")}
    book["next"] = [n for n in book["next"] if n is not old] + [kept]
    save(book)
    print("SAVED", json.dumps(kept, ensure_ascii=False))


if __name__ == "__main__":
    a = sys.argv[1:]
    if a == ["todo"]:
        todo()
    elif len(a) == 2 and a[0] in ("add", "next", "lineup", "through"):
        {"add": add, "next": ahead, "lineup": lineup, "through": through}[a[0]](a[1])
    else:
        print(__doc__)
        sys.exit(2)
