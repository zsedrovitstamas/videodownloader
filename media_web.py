#!/usr/bin/env python3
"""Böngészős felület a média-letöltőhöz (zenei felvételek, csoportos képek és videók).

Helyi szerver (csak ezen a gépen: 127.0.0.1, alapból a 8766-os porton), titkos tokennel védve.

    python media_web.py
    python media_web.py --port 9001 --no-browser
"""
from __future__ import annotations

import argparse
import html
import json
import secrets
import sys
import threading
import webbrowser
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import web_app
from media_downloader import BROWSERS, MODES, MediaDownloader, default_output_dir, parse_links
from web_app import Busy, open_folder

HERE = Path(__file__).resolve().parent
PAGE = HERE / "media_ui.html"


class MediaJob:
    """Az éppen futó (vagy utoljára futott) letöltés; egyszerre egy fut."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.running = False
        self.run_id = 0
        self.lines: list[str] = []
        self.pct = 0.0
        self.status = "Készen áll."
        self.result: dict | None = None
        self.stats = None
        self.downloader: MediaDownloader | None = None

    def _log(self, rid: int, msg: str) -> None:
        with self.lock:
            if rid == self.run_id:
                self.lines.append(msg)

    def _progress(self, rid: int, pct: float, text: str) -> None:
        with self.lock:
            if rid == self.run_id:
                self.pct, self.status = pct, text

    def start(self, links: list[str], kwargs: dict) -> None:
        with self.lock:
            if self.running:
                raise Busy
            self.running = True
            self.run_id += 1
            rid = self.run_id
            self.lines, self.pct, self.result = [], 0.0, None
            self.status = "Indul…"
            dl = MediaDownloader(log=lambda m: self._log(rid, m),
                                 progress=lambda p, t: self._progress(rid, p, t), **kwargs)
            self.downloader = dl
        threading.Thread(target=self._work, args=(rid, dl, links), daemon=True).start()

    def _work(self, rid: int, dl: MediaDownloader, links: list[str]) -> None:
        try:
            s = dl.run(links)
            result = {"videos": s.videos, "audios": s.audios, "images": s.images, "skipped": s.skipped,
                      "bytes": s.bytes, "failed": s.failed, "empty": s.empty, "cancelled": s.cancelled,
                      "text": dl.describe(s)}
        except Exception as exc:  # a szerver ne dőljön el egy váratlan hibától
            self._log(rid, f"✖ {exc}")
            result = {"videos": 0, "audios": 0, "images": 0, "skipped": 0, "bytes": 0, "failed": links,
                      "empty": [], "cancelled": False, "text": f"✖ {exc}"}
        with self.lock:
            self.running = False
            self.result = result
            if not result["cancelled"]:
                self.pct = 100.0
            self.status = "Megszakítva." if result["cancelled"] else "Kész."

    def cancel(self) -> None:
        with self.lock:
            if self.running and self.downloader:
                self.downloader.cancel()
                self.status = "Megszakítás…"

    def skip_wait(self) -> None:
        pass

    snapshot = web_app.Job.snapshot


def parse_config(data: dict) -> tuple[list[str], dict]:
    links = parse_links(str(data.get("links", "")))
    if not links:
        raise ValueError("Adj meg legalább egy linket.")
    mode = data.get("mode", "video")
    if mode not in MODES:
        raise ValueError("Ismeretlen letöltési mód.")
    browser = str(data.get("browser") or "").strip().lower()
    if browser and browser not in BROWSERS:
        raise ValueError("Ismeretlen böngésző.")
    cookies_file = str(data.get("cookiesFile") or "").strip().strip('"')
    if cookies_file:
        path = Path(cookies_file).expanduser()
        if not path.is_file():
            raise ValueError(f"A cookies.txt nem található: {path}")
        cookies_file = str(path)
    out_dir = str(data.get("outDir") or "").strip().strip('"') or str(default_output_dir())
    return links, {
        "out_dir": out_dir,
        "mode": mode,
        "images": bool(data.get("images", True)),
        "cookies_browser": browser or None,
        "cookies_file": cookies_file or None,
        "use_archive": not data.get("again"),
        "verbose": bool(data.get("verbose")),
    }


class Handler(web_app.Handler):
    server_version = "MediaDownloader"

    def do_GET(self) -> None:  # noqa: N802
        if urlparse(self.path).path != "/":
            return super().do_GET()
        if not self._guard(need_token=False):
            return
        nonce = secrets.token_urlsafe(12)
        page = (PAGE.read_text(encoding="utf-8")
                .replace("__NONCE__", nonce)
                .replace("__TOKEN__", self.server.token)
                .replace("__DEFAULT_DIR__", html.escape(str(default_output_dir()), quote=True)))
        csp = (f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; "
               "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
        self._send(200, page.encode(), "text/html; charset=utf-8",
                   {"Content-Security-Policy": csp, "X-Frame-Options": "DENY"})

    def do_POST(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        if path not in ("/api/start", "/api/open-folder"):
            return super().do_POST()
        if not self._guard():
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 <= length <= web_app.MAX_BODY:
                raise ValueError
            data = json.loads(self.rfile.read(length) or b"{}")
            if not isinstance(data, dict):
                raise ValueError
        except ValueError:
            self._json(400, {"error": "Hibás kérés."})
            return
        if path == "/api/start":
            try:
                links, kwargs = parse_config(data)
                self.server.job.start(links, kwargs)
            except ValueError as exc:
                self._json(400, {"error": str(exc)})
            except Busy:
                self._json(409, {"error": "Már fut egy letöltés."})
            else:
                self._json(200, {"ok": True, "links": len(links)})
            return
        folder = Path(str(data.get("outDir") or default_output_dir()).strip().strip('"')).expanduser()
        if not folder.is_dir():
            self._json(400, {"error": "A mappa még nem létezik (még nem töltöttél le semmit)."})
            return
        try:
            open_folder(folder)
        except Exception as exc:
            self._json(500, {"error": f"Nem sikerült megnyitni: {exc}"})
        else:
            self._json(200, {"ok": True})


class Server(web_app.Server):
    def __init__(self, port: int):
        web_app.ThreadingHTTPServer.__init__(self, ("127.0.0.1", port), Handler)
        self.token = secrets.token_urlsafe(24)
        self.allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        self.job = MediaJob()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Böngészős felület a média-letöltőhöz.")
    ap.add_argument("--port", type=int, default=8766, help="port (alapból: %(default)s)")
    ap.add_argument("--no-browser", action="store_true", help="ne nyissa meg automatikusan a böngészőt")
    args = ap.parse_args(argv)
    try:
        server = Server(args.port)
    except OSError as exc:
        print(f"Nem sikerült elindítani a szervert a(z) {args.port}-es porton: {exc}\n"
              "Próbálj másik portot: python media_web.py --port 9001", file=sys.stderr)
        return 1
    url = f"http://127.0.0.1:{args.port}/"
    print(f"Média-letöltő: {url}\nLeállítás: Ctrl+C (vagy zárd be ezt az ablakot)")
    if not args.no_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nLeállítva.")
    finally:
        server.job.cancel()
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
