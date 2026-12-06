"""Fetch free stock footage for the SaralcreditAI launch film.

Sources (in order): Mixkit (curated clip IDs, then keyword search), Wikimedia Commons.
Anything unsourced gets a PLACEHOLDER text file + a CREDITS.md note.

Run from launch_film/:  python scripts/fetch_footage.py
"""
import html
import re
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "assets" / "footage"
CREDITS = OUT / "CREDITS.md"
MAX_BYTES = 50 * 1024 * 1024
TIMEOUT = 60
UA = "Mozilla/5.0 (compatible; SaralFilmFetcher/1.0; +educational launch-film asset fetch)"
S = requests.Session()
S.headers.update({"User-Agent": UA})

KNOWN_TITLES = {21668: "People sitting in a hospital waiting room.", 39516: "Woman sealing documents in the office.",
                21814: "Changing a shop sign to closed.", 8768: "Young woman using smartphone app touchscreen.",
                7386: "Indian city by the river."}

MIXKIT_LICENSE = "Mixkit Free License (free for commercial/non-commercial use, no attribution required) - https://mixkit.co/license/#videoFree"

# name -> (note, curated Mixkit IDs in preference order, Mixkit search slugs, Wikimedia queries)
CLIPS = {
    "ceremony_bell":   ("SEQ 1 - bell ringing / celebration", [13868, 21907], ["bell"], ["stock exchange bell ringing"]),
    "confetti_stage":  ("SEQ 1 - confetti celebration", [39968, 22115], ["party-confetti"], ["confetti cannon"]),
    "ipo_ticker":      ("SEQ 1 - ticker board / trading", [47006, 47018, 47213], ["stock-market"], ["stock ticker board"]),
    "sewing_machine":  ("SEQ 1 - sewing needle close-up", [32429, 32375, 32428], ["sewing-machine"], ["sewing machine needle"]),
    "tailor_working":  ("SEQ 2 - Kavitha portrait", [11446, 12528, 12522], ["tailor"], ["tailor sewing India"]),
    "kirana_store":    ("SEQ 2 - Ravi portrait, small shop", [22554, 4463, 22688], ["vendor"], ["kirana store India", "small shop India"]),
    "street_food":     ("SEQ 2 - Meena portrait, street vendor", [21919, 31348, 32558], ["street-food"], ["street food India", "Indian street food vendor"]),
    "bank_queue":      ("SEQ 3 - TIME, waiting", [21668, 47985, 47990], ["waiting"], ["queue India people waiting", "bank queue"]),
    "cash_counting":   ("SEQ 3 - MONEY, hands counting notes", [18302, 18296, 24354], ["cash"], ["counting rupee notes", "Indian rupee banknotes"]),
    "rejected_stamp":  ("SEQ 3 - STRESS, stamp / paperwork", [39516, 46504, 45922], ["paperwork"], ["rubber stamp", "rejected stamp"]),
    "empty_shop":      ("SEQ 3 - HUMAN, closed shop", [21814, 3559], ["closed"], ["closed shop shutter", "shop shutter closed"]),
    "phone_app":       ("SEQ 8 - person using smartphone app", [8768, 9042, 8791], ["app"], ["smartphone app use"]),
    "document_scan":   ("SEQ 10 - scanning document / QR", [], ["qr-code", "scanner"], ["QR code scanning phone", "document scanning"]),
    "india_aerial":    ("SEQ 14 - Indian city / town", [7386, 6740, 6775], ["india-city"], ["India aerial city", "aerial view India town"]),
    "tailor_phone":    ("SEQ 13 - person on phone in workshop", [], [], ["tailor mobile phone", "workshop mobile phone India"]),
}


def log(*a):
    print(*a, flush=True)


def get(url, **kw):
    kw.setdefault("timeout", TIMEOUT)
    try:
        r = S.get(url, **kw)
    except requests.RequestException as e:
        log(f"    ! {url} -> {type(e).__name__}")
        return None
    if r.status_code != 200:
        log(f"    ! {url} -> HTTP {r.status_code}")
        return None
    return r


def download(url, dest, max_bytes=MAX_BYTES):
    """Stream to dest; abort (and delete) if larger than max_bytes. Returns True on success."""
    try:
        with S.get(url, stream=True, timeout=TIMEOUT) as r:
            if r.status_code != 200:
                log(f"    ! {url} -> HTTP {r.status_code}")
                return False
            size = int(r.headers.get("content-length") or 0)
            if size and size > max_bytes:
                log(f"    ! too large ({size/1e6:.1f} MB)")
                return False
            got = 0
            tmp = dest.with_suffix(dest.suffix + ".part")
            with open(tmp, "wb") as f:
                for chunk in r.iter_content(1 << 16):
                    got += len(chunk)
                    if got > max_bytes:
                        f.close()
                        tmp.unlink(missing_ok=True)
                        log("    ! exceeded size cap")
                        return False
                    f.write(chunk)
            tmp.replace(dest)
            return True
    except requests.RequestException as e:
        log(f"    ! download failed: {type(e).__name__}")
        return False


# ---------------------------------------------------------------- Mixkit
def mixkit_search(slug):
    r = get(f"https://mixkit.co/free-stock-video/{slug}/")
    if not r:
        return []
    out = []
    pat = (r'<img src="https://assets\.mixkit\.co/videos/(\d+)/\d+-thumb[^"]*" '
           r'class="item-grid-video-player__thumb" alt="([^"]*)"')
    for m in re.finditer(pat, r.text):
        out.append((int(m.group(1)), html.unescape(m.group(2)).strip()))
    link = {}
    for m in re.finditer(r'href="(/free-stock-video/[^"]+-(\d+)/)"', r.text):
        link[int(m.group(2))] = "https://mixkit.co" + m.group(1)
    return [(i, t, link.get(i, f"https://mixkit.co/free-stock-video/{slug}/")) for i, t in out]


def mixkit_try(vid, dest, title, page):
    for q in (720, 360):
        url = f"https://assets.mixkit.co/videos/{vid}/{vid}-{q}.mp4"
        log(f"    mixkit {vid} @{q}p")
        if download(url, dest):
            return {"source": page, "file_url": url, "license": MIXKIT_LICENSE, "title": title,
                    "origin": "Mixkit", "res": f"{q}p"}
    return None


def from_mixkit(name, dest, ids, slugs):
    known = {}
    for s in slugs:
        for i, t, p in mixkit_search(s):
            known[i] = (t, p)
    for vid in ids:
        title, page = known.get(vid, (KNOWN_TITLES.get(vid, f"Mixkit video {vid}"), None))
        if page is None:
            page = f"https://mixkit.co/free-stock-video/?id={vid}"
            # resolve title/page from a likely slug search if curated id not in the listed slugs
            for s in ("tailor", "vendor", "waiting", "closed", "paperwork", "india-city", "bell",
                      "party-confetti", "stock-market", "cash", "app", "street-food", "sewing-machine"):
                if vid in known:
                    break
                for i, t, p in mixkit_search(s):
                    known[i] = (t, p)
            title, page = known.get(vid, (title, page))
        res = mixkit_try(vid, dest, title, page)
        if res:
            return res
    return None


# ---------------------------------------------------------------- Wikimedia
WM_API = "https://commons.wikimedia.org/w/api.php"
OK_LICENSE = re.compile(r"(CC[ -]BY|CC0|Public domain|PD|GFDL)", re.I)


def from_wikimedia(name, dest_base, queries):
    for q in queries:
        log(f"    wikimedia search: {q}")
        r = get(WM_API, params={"action": "query", "list": "search", "srsearch": f"{q} filetype:video",
                                "srnamespace": 6, "srlimit": 8, "format": "json"})
        if not r:
            continue
        for hit in r.json().get("query", {}).get("search", []):
            title = hit["title"]
            ir = get(WM_API, params={"action": "query", "titles": title, "prop": "imageinfo",
                                     "iiprop": "url|size|mime|extmetadata", "format": "json"})
            if not ir:
                continue
            for page in ir.json().get("query", {}).get("pages", {}).values():
                info = (page.get("imageinfo") or [None])[0]
                if not info or not info.get("mime", "").startswith(("video/", "application/ogg")):
                    continue
                if info.get("size", 0) > MAX_BYTES:
                    log(f"    skip {title}: {info['size']/1e6:.0f} MB")
                    continue
                lic = (info.get("extmetadata", {}).get("LicenseShortName", {}) or {}).get("value", "")
                if not OK_LICENSE.search(lic):
                    log(f"    skip {title}: license '{lic}'")
                    continue
                ext = Path(info["url"]).suffix.lower() or ".webm"
                dest = dest_base.with_suffix(ext)
                log(f"    wikimedia candidate {title} ({lic})")
                if download(info["url"], dest):
                    return dest, {"source": info.get("descriptionurl", info["url"]), "file_url": info["url"],
                                  "license": lic, "title": title, "origin": "Wikimedia Commons", "res": "native"}
        time.sleep(0.5)
    return None, None


# ---------------------------------------------------------------- main
def main():
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    for name, (note, ids, slugs, wq) in CLIPS.items():
        log(f"[{name}] {note}")
        dest = OUT / f"{name}.mp4"
        meta = None
        if dest.exists() and dest.stat().st_size > 10_000:
            log("    already present; re-fetch to record metadata")
            dest.unlink()
        if ids or slugs:
            if not ids and slugs:  # keyword search only: take the first hit
                for s in slugs:
                    ids = [i for i, _, _ in mixkit_search(s)][:3]
                    if ids:
                        break
            meta = from_mixkit(name, dest, ids, slugs)
        if not meta:
            d, meta = from_wikimedia(name, dest, wq)
            if meta:
                dest = d
        if meta:
            rows.append((name, dest.name, note, meta))
            log(f"    OK  {dest.name} ({dest.stat().st_size/1e6:.1f} MB) via {meta['origin']}")
        else:
            ph = OUT / f"{name}.PLACEHOLDER.txt"
            ph.write_text(f"PLACEHOLDER - to be replaced with Remotion illustration.\nClip: {name}\nUse: {note}\n",
                          encoding="utf-8")
            rows.append((name, ph.name, note, None))
            log("    -- placeholder")

    lines = ["# Footage credits", "",
             "Generated by `scripts/fetch_footage.py`. Sources: Mixkit (free license) and Wikimedia Commons.", "",
             "| File | Use | Status | Source URL | License |", "|---|---|---|---|---|"]
    for name, fn, note, m in rows:
        if m:
            lines.append(f"| {fn} | {note} | Downloaded ({m['origin']}, {m['res']}) - \"{m['title']}\" | "
                         f"{m['source']} | {m['license']} |")
        else:
            lines.append(f"| {fn} | {note} | PLACEHOLDER - to be replaced with Remotion illustration | - | - |")
    lines += ["", "## Notes", "",
              "- Mixkit clips are the 720p renditions (all under 50 MB).",
              "- Some Mixkit matches are approximations (e.g. cash counting shows non-INR notes; india_aerial is "
              "a ground-level Indian city shot, not true aerial). Review before locking the edit.",
              "- Wikimedia clips keep their native container (.webm/.ogv) if any were fetched.", ""]
    CREDITS.write_text("\n".join(lines), encoding="utf-8")
    ok = sum(1 for r in rows if r[3])
    log(f"\nDone: {ok}/{len(rows)} downloaded, {len(rows)-ok} placeholders. Credits: {CREDITS}")


if __name__ == "__main__":
    sys.exit(main())
