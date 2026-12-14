#!/usr/bin/env python3
"""Build the steno course for the device from Typey Type's lesson data.

The lessons live in didoesdigital/typey-type-data (GPL-2.0), not in this
repository: this script downloads them at a pinned commit and writes a compact
copy to apps/steno/data/ (git-ignored), which the .deb ships together with the
data's licence and where it came from.

  tools/build_data.py                 download (cached in .cache/) and build
  tools/build_data.py --src DIR       build from a checkout of typey-type-data

Output, read by flipsteno.course without parsing any Typey Type format:
  data/index.json    every lesson: id, title, category, subcategory, words,
                     where its records are in lessons.bin, the suggested next
  data/lessons.bin   per lesson, zlib of "word<TAB>stroke<LF>" records
  data/LICENSE       the data's GPL-2.0 licence
  data/SOURCE.txt    where the data came from (repository and commit)
"""

import argparse
import io
import json
import os
import re
import shutil
import sys
import tarfile
import urllib.request
import zlib

REPO = "didoesdigital/typey-type-data"
COMMIT = "02e890e1740c5be41b9d519f719f1c6cc7aea788"      # 2026-04-15
URL = "https://codeload.github.com/%s/tar.gz/%s" % (REPO, COMMIT)

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
OUT = os.path.join(APP, "data")
CACHE = os.path.join(APP, ".cache")

LINE = re.compile(r"^'(.*)': (\S+)$")
# Lessons are listed in this order in the browser (Typey Type's own order).
CATEGORIES = ("Fundamentals", "Drills", "Collections", "Stories")


def fetch():
    """The data at COMMIT, unpacked in .cache/ (downloaded once)."""
    root = os.path.join(CACHE, "typey-type-data-" + COMMIT)
    if os.path.isdir(os.path.join(root, "lessons")):
        return root
    os.makedirs(CACHE, exist_ok=True)
    print("downloading %s @ %s" % (REPO, COMMIT[:10]))
    with urllib.request.urlopen(URL, timeout=120) as r:
        blob = r.read()
    with tarfile.open(fileobj=io.BytesIO(blob), mode="r:gz") as t:
        want = [m for m in t.getmembers()
                if m.isfile() and ("/lessons/" in m.name or m.name.count("/") == 1)
                and not m.name.endswith(".html")]
        for m in want:
            name = m.name.split("/", 1)[1]
            if ".." in name.split("/") or name.startswith("/"):
                continue
            dest = os.path.join(root, name)
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            with t.extractfile(m) as src, open(dest, "wb") as f:
                f.write(src.read())
    return root


def read_lesson(path):
    """([(word, stroke)], lines skipped, {setting: value}) from a Typey Type
    lesson.txt: a title line, a blank, the records, maybe settings lines."""
    with open(path, encoding="utf-8") as f:
        lines = f.read().split("\n")
    out, bad, opts = [], 0, {}
    for ln in lines[2:]:
        if not ln.strip():
            continue
        key, eq, val = ln.partition("=")
        if eq and key in ("warning_message", "ignore_characters"):
            opts[key] = val.strip("'")         # lesson settings, kept in the index
            continue
        m = LINE.match(ln)
        if not m or "\t" in m.group(1):
            bad += 1
            continue
        out.append((m.group(1), m.group(2)))
    return out, bad, opts


def build(src):
    with open(os.path.join(src, "lessons", "lessonIndex.json"), encoding="utf-8") as f:
        index = json.load(f)
    tmp = OUT + ".tmp"
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp)
    lessons, offset, total, skipped = [], 0, 0, 0
    order = {c: i for i, c in enumerate(CATEGORIES)}
    with open(os.path.join(tmp, "lessons.bin"), "wb") as blob:
        for n, e in enumerate(index):
            path = os.path.join(src, "lessons", e["path"].lstrip("/"))
            assert os.path.isfile(path), "missing lesson: " + e["path"]
            words, bad, opts = read_lesson(path)
            assert words, "no words in " + e["path"]
            skipped += bad
            data = zlib.compress("".join("%s\t%s\n" % w for w in words).encode("utf-8"), 9)
            blob.write(data)
            lid = e["path"].strip("/").rsplit("/lesson.txt", 1)[0]
            nxt = (e.get("suggestedNext") or "").strip("/").rsplit("/lesson.txt", 1)[0]
            lessons.append({
                "id": lid, "title": e["title"], "sub": e.get("subtitle") or "",
                "cat": e["category"], "subcat": e.get("subcategory") or "",
                "n": len(words), "warn": opts.get("warning_message", ""),
                "ignore": opts.get("ignore_characters", ""), "at": offset, "len": len(data), "next": nxt,
                "_k": (order.get(e["category"], 99), n),
            })
            offset += len(data)
            total += len(words)
    lessons.sort(key=lambda d: d.pop("_k"))
    meta = {"source": "https://github.com/%s/tree/%s" % (REPO, COMMIT), "commit": COMMIT,
            "lessons": lessons}
    with open(os.path.join(tmp, "index.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, separators=(",", ":"))
    shutil.copy(os.path.join(src, "LICENSE"), os.path.join(tmp, "LICENSE"))
    with open(os.path.join(tmp, "SOURCE.txt"), "w") as f:
        f.write("Lessons from Typey Type for Stenographers by Di Does Digital (DiDoesDigital),\n"
                "https://didoesdigital.com/typey-type\n\n"
                "Source: https://github.com/%s at commit %s\n"
                "Licence: GPL-2.0 (see LICENSE). Converted unchanged to a compact format\n"
                "(word<TAB>stroke per line, zlib per lesson) by apps/steno/tools/build_data.py\n"
                "in https://github.com/theuncancelable/cardputerzero\n" % (REPO, COMMIT))
    shutil.rmtree(OUT, ignore_errors=True)
    os.replace(tmp, OUT)
    print("%d lessons, %d words, %d KB (%d lines skipped)"
          % (len(lessons), total, offset // 1024, skipped))
    return len(lessons)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", help="a checkout of typey-type-data (default: download it)")
    args = ap.parse_args()
    n = build(args.src or fetch())
    return 0 if n else 1


if __name__ == "__main__":
    sys.exit(main())
