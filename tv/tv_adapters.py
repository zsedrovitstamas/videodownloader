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

def folder(sid: str, root: Path) -> dict:
    """Bármely mappa videói, almappánként egy sor. Ha van mellette yt-dlp .info.json, abból veszi a címet,
    a leírást és a fejezeteket; ha van azonos nevű kép, az lesz a borító."""
    items, groups = {}, {}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith((".", "_")))
        names = set(filenames)
        for fn in sorted(filenames):
            p = Path(dirpath) / fn
            if p.suffix.lower() not in VIDEO_EXT:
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
            top = Path(rel).parts[0] if len(Path(rel).parts) > 1 else "Egyéb"
            groups.setdefault(top, []).append(vid)
    rows = [{"title": k, "items": v} for k, v in groups.items()]
    return {"items": items, "rows": rows, "home": list(range(min(1, len(rows))))}


ADAPTERS = {"lexfit": lexfit, "paola": paola, "folder": folder}
