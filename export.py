#!/usr/bin/env python3
"""Builds data.json from saved copies of the source collections.

    python3 export.py calendar=FILE countries=FILE ... [--check]

Give all nine collections listed in FIELDS. Each FILE holds one JSON object per line: {"id": ..., "data": {...}}.
Only the fields listed below are ever written, so notes and other text stay out.
Nothing is written, and the exit code is 1, when anything looks wrong.
"""
import datetime as dt
import json
import os
import re
import sys

FIELDS = {
    "countries": "country method status artist broadcaster method_confirmed urgent source grp artist_confirmed selection_done verified tag",
    "countryx": "country participation part_note part_short part_source hist_note hist_source verified part_tag hist_tag entries",
    "entries": "country artist title how verified source direct apple state tag",
    "songs": "country artist title writers announced released performed outcome stage source verified tag",
    "songmeta": "direct apple watch nf_short esc_short nf_flag esc_flag",
    "calendar": "date end_date date_label event time_dublin country source verified urgent superseded_by exact tag",
    "odds": "market country kind as_of source note value tag",
    "draw": "status note result source tag",
    "run": "at at_label run_kind",
}
PRIVATE = re.compile(r"\b(the user|user's|the owner|hub owner|owner's request|macbook|laptop|his phone|my phone)\b|claude\.ai|[\w.+-]+@[\w-]+\.\w+", re.I)
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data.json")


def stop(why):
    print("STOPPED, nothing written:", why)
    sys.exit(1)


def read(name, path):
    rows = {}
    with open(path, encoding="utf-8") as f:
        for n, line in enumerate(f, 1):
            line = line.strip()
            if not line.startswith("{"):
                continue
            try:
                doc = json.loads(line)
            except ValueError:
                stop(f"{name}: line {n} is not complete JSON")
            if isinstance(doc.get("data"), dict) and doc.get("id"):
                rows[doc["id"]] = doc["data"]
    return rows


def when(text):
    return dt.datetime.fromisoformat(text.replace("Z", "+00:00"))


def main():
    args = [a for a in sys.argv[1:] if a != "--check"]
    files = dict(a.split("=", 1) for a in args if "=" in a)
    files.pop("issues", None)
    if set(files) != set(FIELDS):
        stop(f"need exactly these collections: {' '.join(FIELDS)}")

    new, private = {}, []
    for name, fields in FIELDS.items():
        keep = fields.split()
        new[name] = []
        for rid, row in sorted(read(name, files[name]).items()):
            clean = {"id": rid, **{k: row[k] for k in keep if row.get(k) not in (None, "")}}
            private += [f"{name}/{rid}.{k}" for k, v in clean.items() if isinstance(v, str) and PRIVATE.search(v)]
            new[name].append(clean)
    new["issues"] = []  # the format has ten lists; the change log is private, so it stays empty
    if private:
        stop("text that may be private in " + ", ".join(private[:10]))

    ids = [r["id"] for r in new["run"]]
    if "latest" not in ids:
        stop("no 'latest' run")
    newest = max(when(r["at"]) for r in new["run"])
    if newest > dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=10):
        stop("the newest run is in the future")

    if os.path.exists(OUT):
        with open(OUT, encoding="utf-8") as f:
            old = json.load(f)
        # Rows are never deleted at the source, so a missing one means a bad read.
        for name in FIELDS:
            gone = {r["id"] for r in old[name]} - {r["id"] for r in new[name]}
            if gone:
                stop(f"{name} lost {len(gone)} rows, for example {sorted(gone)[0]}")
        if newest < max(when(r["at"]) for r in old["run"]):
            stop("this copy is older than the published one")
        if old == new:
            print("NO CHANGE")
            return
        for name in FIELDS:
            before = {r["id"]: r for r in old[name]}
            changed = sum(before.get(r["id"]) != r for r in new[name])
            if changed:
                print(f"{name}: {changed} new or changed")
    elif len(new["countries"]) < 40:
        stop("too few countries for a first file")

    if "--check" in sys.argv:
        print("CHECK ONLY, nothing written")
        return
    with open(OUT + ".tmp", "w", encoding="utf-8") as f:
        json.dump(new, f, ensure_ascii=False, indent=1)
        f.write("\n")
    os.replace(OUT + ".tmp", OUT)
    print("WROTE data.json", {k: len(v) for k, v in new.items()})


main()
