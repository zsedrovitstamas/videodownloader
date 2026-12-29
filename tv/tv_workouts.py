"""Edzésnapló: a lejátszó 10 mp-enkénti haladás-mentéseiből rakja össze az elvégzett edzéseket.

A felületen nem kell hozzá semmit nyomni. Egymás utáni videók egy edzésnek számítanak, ha köztük
MERGE_GAP-nél rövidebb a szünet; a szünetben töltött idő nem számít bele az aktív időbe, és MIN_ACTIVE-nál
rövidebb nézegetésből nem lesz edzés. A telefon a GET /api/workouts?since=<unix idő> címről olvassa.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path

TICK_GAP = 25         # mp; ennél ritkább mentés = közben állt a videó
MERGE_GAP = 15 * 60   # mp; ennyi kihagyás után új edzés kezdődik
MIN_ACTIVE = 5 * 60   # mp; ennél rövidebb nézés nem edzés
KEEP = 2000
WHO_TTL = 10 * 60     # mp; a „Ki edz most?” választás ennyi ideig vár az első videóra
MAX_PEOPLE = 12

# az első találat nyer; a neveket a videó útja, forrása és címe adja
KINDS = [
    ("stretching", r"kineto|stretch|ny[uú]jt|flexib|mobility|split|pancake|spárga|sparga"),
    ("yoga", r"\byoga|\bj[oó]ga"),
    ("pilates", r"pilates|paola|callanetics"),
    ("dance", r"balett|ballet|\bdance|\btánc"),
    ("strength", r"lexfit|erős|strength|súlyz"),
]


def kind_of(vid: str, item: dict) -> str:
    text = " ".join([vid, *(str(item.get(k) or "") for k in ("src", "file", "title"))]).lower()
    return next((k for k, rx in KINDS if re.search(rx, text)), "other")


class Workouts:
    def __init__(self, path: Path):
        self.path = path
        self.pending = None  # (nevek, idő): a következő edzéshez választott személyek
        self.lock = threading.Lock()
        try:
            self.data = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            self.data = []
        except ValueError:  # sérült napló: félretesszük, nem írjuk felül
            os.replace(path, path.with_suffix(".serult"))
            self.data = []

    def tick(self, vid: str, item: dict, now: float | None = None):
        """Egy haladás-mentés érkezett: a videó most épp megy (vagy most állt le)."""
        now = int(now if now is not None else time.time())
        with self.lock:
            w = self.data[-1] if self.data else None
            who = None
            if self.pending and now - self.pending[1] <= WHO_TTL:
                who = self.pending[0]
            self.pending = None
            if w is not None and who is not None and w.get("who") == who:
                who = None  # ugyanazok folytatják
            if w is None or now - w["end"] > MERGE_GAP or now < w["end"] or who is not None:
                if w is not None and w["active"] < MIN_ACTIVE:
                    self.data.pop()  # belenézés volt, nem edzés
                w = {"id": f"tv-{now}", "start": now, "end": now, "active": 0, "who": who or [], "videos": []}
                self.data.append(w)
            gap = now - w["end"]
            v = next((x for x in w["videos"] if x["id"] == vid), None)
            if v is None:
                v = {"id": vid, "title": item.get("title") or vid, "kind": kind_of(vid, item), "active": 0,
                     "start": now, "end": now}
                w["videos"].append(v)
            if gap <= TICK_GAP:
                w["active"] += gap
                v["active"] += gap
            w["end"] = v["end"] = now
            del self.data[:-KEEP]
            self._save()

    def _save(self):
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.path)

    def choose(self, who: list, now: float | None = None):
        """A TV-n kiválasztották, ki edz. Ha mások, mint az előbb, a következő videóval új edzés kezdődik."""
        with self.lock:
            self.pending = (sorted(who), now if now is not None else time.time())

    def set_who(self, ids: list, who: list):
        """Utólagos javítás a napló oldalán."""
        with self.lock:
            for w in self.data:
                if w["id"] in ids:
                    w["who"] = sorted(who)
            self._save()

    def finished(self, since: float = 0, now: float | None = None) -> list:
        """A lezárult edzések, amelyek vége `since` utáni. Az id állandó, ezzel szűrhető a duplázás."""
        now = now if now is not None else time.time()
        out = []
        with self.lock:
            for w in self.data:
                is_open = w is self.data[-1] and now - w["end"] <= MERGE_GAP
                if w["end"] <= since or w["active"] < MIN_ACTIVE or is_open:
                    continue
                vids = [v for v in w["videos"] if v["active"] >= 30] or w["videos"]
                by_kind = {}
                for v in vids:
                    by_kind[v["kind"]] = by_kind.get(v["kind"], 0) + v["active"]
                out.append({"id": w["id"], "start": w["start"], "end": w["end"], "active": w["active"],
                            "who": w.get("who", []), "kind": max(by_kind, key=by_kind.get),
                            "title": " + ".join(v["title"] for v in vids), "videos": vids})
        return out


class People:
    """A választható személyek és a legutóbbi választás. A nevek csak itt, a szerver adatmappájában vannak."""

    def __init__(self, path: Path):
        self.path = path
        self.lock = threading.Lock()
        try:
            self.d = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.d = {"people": [], "last": []}

    def update(self, people=None, last=None):
        with self.lock:
            if people is not None:
                names = [" ".join(str(n).split())[:40] for n in people]
                self.d["people"] = list(dict.fromkeys(n for n in names if n))[:MAX_PEOPLE]
            if last is not None:
                self.d["last"] = last
            self.d["last"] = [n for n in self.d["last"] if n in self.d["people"]]
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.d, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, self.path)

    def valid(self, names) -> list:
        if not isinstance(names, list):
            raise ValueError("names")
        return [n for n in self.d["people"] if n in names]
