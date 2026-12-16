#!/usr/bin/env python3
"""
sync-shelf.py — publish the Mac app's shelf to the public site.

Reads Armarium.app's own localStorage, looks each book up in Open Library for a
cover, a description and a cover-derived spine colour, and writes the result
into index.html between the SEED markers. Then: ./publish.sh

Your ratings, marginalia, page counts, dates and titles are never overwritten —
only cover / blurb / tint / year are added. Enrichment is cached in
.shelf-cache.json so re-running is fast and does not hammer the API.

    ./sync-shelf.py              # sync and show what matched
    ./sync-shelf.py --refresh    # ignore the cache and look everything up again
    ./sync-shelf.py --dry-run    # show what would change, write nothing
"""

import io
import json
import os
import pathlib
import re
import sqlite3
import sys
import time
import urllib.parse
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent
INDEX = HERE / "index.html"
CACHE = HERE / ".shelf-cache.json"
OWNER = "Elijah Shriner"
WEBKIT = pathlib.Path.home() / "Library/WebKit/com.elijahshriner.armarium"
OL = "https://openlibrary.org"
UA = "Armarium-shelf-sync/1.0"

REFRESH = "--refresh" in sys.argv
DRY = "--dry-run" in sys.argv


def get(url, as_json=True, tries=3):
    for n in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=25) as r:
                raw = r.read()
            return json.loads(raw) if as_json else raw
        except Exception as e:
            if n == tries - 1:
                print(f"    ! {type(e).__name__} on {url[:70]}")
                return None
            time.sleep(1.5 * (n + 1))


# ---------------------------------------------------------------- the Mac app

def read_mac_store():
    """Pull the armarium.v1 blob straight out of WKWebView's localStorage."""
    dbs = list(WEBKIT.rglob("localstorage.sqlite3"))
    if not dbs:
        sys.exit(f"No Armarium store under {WEBKIT}. Has the app ever run?")
    db = max(dbs, key=lambda p: p.stat().st_mtime)
    tmp = HERE / ".shelf-read.sqlite3"
    tmp.write_bytes(db.read_bytes())          # copy: the app may hold a lock
    try:
        con = sqlite3.connect(tmp)
        for key, val in con.execute("select key, value from ItemTable"):
            if "armarium" not in str(key):
                continue
            s = val.decode("utf-16-le") if isinstance(val, bytes) else val
            return json.loads(s)
        sys.exit("Found the store but no armarium.v1 key in it.")
    finally:
        con.close()
        tmp.unlink(missing_ok=True)


# ------------------------------------------------------------- Open Library

def is_latin(s):
    return not re.search(r"[^\u0000-ɏḀ-ỿ\s\W\d]", s or "")


def clean_blurb(s):
    if isinstance(s, dict):
        s = s.get("value", "")
    t = str(s or "")
    t = re.split(r"\n\s*-{4,}\s*\n", t)[0]
    t = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", t)
    t = re.sub(r"\[([^\]]+)\]\[[^\]]*\]", r"\1", t)
    t = re.sub(r"^\s*\[\d+\]:.*$", "", t, flags=re.M)
    t = re.sub(r"\(\s*\)", "", t).replace("\r", "")
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r"\n{3,}", "\n\n", t).strip()
    if len(t) > 1100:
        cut = t[:1100]
        stop = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
        t = cut[: stop + 1] if stop > 500 else cut.strip() + "…"
    return t


def as_cloth(rgb):
    """Same clamp as the page's asCloth(): dyed bookcloth, dark enough for gilt."""
    import colorsys
    r, g, b = [v / 255 for v in rgb]
    h, l, s = colorsys.rgb_to_hls(r, g, b)
    s = min(.60, max(.16, s * 1.2))
    l = min(.33, max(.16, l * .62))
    r, g, b = colorsys.hls_to_rgb(h, l, s)
    return [round(r * 255), round(g * 255), round(b * 255)]


def cover_tint(cover_id):
    """Average the jacket's ink, skipping paper-white and print-black."""
    if not cover_id:
        return None
    raw = get(f"https://covers.openlibrary.org/b/id/{cover_id}-M.jpg", as_json=False)
    if not raw:
        return None
    try:
        from PIL import Image
        im = Image.open(io.BytesIO(raw)).convert("RGB").resize((26, 26))
    except Exception:
        return None
    tot = [0, 0, 0]
    n = 0
    for R, G, B in im.getdata():
        mx, mn = max(R, G, B), min(R, G, B)
        if mx > 236 and mn > 222:      # paper
            continue
        if mx < 26:                    # print
            continue
        tot[0] += R; tot[1] += G; tot[2] += B; n += 1
    if not n:
        return None
    return as_cloth([round(v / n) for v in tot])


def norm(s):
    s = re.sub(r"[^a-z0-9 ]", " ", (s or "").lower())
    s = re.sub(r"^(the|a|an) ", "", s.strip())
    return re.sub(r"\s+", " ", s).strip()


def ratio(a, b):
    from difflib import SequenceMatcher
    return SequenceMatcher(None, a, b).ratio()


def score(book, doc):
    """Fuzzy, so a typed title still matches ('Barttleby' finds 'Bartleby'),
    and long enough to reject the anthologies Open Library loves to return."""
    bt, dt = norm(book.get("title")), norm(doc.get("title"))
    if not bt or not dt:
        return 0
    # the best of whole-title similarity and "doc title starts with my title",
    # so "Fear and Trembling" still matches "Fear and trembling, and, The..."
    r = ratio(bt, dt)
    if dt.startswith(bt) or bt.startswith(dt):
        r = max(r, .92)
    pts = 100 * r

    ba = norm(book.get("author"))
    authors = [norm(a) for a in (doc.get("author_name") or [])]
    if ba and authors:
        best_a = max(ratio(ba, a) for a in authors)
        last = ba.split()[-1] if ba.split() else ""
        if last and any(last in a for a in authors):
            best_a = max(best_a, .9)       # surname alone is a strong signal
        pts += 55 * best_a
    # an anthology whose title dwarfs the book's is almost never the book
    if len(dt) > len(bt) * 2.2:
        pts -= 45
    if doc.get("cover_i"):
        pts += 12
    # Open Library carries thin stub records beside the canonical one. A work
    # with many editions is the record everyone else uses — and the one that
    # actually has a jacket scanned.
    ec = doc.get("edition_count") or 0
    pts += min(16, (ec ** .5) * 2)
    return pts


FIELDS = ("key,title,author_name,author_key,first_publish_year,edition_count,"
          "number_of_pages_median,cover_i,editions,editions.title,editions.language")


def search(q):
    url = f"{OL}/search.json?q={urllib.parse.quote(q)}&limit=10&fields={FIELDS}"
    d = get(url)
    return (d or {}).get("docs") or []


def cover_score(book, doc):
    """Scoring for the cover hunt only: judge mostly by title, because the
    record that actually has a jacket is often filed under a translator, an
    editor, or the author's name in another script ('Πλάτων' for Plato)."""
    if not doc.get("cover_i"):
        return 0
    title = (book.get("title") or "")
    short = re.split(r"[:;(]", title)[0].strip()
    bts = [t for t in {norm(title), norm(short)} if t]
    dt = norm(doc.get("title"))
    if not dt or not bts:
        return 0
    r = max(ratio(bt, dt) for bt in bts)
    if any(dt in bt or bt in dt for bt in bts):
        r = max(r, .90)
    author = norm(book.get("author"))
    surname = author.split()[-1] if author else ""
    authors = [norm(a) for a in (doc.get("author_name") or [])]
    named = bool(surname) and any(surname in a for a in authors)
    # A weak title needs the author's name to vouch for it; a near-exact title
    # can stand on its own, since that is how the Greek-titled Plato gets in.
    if r < .6 or (r < .85 and not named):
        return 0
    pts = 100 * r + (35 if named else 0)
    pts += min(14, ((doc.get("edition_count") or 0) ** .5) * 2)
    return pts


def hunt_cover(book, primary_title):
    """Last resort for a book whose own work record has no jacket anywhere:
    find a different record of the same book that does, and borrow only its
    cover. Eli's title and author are never touched."""
    title = (book.get("title") or "").strip()
    author = (book.get("author") or "").strip()
    short = re.split(r"[:;(]", title)[0].strip()
    surname = author.split()[-1] if author else ""

    # Compound names get split by hand and joined by cataloguers — "Harper
    # Collins" is filed as "HarperCollins", and the space alone loses the match.
    w = short.split()
    joined = [" ".join(w[:i] + [w[i] + w[i + 1]] + w[i + 2:]) for i in range(len(w) - 1)]

    best, best_pts = None, 0
    seen = set()
    for q in ([f"{short} {author}", f'title:"{short}"', f"{author} {short}",
               f"{primary_title} {surname}".strip(), short]
              + [f'title:"{j}"' for j in joined]):
        q = " ".join(q.split())
        if not q or q in seen:
            continue
        seen.add(q)
        for d in search(q):
            p = cover_score(book, d)
            if p > best_pts:
                best, best_pts = d, p
        if best_pts >= 130:
            break
    return best


def lookup(book):
    """Find the best catalogue match, trying progressively looser queries."""
    title = (book.get("title") or "").strip()
    author = (book.get("author") or "").strip()
    short = re.split(r"[:;(]", title)[0].strip()      # drop a long subtitle
    surname = author.split()[-1] if author else ""

    # A ladder, precise first. Open Library's plain relevance is poor for famous
    # books — "The Screwtape Letters C.S. Lewis" returns study guides and a stage
    # adaptation but not the book — so a fielded query goes first. The author-only
    # rung is what rescues a mistyped title: the catalogue does no fuzzy matching
    # of its own, but a surname does, and the scorer recognises the work.
    ladder = []
    if surname:
        ladder.append(f'title:"{short}" AND author:"{surname}"')
    ladder += [f'title:"{short}"', f"{title} {author}", short]
    if author:
        ladder.append(f'author:"{author}"')

    tried, best, best_pts = [], None, 0
    for q in ladder:
        q = " ".join(q.split())
        if not q or q in tried:
            continue
        tried.append(q)
        for d in search(q):
            p = score(book, d)
            if p > best_pts:
                best, best_pts = d, p
        if best_pts >= 140:            # a confident title+author agreement
            break
    if not best or best_pts < 80:
        return None

    title = best.get("title") or ""
    ed = ((best.get("editions") or {}).get("docs") or [None])[0]
    if ed and ed.get("title") and not is_latin(title) and is_latin(ed["title"]):
        title = ed["title"]

    cover_id = best.get("cover_i")
    blurb = ""
    if best.get("key"):
        w = get(f"{OL}{best['key']}.json")
        if w:
            blurb = clean_blurb(w.get("description"))
        # A work record often carries no jacket even when its editions do —
        # true of patristic texts and study bibles especially. Borrow one.
        if not cover_id:
            eds = get(f"{OL}{best['key']}/editions.json?limit=40")
            for e in (eds or {}).get("entries", []):
                if e.get("covers"):
                    c = [c for c in e["covers"] if isinstance(c, int) and c > 0]
                    if c:
                        cover_id = c[0]
                        break

    borrowed = None
    if not cover_id:
        alt = hunt_cover(book, title)
        if alt:
            cover_id = alt.get("cover_i")
            borrowed = f"{alt.get('title')} — {(alt.get('author_name') or ['?'])[0]}"
            if not blurb and alt.get("key"):       # take its description too
                w2 = get(f"{OL}{alt['key']}.json")
                if w2:
                    blurb = clean_blurb(w2.get("description"))

    return {
        "olKey": best.get("key") or None,
        "coverId": cover_id,
        "cover": f"https://covers.openlibrary.org/b/id/{cover_id}-M.jpg" if cover_id else None,
        "blurb": blurb or None,
        "year": best.get("first_publish_year"),
        "tint": cover_tint(cover_id),
        "_matched": f"{title} — {(best.get('author_name') or ['?'])[0]}"
                    + (f"   [cover from: {borrowed[:40]}]" if borrowed else ""),
    }


# ------------------------------------------------------------------- writing

def main():
    state = read_mac_store()
    books = state.get("books", [])
    if not books:
        sys.exit("No books in the Mac app yet — nothing to publish.")

    cache = {}
    if CACHE.exists() and not REFRESH:
        try:
            cache = json.loads(CACHE.read_text())
        except Exception:
            cache = {}

    print(f"{len(books)} volume(s) in the Mac app\n")
    enriched, hits = [], 0
    for b in books:
        key = f"{b.get('title','')}|{b.get('author','')}".lower()
        got = cache.get(key)
        if got is None:
            got = lookup(b) or {}
            cache[key] = got
            time.sleep(.4)                       # be a good citizen
        out = dict(b)
        # Eli's own record wins on every field he typed; only add what he lacks.
        for f in ("olKey", "coverId", "cover", "blurb", "year", "tint"):
            if not out.get(f) and got.get(f):
                out[f] = got[f]
        enriched.append(out)
        mark = "✓" if got.get("cover") else ("~" if got else "·")
        if got.get("cover"):
            hits += 1
        # _matched is stripped before the cache is written, so a cached hit has
        # no match line to report — say so rather than crying "no match".
        note = got.get("_matched") or (
            "already matched (cached) — run --refresh to re-look-up"
            if got.get("cover") or got.get("olKey")
            else "no match in the catalogue"
        )
        print(f"  {mark} {b.get('title','')[:34]:36} → {note[:52]}")

    for v in cache.values():
        v.pop("_matched", None) if isinstance(v, dict) else None
    for e in enriched:
        e.pop("_matched", None)

    seed = {
        "owner": OWNER,
        "synced": time.strftime("%Y-%m-%d"),
        "goal": state.get("goal", 24),
        "theme": "light",            # the public shelf opens in daylight
        "sound": False,              # no bell for a visitor who didn't ring it
        "sort": state.get("sort", "finished"),
        "remind": {"on": False, "hour": 21, "minute": 0},
        "v": 1,
        "books": enriched,
    }

    block = ("/* SEED:BEGIN */\nconst SEED=" +
             json.dumps(seed, ensure_ascii=False, indent=1) +
             ";\n/* SEED:END */")
    html = INDEX.read_text()
    if "/* SEED:BEGIN */" not in html:
        sys.exit("index.html has no SEED markers — did they get edited away?")
    new = re.sub(r"/\* SEED:BEGIN \*/.*?/\* SEED:END \*/", lambda _: block,
                 html, flags=re.S)

    print(f"\n{hits}/{len(books)} with covers · seed is {len(block)//1024} KB")
    if DRY:
        print("--dry-run: index.html not written")
        return
    INDEX.write_text(new)
    CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=1))
    print("index.html updated. Now:  ./publish.sh   (and ./deploy.sh for the Mac app)")


if __name__ == "__main__":
    main()
