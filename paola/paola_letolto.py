#!/usr/bin/env python3
"""PAOLA PILATES letöltő – a paola_gyujto.js által mentett paola_export.json alapján.

Használat:
    python paola_letolto.py paola_export.json D:\\Paola            (vagy \\\\NAS\\video\\Paola)
    python paola_letolto.py paola_export.json D:\\Paola --lang en  (csak angol; 'it' = csak olasz)
    python paola_letolto.py paola_export.json D:\\Paola --max 720  (felbontás korlát, helytakarékos)

Minden videóhoz:
    <cél>/<English|Italiano>/<ID> - <cím>.mp4        (alapból a legjobb minőség, 1080p)
    <cél>/<English|Italiano>/<ID> - <cím>.jpg        (borítókép)
    <cél>/<English|Italiano>/<ID> - <cím>.info.json  (leírás, kategóriák, szint, gyűjtemények)
Ezen felül az oldal szerkezete: <cél>/_kepek/ (gyűjtemény-borítók), és a végén frissíti a
<cél>/library.json és <cél>/index.html fájlt: a főoldal és a hubok sorai, kategóriák, gyűjtemények
(programok) a videók sorrendjével, szöveges oldalak – helyi, böngészhető tükör, relatív utakkal.
A már letöltött videókat kihagyja, így bármikor újra futtatható. A lejárt linkű videókat
kihagyja és a végén szól: ilyenkor futtasd újra a gyűjtőt, majd ezt.
Kell hozzá: Python 3.8+ és ffmpeg (a PATH-ban, vagy az imageio-ffmpeg csomagból).
"""
import argparse, json, os, re, shutil, subprocess, sys, tempfile, time, urllib.parse, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/158.0 Safari/537.36"
REF = "https://studio.paolapilates.com/"
HEADERS = f"Referer: {REF}\r\nOrigin: https://studio.paolapilates.com\r\nUser-Agent: {UA}\r\n"
LANG_DIR = {"en": "English", "it": "Italiano"}
META_KEYS = ("code", "slug", "title", "description", "lang", "level", "mins", "duration", "categories",
             "collections", "sections", "poster")
FFMPEG = "ffmpeg"
FFPROBE = None


def find_ffmpeg():
    """Rendszer ffmpeg, ennek hiányában az imageio-ffmpeg csomagban lévő (a repó requirements.txt-je telepíti)."""
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def safe(name: str, maxlen: int = 90) -> str:
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", name or "").replace("—", "-").replace("–", "-")
    name = re.sub(r"\s+", " ", name).strip(" .")
    return name[:maxlen].rstrip(" .") or "nevtelen"


def http_get(url: str, timeout=30) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Referer": REF, "Origin": REF.rstrip("/")})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def pick_variant(master_url: str, max_h: int):
    """A mester-playlistből a max_h-nál nem nagyobb legjobb videó + (ha külön van) a hangsáv URL-je."""
    text = http_get(master_url).decode("utf-8", "replace")
    lines = [l.strip() for l in text.splitlines()]
    audio = {}
    for l in lines:
        if l.startswith("#EXT-X-MEDIA:") and "TYPE=AUDIO" in l:
            g = re.search(r'GROUP-ID="([^"]+)"', l); u = re.search(r'URI="([^"]+)"', l)
            if g and u and (g.group(1) not in audio or "DEFAULT=YES" in l):
                audio[g.group(1)] = urllib.parse.urljoin(master_url, u.group(1))
    variants = []
    for i, l in enumerate(lines):
        if l.startswith("#EXT-X-STREAM-INF:"):
            res = re.search(r"RESOLUTION=(\d+)x(\d+)", l); bw = re.search(r"[^-]BANDWIDTH=(\d+)", l)
            ag = re.search(r'AUDIO="([^"]+)"', l)
            uri = next((x for x in lines[i + 1:] if x and not x.startswith("#")), None)
            if uri:
                variants.append((int(res.group(2)) if res else 0, int(bw.group(1)) if bw else 0,
                                 urllib.parse.urljoin(master_url, uri), audio.get(ag.group(1)) if ag else None))
    if not variants:
        return master_url, None, None
    ok = [v for v in variants if v[0] <= max_h] or [min(variants)]
    best = max(ok)
    return best[2], best[3], best[0]


def chapters_of(v: dict) -> list:
    out = []
    for s in v.get("sections") or []:
        if not isinstance(s, dict):
            continue
        start = next((s[k] for k in ("start", "startTime", "start_time", "time", "from") if k in s), None)
        title = next((s[k] for k in ("title", "name", "label") if k in s), None)
        try:
            out.append((float(start), str(title or "")))
        except (TypeError, ValueError):
            pass
    return sorted(out)


def ffmetadata(v: dict) -> str:
    esc = lambda s: re.sub(r"([=;#\\\n])", r"\\\1", str(s or ""))
    lines = [";FFMETADATA1", f"title={esc(v.get('title'))}", f"comment={esc(v.get('description'))}",
             f"genre={esc(', '.join(c['name'] for c in v.get('categories') or []))}"]
    ch = chapters_of(v)
    for i, (start, name) in enumerate(ch):
        s = int(start * 1000)
        e = int(ch[i + 1][0] * 1000) if i + 1 < len(ch) else s + 60000
        if e > s:
            lines += ["[CHAPTER]", "TIMEBASE=1/1000", f"START={s}", f"END={e}", f"title={esc(name)}"]
    return "\n".join(lines) + "\n"


def download_video(v: dict, dest: Path, max_h: int) -> bool:
    try:
        vurl, aurl, h = pick_variant(v["hls"], max_h)
    except Exception as e:
        print(f"  playlist hiba: {e}")
        return False
    tmp = dest.with_name(dest.stem + ".part.mp4")
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as mf:
        mf.write(ffmetadata(v)); meta_path = mf.name
    cmd = [FFMPEG, "-hide_banner", "-loglevel", "error", "-stats", "-y", "-headers", HEADERS, "-i", vurl]
    if aurl:
        cmd += ["-headers", HEADERS, "-i", aurl]
    cmd += ["-i", meta_path]
    mi = 2 if aurl else 1
    cmd += ["-map", "0:v:0", "-map", "1:a:0" if aurl else "0:a:0?", "-map_metadata", str(mi), "-map_chapters", str(mi),
            "-c", "copy", "-bsf:a", "aac_adtstoasc", "-movflags", "+faststart", str(tmp)]
    print(f"  {h or '?'}p")
    try:
        r = subprocess.run(cmd)
    finally:
        os.unlink(meta_path)
    if r.returncode == 0 and tmp.exists() and tmp.stat().st_size > 100_000:
        tmp.replace(dest)
        return True
    if tmp.exists():
        tmp.unlink()
    return False


def probe_duration(p: Path):
    if not FFPROBE:
        return None
    try:
        out = subprocess.run([FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                             capture_output=True, text=True, timeout=60).stdout.strip()
        return round(float(out)) if out else None
    except Exception:
        return None


def write_library(root: Path):
    site = {}
    if (root / "site.json").exists():
        try:
            site = json.loads((root / "site.json").read_text(encoding="utf-8"))
        except Exception:
            site = {}
    ctitle = {c["slug"]: c.get("title") for c in site.get("collections", [])}
    vids = []
    for info in sorted(root.rglob("*.info.json")):
        try:
            v = json.loads(info.read_text(encoding="utf-8"))
        except Exception:
            continue
        base = info.name[: -len(".info.json")]
        mp4 = info.with_name(base + ".mp4")
        if not mp4.exists():
            continue
        jpg = info.with_name(base + ".jpg")
        cats = [c["name"] for c in v.get("categories") or []]
        lvl_re = re.compile(r"^(level|livello)\s*\d", re.I)
        topical = [c for c in cats if not lvl_re.match(c) and c.lower() not in ("new", "novità", "collections")]
        v.update({
            "file": mp4.relative_to(root).as_posix(),
            "thumbFile": jpg.relative_to(root).as_posix() if jpg.exists() else None,
            "theme": topical[0] if topical else LANG_DIR.get(v.get("lang"), ""),
            "series": ctitle.get((v.get("collections") or [None])[0]),
            "collectionTitles": [ctitle.get(c, c) for c in v.get("collections") or []],
            "types": topical,
            "format": (v.get("lang") or "").upper(),
            "mins": v.get("mins") or (round(v["duration"] / 60) if v.get("duration") else None),
        })
        vids.append(v)
    vids.sort(key=lambda x: (x.get("lang") or "", x.get("title") or ""))
    data = {"videos": vids, **site}
    (root / "library.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tpl = (HERE / "paola_index.html").read_text(encoding="utf-8")
    html = tpl.replace("/*__DATA__*/null", json.dumps(data, ensure_ascii=False).replace("</", "<\\/"))
    (root / "index.html").write_text(html, encoding="utf-8")
    print(f"Könyvtár frissítve: {root / 'index.html'} ({len(vids)} videó)")


def save_site(data: dict, root: Path):
    """Az oldal szerkezete (tokenek nélkül) + gyűjtemény-borítók a _kepek mappába."""
    if "site" not in data:
        return
    img_dir = root / "_kepek"; img_dir.mkdir(exist_ok=True)
    cols = []
    for c in data.get("collections", []):
        c = dict(c)
        if c.get("poster"):
            dest = img_dir / f"c_{safe(c['slug'].rsplit('/', 1)[-1], 80)}.jpg"
            if not dest.exists():
                try:
                    dest.write_bytes(http_get(c["poster"]))
                except Exception as e:
                    print(f"  borító hiba ({c.get('title')}): {e}")
            if dest.exists():
                c["posterFile"] = dest.relative_to(root).as_posix()
        cols.append(c)
    site = dict(data["site"], collections=cols, programSlugs=data.get("programSlugs", {}),
                exportedAt=data.get("exportedAt"))
    (root / "site.json").write_text(json.dumps(site, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Oldalszerkezet mentve: {len(site.get('categories', {}))} kategória, {len(cols)} gyűjtemény, "
          f"{len(site.get('hubs', []))} hub, {len(site.get('pages', []))} szöveges oldal")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("export"); ap.add_argument("cel")
    ap.add_argument("--lang", choices=["en", "it", "all"], default="all")
    ap.add_argument("--max", type=int, default=1080, help="max. felbontás (pl. 720)")
    a = ap.parse_args()
    global FFMPEG, FFPROBE
    FFMPEG = find_ffmpeg()
    if not FFMPEG:
        sys.exit("Nem találom az ffmpeg-et. Futtasd egyszer a start_web.bat-ot (telepíti), vagy: pip install imageio-ffmpeg")
    FFPROBE = shutil.which("ffprobe")
    data = json.loads(Path(a.export).read_text(encoding="utf-8"))
    root = Path(a.cel); root.mkdir(parents=True, exist_ok=True)
    save_site(data, root)
    vids = [v for v in data["videos"] if a.lang == "all" or v.get("lang") == a.lang]
    print(f"{len(vids)} videó az exportban ({a.lang}), max {a.max}p → {root}")
    ok = skip = fail = expired = 0
    failed = []
    for i, v in enumerate(vids, 1):
        folder = root / LANG_DIR.get(v.get("lang"), "Egyéb")
        folder.mkdir(parents=True, exist_ok=True)
        base = f"{v['code']} - {safe(v['title'])}"
        mp4, jpg, info = folder / f"{base}.mp4", folder / f"{base}.jpg", folder / f"{base}.info.json"
        if not mp4.exists():  # korábban más címmel mentett ugyanilyen azonosítójú videó: átnevezés újratöltés helyett
            for old in folder.glob(f"{v['code']} - *.mp4"):
                if old.name.endswith(".part.mp4"):
                    continue
                ob = old.name[: -len(".mp4")]
                for ext in (".mp4", ".jpg", ".info.json"):
                    src = folder / f"{ob}{ext}"
                    if src.exists() and not (folder / f"{base}{ext}").exists():
                        src.rename(folder / f"{base}{ext}")
                print(f"  átnevezve: {ob} -> {base}")
                break
        meta = {k: v.get(k) for k in META_KEYS}
        if info.exists():  # korábban mért hossz megtartása
            try:
                old = json.loads(info.read_text(encoding="utf-8"))
                meta["duration"] = meta.get("duration") or old.get("duration")
            except Exception:
                pass
        if v.get("poster") and not jpg.exists():
            try:
                jpg.write_bytes(http_get(v["poster"]))
            except Exception as e:
                print(f"  borítókép hiba: {e}")
        if mp4.exists():
            skip += 1
            info.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
            continue
        if not v.get("hls"):
            fail += 1; failed.append(v["code"]); continue
        if v.get("hlsExp") and time.time() > v["hlsExp"] - 120:
            expired += 1; continue
        print(f"[{i}/{len(vids)}] {LANG_DIR.get(v.get('lang'), '')}/{base}")
        if download_video(v, mp4, a.max):
            ok += 1
            meta["duration"] = meta.get("duration") or probe_duration(mp4)
        else:
            fail += 1; failed.append(v["code"])
            print("  HIBA – ha 403, lejárt a link: futtasd újra a gyűjtőt, majd ezt.")
        info.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    write_library(root)
    print(f"\nKész. Új: {ok}, már megvolt: {skip}, hiba: {fail}, lejárt link: {expired}"
          + (f" (hibás: {', '.join(failed[:30])})" if failed else ""))
    if expired:
        print("Lejárt linkek: futtasd újra a gyűjtőt a böngészőben, majd ezt a letöltőt – onnan folytatja.")


if __name__ == "__main__":
    main()
