#!/usr/bin/env python3
"""KINETO-FLEX kurzus letöltő – a kineto_gyujto.js által mentett kineto_export.json alapján.

Használat:
    python kineto_letolto.py kineto_export.json D:\\Kineto             (vagy \\\\NAS\\video\\Kineto)
    python kineto_letolto.py kineto_export.json D:\\Kineto --max 2160  (4K, ahol van; kb. 4× akkora)
    python kineto_letolto.py kineto_export.json D:\\Kineto --max 720   (helytakarékos)
    python kineto_letolto.py kineto_export.json D:\\Kineto --eredeti   (a feltöltött eredeti fájl, legnagyobb)

A kurzus szerkezetét követi:
    <cél>/<Kurzus címe>/NN - <szekció>/NN - <lecke>.mp4          videó (alapból 1080p)
                                       NN - <lecke>.jpg          borítókép
                                       NN - <lecke>.info.json    metaadat (azonosító, szekció, hossz, sorrend)
                                       NN - <lecke>.html         olvasnivaló lecke (képekkel)
                                       <eredeti név>.pdf         letölthető PDF-ek
    <cél>/<Kurzus címe>/_kepek/      a leckék képei
    <cél>/<Kurzus címe>/kurzus.json  a teljes szerkezet (ebből lesz később az adatbázis is)
    <cél>/<Kurzus címe>/index.html   helyi kurzuslejátszó: szekciók, leckék sorrendben, lassítás, A–B ismétlés
A videók a Wistia nyilvános, nem lejáró linkjeiről jönnek, ffmpeg nem kell. A már letöltött fájlokat
kihagyja, a félbeszakadtat folytatja, így bármikor újra futtatható (pl. a kurzus bővülése után új exporttal).
Kell hozzá: Python 3.9+.
"""
import argparse, base64, hashlib, json, re, sys, time, urllib.parse, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/158.0 Safari/537.36"
REF = "https://courses.kineto-flex.com/"
MP4_TYPES = ("hd_mp4_video", "md_mp4_video", "mp4_video", "iphone_video")
META_KEYS = ("id", "type", "title", "subtitle", "description", "duration", "sourceId", "videoType", "optional")


def safe(name: str, maxlen: int = 90) -> str:
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", name or "").replace("—", "-").replace("–", "-")
    name = re.sub(r"\s+", " ", name).strip(" .")
    return name[:maxlen].rstrip(" .") or "nevtelen"


def http_get(url: str, timeout=60) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Referer": REF})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def wistia_info(sid: str):
    try:
        m = json.loads(http_get(f"https://fast.wistia.com/embed/medias/{sid}.json"))["media"]
        return {"hashedId": m.get("hashedId"), "duration": m.get("duration"),
                "assets": [{k: a.get(k) for k in ("type", "display_name", "width", "height", "size", "url")}
                           | {"name": a.get("display_name")} for a in m.get("assets", []) if a.get("url")]}
    except Exception as e:
        print(f"  Wistia-adat hiba ({sid}): {e}")
        return None


def pick_asset(w: dict, max_h: int, original: bool):
    assets = (w or {}).get("assets") or []
    if original:
        o = [a for a in assets if a.get("type") == "original"]
        if o:
            return o[0]
    mp4 = [a for a in assets if a.get("type") in MP4_TYPES and (a.get("height") or 0) <= max_h]
    if mp4:
        return max(mp4, key=lambda a: ((a.get("height") or 0), a.get("size") or 0))
    o = [a for a in assets if a.get("type") == "original"]
    if o:
        return o[0]
    any_mp4 = [a for a in assets if a.get("type") in MP4_TYPES]
    return min(any_mp4, key=lambda a: a.get("height") or 0) if any_mp4 else None


def download(url: str, dest: Path, expect: int = 0) -> bool:
    """Letöltés .part fájlba, megszakadt letöltés folytatásával (Range)."""
    tmp = dest.with_name(dest.name + ".part")
    for attempt in range(4):
        have = tmp.stat().st_size if tmp.exists() else 0
        if expect and have >= expect:
            break
        headers = {"User-Agent": UA, "Referer": REF}
        if have:
            headers["Range"] = f"bytes={have}-"
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60) as r:
                mode = "ab" if have and r.status == 206 else "wb"
                total = expect or (int(r.headers.get("Content-Length") or 0) + (have if mode == "ab" else 0))
                done = have if mode == "ab" else 0
                t0, last = time.time(), 0
                with open(tmp, mode) as f:
                    while True:
                        chunk = r.read(1 << 20)
                        if not chunk:
                            break
                        f.write(chunk); done += len(chunk)
                        if time.time() - last > 1:
                            last = time.time()
                            spd = (done - have) / max(0.1, last - t0) / 1e6
                            pct = f"{done * 100 // total}%" if total else f"{done // 1_000_000} MB"
                            print(f"\r  {pct}  {spd:.1f} MB/s   ", end="", flush=True)
                print("\r" + " " * 40 + "\r", end="")
            if not expect or tmp.stat().st_size >= expect:
                break
        except Exception as e:
            print(f"\n  hálózati hiba ({e}), újrapróbálom…")
            time.sleep(3 * (attempt + 1))
    if tmp.exists() and tmp.stat().st_size > 10_000 and (not expect or tmp.stat().st_size >= expect):
        tmp.replace(dest)
        return True
    return False


def img_name(url: str) -> str:
    ext = Path(urllib.parse.urlparse(url).path).suffix.lower()
    if ext not in (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg"):
        ext = ".jpg"
    return hashlib.sha1(url.encode()).hexdigest()[:16] + ext


def save_images(html: str, urls, img_dir: Path, prefix: str) -> str:
    for u in urls or []:
        name = img_name(u)
        p = img_dir / name
        if not p.exists():
            try:
                p.write_bytes(http_get(u))
            except Exception as e:
                print(f"  kép hiba: {e}")
                continue
        html = html.replace(f'src="{u}"', f'src="{prefix}{name}"')
    return html


EBOOK_PAGE = """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>{title}</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>body{{max-width:860px;margin:30px auto;padding:0 20px;font:18px/1.6 system-ui,"Segoe UI",sans-serif;background:#15151a;color:#eee}}
img{{max-width:100%;border-radius:8px}}a{{color:#7fc6ff}}h1,h2,h3{{line-height:1.25}}</style></head>
<body><p><a href="../index.html">← Kurzus</a></p>{body}</body></html>"""


def existing_by_id(course_dir: Path) -> dict:
    out = {}
    for info in course_dir.rglob("*.info.json"):
        try:
            out[json.loads(info.read_text(encoding="utf-8")).get("id")] = info
        except Exception:
            pass
    return out


def move_old(old_info: Path, new_base: Path):
    ob = old_info.name[: -len(".info.json")]
    for ext in (".mp4", ".jpg", ".html", ".info.json"):
        src = old_info.with_name(ob + ext)
        dst = new_base.with_name(new_base.name + ext)
        if src.exists() and not dst.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            src.rename(dst)
    print(f"  áthelyezve: {old_info.parent.name}/{ob} -> {new_base.parent.name}/{new_base.name}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("export"); ap.add_argument("cel")
    ap.add_argument("--max", type=int, default=1080, help="max. felbontás (pl. 720, 1080, 2160)")
    ap.add_argument("--eredeti", action="store_true", help="az eredeti feltöltött fájl (legjobb minőség, legnagyobb)")
    ap.add_argument("--csak-szoveg", action="store_true", help="csak a szerkezet, olvasnivalók, PDF-ek és képek, videó nélkül")
    a = ap.parse_args()

    data = json.loads(Path(a.export).read_text(encoding="utf-8"))
    course = data["course"]
    root = Path(a.cel)
    cdir = root / safe(course["title"])
    img_dir = cdir / "_kepek"
    img_dir.mkdir(parents=True, exist_ok=True)
    known = existing_by_id(cdir)

    if course.get("image"):
        p = img_dir / ("kurzus_" + img_name(course["image"]))
        if not p.exists():
            try:
                p.write_bytes(http_get(course["image"]))
            except Exception:
                pass
        if p.exists():
            course["imageFile"] = p.relative_to(cdir).as_posix()

    units_all = [u for s in data["sections"] for u in s["units"]]
    nvid = sum(1 for u in units_all if u["type"] == "ivideo")
    print(f"{course['title']}: {len(data['sections'])} szekció, {len(units_all)} lecke, {nvid} videó → {cdir}"
          f" ({'eredeti' if a.eredeti else f'max {a.max}p'})")

    ok = skip = fail = 0
    failed, out_sections, vi = [], [], 0
    for si, s in enumerate(data["sections"], 1):
        sdir = cdir / f"{si:02d} - {safe(s['title'], 80)}"
        sdir.mkdir(exist_ok=True)
        osec = {k: s.get(k) for k in ("id", "title", "description")} | {"folder": sdir.relative_to(cdir).as_posix(), "units": []}
        for ui, u in enumerate(s["units"], 1):
            base = sdir / f"{ui:02d} - {safe(u.get('title'))}"
            meta = {k: u.get(k) for k in META_KEYS} | {"section": s["title"], "sectionIndex": si, "index": ui,
                                                       "course": course["title"]}
            ou = {k: u.get(k) for k in ("id", "type", "title", "subtitle", "duration", "optional", "questionsCount")}
            info = base.with_name(base.name + ".info.json")
            if u["id"] in known and known[u["id"]] != info and not info.exists():
                move_old(known[u["id"]], base)

            if u["type"] == "ivideo":
                vi += 1
                mp4, jpg = base.with_name(base.name + ".mp4"), base.with_name(base.name + ".jpg")
                w = u.get("wistia") or (wistia_info(u["sourceId"]) if u.get("sourceId") else None)
                still = next((x for x in (w or {}).get("assets", []) if x.get("type") == "still_image"), None)
                if still and not jpg.exists():
                    try:
                        jpg.write_bytes(http_get(still["url"]))
                    except Exception as e:
                        print(f"  borítókép hiba: {e}")
                if mp4.exists():
                    skip += 1
                elif a.csak_szoveg:
                    pass
                else:
                    asset = pick_asset(w, a.max, a.eredeti)
                    if not asset:
                        fail += 1; failed.append(u["title"]); print(f"[{vi}/{nvid}] nincs letölthető változat: {u['title']}")
                    else:
                        print(f"[{vi}/{nvid}] {sdir.name}/{base.name}  ({asset.get('name') or asset.get('height')}, "
                              f"{(asset.get('size') or 0) / 1e6:.0f} MB)")
                        if download(asset["url"], mp4, asset.get("size") or 0):
                            ok += 1; meta["quality"] = asset.get("name")
                        else:
                            fail += 1; failed.append(u["title"]); print("  HIBA – futtasd újra, onnan folytatja.")
                if info.exists() and "quality" not in meta:
                    try:
                        meta["quality"] = json.loads(info.read_text(encoding="utf-8")).get("quality")
                    except Exception:
                        pass
                info.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
                ou.update(file=mp4.relative_to(cdir).as_posix() if mp4.exists() else None,
                          thumb=jpg.relative_to(cdir).as_posix() if jpg.exists() else None,
                          description=u.get("description") or "")

            elif u["type"] in ("pbEbook", "ebook"):
                body = u.get("html") or ""
                body_idx = save_images(body, u.get("images"), img_dir, "_kepek/")
                body_page = body_idx.replace('src="_kepek/', 'src="../_kepek/')
                html = base.with_name(base.name + ".html")
                html.write_text(EBOOK_PAGE.format(title=u.get("title", ""), body=body_page), encoding="utf-8")
                info.write_text(json.dumps(meta | {"text": u.get("text")}, ensure_ascii=False, indent=1), encoding="utf-8")
                ou.update(page=html.relative_to(cdir).as_posix(), html=body_idx, readTime=u.get("readTime"))

            elif u["type"] == "pdf":
                name = safe(Path(u.get("pdfName") or "dokumentum.pdf").stem) + ".pdf"
                pdf = sdir / name
                if u.get("pdfBase64") and not pdf.exists():
                    pdf.write_bytes(base64.b64decode(u["pdfBase64"]))
                ou.update(file=pdf.relative_to(cdir).as_posix() if pdf.exists() else None, pdfName=name)
                if not pdf.exists():
                    print(f"  PDF hiányzik az exportból: {u.get('title')} – futtasd újra a gyűjtőt.")

            else:
                ou["note"] = "Önértékelő kérdőív – csak az oldalon tölthető ki." if u["type"] == "newSurvey" \
                    else "Ez a lecketípus nincs letöltve."
            osec["units"].append(ou)
        out_sections.append(osec)

    lib = {"source": data.get("source"), "site": data.get("site"), "exportedAt": data.get("exportedAt"),
           "course": course, "sections": out_sections}
    (cdir / "kurzus.json").write_text(json.dumps(lib, ensure_ascii=False, indent=1), encoding="utf-8")
    tpl = (HERE / "kineto_index.html").read_text(encoding="utf-8")
    (cdir / "index.html").write_text(tpl.replace("/*__DATA__*/null", json.dumps(lib, ensure_ascii=False).replace("</", "<\\/")),
                                     encoding="utf-8")
    print(f"\nKész: {cdir / 'index.html'}\nVideó – új: {ok}, már megvolt: {skip}, hiba: {fail}"
          + (f" ({', '.join(failed[:20])})" if failed else ""))


if __name__ == "__main__":
    main()
