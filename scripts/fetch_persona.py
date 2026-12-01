"""Build eval personas from freely licensed Wikimedia Commons photos.

Used by the eval workflow (see eval/README.md), in two steps:

  1. Download candidates for curation, with each file's description, GPS, author and licence:
       python scripts/fetch_persona.py candidates "Category:Toa Payoh" --match "14-05-2024"
     -> eval/personas/_candidates/<slug>/NN.jpg + metadata.json

  2. Build a persona from a curated manifest (eval/manifests/<name>.json):
       python scripts/fetch_persona.py build eval/manifests/toa-payoh.json
     -> eval/personas/<name>/01.jpg ... + truth.json + ATTRIBUTION.md

Manifest format:
  {"name": "toa-payoh", "home": "Blk ..., Lorong 8 Toa Payoh, Singapore",
   "files": ["File:Toa Payoh 14-05-2024(11).jpg", ...]}      # in posting order

Photos are CC-licensed; ATTRIBUTION.md records author and licence for each, which the licences
require if they are shown publicly (for example in the demo video).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

import httpx

API = "https://commons.wikimedia.org/w/api.php"
UA = {"User-Agent": "doxx-check-eval/1.0 (hackathon privacy research; https://github.com/Zhanrock/doxx-check)"}
ROOT = Path(__file__).resolve().parent.parent
WIDTH = 1600


def _clean(html: str) -> str:
    return re.sub(r"<[^>]+>", "", html or "").strip()


def _info(pages: dict) -> list:
    out = []
    for p in pages.values():
        ii = (p.get("imageinfo") or [{}])[0]
        md = ii.get("extmetadata", {})
        val = lambda k: _clean(md.get(k, {}).get("value", ""))
        out.append({
            "title": p["title"],
            "url": ii.get("thumburl") or ii.get("url"),
            "page": ii.get("descriptionurl"),
            "description": val("ImageDescription")[:300],
            "date": val("DateTimeOriginal"),
            "gps": [val("GPSLatitude"), val("GPSLongitude")] if val("GPSLatitude") else None,
            "author": val("Artist"),
            "license": val("LicenseShortName"),
            "license_url": val("LicenseUrl"),
        })
    return out


def _query(client: httpx.Client, **params) -> list:
    params.update(action="query", format="json", prop="imageinfo", iiprop="url|extmetadata", iiurlwidth=WIDTH)
    items, cont = [], {}
    while True:
        r = client.get(API, params={**params, **cont}, headers=UA, timeout=60)
        r.raise_for_status()
        j = r.json()
        items += _info(j.get("query", {}).get("pages", {}))
        if "continue" not in j:
            return items
        cont = j["continue"]


def _download(client: httpx.Client, url: str, dest: Path) -> None:
    for attempt in range(3):
        r = client.get(url, headers=UA, timeout=120, follow_redirects=True)
        if r.status_code == 200:
            dest.write_bytes(r.content)
            return
        time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"download failed ({r.status_code}): {url}")


def candidates(category: str, match: str) -> None:
    slug = re.sub(r"[^a-z0-9]+", "-", (category.split(":", 1)[-1] + " " + match).lower()).strip("-")
    out = ROOT / "eval" / "personas" / "_candidates" / slug
    out.mkdir(parents=True, exist_ok=True)
    with httpx.Client() as c:
        items = _query(c, generator="categorymembers", gcmtitle=category, gcmtype="file", gcmlimit=200)
        items = [i for i in items if match.lower() in i["title"].lower() and i["url"]]
        items.sort(key=lambda i: [int(n) if n.isdigit() else n for n in re.split(r"(\d+)", i["title"])])
        for n, it in enumerate(items, 1):
            it["local"] = f"{n:02d}.jpg"
            _download(c, it["url"], out / it["local"])
            print(f"{it['local']}  {it['title']}  gps={it['gps']}")
    (out / "metadata.json").write_text(json.dumps(items, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\n{len(items)} candidates in {out}")


def build(manifest: str) -> None:
    m = json.loads(Path(manifest).read_text(encoding="utf-8"))
    out = ROOT / "eval" / "personas" / m["name"]
    out.mkdir(parents=True, exist_ok=True)
    with httpx.Client() as c:
        items = _query(c, titles="|".join(m["files"]))
        by_title = {i["title"].replace("_", " "): i for i in items}
        credits = [f"# Photo credits: {m['name']}", "",
                   "All photos from Wikimedia Commons; used for privacy-testing under their licences.", ""]
        names = []
        for n, title in enumerate(m["files"], 1):
            it = by_title.get(title.replace("_", " "))
            if not it or not it["url"]:
                sys.exit(f"Not found on Commons: {title}")
            name = f"{n:02d}.jpg"
            _download(c, it["url"], out / name)
            names.append(name)
            credits.append(f"- {name}: [{title}]({it['page']}) by {it['author'] or 'unknown'}, "
                           f"{it['license']} ({it['license_url']})")
            print(name, title)
    (out / "truth.json").write_text(json.dumps({"home": m["home"], "order": names}, indent=2), encoding="utf-8")
    (out / "ATTRIBUTION.md").write_text("\n".join(credits) + "\n", encoding="utf-8")
    print(f"\nPersona ready: {out}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("candidates")
    a.add_argument("category")
    a.add_argument("--match", default="")
    b = sub.add_parser("build")
    b.add_argument("manifest")
    args = ap.parse_args()
    candidates(args.category, args.match) if args.cmd == "candidates" else build(args.manifest)
