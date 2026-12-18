"""Forrás-adapterek a TV-s felülethez.

Minden adapter egy letöltött tárat (Lexfit, Paola, sima videómappa) alakít közös formára:

    {
      "items": {AZON: {...}},          # videók ("kind": "video") és csoportok ("kind": "group")
      "rows":  [{"title": ..., "items": [AZON, ...]}],   # a forrás oldalának sorai
      "home":  [sor-index, ...],       # ezek a sorok kerülnek a közös főoldalra
    }

Videó:  title, sub, desc, mins, thumb, file, chapters[{start, title}]
Csoport (program, kihívás, gyűjtemény): title, sub, desc, thumb, items[videó-AZON], facts[]

A "thumb" és a "file" a forrás gyökeréhez képest relatív út, "/" elválasztóval; a szerver
/m/<forrás>/<út> alatt adja ki. Így a tár bárhová költözhet (NAS), csak a gyökér változik.
Új forrástípushoz elég egy új függvény az ADAPTERS táblában.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

VIDEO_EXT = {".mp4", ".m4v", ".webm", ".mov", ".mkv"}
IMG_EXT = (".jpg", ".jpeg", ".png", ".webp")


def _load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _exists(root: Path, rel: str | None) -> bool:
    return bool(rel) and (root / rel).is_file()


def _mins(sec) -> int | None:
    try:
        return max(1, round(float(sec) / 60))
    except (TypeError, ValueError):
        return None


def _join(*parts) -> str:
    return " · ".join(str(p) for p in parts if p not in (None, "", []))


def _group(sid, key, title, items, **kw):
    gid = f"{sid}:g:{key}"
    return gid, dict(kind="group", src=sid, title=title, items=items, **kw)


# ---------------------------------------------------------------- Lexfit

def lexfit(sid: str, root: Path) -> dict:
    lib = _load(root / "library.json")
    items, rows = {}, []
    by_code = {}
    for v in lib.get("videos", []):
        if not _exists(root, v.get("file")):
            continue
        vid = f"{sid}:v:{v['code']}"
        level = v.get("level")
        items[vid] = dict(
            kind="video", src=sid, title=v.get("title") or v["code"],
            sub=_join(v.get("theme"), f"{v['mins']} perc" if v.get("mins") else None,
                      f"{level}. szint" if level else None),
            desc=_join(v.get("format"), *(v.get("types") or [])),
            mins=v.get("mins") or _mins(v.get("duration")),
            thumb=v.get("thumbFile") if _exists(root, v.get("thumbFile")) else None,
            file=v["file"],
            chapters=[{"start": c["start"], "title": c["title"]} for c in v.get("chapters") or []],
            types=v.get("types") or [], theme=v.get("theme"), lib=v.get("source") == "library",
        )
        by_code[v["code"]] = vid

    def first_thumb(ids):
        return next((items[i]["thumb"] for i in ids if items[i].get("thumb")), None)

    progs = []
    for p in sorted(lib.get("programs", []), key=lambda p: p.get("order", 0)):
        ids = [by_code[c] for c in p.get("codes", []) if c in by_code]
        if ids:
            gid, g = _group(sid, p["slug"], p["title"], ids, sub=_join(p.get("eyebrow"), f"{len(ids)} videó"),
                            desc=p.get("synopsis") or "", thumb=first_thumb(ids),
                            facts=[f"{f['label']}: {f['value']}" for f in p.get("facts") or []])
            items[gid] = g
            progs.append(gid)
    chals = []
    for c in sorted(lib.get("challenges", []), key=lambda c: c.get("sortDate") or "", reverse=True):
        days = sorted(c.get("days") or [], key=lambda d: d.get("order", 0))
        ids = [by_code[d["code"]] for d in days if d.get("code") in by_code]
        if ids:
            gid, g = _group(sid, "k-" + c["slug"], c["title"], ids,
                            sub=_join(c.get("monthLabel"), c.get("bodyPart"), f"{len(ids)} nap"),
                            desc=c.get("synopsis") or "", thumb=first_thumb(ids),
                            facts=[x for x in (c.get("series"), c.get("equipment")) if x])
            items[gid] = g
            chals.append(gid)
    if progs:
        rows.append({"title": "Programok", "items": progs})
    if chals:
        rows.append({"title": "Kihívások", "items": chals})
    for f in lib.get("featured", []):
        flt = f.get("filter") or {}
        if flt.get("group") == "type":
            ids = [i for i, v in items.items() if v["kind"] == "video" and v["lib"] and flt.get("opt") in v["types"]]
            if ids:
                rows.append({"title": f"{f.get('eyebrow', '').capitalize()}: {f.get('title', '')}".strip(": "), "items": ids})
    themes: dict[str, list] = {}
    for i, v in items.items():
        if v["kind"] == "video" and v["lib"]:
            themes.setdefault(v.get("theme") or "Egyéb", []).append(i)
    for t, ids in themes.items():
        rows.append({"title": t, "items": ids})
    for v in items.values():  # csak a szűréshez kellett
        v.pop("types", None), v.pop("lib", None), v.pop("theme", None)
    return {"items": items, "rows": rows, "home": list(range(min(2, len(rows))))}


# ---------------------------------------------------------------- Paola Pilates

def paola(sid: str, root: Path) -> dict:
    lib = _load(root / "library.json")
    if "categories" not in lib and (root / "site.json").is_file():
        lib.update(_load(root / "site.json"))
    items, rows = {}, []
    by_code, by_slug = {}, {}
    for v in lib.get("videos", []):
        if not _exists(root, v.get("file")):
            continue
        vid = f"{sid}:v:{v['code']}"
        lvl = v.get("level")
        items[vid] = dict(
            kind="video", src=sid, title=v.get("title") or v["code"],
            sub=_join(f"{v['mins']} perc" if v.get("mins") else None, f"Level {lvl}" if lvl else None,
                      v.get("series")),
            desc=v.get("description") or "",
            mins=v.get("mins") or _mins(v.get("duration")),
            thumb=v.get("thumbFile") if _exists(root, v.get("thumbFile")) else None,
            file=v["file"],
            chapters=[{"start": s.get("start", 0), "title": s.get("title", "")} for s in v.get("sections") or []
                      if isinstance(s, dict)],
        )
        by_code[str(v["code"])] = vid
        if v.get("slug"):
            by_slug[v["slug"]] = vid
    langs = {v.get("lang") for v in lib.get("videos", []) if f"{sid}:v:{v['code']}" in items}
    colls = []
    for c in lib.get("collections", []):
        if c.get("lang") and c["lang"] not in langs:  # pl. olasz gyűjtemény, ha csak az angol videók vannak meg
            continue
        ids = []
        for it in c.get("items", []):
            vid = by_code.get(str(it.get("code") or it.get("programId")))
            if vid and vid not in ids:
                ids.append(vid)
        if not ids:
            continue
        gid, g = _group(sid, c["slug"].rsplit("/", 1)[-1], c["title"], ids,
                        sub=f"{len(ids)} videó", desc=c.get("description") or "",
                        thumb=c.get("posterFile") if _exists(root, c.get("posterFile")) else items[ids[0]]["thumb"],
                        facts=[])
        items[gid] = g
        by_slug[c["slug"]] = gid
        colls.append(gid)
    cats = lib.get("categories") or {}
    order = list((lib.get("home") or {}).get("rows", []))
    for h in lib.get("hubs", []):
        order += h.get("rows", [])
    seen, home = set(), []
    for slug in order:
        if slug in seen or slug not in cats:
            continue
        seen.add(slug)
        ids = []
        for s in cats[slug].get("items", []):
            i = by_slug.get(s)
            if i and i not in ids:
                ids.append(i)
        # a sor nagy része hiányzik (pl. olasz sor, ha csak az angol videók vannak letöltve): kihagyjuk
        if ids and len(ids) * 2 >= len(cats[slug].get("items", [])):
            title = cats[slug].get("title") or slug
            if slug.startswith("category-vinebqynzpy") or "Programs" in title:
                home.insert(0, len(rows))
            elif slug in ("new-classes",) and len(home) < 2:
                home.append(len(rows))
            rows.append({"title": title, "items": ids})
    if colls:
        rows.append({"title": "Minden gyűjtemény", "items": colls})
    allv = sorted((i for i, v in items.items() if v["kind"] == "video"), key=lambda i: items[i]["title"].lower())
    if allv:
        rows.append({"title": f"Minden videó ({len(allv)})", "items": allv})
    return {"items": items, "rows": rows, "home": home[:2] or list(range(min(2, len(rows))))}


# ---------------------------------------------------------------- sima mappa (YouTube, Reels, bármi)

def _skip_dir(name: str) -> bool:
    # rejtett, rendszer- és Synology-mappák (@eaDir, #recycle), valamint a letöltők mentései (_backup…)
    return name.startswith((".", "_", "@", "#"))


def _natural(s: str):
    """Természetes sorrend: '2. nap' a '10. nap' elé kerül."""
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", s)]


def folder(sid: str, root: Path, exclude=()) -> dict:
    """Bármely mappa videói; minden videót tartalmazó (al)mappa egy sor, az útvonala a címe
    (pl. "Kiss Zsuzsi › 21 napos"), a videók természetes sorrendben. Ha van mellette yt-dlp .info.json,
    abból jön a cím, a leírás és a fejezetek; az azonos nevű kép a borító.
    Az exclude mappáit (pl. a Paola tükrét, ami külön forrás) kihagyja."""
    excl = {Path(e).resolve() for e in exclude}
    items, groups = {}, {}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted((d for d in dirnames if not _skip_dir(d)
                              and (Path(dirpath) / d).resolve() not in excl), key=_natural)
        names = set(filenames)
        for fn in sorted(filenames, key=_natural):
            p = Path(dirpath) / fn
            if p.suffix.lower() not in VIDEO_EXT or fn.startswith("."):
                continue
            rel = p.relative_to(root).as_posix()
            stem = p.stem
            info = {}
            if stem + ".info.json" in names:
                try:
                    info = _load(p.with_name(stem + ".info.json"))
                except (OSError, ValueError):
                    info = {}
            thumb = next((p.with_name(stem + e).relative_to(root).as_posix() for e in IMG_EXT if stem + e in names), None)
            vid = f"{sid}:v:{rel}"
            items[vid] = dict(
                kind="video", src=sid, title=info.get("title") or info.get("fulltitle") or stem,
                sub=_join(info.get("uploader") or info.get("channel"),
                          f"{_mins(info['duration'])} perc" if info.get("duration") else None),
                desc=info.get("description") or "", mins=_mins(info.get("duration")),
                thumb=thumb, file=rel,
                chapters=[{"start": c.get("start_time", 0), "title": c.get("title", "")}
                          for c in info.get("chapters") or []],
            )
            parent = Path(rel).parent
            groups.setdefault("" if str(parent) == "." else " › ".join(parent.parts), []).append(vid)
    rows = [{"title": k or "Videók", "items": v} for k, v in sorted(groups.items(), key=lambda kv: _natural(kv[0]))]
    return {"items": items, "rows": rows, "home": list(range(min(1, len(rows))))}


KNOWN_TITLES = {"lexfit": "Lexfit", "paola": "Paola Pilates", "kineto": "Kineto-flex"}


def _slug(name: str) -> str:
    import unicodedata
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-") or "mappa"


def detect_sources(base: Path) -> list[dict]:
    """A base mappafát bejárva kitalálja a forrásokat:
      * library.json kihívásokkal/programokkal = lexfit, gyűjteményekkel = paola, kurzus.json = kineto
        (bárhol a fában, pl. Pilates/Paola);
      * a base minden további felső szintű mappája egy "folder" forrás (saját fül), a fenti speciális
        tárak kihagyásával; a base-ben közvetlenül lévő videók egy "Egyéb" fülre kerülnek.
    Az azonosító a típusból / a mappanévből jön, így stabil marad, és a mentett haladás megmarad."""
    specials, used = [], set()

    def new_id(x):
        sid = x
        n = 2
        while sid in used:
            sid, n = f"{x}{n}", n + 1
        used.add(sid)
        return sid

    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = sorted((d for d in dirnames if not _skip_dir(d)), key=_natural)
        d = Path(dirpath)
        kind = None
        if "library.json" in filenames:
            try:
                data = _load(d / "library.json")
            except (OSError, ValueError):
                data = {}
            kind = ("lexfit" if "challenges" in data or "programs" in data
                    else "paola" if "collections" in data or "hubs" in data else None)
        elif "kurzus.json" in filenames:
            kind = "kineto"
        if kind:
            dirnames[:] = []  # a speciális tár belsejét az adaptere kezeli
            specials.append({"type": kind, "path": str(d)})
    out = []
    special_paths = [Path(s["path"]).resolve() for s in specials]
    tops = sorted((p for p in base.iterdir() if p.is_dir() and not _skip_dir(p.name)), key=lambda p: _natural(p.name))
    for top in tops:
        inner = [sp for sp in special_paths if sp == top.resolve() or top.resolve() in sp.parents]
        for s in specials:
            if Path(s["path"]).resolve() in inner:
                sid = new_id(s["type"])
                title = KNOWN_TITLES[s["type"]] + ("" if sid == s["type"] else f" ({Path(s['path']).name})")
                out.append({"id": sid, "type": s["type"], "title": title, "path": s["path"]})
        if top.resolve() in inner:
            continue
        out.append({"id": new_id(_slug(top.name)), "type": "folder", "title": top.name, "path": str(top),
                    "exclude": [str(sp) for sp in inner]})
    if any(p.is_file() and p.suffix.lower() in VIDEO_EXT for p in base.iterdir()):
        out.append({"id": new_id("egyeb"), "type": "folder", "title": "Egyéb", "path": str(base),
                    "exclude": [str(t) for t in tops]})
    for s in specials:  # a base maga speciális tár
        if Path(s["path"]).resolve() == base.resolve():
            out.insert(0, {"id": new_id(s["type"]), "type": s["type"], "title": KNOWN_TITLES[s["type"]], "path": s["path"]})
    return out


def scan_stamp(base: Path) -> list:
    """A mappafa "ujjlenyomata": minden mappa módosítási ideje (új/törölt fájl ezt változtatja)
    és a library.json / kurzus.json fájloké (a letöltő ezeket írja át)."""
    st = []
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = sorted(d for d in dirnames if not _skip_dir(d))
        try:
            st.append((dirpath, os.stat(dirpath).st_mtime))
        except OSError:
            pass
        for f in ("library.json", "kurzus.json"):
            if f in filenames:
                try:
                    st.append((f"{dirpath}/{f}", os.stat(os.path.join(dirpath, f)).st_mtime))
                except OSError:
                    pass
    return st


# ---------------------------------------------------------------- Kineto-flex (LearnWorlds kurzus)

_LEVEL = re.compile(r"^(.*?)\s+(Beginner|Intermediate|Advanced)\b", re.I)
_FOLLOW = re.compile(r"^Follow-?along version:?\s*", re.I)


def _course_dirs(root: Path) -> list[Path]:
    """A kurzus mappája (kurzus.json) – maga a gyökér, vagy a közvetlen almappái (több kurzus)."""
    if (root / "kurzus.json").is_file():
        return [root]
    return sorted(p.parent for p in root.glob("*/kurzus.json"))


def kineto(sid: str, root: Path) -> dict:
    """A kineto_letolto.py tükre. Edzés-szekció (több gyakorlatvideó) = csoport, a bevezető olvasnivaló
    szövege a leírása; a follow-along szekció egyetlen videója közvetlenül a sorba kerül.
    Soronként egy kurzusrész (Hip Mobility, Pancake, …), előtte a bevezető videók, és egy külön
    'Follow-along edzések' sor."""
    items, rows, home = {}, [], []
    dirs = _course_dirs(root)
    if not dirs:
        raise FileNotFoundError(f"nincs kurzus.json: {root}")
    for cdir in dirs:
        lib = _load(cdir / "kurzus.json")
        pre = cdir.relative_to(root).as_posix()
        rel = lambda f: f if pre == "." else f"{pre}/{f}"
        ctitle = lib.get("course", {}).get("title") or cdir.name
        parts: dict[str, list] = {}
        intro, follow = [], []
        for si, s in enumerate(lib.get("sections", []), 1):
            title = s.get("title") or f"{si}. szekció"
            is_follow = bool(_FOLLOW.match(title))
            base = _FOLLOW.sub("", title)
            m = _LEVEL.match(base)
            part = m.group(1).strip() if m else None
            text = "\n\n".join(_html_text(u.get("html")) for u in s.get("units", [])
                                 if u.get("type") in ("pbEbook", "ebook") and u.get("html"))
            vids = []
            for u in s.get("units", []):
                if u.get("type") != "ivideo" or not u.get("file") or not _exists(root, rel(u["file"])):
                    continue
                vid = f"{sid}:v:{u['id']}"
                items[vid] = dict(
                    kind="video", src=sid, title=u.get("title") or "",
                    sub=_join(base if not is_follow else "Follow-along",
                              f"{_mins(u['duration'])} perc" if u.get("duration") else None),
                    desc=u.get("description") or "", mins=_mins(u.get("duration")),
                    thumb=rel(u["thumb"]) if u.get("thumb") and _exists(root, rel(u["thumb"])) else None,
                    file=rel(u["file"]), chapters=[],
                )
                vids.append(vid)
            if not vids:
                continue
            if len(vids) == 1 and (is_follow or not part):
                v = items[vids[0]]
                if is_follow:
                    v["title"] = f"{base} (follow-along)"
                    v["sub"] = _join("Follow-along", f"{v['mins']} perc" if v.get("mins") else None)
                    follow.append(vids[0])
                (parts.setdefault(part, []) if part else intro).append(vids[0])
                continue
            mins = sum(items[v].get("mins") or 0 for v in vids)
            gid, g = _group(sid, s.get("id") or str(si), title, vids,
                            sub=_join(f"{len(vids)} gyakorlat külön videóban", f"{mins} perc" if mins else None),
                            desc=text, thumb=next((items[v]["thumb"] for v in vids if items[v].get("thumb")), None),
                            facts=[])
            items[gid] = g
            (parts.setdefault(part, []) if part else intro).append(gid)
        prefix = f"{ctitle}: " if len(dirs) > 1 else ""
        if follow:
            home.append(len(rows))
            rows.append({"title": prefix + "Follow-along edzések", "items": follow})
        for part, ids in parts.items():
            if len(home) < 2:
                home.append(len(rows))
            rows.append({"title": prefix + part, "items": ids})
        if intro:
            rows.append({"title": prefix + "Bevezető és alapok", "items": intro})
    return {"items": items, "rows": rows, "home": home or list(range(min(2, len(rows))))}


def _html_text(html: str | None) -> str:
    """Az olvasnivaló HTML-jéből egyszerű szöveg a TV-s leírásmezőhöz."""
    t = re.sub(r"<(br|/p|/div|/h[1-6]|/li)\s*/?>", "\n", html or "", flags=re.I)
    t = re.sub(r"<li[^>]*>", "• ", t, flags=re.I)
    t = re.sub(r"<[^>]+>", "", t)
    t = t.replace("&nbsp;", " ").replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"')
    t = re.sub(r"[ \t]+", " ", t)
    return re.sub(r"\n\s*\n+", "\n", t).strip()


ADAPTERS = {"lexfit": lexfit, "paola": paola, "kineto": kineto, "folder": folder}
