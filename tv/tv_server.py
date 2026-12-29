#!/usr/bin/env python3
"""Közös edzésvideó-felület a TV-hez (LG webOS böngésző, távirányító).

A letöltött tárakat (Lexfit, Paola Pilates, YouTube/Reels mappák) egy főoldalon kínálja, és kiszolgálja
a videókat a helyi hálózaton, tekerés-támogatással (HTTP Range). Csak a Python beépített moduljait használja.

    python tv_server.py                  # a tv_config.json alapján (első indításkor létrehozza)
    python tv_server.py --port 8800

A TV böngészőjében: http://<ennek a gépnek az IP-címe>:8800  (indításkor kiírja).
A források helyét a tv_config.json "sources" listája adja; NAS-ra költözéskor csak a "path" értékeket
kell átírni (pl. \\\\NAS\\video\\Lexfit), a videók relatív úttal szerepelnek.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import mimetypes
import os
import shutil
import subprocess
import socket
import sys
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from tv_adapters import ADAPTERS, detect_sources, scan_stamp
from tv_withings import Withings, WithingsError, journal
from tv_workouts import People, Workouts

HERE = Path(__file__).resolve().parent
PAGE = HERE / "tv_index.html"
JOURNAL = HERE / "tv_naplo.html"
CONFIG = HERE / "tv_config.json"
DEFAULT_CONFIG = {
    "port": 8800,
    "progress_file": "tv_progress.json",
    "sources": [
        {"id": "lexfit", "type": "lexfit", "title": "Lexfit", "path": "F:\\Lexfit"},
        {"id": "paola", "type": "paola", "title": "Paola Pilates", "path": "D:\\Paola"},
        {"id": "kineto", "type": "kineto", "title": "Kineto-flex", "path": "D:\\Kineto"},
    ],
}
CHUNK = 1024 * 1024
mimetypes.add_type("video/mp4", ".mp4")
mimetypes.add_type("video/mp4", ".m4v")
mimetypes.add_type("video/webm", ".webm")
mimetypes.add_type("image/webp", ".webp")


class Library:
    """A források katalógusa. Forrás jöhet a beállítás "sources" listájából és/vagy a "scan" mappa
    bejárásából (tv_adapters.detect_sources). Ha a library.json/kurzus.json vagy a mappafa változik
    (új videó, új mappa), a következő katalógus-kéréskor újraépül (legfeljebb RECHECK mp-enként néz rá)."""

    RECHECK = 30

    def __init__(self, sources, scan=None):
        self.static = list(sources or [])
        self.scan = Path(scan) if scan else None
        self.sources = []
        self.roots = {}
        self.lock = threading.Lock()
        self.stamp = None
        self.checked = 0.0
        self.data = None
        self.items = {}
        self.on_build = None

    def _stamp(self):
        st = []
        if self.scan:
            st.append(scan_stamp(self.scan))
        for s in self.static:
            root = Path(s["path"])
            for p in [root / "library.json", root / "kurzus.json", *sorted(root.glob("*/kurzus.json"))]:
                try:
                    st.append((str(p), p.stat().st_mtime))
                except OSError:
                    pass
            if s.get("type") == "folder":
                st.append(scan_stamp(root))
        return st

    def catalog(self, force=False) -> bytes:
        with self.lock:
            now = time.time()
            if self.data is not None and not force and now - self.checked < self.RECHECK:
                return self.data
            self.checked = now
            stamp = self._stamp()
            if force or self.data is None or stamp != self.stamp:
                first = self.data is None
                self.data = self._build()
                self.stamp = stamp
                if not first and self.on_build:
                    self.on_build()  # új videók miniatűrjei a háttérben
            return self.data

    def _build(self) -> bytes:
        out = {"sources": [], "items": {}, "built": time.strftime("%Y-%m-%d %H:%M:%S")}
        srcs = list(self.static)
        if self.scan:
            try:
                ids = {s["id"] for s in srcs}
                srcs += [s for s in detect_sources(self.scan) if s["id"] not in ids]
            except OSError as e:
                print(f"  HIBA – a {self.scan} mappa nem olvasható: {e}")
        self.sources = srcs
        self.roots = {s["id"]: Path(s["path"]) for s in srcs}
        for s in self.sources:
            entry = {"id": s["id"], "title": s.get("title") or s["id"], "rows": [], "home": []}
            try:
                kind = s.get("type", "folder")
                fn = ADAPTERS[kind]
                if kind == "folder":
                    res = fn(s["id"], self.roots[s["id"]], s.get("exclude") or ())
                else:
                    res = fn(s["id"], self.roots[s["id"]])
                if not res["rows"]:
                    continue  # üres mappa: nem kell külön fül
                entry.update(rows=res["rows"], home=res["home"])
                out["items"].update(res["items"])
                n = sum(1 for v in res["items"].values() if v["kind"] == "video")
                print(f"  {entry['title']}: {n} videó, {len(res['rows'])} sor  ({self.roots[s['id']]})")
            except Exception as e:  # egy hibás forrás ne vigye el a többit
                entry["error"] = f"{type(e).__name__}: {e}"
                print(f"  HIBA – {entry['title']} ({self.roots[s['id']]}): {entry['error']}")
            out["sources"].append(entry)
        self.items = out["items"]
        return json.dumps(out, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


class Thumbs:
    """Kicsinyített miniatűrök a szerver saját lemezén (cache_dir), ffmpeg-gel.

    * képből: WIDTH széles JPEG (a NAS-on lévő eredeti gyakran Full HD, a kártyához ez sok);
    * kép nélküli videóból: egy képkocka a videó elejéről (YouTube/Reels mappák).
    A fájlnév a forrás útjából, méretéből és módosítási idejéből jön, így a megváltozott kép új miniatűrt kap.
    Ha nincs ffmpeg, a képet változatlanul adja ki, videóhoz nincs miniatűr."""

    WIDTH = 640
    IMG = {".jpg", ".jpeg", ".png", ".webp"}

    def __init__(self, cache_dir: Path):
        self.dir = cache_dir
        self.dir.mkdir(parents=True, exist_ok=True)
        self.ffmpeg = shutil.which("ffmpeg")
        self.sem = threading.Semaphore(2)  # egyszerre legfeljebb 2 ffmpeg, hogy a NAS-t ne terhelje
        self.failed = set()

    def path_for(self, target: Path) -> Path:
        target = target.resolve()
        st = target.stat()
        key = hashlib.sha1(f"{target}|{st.st_size}|{int(st.st_mtime)}|{self.WIDTH}".encode("utf-8")).hexdigest()
        return self.dir / key[:2] / f"{key}.jpg"

    def get(self, target: Path) -> Path | None:
        """A miniatűr útja (szükség esetén elkészíti), vagy None."""
        if not self.ffmpeg:
            return target if target.suffix.lower() in self.IMG else None
        out = self.path_for(target)
        if out.is_file():
            return out
        if out in self.failed:
            return None
        with self.sem:
            if out.is_file():
                return out
            out.parent.mkdir(parents=True, exist_ok=True)
            tmp = out.with_suffix(".tmp.jpg")
            vf = f"scale='min({self.WIDTH},iw)':-2"
            if target.suffix.lower() in self.IMG:
                tries = [["-i", str(target)]]
            else:  # videó: a 30. másodperc (a bevezető után), rövid videónál az 1.
                tries = [["-ss", "30", "-i", str(target)], ["-ss", "1", "-i", str(target)]]
            for inp in tries:
                try:
                    subprocess.run([self.ffmpeg, "-v", "error", "-y", *inp, "-frames:v", "1", "-vf", vf,
                                    "-q:v", "4", str(tmp)], timeout=90, check=True,
                                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    if tmp.is_file() and tmp.stat().st_size > 0:
                        os.replace(tmp, out)
                        return out
                except (subprocess.SubprocessError, OSError):
                    pass
            self.failed.add(out)
            return None

    def warm(self, lib: "Library"):
        """A háttérben elkészíti az összes hiányzó miniatűrt, hogy az első görgetés is gyors legyen."""
        if not self.ffmpeg:
            return
        if getattr(self, "_warming", False):
            return
        self._warming = True

        def run():
            try:
                self._run_warm(lib)
            finally:
                self._warming = False

        threading.Thread(target=run, daemon=True).start()

    def _run_warm(self, lib: "Library"):
        try:
            cat = json.loads(lib.catalog())
        except Exception:
            return
        n = 0
        for it in cat["items"].values():
            rel = it.get("thumb") or (it.get("file") if it.get("kind") == "video" else None)
            root = lib.roots.get(it.get("src"))
            if not rel or root is None:
                continue
            try:
                t = root / rel
                if not self.path_for(t).is_file() and self.get(t):
                    n += 1
            except OSError:
                pass
        if n:
            print(f"  Miniatűrök elkészítve: {n} db")


class Progress:
    def __init__(self, path: Path):
        self.path = path
        self.lock = threading.Lock()
        try:
            self.data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.data = {}

    def update(self, rec: dict):
        vid = str(rec.get("id", ""))[:500]
        if not vid:
            return
        with self.lock:
            cur = self.data.get(vid, {})
            cur.update(pos=float(rec.get("pos") or 0), dur=float(rec.get("dur") or 0), ts=int(time.time()))
            if rec.get("done"):
                cur["done"] = True
            if rec.get("reset"):
                cur.pop("done", None)
            self.data[vid] = cur
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, self.path)

    def dump(self) -> bytes:
        with self.lock:
            return json.dumps(self.data, ensure_ascii=False).encode("utf-8")


class Handler(BaseHTTPRequestHandler):
    server_version = "EdzesTV/1.0"
    protocol_version = "HTTP/1.1"
    lib: Library
    prog: Progress
    work: Workouts
    people: People
    withings: Withings
    thumbs: Thumbs

    def log_message(self, fmt, *args):  # csendes napló: csak a hibák
        pass

    # --- segédek
    def _send(self, code, body: bytes, ctype="application/json; charset=utf-8", cache="no-store"):
        if len(body) > 2048 and "gzip" in self.headers.get("Accept-Encoding", ""):
            body = gzip.compress(body, 5)
            gz = True
        else:
            gz = False
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        if gz:
            self.send_header("Content-Encoding", "gzip")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        try:
            path = urlparse(self.path).path
            if path in ("/", "/index.html"):
                return self._send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
            if path == "/api/catalog":
                return self._send(200, self.lib.catalog())
            if path == "/api/reload":
                return self._send(200, self.lib.catalog(force=True))
            if path == "/api/progress":
                return self._send(200, self.prog.dump())
            if path == "/naplo":
                return self._send(200, JOURNAL.read_bytes(), "text/html; charset=utf-8")
            if path == "/api/people":
                return self._send(200, json.dumps(self.people.d, ensure_ascii=False).encode("utf-8"))
            if path == "/api/naplo":
                body = {"withings": self.withings.status(), "people": self.people.d["people"],
                        "entries": journal(self.withings.workouts(), self.work.finished())}
                return self._send(200, json.dumps(body, ensure_ascii=False).encode("utf-8"))
            if path == "/api/workouts":
                try:
                    since = float(parse_qs(urlparse(self.path).query).get("since", ["0"])[0])
                except ValueError:
                    return self._send(400, b'{"error":"bad since"}')
                body = {"now": int(time.time()), "workouts": self.work.finished(since)}
                return self._send(200, json.dumps(body, ensure_ascii=False).encode("utf-8"))
            if path.startswith("/m/"):
                return self._media(path)
            if path.startswith("/t/"):
                return self._thumb(path)
            self._send(404, b'{"error":"not found"}')
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass
        except Exception:
            traceback.print_exc()
            try:
                self._send(500, b'{"error":"server"}')
            except Exception:
                pass

    def do_POST(self):
        try:
            path = urlparse(self.path).path
            if path.startswith("/api/withings/"):
                return self._withings(path)
            if path in ("/api/people", "/api/who", "/api/naplo/who"):
                return self._people(path)
            if path != "/api/progress":
                return self._send(404, b"{}")
            n = int(self.headers.get("Content-Length") or 0)
            if n > 65536:
                return self._send(413, b"{}")
            rec = json.loads(self.rfile.read(n) or b"{}")
            self.prog.update(rec)
            self._log_workout(rec)
            self._send(200, b'{"ok":true}')
        except (ValueError, TypeError):
            self._send(400, b'{"error":"bad request"}')

    def _resolve(self, path):
        parts = path.split("/", 3)
        if len(parts) < 4:
            return None
        root = self.lib.roots.get(unquote(parts[2]))
        if root is None:
            return None
        target = (root / unquote(parts[3])).resolve()
        try:
            target.relative_to(root.resolve())
        except ValueError:
            return None
        return target if target.is_file() else None

    def _thumb(self, path):
        target = self._resolve(path)
        thumb = self.thumbs.get(target) if target else None
        if not thumb:
            return self._send(404, b"{}")
        etag = '"' + thumb.name[:16] + str(int(thumb.stat().st_mtime)) + '"'
        if self.headers.get("If-None-Match") == etag:
            self.send_response(304)
            self.send_header("ETag", etag)
            self.send_header("Cache-Control", "max-age=2592000")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        body = thumb.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", mimetypes.guess_type(thumb.name)[0] or "image/jpeg")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "max-age=2592000")  # 30 nap a TV-n
        self.send_header("ETag", etag)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self) -> dict:
        # a JSON-típus megkövetelése miatt idegen weboldal nem tud ide a böngészőn át beküldeni
        n = int(self.headers.get("Content-Length") or 0)
        if n > 65536 or not (self.headers.get("Content-Type") or "").startswith("application/json"):
            raise ValueError("content")
        rec = json.loads(self.rfile.read(n) or b"{}")
        if not isinstance(rec, dict):
            raise ValueError("object")
        return rec

    def _people(self, path):
        rec = self._json()
        if path == "/api/people":  # a teljes névsor
            if not isinstance(rec.get("people"), list):
                raise ValueError("people")
            self.people.update(people=rec["people"])
        elif path == "/api/who":  # választás a TV-n
            who = self.people.valid(rec.get("who"))
            self.people.update(last=who)
            self.work.choose(who)
        else:  # javítás a naplóban
            ids = rec.get("ids")
            if not isinstance(ids, list):
                raise ValueError("ids")
            self.work.set_who(ids, self.people.valid(rec.get("who")))
        self._send(200, b'{"ok":true}')

    def _withings(self, path):
        rec = self._json()
        try:
            if path == "/api/withings/begin":
                out = {"url": self.withings.begin(str(rec.get("id") or ""), str(rec.get("secret") or ""))}
            elif path == "/api/withings/finish":
                self.withings.finish(str(rec.get("url") or ""))
                out = {"ok": True}
            else:
                return self._send(404, b"{}")
            self._send(200, json.dumps(out).encode("utf-8"))
        except (WithingsError, OSError) as e:
            self._send(502, json.dumps({"error": str(e)}, ensure_ascii=False).encode("utf-8"))

    def _log_workout(self, rec):
        vid = str(rec.get("id", ""))[:500]
        if not vid or rec.get("reset"):
            return
        try:  # a napló hibája ne rontsa el a haladás mentését
            self.work.tick(vid, self.lib.items.get(vid) or {})
        except Exception:
            traceback.print_exc()

    def _media(self, path):
        _, _, sid, rel = path.split("/", 3) if path.count("/") >= 3 else ("", "", "", "")
        root = self.lib.roots.get(unquote(sid))
        if root is None:
            return self._send(404, b"{}")
        rel = unquote(rel)
        target = (root / rel).resolve()
        try:
            target.relative_to(root.resolve())
        except ValueError:
            return self._send(403, b"{}")
        if not target.is_file():
            return self._send(404, b"{}")
        size = target.stat().st_size
        ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        start, end = 0, size - 1
        rng = self.headers.get("Range")
        partial = False
        if rng and rng.startswith("bytes="):
            a, _, b = rng[6:].split(",")[0].strip().partition("-")
            try:
                if a:
                    start = int(a)
                    end = min(int(b), size - 1) if b else size - 1
                else:  # utolsó N bájt
                    start = max(0, size - int(b))
                partial = True
            except ValueError:
                pass
            if start >= size or start > end:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
        length = end - start + 1
        self.send_response(206 if partial else 200)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(length))
        if partial:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.send_header("Cache-Control", "max-age=2592000" if ctype.startswith("image/") else "no-cache")
        self.end_headers()
        if self.command == "HEAD":
            return
        with open(target, "rb") as f:
            f.seek(start)
            left = length
            while left > 0:
                buf = f.read(min(CHUNK, left))
                if not buf:
                    break
                self.wfile.write(buf)
                left -= len(buf)


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        # a böngésző (TV) gyakran bontja a kapcsolatot, pl. tekeréskor: ez nem hiba
        if isinstance(sys.exc_info()[1], (ConnectionResetError, ConnectionAbortedError, BrokenPipeError, TimeoutError)):
            return
        super().handle_error(request, client_address)


def lan_ips():
    """Az alapértelmezett útvonal címe (ezt látja a TV), utána a többi (VPN, WSL, VirtualBox...)."""
    main, ips = None, set()
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("192.0.2.1", 9))  # nem küld csomagot, csak kiválasztja a kimenő hálózati kártyát
        main = s.getsockname()[0]
        s.close()
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except OSError:
        pass
    rest = sorted(i for i in ips if not i.startswith("127.") and i != main)
    return ([main] if main else []), rest


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default=str(CONFIG))
    ap.add_argument("--port", type=int)
    ap.add_argument("--scan", metavar="MAPPA",
                    help="ezt a mappát figyelje (felismeri benne a tárakat), beírja a beállításba, és kilép")
    args = ap.parse_args()
    cfg_path = Path(args.config)
    if args.scan:
        cfg = json.loads(cfg_path.read_text(encoding="utf-8")) if cfg_path.exists() else dict(DEFAULT_CONFIG)
        srcs = detect_sources(Path(args.scan))
        if not srcs:
            sys.exit(f"Nem találtam tárat itt: {args.scan}")
        cfg["scan"] = args.scan
        cfg["sources"] = []
        cfg_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
        for s in srcs:
            print(f"  {s['title']:<20} ({s['type']}): {s['path']}")
        print(f"Beírva: {cfg_path}  (a mappát induláskor és változáskor újra bejárja, új mappák maguktól megjelennek)")
        return
    if not cfg_path.exists():
        cfg_path.write_text(json.dumps(DEFAULT_CONFIG, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Létrehoztam a beállítást: {cfg_path}  (itt írhatod át a tárak helyét)")
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    port = args.port or int(cfg.get("port", 8800))
    prog_path = Path(cfg.get("progress_file", "tv_progress.json"))
    if not prog_path.is_absolute():
        prog_path = cfg_path.parent / prog_path

    Handler.lib = Library(cfg.get("sources"), cfg.get("scan"))
    Handler.prog = Progress(prog_path)
    Handler.work = Workouts(prog_path.with_name("tv_workouts.json"))
    Handler.people = People(prog_path.with_name("tv_people.json"))
    Handler.withings = Withings(prog_path.with_name("tv_withings.json"))
    threading.Thread(target=Handler.withings.loop, daemon=True).start()
    cache = Path(cfg.get("thumb_cache", "tv_thumbs"))
    if not cache.is_absolute():
        cache = cfg_path.parent / cache
    Handler.thumbs = Thumbs(cache)
    print("Tárak beolvasása...")
    Handler.lib.catalog()
    if Handler.thumbs.ffmpeg:
        print(f"Miniatűrök: {cache} (a hiányzókat a háttérben elkészítem)")
        Handler.thumbs.warm(Handler.lib)
        Handler.lib.on_build = lambda: Handler.thumbs.warm(Handler.lib)
    else:
        print("Miniatűrök: nincs ffmpeg, az eredeti képeket adom ki (videóhoz nincs miniatűr)")
    srv = Server(("0.0.0.0", port), Handler)
    main_ip, other = lan_ips()
    print("\nKész. A TV böngészőjében ezt a címet nyisd meg:")
    for ip in main_ip or other[:1] or ["<a gép IP-címe>"]:
        print(f"    http://{ip}:{port}")
    if main_ip and other:
        print("(Ha ez nem érhető el a TV-ről, a gép további címei: " + ", ".join(other) + ")")
    print("Edzésnapló (gépről, telefonról): ugyanez a cím /naplo végződéssel")
    print(f"Ezen a gépen: http://localhost:{port}\nLeállítás: Ctrl+C vagy zárd be az ablakot.")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    sys.exit(main())
