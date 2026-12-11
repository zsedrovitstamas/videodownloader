#!/usr/bin/env python3
"""LEXFIT letöltő – a lexfit_gyujto.js által mentett lexfit_export.json alapján.

Használat:
    python lexfit_letolto.py lexfit_export.json  D:\\Lexfit      (vagy \\\\NAS\\video\\Lexfit)
    (az első paraméter lehet mappa is, pl. a Letöltések: ekkor a legfrissebb lexfit_export*.json-t veszi)

Minden videóhoz:
    <cél>/<Kategória>/<KÓD> - <cím>.mp4        (1080p, fejezetekkel)
    <cél>/Kihívások/<kihívás>/<NN>. nap - <KÓD> - <cím>.mp4
    <cél>/<Kategória>/<KÓD> - <cím>.jpg        (bélyegkép)
    <cél>/<Kategória>/<KÓD> - <cím>.info.json  (minden adat: szint, típus, blokkok, gyakorlatok időpontjai)
A végén frissíti: <cél>/library.json és <cél>/index.html (helyi, böngészhető könyvtár).
A már letöltött videókat kihagyja, így bármikor újra futtatható.
Kell hozzá: Python 3.8+ és ffmpeg (a PATH-ban, vagy az imageio-ffmpeg csomagból).
"""
import calendar, json, os, re, shutil, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/158.0 Safari/537.36"
HEADERS = f"Referer: https://www.lexfit.hu/\r\nOrigin: https://www.lexfit.hu\r\nUser-Agent: {UA}\r\n"


def safe(name: str, maxlen: int = 90) -> str:
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", name or "").replace("—", "-").replace("–", "-")
    name = re.sub(r"\s+", " ", name).strip(" .")
    return name[:maxlen].rstrip(" .") or "nevtelen"


def fmt_ts(sec: float) -> str:
    sec = int(sec or 0)
    return f"{sec // 60}:{sec % 60:02d}"


def chapters_of(v: dict) -> list:
    """Blokkok + gyakorlatok -> lapos fejezetlista (start mp, cím)."""
    out = []
    for b in v.get("blocks") or []:
        items = sorted(b.get("items") or [], key=lambda x: x.get("start", 0))
        if not items:
            out.append((b.get("start", 0), b.get("name", "")))
        for it in items:
            out.append((it.get("start", 0), f'{b.get("name", "")}: {it.get("name", "")}'))
    out = sorted({s: n for s, n in out}.items())
    return out


def ffmetadata(v: dict, duration: float) -> str:
    esc = lambda s: re.sub(r"([=;#\\\n])", r"\\\1", s or "")
    lines = [";FFMETADATA1", f"title={esc(v['title'])}", f"comment={esc(v.get('code',''))}",
             f"genre={esc(v.get('theme',''))}"]
    ch = chapters_of(v)
    end_total = int((duration or v.get("duration") or 0) * 1000) or None
    for i, (start, name) in enumerate(ch):
        s = int(start * 1000)
        e = int(ch[i + 1][0] * 1000) if i + 1 < len(ch) else (end_total or s + 60000)
        if e <= s:
            continue
        lines += ["[CHAPTER]", "TIMEBASE=1/1000", f"START={s}", f"END={e}", f"title={esc(name)}"]
    return "\n".join(lines) + "\n"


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


FFMPEG = "ffmpeg"
EXPIRED = {"hit": False}
NOISE = re.compile(r"Invalid NAL unit size|missing picture in access unit")


def link_exp(url: str) -> float:
    """A Mux-token lejárati ideje (unix mp), 0 ha nem olvasható."""
    try:
        import base64
        tok = re.search(r"token=([^&]+)", url).group(1).split(".")[1]
        return json.loads(base64.urlsafe_b64decode(tok + "=" * (-len(tok) % 4)))["exp"]
    except Exception:
        return 0


def download_thumb(url: str, dest: Path):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Referer": "https://www.lexfit.hu/"})
    with urllib.request.urlopen(req, timeout=30) as r, open(dest, "wb") as f:
        shutil.copyfileobj(r, f)


def download_video(v: dict, dest: Path) -> bool:
    tmp = dest.with_suffix(".part.mp4")
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as mf:
        mf.write(ffmetadata(v, v.get("duration")))
        meta_path = mf.name
    cmd = [FFMPEG, "-hide_banner", "-loglevel", "error", "-stats", "-y",
           "-headers", HEADERS, "-i", v["hls"],
           "-i", meta_path, "-map_metadata", "1", "-map_chapters", "1",
           "-c", "copy", "-movflags", "+faststart", str(tmp)]
    # alapértelmezett sávválasztás: a legnagyobb felbontású videó + hang.
    # Az ffmpeg a kisebb felbontású változatok vizsgálatakor ártalmatlan
    # "Invalid NAL unit size" / "missing picture" sorokat ír: ezeket kiszűrjük.
    try:
        r = subprocess.Popen(cmd, stderr=subprocess.PIPE)
        buf = b""
        while True:
            ch = r.stderr.read(1)
            if not ch:
                break
            buf += ch
            if ch in (b"\r", b"\n"):
                line = buf.decode("utf-8", "replace")
                buf = b""
                if NOISE.search(line):
                    continue
                if "403" in line:
                    EXPIRED["hit"] = True
                sys.stderr.write(line)
                sys.stderr.flush()
        if buf and not NOISE.search(buf.decode("utf-8", "replace")):
            sys.stderr.write(buf.decode("utf-8", "replace"))
        r.wait()
    finally:
        os.unlink(meta_path)
    if r.returncode == 0 and tmp.exists() and tmp.stat().st_size > 100_000:
        tmp.replace(dest)
        return True
    if tmp.exists():
        tmp.unlink()
    return False


def write_library(root: Path):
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
        v["file"] = mp4.relative_to(root).as_posix()
        v["thumbFile"] = jpg.relative_to(root).as_posix() if jpg.exists() else None
        v.pop("hls", None); v.pop("thumb", None)
        vids.append(v)
    vids.sort(key=lambda x: (x.get("source") == "challenge", x.get("theme") or "", x.get("code") or ""))
    struct = {"programs": [], "challenges": []}
    sp = root / "lexfit_struktura.json"
    if sp.exists():
        try:
            struct = json.loads(sp.read_text(encoding="utf-8"))
        except Exception:
            pass
    lib = {"videos": vids, "programs": struct.get("programs", []), "challenges": struct.get("challenges", []),
           "featured": struct.get("featured", [])}
    (root / "library.json").write_text(json.dumps(lib, ensure_ascii=False, indent=1), encoding="utf-8")
    tpl = (HERE / "lexfit_index.html").read_text(encoding="utf-8")
    # az adatot beágyazzuk is, így file:// alól (dupla kattintással) is működik
    html = tpl.replace("/*__DATA__*/null", json.dumps(lib, ensure_ascii=False).replace("</", "<\\/"))
    (root / "index.html").write_text(html, encoding="utf-8")
    print(f"Könyvtár frissítve: {root / 'index.html'} ({len(vids)} videó)")


def main():
    if len(sys.argv) < 3:
        print(__doc__); sys.exit(1)
    export, root = Path(sys.argv[1]), Path(sys.argv[2])
    if export.is_dir():
        cands = sorted(export.glob("lexfit_export*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        if not cands:
            sys.exit(f"Nincs lexfit_export*.json itt: {export}. Futtasd előbb a gyűjtőt a Lexfit oldalon.")
        export = cands[0]
        print(f"Export: {export.name} (mentve: {time.strftime('%Y-%m-%d %H:%M', time.localtime(export.stat().st_mtime))})")
    global FFMPEG
    FFMPEG = find_ffmpeg()
    if not FFMPEG:
        sys.exit("Nem találom az ffmpeg-et. Futtasd egyszer a start_web.bat-ot (telepíti), vagy: pip install imageio-ffmpeg")
    data = json.loads(export.read_text(encoding="utf-8"))
    age_h = (time.time() - calendar.timegm(time.strptime(data["exportedAt"][:19], "%Y-%m-%dT%H:%M:%S"))) / 3600
    if age_h > 5.5:
        print(f"Figyelem: az export {age_h:.1f} órás, a linkek kb. 6 óráig élnek. Ha hibát kapsz, futtasd újra a gyűjtőt.")
    root.mkdir(parents=True, exist_ok=True)
    if data.get("programs") or data.get("challenges"):
        (root / "lexfit_struktura.json").write_text(json.dumps(
            {"programs": data.get("programs") or [], "challenges": data.get("challenges") or [],
             "featured": data.get("featured") or []},
            ensure_ascii=False, indent=1), encoding="utf-8")
    vids = data["videos"]
    ok = skip = fail = expired = 0
    failed = []
    for i, v in enumerate(vids, 1):
        if v.get("source") == "challenge":
            folder = root / "Kihívások" / safe(v.get("challengeTitle") or v.get("challenge") or "Egyéb", 60)
            base = f"{int(v.get('day') or 0):02d}. nap - {v['code']} - {safe(v['title'], 70)}"
        else:
            folder = root / safe(v.get("theme") or "Egyéb", 40)
            base = f"{v['code']} - {safe(v['title'])}"
        folder.mkdir(parents=True, exist_ok=True)
        mp4, jpg, info = folder / f"{base}.mp4", folder / f"{base}.jpg", folder / f"{base}.info.json"
        meta = {k: v.get(k) for k in ("source", "code", "title", "theme", "series", "kind", "format", "level", "mins",
                                      "duration", "types", "phase", "blocks", "programs", "challenge",
                                      "challengeTitle", "day", "orientation", "createdAt", "updatedAt")}
        meta = {k: x for k, x in meta.items() if x is not None}
        meta["chapters"] = [{"start": s, "time": fmt_ts(s), "title": n} for s, n in chapters_of(v)]
        info.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
        if v.get("hls") and not mp4.exists() and 0 < link_exp(v["hls"]) < time.time() + 60:
            expired += 1
            continue
        if v.get("thumb") and not jpg.exists():
            try:
                download_thumb(v["thumb"], jpg)
            except Exception as e:
                if "403" in str(e) and not mp4.exists():
                    EXPIRED["hit"] = True
                print(f"  bélyegkép hiba: {e}")
        if mp4.exists():
            skip += 1
            continue
        if not v.get("hls"):
            print(f"[{i}/{len(vids)}] {v['code']} kihagyva: {v.get('error')}")
            fail += 1; failed.append(v["code"]); continue
        print(f"[{i}/{len(vids)}] {base}")
        if download_video(v, mp4):
            ok += 1
        else:
            fail += 1; failed.append(v["code"])
            if EXPIRED["hit"]:
                left = len(vids) - i
                print(f"\nLEJÁRTAK A LINKEK (403). Leállok, hátravan még kb. {left} videó.")
                print("Futtasd újra a gyűjtőt a Lexfit Videótár oldalán, majd ezt a bat-ot ugyanarra a célmappára:")
                print("a már letöltött videókat kihagyja.")
                break
            print("  HIBA – próbáld újra később; ha 403, lejárt a link: futtasd újra a gyűjtőt.")
    write_library(root)
    print(f"\nKész. Új: {ok}, már megvolt: {skip}, hiba: {fail}" + (f" ({', '.join(failed)})" if failed else ""))
    if expired:
        print(f"{expired} videó linkje már lejárt az exportban. Töltsd újra a Lexfit oldalt (F5), futtasd újra a gyűjtőt, majd ezt.")


if __name__ == "__main__":
    main()
