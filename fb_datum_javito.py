#!/usr/bin/env python3
"""Hiányos nevű Facebook-videók utólagos javítása.

Három esetet javít. YouTube: „2022-08-31 - August 25, 2022 [ID].mp4” (a cím csak dátum) -> a leírás első
értelmes sora lesz a cím. Facebook: „0000-00-00 - Facebook [AZONOSÍTÓ].mp4” (nincs dátum) és „2023-05-05 - Facebook [AZONOSÍTÓ].mp4”
(van dátum, de a cím csak „Facebook”). Ha a metaadatok.csv-ben megvan a videó leírása (és a dátum), helyben,
kérés nélkül adja a címet (a leírás első sora, ahogy a letöltő is). Különben letöltés NÉLKÜL újra lekérdezi a
Facebookot: a dátumot, ha az oldal nem adja, a CDN-link korából becsüli (±1 nap). A meglévő dátumot nem írja felül.
Átnevezi a fájlt és a mellette lévő azonos nevű kísérőfájlokat, és frissíti a metaadatok.csv-t (a hiányzó
videókhoz új sort ír: leírás, hossz, nézettség stb.).

Alapból csak kiírja, mit csinálna. Az átnevezéshez add meg a --vegrehajt kapcsolót. Több mappa is megadható.

  python fb_datum_javito.py "C:\\Users\\...\\YouTube letöltések" "\\\\DS218\\video\\torna\\Pilates" --browser firefox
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

# „<dátum> - <cím> [<számjegyes azonosító>].<kiterjesztés>” – csak a Facebook számjegyes azonosítói
BROKEN = re.compile(r"^(?P<date>\d{4}-\d{2}-\d{2}) - (?P<title>.*) \[(?P<id>\d{6,}|[A-Za-z0-9_-]{11})\]"
                    r"\.(?P<ext>mp4|webm|mkv|m4a|mp3)$", re.I)
GENERIC_TITLES = ("Facebook", "NA", "")
# YouTube-videó, aminek a címe csak egy dátum (pl. „August 25, 2022”, „2022.08.25”, „25/08/2022”)
_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
DATE_TITLE = re.compile(rf"^\s*(?:{_MONTH}\s+\d{{1,2}}(?:st|nd|rd|th)?,?\s+\d{{4}}|\d{{1,2}}\s+{_MONTH},?\s+\d{{4}}"
                        r"|\d{4}[-./]\s?\d{1,2}[-./]\s?\d{1,2}\.?|\d{1,2}[-./]\d{1,2}[-./]\d{2,4})\s*$", re.I)


def is_youtube_id(vid: str) -> bool:
    return not vid.isdigit()


def needs_fix(m: re.Match) -> bool:
    if is_youtube_id(m["id"]):
        return bool(DATE_TITLE.match(m["title"]))
    return m["date"] == "0000-00-00" or m["title"].strip() in GENERIC_TITLES


def yt_title_from_description(desc: str) -> str:
    """YouTube: a leírás első értelmes sora (link és csak-hashtag sor nélkül), legfeljebb 90 karakter."""
    for line in (desc or "").splitlines():
        line = re.sub(TRAILING_HASHTAGS, "", line).strip()
        if not line or "http" in line.lower() or line.startswith("#") or DATE_TITLE.match(line):
            continue
        return line[:90]
    return ""
# a fájlnév-sablon csatornamappa és almappa nélküli része (ugyanaz, mint letöltéskor)
NAME_TEMPLATE = DEFAULT_TEMPLATE.split("{kind}/", 1)[1]
META_FILE = "metaadatok.csv"


def find_broken(root: Path) -> list[Path]:
    """Dátum nélküli / csak „Facebook” címet kapott Facebook-fájlok és csak dátum címet kapott YouTube-fájlok."""
    out = []
    for p in root.rglob("* - *"):
        m = BROKEN.match(p.name)
        if m and p.is_file() and needs_fix(m):
            out.append(p)
    return sorted(out)


def video_url(path: Path, vid: str) -> str:
    if is_youtube_id(vid):
        return f"https://www.youtube.com/watch?v={vid}"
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
        "ignore_no_formats_error": True,  # csak az adatok kellenek, a formátum mindegy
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
    if not path.exists():
        return 0, 0  # ahol nincs metaadatok.csv (pl. a NAS-on), ott nem hozunk létre újat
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


def load_csv_info(root: Path) -> dict[str, dict]:
    """A metaadatok.csv-ben már meglévő adatok azonosító szerint (hogy ne kelljen a Facebookot kérdezni)."""
    try:
        with open(root / META_FILE, encoding="utf-8-sig", newline="") as fh:
            return {row["azonosito"]: row for row in csv.DictReader(fh) if row.get("azonosito")}
    except (OSError, KeyError, csv.Error):
        return {}


def title_from_description(desc: str) -> str:
    """Ugyanaz, amit a letöltő csinál, ha a Facebook csak „Facebook”-ot ad címnek: a leírás első sora."""
    m = re.match(FB_GENERIC_TITLE, "Facebook\n" + (desc or ""))
    if not m:
        return ""
    title = re.sub(FB_TITLE_STATS, r"\1", m["title"])
    return re.sub(TRAILING_HASHTAGS, "", title).strip()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Facebook-videók átnevezése, ha a dátum 0000-00-00 vagy a cím csak „Facebook”.")
    ap.add_argument("folders", nargs="*", default=[str(default_output_dir())],
                    help="a letöltések mappái (több is megadható, pl. a NAS mappája is)")
    ap.add_argument("--browser", choices=BROWSERS, help="a Facebookra belépett böngésző sütijei (ajánlott: firefox)")
    ap.add_argument("--cookies", help="cookies.txt fájl a böngésző helyett")
    ap.add_argument("--vegrehajt", action="store_true", help="tényleg nevezze át (nélküle csak kiírja a tervet)")
    ap.add_argument("--max", type=int, default=0, help="legfeljebb ennyi fájlt dolgozzon fel mappánként (0 = mindet)")
    ap.add_argument("--csak-csv", action="store_true",
                    help="ne kérdezze a Facebookot, csak a metaadatok.csv-ben lévő leírásból dolgozzon")
    args = ap.parse_args(argv)
    if not args.vegrehajt:
        print("Próbafutás: csak kiírom a tervet. Az átnevezéshez futtasd újra a --vegrehajt kapcsolóval.")
    ydl = build_ydl(args)
    failed = 0
    for folder in args.folders:
        failed += fix_folder(Path(folder), ydl, args)
    return 0 if not failed else 1


def fix_folder(root: Path, ydl: yt_dlp.YoutubeDL, args) -> int:
    files = find_broken(root)
    if args.max:
        files = files[: args.max]
    print(f"\n{len(files)} javítandó fájl (Facebook: 0000-00-00 vagy „Facebook” cím; YouTube: csak dátum a cím) "
          f"a(z) {root} mappában.")
    known = load_csv_info(root)
    fixes: dict[str, list] = {}
    ok = no_date = no_title = failed = from_csv = 0
    for n, path in enumerate(files, 1):
        m = BROKEN.match(path.name)
        vid, ext, old_date = m["id"], m["ext"], m["date"]
        row = known.get(vid) or {}
        csv_title = title_from_description(row.get("leiras", ""))
        csv_date = row.get("feltoltve", "") if re.fullmatch(r"\d{8}", row.get("feltoltve", "")) else ""
        file_date = old_date.replace("-", "") if old_date != "0000-00-00" else ""
        info = None
        if is_youtube_id(vid):
            # YouTube: a cím csak egy dátum; a leírás első sora lesz a cím, a dátum marad
            title = yt_title_from_description(row.get("leiras", ""))
            if title:
                from_csv += 1
            elif not args.csak_csv:
                try:
                    got = ydl.extract_info(video_url(path, vid), download=False, process=False)
                    title = yt_title_from_description(got.get("description") or "")
                except Exception as exc:
                    failed += 1
                    print(f"[{n}/{len(files)}] ✖ {path.name}: {str(exc).splitlines()[0][:200]}")
                    continue
                finally:
                    time.sleep(random.uniform(2, 5))
            if not title:
                print(f"[{n}/{len(files)}] – {path.name}: a leírásban sincs használható szöveg (marad)")
                continue
            info = {"id": vid, "title": title, "upload_date": file_date}
        elif csv_title and (file_date or csv_date):
            # minden megvan helyben: nincs Facebook-kérés
            info = {"id": vid, "title": csv_title, "upload_date": file_date or csv_date}
            from_csv += 1
        elif not args.csak_csv:
            try:
                info = ydl.extract_info(video_url(path, vid), download=False)
            except Exception as exc:  # egy hibás videó ne állítsa meg a többit
                failed += 1
                print(f"[{n}/{len(files)}] ✖ {path.name}: {str(exc).splitlines()[0][:200]}")
                continue
            finally:
                time.sleep(random.uniform(2, 5))  # kímélet: a Facebook gyorsan letilt
            info["id"] = vid  # a fájlban lévő azonosító marad (a megosztott linkek néha másikat adnak)
            if file_date:
                info["upload_date"] = file_date  # a meglévő dátumot nem írjuk felül (pl. becsültre)
            elif csv_date and not info.get("upload_date"):
                info["upload_date"] = csv_date
            if info.get("title") in (None, "", "Facebook", "NA") and csv_title:
                info["title"] = csv_title
        if info is None:
            print(f"[{n}/{len(files)}] – {path.name}: a metaadatok.csv-ben nincs hozzá leírás (kihagyva)")
            continue
        target = path.with_name(new_name(ydl, info, ext))
        if target == path:
            print(f"[{n}/{len(files)}] = {path.name} (a Facebook sem ad többet)")
            continue
        if target.exists():
            failed += 1
            print(f"[{n}/{len(files)}] ✖ {path.name}: már létezik {target.name}")
            continue
        if target.name.startswith("0000-00-00"):
            no_date += 1
        if BROKEN.match(target.name) and BROKEN.match(target.name)["title"].strip() in GENERIC_TITLES:
            no_title += 1
        print(f"[{n}/{len(files)}] {path.parent.name}\\{path.name}\n      -> {target.name}")
        if is_youtube_id(vid):
            pass  # a metaadatok.csv-ben a YouTube eredeti címe marad
        elif "formats" in info or vid not in known:
            fixes[vid] = meta_row(info)
        elif not row.get("feltoltve") or row.get("cim") in ("", "Facebook", "NA"):
            fixes[vid] = meta_row(dict(info, description=row.get("leiras", "")))
        if args.vegrehajt:
            old_stem, new_stem = path.name[: -len(path.suffix)], target.name[: -len(target.suffix)]
            for side in siblings(path):
                side.rename(side.with_name(new_stem + side.name[len(old_stem):]))
            path.rename(target)
        ok += 1

    print(f"Kész ({root}): {ok} {'átnevezve' if args.vegrehajt else 'átnevezhető'} ({from_csv} a metaadatok.csv "
          f"alapján, kérés nélkül); ebből {no_date} továbbra is dátum, {no_title} cím nélkül; {failed} hiba.")
    if args.vegrehajt:
        changed, added = update_csv(root, fixes)
        if changed or added:
            print(f"metaadatok.csv: {changed} sor frissítve, {added} új sor (az eredeti mentése: metaadatok_mentes.csv).")
    return failed


if __name__ == "__main__":
    sys.exit(main())
