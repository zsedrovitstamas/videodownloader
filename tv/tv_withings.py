"""Withings-összekötés: az órával mért edzések letöltése és párosítása a TV-n lejátszott videókhoz.

Csak olvas a Withingsből (a nyilvános API-ban nincs edzés-beküldés). A kulcsok és a letöltött edzések a
tv_withings.json-ban vannak a haladás mellett; a kulcsokat a szerver soha nem adja ki.

A Withings csak nyilvános https címet fogad el visszatérési címnek, a TV-szerver viszont helyi. Ezért a
visszatérési cím (REDIRECT) a repó GitHub-oldala: engedélyezés után a böngésző címsorában ott lesz a kód,
azt a címet kell a napló oldalára bemásolni. A kód a titkos kulcs nélkül nem használható.
"""
from __future__ import annotations

import json
import os
import secrets
import threading
import time
import traceback
import urllib.request
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse

from tv_workouts import MIN_ACTIVE

API = "https://wbsapi.withings.net"
AUTHORIZE = "https://account.withings.com/oauth2_user/authorize2"
REDIRECT = "https://github.com/zsedrovitstamas/videodownloader"
FIELDS = "calories,intensity,manual_calories,hr_average,hr_min,hr_max,pause_duration"
EVERY = 30 * 60          # mp; a Withings legfeljebb 10 percenkénti lekérdezést kér
DAYS = 30                # ennyi napra visszamenőleg kérdez le (az óra késve is szinkronizálhat)
MIN_OVERLAP = 60         # mp; ennyi közös idő kell a párosításhoz

CATEGORY = {1: "Séta", 2: "Futás", 3: "Túra", 6: "Kerékpár", 7: "Úszás", 16: "Súlyzós edzés", 17: "Fitnesz",
            18: "Elliptikus tréner", 19: "Pilates", 28: "Jóga", 29: "Tánc", 36: "Egyéb", 187: "Evezés",
            188: "Zumba", 272: "Multisport", 306: "Beltéri séta", 307: "Beltéri futás", 308: "Szobabicikli",
            491: "Lépcsőzőgép"}


class WithingsError(Exception):
    pass


def http_post(url, data, token=None):
    req = urllib.request.Request(url, urlencode(data).encode(), {"User-Agent": "EdzesTV/1.0"})
    if token:
        req.add_header("Authorization", "Bearer " + token)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


class Withings:
    def __init__(self, path: Path, post=http_post):
        self.path = path
        self.post = post
        self.lock = threading.RLock()
        self.state = None
        self.error = None
        try:
            self.d = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.d = {}

    def _save(self):
        tmp = self.path.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)  # kulcsok: csak a szerver olvashatja
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(self.d, f, ensure_ascii=False)
        os.replace(tmp, self.path)

    def status(self) -> dict:
        return {"app": bool(self.d.get("client_id")), "connected": bool(self.d.get("refresh_token")),
                "synced": self.d.get("synced"), "error": self.error, "redirect": REDIRECT}

    # --- összekötés
    def begin(self, client_id: str, client_secret: str) -> str:
        """Eltárolja az alkalmazás kulcsait, és visszaadja az engedélyező oldal címét."""
        with self.lock:
            if client_id and client_secret:
                self.d.update(client_id=client_id.strip(), client_secret=client_secret.strip())
                self._save()
            if not self.d.get("client_id"):
                raise WithingsError("Hiányzik a Client ID vagy a Secret.")
            self.state = secrets.token_urlsafe(16)
            return AUTHORIZE + "?" + urlencode({
                "response_type": "code", "client_id": self.d["client_id"], "scope": "user.activity",
                "redirect_uri": REDIRECT, "state": self.state})

    def finish(self, url: str):
        """A címsorból bemásolt visszatérési cím feldolgozása (a kód kb. 30 másodpercig él)."""
        q = parse_qs(urlparse(url.strip()).query)
        code, state = q.get("code", [""])[0], q.get("state", [""])[0]
        with self.lock:
            if not code:
                raise WithingsError("Ebben a címben nincs kód. A teljes címsort másold be.")
            if not self.state or not secrets.compare_digest(state.encode(), self.state.encode()):
                raise WithingsError("Ez egy korábbi engedélyezés címe. Kezdd újra az Engedélyezés gombbal.")
            self.state = None
            self._token({"grant_type": "authorization_code", "code": code, "redirect_uri": REDIRECT})
        self.sync()

    def _call(self, path, data, token=None) -> dict:
        r = self.post(API + path, data, token)
        if r.get("status") != 0:
            raise WithingsError(f"A Withings hibát adott ({r.get('status')}): {r.get('error') or 'ismeretlen'}")
        return r.get("body") or {}

    def _token(self, extra):
        b = self._call("/v2/oauth2", {"action": "requesttoken", "client_id": self.d["client_id"],
                                      "client_secret": self.d["client_secret"], **extra})
        self.d.update(access_token=b["access_token"], refresh_token=b["refresh_token"],
                      expires=int(time.time()) + int(b.get("expires_in") or 10800))
        self._save()

    # --- letöltés
    def sync(self):
        with self.lock:
            if not self.d.get("refresh_token"):
                return
            try:
                if time.time() > self.d.get("expires", 0) - 300:
                    self._token({"grant_type": "refresh_token", "refresh_token": self.d["refresh_token"]})
                now = time.time()
                day = lambda t: time.strftime("%Y-%m-%d", time.localtime(t))
                req = {"action": "getworkouts", "startdateymd": day(now - DAYS * 86400),
                       "enddateymd": day(now + 86400), "data_fields": FIELDS}
                got = {}
                while True:
                    b = self._call("/v2/measure", req, self.d["access_token"])
                    for w in b.get("series") or []:
                        x = w.get("data") or {}
                        got[str(w.get("id") or w["startdate"])] = {
                            "start": w["startdate"], "end": w["enddate"], "category": w.get("category"),
                            "kcal": x.get("manual_calories") or x.get("calories"),
                            "hr": x.get("hr_average"), "hr_max": x.get("hr_max")}
                    if not b.get("more") or b.get("offset") == req.get("offset"):
                        break
                    req["offset"] = b["offset"]
                # az időablakon belül a Withings az igazság (ott törölt edzés itt is eltűnik), a régebbi marad
                edge = now - (DAYS - 1) * 86400
                old = {k: w for k, w in self.d.get("workouts", {}).items() if w["start"] < edge}
                self.d.update(workouts={**old, **got}, synced=int(now))
                self._save()
                self.error = None
            except Exception as e:
                self.error = str(e) if isinstance(e, WithingsError) else f"{type(e).__name__}: {e}"
                raise

    def loop(self):
        while True:
            try:
                self.sync()
            except WithingsError as e:
                print(f"Withings: {e}")
            except Exception:
                traceback.print_exc()
            time.sleep(EVERY)

    def workouts(self) -> list:
        return sorted(self.d.get("workouts", {}).values(), key=lambda w: w["start"])


def journal(watch: list, tv: list) -> list:
    """Az órás edzések a hozzájuk tartozó videókkal, plusz a TV-s edzések, amelyekhez nem volt órás mérés."""
    out, used = [], set()
    for w in watch:
        vids, ids, who = [], [], []
        for s in tv:
            for v in s["videos"]:
                a, b = v.get("start", s["start"]), v.get("end", s["end"])
                if min(b, w["end"]) - max(a, w["start"]) >= MIN_OVERLAP and v["active"] >= 30:
                    vids.append(v)
                    used.add((s["id"], v["id"]))
                    if s["id"] not in ids:
                        ids.append(s["id"])
                        who += [n for n in s.get("who", []) if n not in who]
        out.append({**w, "watch": True, "name": CATEGORY.get(w["category"], "Edzés"), "tv": ids, "who": who,
                    "videos": [{"title": v["title"], "active": v["active"]} for v in vids]})
    for s in tv:  # ami az órás mérésen kívül ment, külön tétel (rövid belenézés nem)
        rest = [v for v in s["videos"] if (s["id"], v["id"]) not in used]
        active = sum(v["active"] for v in rest)
        if active >= MIN_ACTIVE:
            out.append({"start": min(v.get("start", s["start"]) for v in rest),
                        "end": max(v.get("end", s["end"]) for v in rest),
                        "active": active, "watch": False, "name": "TV", "tv": [s["id"]], "who": s.get("who", []),
                        "videos": [{"title": v["title"], "active": v["active"]} for v in rest]})
    return sorted(out, key=lambda x: -x["start"])
