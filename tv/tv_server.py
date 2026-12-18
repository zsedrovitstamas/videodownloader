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
import json
import mimetypes
import os
import socket
import sys
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

from tv_adapters import ADAPTERS

HERE = Path(__file__).resolve().parent
PAGE = HERE / "tv_index.html"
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
    """A források katalógusa; a library.json változásakor (vagy /api/reload-ra) újraépül."""

    def __init__(self, sources):
        self.sources = sources
        self.roots = {s["id"]: Path(s["path"]) for s in sources}
        self.lock = threading.Lock()
        self.stamp = None
        self.data = None

    def _stamp(self):
        st = []
        for s in self.sources:
            root = self.roots[s["id"]]
            for p in [root / "library.json", root / "kurzus.json", *sorted(root.glob("*/kurzus.json"))]:
                try:
                    st.append((p.name, p.stat().st_mtime))
                except OSError:
                    pass
            st.append(s["id"])
        return st

    def catalog(self, force=False) -> bytes:
        with self.lock:
            stamp = self._stamp()
            if force or self.data is None or stamp != self.stamp:
                self.data = self._build()
                self.stamp = stamp
            return self.data

    def _build(self) -> bytes:
        out = {"sources": [], "items": {}, "built": time.strftime("%Y-%m-%d %H:%M:%S")}
        for s in self.sources:
            entry = {"id": s["id"], "title": s.get("title") or s["id"], "rows": [], "home": []}
            try:
                fn = ADAPTERS[s.get("type", "folder")]
                res = fn(s["id"], self.roots[s["id"]])
                entry.update(rows=res["rows"], home=res["home"])
                out["items"].update(res["items"])
                n = sum(1 for v in res["items"].values() if v["kind"] == "video")
                print(f"  {entry['title']}: {n} videó, {len(res['rows'])} sor  ({self.roots[s['id']]})")
            except Exception as e:  # egy hibás forrás ne vigye el a többit
                entry["error"] = f"{type(e).__name__}: {e}"
                print(f"  HIBA – {entry['title']} ({self.roots[s['id']]}): {entry['error']}")
            out["sources"].append(entry)
        return json.dumps(out, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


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
            if path.startswith("/m/"):
                return self._media(path)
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
            if urlparse(self.path).path != "/api/progress":
                return self._send(404, b"{}")
            n = int(self.headers.get("Content-Length") or 0)
            if n > 65536:
                return self._send(413, b"{}")
            self.prog.update(json.loads(self.rfile.read(n) or b"{}"))
            self._send(200, b'{"ok":true}')
        except (ValueError, TypeError):
            self._send(400, b'{"error":"bad request"}')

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
        self.send_header("Cache-Control", "max-age=86400" if ctype.startswith("image/") else "no-cache")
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


KNOWN_TITLES = {"lexfit": "Lexfit", "paola": "Paola Pilates", "kineto": "Kineto-flex"}


def detect_sources(base: Path) -> list[dict]:
    """A base mappa közvetlen almappáiból (és magából a base-ből) kitalálja a tárakat:
    library.json kihívásokkal = lexfit, gyűjteményekkel = paola, kurzus.json = kineto,
    egyéb videós mappa = folder (pl. YouTube, Reels). Az id a típus, hogy a mentett haladás megmaradjon."""
    from tv_adapters import VIDEO_EXT, _course_dirs
    found, used = [], set()
    for d in [base] + sorted(p for p in base.iterdir() if p.is_dir() and not p.name.startswith((".", "_", "#", "@"))):
        kind = None
        lib = d / "library.json"
        if lib.is_file():
            try:
                data = json.loads(lib.read_text(encoding="utf-8"))
            except ValueError:
                data = {}
            kind = "lexfit" if "challenges" in data or "programs" in data else "paola" if "collections" in data or "hubs" in data else None
        elif _course_dirs(d):
            kind = "kineto"
        elif d != base and any(p.suffix.lower() in VIDEO_EXT for p in d.rglob("*")):
            kind = "folder"
        if not kind:
            continue
        sid = kind if kind != "folder" else "".join(c for c in d.name.lower() if c.isalnum()) or "mappa"
        while sid in used:
            sid += "2"
        used.add(sid)
        found.append({"id": sid, "type": kind, "title": KNOWN_TITLES.get(kind, d.name), "path": str(d)})
        if d == base:
            break
    return found


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default=str(CONFIG))
    ap.add_argument("--port", type=int)
    ap.add_argument("--scan", metavar="MAPPA",
                    help="a mappa almappáiból felismeri a tárakat, beírja a beállításba, és kilép")
    args = ap.parse_args()
    cfg_path = Path(args.config)
    if args.scan:
        cfg = json.loads(cfg_path.read_text(encoding="utf-8")) if cfg_path.exists() else dict(DEFAULT_CONFIG)
        srcs = detect_sources(Path(args.scan))
        if not srcs:
            sys.exit(f"Nem találtam tárat itt: {args.scan}")
        cfg["sources"] = srcs
        cfg_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
        for s in srcs:
            print(f"  {s['title']:<16} ({s['type']}): {s['path']}")
        print(f"Beírva: {cfg_path}")
        return
    if not cfg_path.exists():
        cfg_path.write_text(json.dumps(DEFAULT_CONFIG, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Létrehoztam a beállítást: {cfg_path}  (itt írhatod át a tárak helyét)")
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    port = args.port or int(cfg.get("port", 8800))
    prog_path = Path(cfg.get("progress_file", "tv_progress.json"))
    if not prog_path.is_absolute():
        prog_path = cfg_path.parent / prog_path

    Handler.lib = Library(cfg["sources"])
    Handler.prog = Progress(prog_path)
    print("Tárak beolvasása...")
    Handler.lib.catalog()
    srv = Server(("0.0.0.0", port), Handler)
    main_ip, other = lan_ips()
    print("\nKész. A TV böngészőjében ezt a címet nyisd meg:")
    for ip in main_ip or other[:1] or ["<a gép IP-címe>"]:
        print(f"    http://{ip}:{port}")
    if main_ip and other:
        print("(Ha ez nem érhető el a TV-ről, a gép további címei: " + ", ".join(other) + ")")
    print(f"Ezen a gépen: http://localhost:{port}\nLeállítás: Ctrl+C vagy zárd be az ablakot.")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    sys.exit(main())
