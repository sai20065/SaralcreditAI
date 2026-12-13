"""
Replace the *generated* trade photos in test_fixtures with REAL, freely-licensed
photographs from Wikimedia Commons (no paid API). Certificates, bills, CSVs and
PDFs stay synthetic — those must never be real records.

Each downloaded image's licence + author + source URL is recorded in a per-folder
CREDITS.md. Images are generic stock illustrating the *trade*, not the fictional
named business. Run:  python scripts/fetch_real_photos.py
"""
from __future__ import annotations
import json, re, time, urllib.parse, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "test_fixtures"
UA = "SaralcreditAI-demo-fixtures/1.0 (educational hackathon demo; contact via project)"
API = "https://commons.wikimedia.org/w/api.php"

# folder-name (fid prefix) -> search queries for that trade
MSME_QUERIES = {
    "KA-BLR-0412": ["tailor shop india", "sewing machine tailor", "tailoring workshop", "garment stitching india"],
    "KA-BLR-0388": ["kirana store india", "grocery shop india", "provision store india", "indian general store"],
    "KA-BLR-0401": ["street food cart india", "chaat stall india", "indian street food vendor", "food stall india"],
    "KA-BLR-0377": ["carpentry workshop", "woodworking workshop", "carpenter india", "furniture workshop"],
    "KA-MYS-0520": ["handloom weaving india", "handloom loom", "saree weaving india", "indian weaver loom"],
}
BANK_QUERIES = ["bank branch india", "bank building india", "indian bank office"]

OK_LICENSE = re.compile(r"(cc[\s-]?by|cc[\s-]?by[\s-]?sa|cc0|public domain|pd-)", re.I)


_last = [0.0]
def _throttle(gap=1.6):
    dt = time.time() - _last[0]
    if dt < gap:
        time.sleep(gap - dt)
    _last[0] = time.time()


def _get(params: dict) -> dict:
    url = API + "?" + urllib.parse.urlencode(params)
    for attempt in range(5):
        _throttle()
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < 4:
                time.sleep(4 * (attempt + 1)); continue
            raise
    return {}


def search_files(query: str, limit: int = 12) -> list[str]:
    d = _get({"action": "query", "list": "search", "srsearch": query,
              "srnamespace": 6, "srlimit": limit, "format": "json"})
    return [x["title"] for x in d.get("query", {}).get("search", [])]


def file_info(title: str) -> dict | None:
    d = _get({"action": "query", "titles": title, "prop": "imageinfo",
              "iiprop": "url|extmetadata|mime|size", "iiurlwidth": 1280, "format": "json"})
    pages = d.get("query", {}).get("pages", {})
    for _, pg in pages.items():
        ii = (pg.get("imageinfo") or [None])[0]
        if not ii:
            return None
        mime = ii.get("mime", "")
        if mime not in ("image/jpeg", "image/png"):
            return None
        meta = ii.get("extmetadata", {})
        lic = (meta.get("LicenseShortName", {}) or {}).get("value", "")
        if not OK_LICENSE.search(lic):
            return None
        artist = re.sub("<[^>]+>", "", (meta.get("Artist", {}) or {}).get("value", "")).strip() or "Unknown"
        return {
            "title": title,
            "url": ii.get("thumburl") or ii.get("url"),
            "ext": "jpg" if mime == "image/jpeg" else "png",
            "license": lic,
            "artist": artist[:120],
            "descurl": ii.get("descriptionurl", ""),
        }
    return None


def download(url: str, dest: Path) -> bool:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=60) as r:
            data = r.read()
        if len(data) < 6000:          # skip tiny/placeholder
            return False
        dest.write_bytes(data)
        return True
    except Exception as e:
        print("   download failed:", repr(e)[:90])
        return False


def pick(queries: list[str], want: int) -> list[dict]:
    seen, out = set(), []
    for q in queries:
        if len(out) >= want:
            break
        try:
            titles = search_files(q)
        except Exception as e:
            print("   search failed:", repr(e)[:90]); continue
        for t in titles:
            if len(out) >= want or t in seen:
                continue
            seen.add(t)
            try:
                info = file_info(t)
            except Exception:
                info = None
            if info and info["url"]:
                out.append(info)
    return out


def write_credits(folder: Path, items: list[dict]):
    lines = ["# Photo credits\n",
             "Real photographs below are from Wikimedia Commons under the licence shown.",
             "They are generic stock illustrating the trade — NOT the fictional business named",
             "in this folder. Certificates, bills, ledgers and PDFs here remain synthetic.\n"]
    for it in items:
        lines.append(f"- **{it['saved']}** — {it['license']} — by {it['artist']}\n  {it['descurl']}")
    (folder / "CREDITS.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def clear_generated_trade_images(images: Path):
    # remove generated trade photos (NOT the bills subfolder) so real ones take their place
    for f in images.glob("*.jpg"):
        f.unlink()
    for f in images.glob("*.png"):
        f.unlink()


def main():
    total = 0
    print("MSME trade photos (real, Wikimedia Commons)")
    for d in sorted((ROOT / "msmes").iterdir()):
        fid = d.name.split("_")[0]
        q = MSME_QUERIES.get(fid)
        if not q:
            continue
        imgs = d / "images"
        picks = pick(q, want=6)
        if not picks:
            print(f"  {fid}: no licensed images found, keeping generated"); continue
        clear_generated_trade_images(imgs)
        saved = []
        for i, info in enumerate(picks):
            name = f"{i+1:02d}_{fid}_photo.{info['ext']}"
            if download(info["url"], imgs / name):
                info["saved"] = f"images/{name}"; saved.append(info); total += 1
        write_credits(d, saved)
        print(f"  {fid}: {len(saved)} real photos")

    print("Bank branch photos (real, Wikimedia Commons)")
    bank_pool = pick(BANK_QUERIES, want=10)
    for j, d in enumerate(sorted((ROOT / "banks").iterdir())):
        imgs = d / "images"
        # keep the generated licence/empanelment pngs; replace branch jpgs with real photos
        for f in imgs.glob("*.jpg"):
            f.unlink()
        saved = []
        two = bank_pool[(j * 2) % max(1, len(bank_pool)): (j * 2) % max(1, len(bank_pool)) + 2] or bank_pool[:2]
        for i, info in enumerate(two):
            name = f"{i+1:02d}_branch_photo.{info['ext']}"
            if download(info["url"], imgs / name):
                info["saved"] = f"images/{name}"; saved.append(info); total += 1
        write_credits(d, saved)
        print(f"  {d.name.split('_')[0]}: {len(saved)} real photos")

    print(f"\nDownloaded {total} real, licensed photos.")


if __name__ == "__main__":
    main()
