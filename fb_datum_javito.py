#!/usr/bin/env python3
"""Dátum nélkül letöltött Facebook-videók utólagos javítása.

A „0000-00-00 - Facebook [AZONOSÍTÓ].mp4” nevű fájlokhoz újra lekérdezi a Facebookot (videót NEM tölt le),
és ugyanazzal a logikával, amit a letöltő is használ, kitölti a dátumot (ha az oldal nem adja: a CDN-link
korából becsüli, ±1 nap) és a címet (ha a Facebook csak „Facebook”-ot ad: a leírás első sora). Utána
átnevezi a fájlt és a mellette lévő azonos nevű kísérőfájlokat, és frissíti a metaadatok.csv-t (a hiányzó videókhoz új sort ír: leírás, hossz, nézettség stb.).

Alapból csak kiírja, mit csinálna. Az átnevezéshez add meg a --vegrehajt kapcsolót.

  python fb_datum_javito.py "C:\\Users\\...\\YouTube letöltések" --browser firefox
  python fb_datum_javito.py "C:\\Users\\...\\YouTube letöltések" --browser firefox --vegrehajt
"""

from __future__ import annotations

import argparse
import csv
import random
import re
import sys
import time
from pathlib import Path

import yt_dlp
from yt_dlp.postprocessor.metadataparser import MetadataParserPP

from shorts_downloader import (BROWSERS, DEFAULT_TEMPLATE, Downloader, FB_GENERIC_TITLE, FB_TITLE_STATS, TRAILING_HASHTAGS,
                               _FbDatePP, default_output_dir)

# „0000-00-00 - <cím> [<számjegyes azonosító>].<kiterjesztés>” – csak a Facebook számjegyes azonosítói
UNDATED = re.compile(r"^0000-00-00 - .* \[(?P<id>\d{6,})\]\.(?P<ext>mp4|webm|mkv|m4a|mp3)$", re.I)
# a fájlnév-sablon csatornamappa és almappa nélküli része (ugyanaz, mint letöltéskor)
NAME_TEMPLATE = DEFAULT_TEMPLATE.split("{kind}/", 1)[1]
META_FILE = "metaadatok.csv"


def find_undated(root: Path) -> list[Path]:
    return sorted(p for p in root.rglob("0000-00-00 - *") if p.is_file() and UNDATED.match(p.name))


def video_url(path: Path, vid: str) -> str:
    if path.parent.name.lower() == "reels":
        return f"https://www.facebook.com/reel/{vid}"
    return f"https://www.facebook.com/watch/?v={vid}"


def build_ydl(args) -> yt_dlp.YoutubeDL:
    opts = {
        "skip_download": True,
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "windowsfilenames": True,
        "outtmpl": NAME_TEMPLATE,
        "sleep_interval_requests": 1,
        "postprocessors": [{
            "key": "MetadataParser",
            "when": "pre_process",
            "actions": [(MetadataParserPP.interpretter, "%(title)s\n%(description)s", FB_GENERIC_TITLE),
                        (MetadataParserPP.replacer, "title", FB_TITLE_STATS, r"\1"),
                        (MetadataParserPP.replacer, "title", TRAILING_HASHTAGS, "")],
        }],
    }
    if args.cookies:
        opts["cookiefile"] = args.cookies
    elif args.browser:
        opts["cookiesfrombrowser"] = (args.browser,)
    ydl = yt_dlp.YoutubeDL(opts)
    ydl.add_post_processor(_FbDatePP(), when="pre_process")
    return ydl


def new_name(ydl: yt_dlp.YoutubeDL, info: dict, ext: str) -> str:
    info = dict(info, ext=ext)
    return Path(ydl.prepare_filename(info)).name


def siblings(path: Path) -> list[Path]:
    """A videó mellett lévő, azonos nevű kísérőfájlok (pl. .info.json, .jpg, .webp)."""
    stem = path.name[: -len(path.suffix)]
    return [p for p in path.parent.iterdir() if p != path and p.is_file() and p.name.startswith(stem + ".")]


def meta_row(info: dict) -> list:
    """Ugyanazok az oszlopok, amiket a letöltő ír a metaadatok.csv-be."""
    return [
        info.get("id") or "", info.get("webpage_url") or "", info.get("channel") or info.get("uploader") or "",
        info.get("upload_date") or "", info.get("duration") or "", info.get("view_count") or "",
        info.get("like_count") or "", info.get("title") or "", info.get("description") or "",
        ", ".join(info.get("tags") or []), ", ".join(info.get("categories") or []), "letöltésre kerül",
    ]


def update_csv(root: Path, fixes: dict[str, list]) -> tuple[int, int]:
    """A metaadatok.csv meglévő soraiban kitölti a dátumot és a címet; a hiányzó videókhoz új sort ír."""
    path = root / META_FILE
    if not fixes:
        return 0, 0
    rows: list[list] = []
    if path.exists():
        with open(path, encoding="utf-8-sig", newline="") as fh:
            rows = list(csv.reader(fh))
    if not rows:
        rows = [list(Downloader.META_COLUMNS)]
    head = rows[0]
    try:
        i_id, i_date, i_title = head.index("azonosito"), head.index("feltoltve"), head.index("cim")
    except ValueError:
        return 0, 0
    changed = 0
    seen = set()
    for row in rows[1:]:
        if len(row) > max(i_id, i_date, i_title) and row[i_id] in fixes:
            seen.add(row[i_id])
            new = fixes[row[i_id]]
            date, title = new[3], new[7]
            if not row[i_date]:
                row[i_date] = date
            if row[i_title] in ("", "Facebook", "NA"):
                row[i_title] = title
            changed += 1
    added = [fixes[v] for v in fixes if v not in seen]
    rows += added
    if changed or added:
        backup = path.with_name(path.stem + "_mentes.csv")
        if path.exists() and not backup.exists():
            backup.write_bytes(path.read_bytes())
        with open(path, "w", encoding="utf-8-sig", newline="") as fh:
            csv.writer(fh).writerows(rows)
    return changed, len(added)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Dátum nélküli (0000-00-00) Facebook-videók átnevezése.")
    ap.add_argument("folder", nargs="?", default=str(default_output_dir()), help="a letöltések mappája")
    ap.add_argument("--browser", choices=BROWSERS, help="a Facebookra belépett böngésző sütijei (ajánlott: firefox)")
    ap.add_argument("--cookies", help="cookies.txt fájl a böngésző helyett")
    ap.add_argument("--vegrehajt", action="store_true", help="tényleg nevezze át (nélküle csak kiírja a tervet)")
    ap.add_argument("--max", type=int, default=0, help="legfeljebb ennyi fájlt dolgozzon fel (0 = mindet)")
    args = ap.parse_args(argv)

    root = Path(args.folder)
    files = find_undated(root)
    if args.max:
        files = files[: args.max]
    print(f"{len(files)} dátum nélküli Facebook-fájl a(z) {root} mappában.")
    if not args.vegrehajt:
        print("Próbafutás: csak kiírom a tervet. Az átnevezéshez futtasd újra a --vegrehajt kapcsolóval.")

    ydl = build_ydl(args)
    fixes: dict[str, list] = {}
    ok = no_date = failed = 0
    for n, path in enumerate(files, 1):
        m = UNDATED.match(path.name)
        vid, ext = m["id"], m["ext"]
        url = video_url(path, vid)
        try:
            info = ydl.extract_info(url, download=False)
        except Exception as exc:  # egy hibás videó ne állítsa meg a többit
            failed += 1
            print(f"[{n}/{len(files)}] ✖ {path.name}: {str(exc).splitlines()[0][:200]}")
            continue
        info["id"] = vid  # a fájlban lévő azonosító marad (a megosztott linkek néha másikat adnak)
        target = path.with_name(new_name(ydl, info, ext))
        if target.name.startswith("0000-00-00"):
            no_date += 1
        if target == path:
            print(f"[{n}/{len(files)}] = {path.name} (nincs mit javítani)")
            continue
        if target.exists():
            failed += 1
            print(f"[{n}/{len(files)}] ✖ {path.name}: már létezik {target.name}")
            continue
        print(f"[{n}/{len(files)}] {path.parent.parent.name}\\{path.parent.name}\\{path.name}\n      -> {target.name}")
        fixes[vid] = meta_row(info)
        if args.vegrehajt:
            old_stem, new_stem = path.name[: -len(path.suffix)], target.name[: -len(target.suffix)]
            for side in siblings(path):
                side.rename(side.with_name(new_stem + side.name[len(old_stem):]))
            path.rename(target)
        ok += 1
        time.sleep(random.uniform(2, 5))  # kímélet: a Facebook gyorsan letilt

    print(f"\nKész: {ok} {'átnevezve' if args.vegrehajt else 'átnevezhető'}, ebből {no_date} továbbra is dátum "
          f"nélkül (a Facebook semmit sem adott), {failed} hiba.")
    if args.vegrehajt:
        changed, added = update_csv(root, fixes)
        if changed or added:
            print(f"metaadatok.csv: {changed} sor frissítve, {added} új sor (az eredeti mentése: metaadatok_mentes.csv).")
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
