#!/usr/bin/env python3
"""Böngészős felület a letöltőhöz.

Elindít egy helyi szervert (csak ezen a gépen érhető el: 127.0.0.1), és megnyitja az oldalt a
böngészőben. Az oldalon beilleszthető egy vagy több link; a letöltés ezen a gépen fut, az oldal
élőben mutatja a haladást.

    python web_app.py                # megnyitja a böngészőt (alapból a 8765-ös porton)
    python web_app.py --port 9000 --no-browser
"""
from __future__ import annotations

import argparse
import hmac
import html
import json
import secrets
import subprocess
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from shorts_downloader import BROWSERS, KINDS, Downloader, default_output_dir, parse_links, plan

HERE = Path(__file__).resolve().parent
PAGE = HERE / "web_ui.html"
MAX_BODY = 64 * 1024
MAX_LINKS = 200
MAX_TERMS_LEN = 1000


class Busy(Exception):
    pass


class Job:
    """Az éppen futó (vagy utoljára futott) letöltés állapota; egyszerre egy fut."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.running = False
        self.run_id = 0
        self.lines: list[str] = []
        self.pct = 0.0
        self.status = "Készen áll."
        self.result: dict | None = None
        self.stats: dict | None = None  # a legutóbbi részletes haladás (sebesség, hátralévő idő…)
        self.downloader: Downloader | None = None

    def _log(self, run_id: int, msg: str) -> None:
        with self.lock:
            if run_id == self.run_id:
                self.lines.append(msg)

    def _progress(self, run_id: int, pct: float, text: str) -> None:
        with self.lock:
            if run_id == self.run_id:
                self.pct, self.status = pct, text

    def _stats(self, run_id: int, data: dict) -> None:
        with self.lock:
            if run_id == self.run_id:
                self.stats = data

    def start(self, links: list[str], kwargs: dict) -> None:
        with self.lock:
            if self.running:
                raise Busy
            self.running = True
            self.run_id += 1
            rid = self.run_id
            self.lines, self.pct, self.result, self.stats = [], 0.0, None, None
            self.status = "Indul…"
            dl = Downloader(
                log=lambda m: self._log(rid, m),
                progress=lambda p, t: self._progress(rid, p, t),
                stats=lambda s: self._stats(rid, s),
                **kwargs,
            )
            dl.wait_hint = "kattints a „Folytatás most” gombra"
            self.downloader = dl
        threading.Thread(target=self._work, args=(rid, dl, links), daemon=True).start()

    def _work(self, rid: int, dl: Downloader, links: list[str]) -> None:
        result: dict
        try:
            s = dl.run(links)
            result = {
                "downloaded": len(s.downloaded),
                "skipped": s.skipped,
                "too_short": s.too_short,
                "filtered": s.filtered,
                "would_download": s.would_download,
                "dry_run": dl.dry_run,
                "bytes": s.bytes,
                "avg_speed": s.avg_speed,
                "unavailable": s.unavailable,
                "known_unavailable": s.known_unavailable,
                "rate_limited": s.rate_limited,
                "unresolved": s.unresolved,
                "errors": s.errors,
                "cancelled": s.cancelled,
            }
        except Exception as exc:  # a szerver ne dőljön el egy váratlan hibától
            self._log(rid, f"✖ {exc}")
            result = {"downloaded": 0, "skipped": 0, "too_short": 0, "filtered": 0, "would_download": 0,
                      "dry_run": False, "errors": 1, "cancelled": False}
        with self.lock:
            self.running = False
            self.result = result
            self.pct = 100.0 if not result["cancelled"] else self.pct
            self.status = "Megszakítva." if result["cancelled"] else "Kész."

    def cancel(self) -> None:
        with self.lock:
            if self.running and self.downloader:
                self.downloader.cancel()
                self.status = "Megszakítás…"

    def skip_wait(self) -> None:
        with self.lock:
            if self.running and self.downloader:
                self.downloader.skip_wait()

    def snapshot(self, since: int, run: int) -> dict:
        with self.lock:
            if run != self.run_id:
                since = 0  # új futás: az elejétől kérjük
            since = max(0, min(since, len(self.lines)))
            return {
                "running": self.running,
                "run": self.run_id,
                "lines": self.lines[since:],
                "next": len(self.lines),
                "pct": round(self.pct, 1),
                "status": self.status,
                "stats": self.stats,
                "result": self.result,
            }


def parse_config(data: dict) -> tuple[list[str], dict]:
    """A böngészőből jövő beállítások ellenőrzése; ValueError-ral jelzi a hibát (magyarul)."""
    links = parse_links(str(data.get("links", "")))
    if not links:
        raise ValueError("Adj meg legalább egy linket.")
    if len(links) > MAX_LINKS:
        raise ValueError(f"Legfeljebb {MAX_LINKS} link adható meg egyszerre.")

    kind = data.get("kind", "both")
    if kind not in KINDS:
        raise ValueError("Ismeretlen típus.")
    for link in links:
        plan(link, kind)  # hibás linknél ValueError

    try:
        min_minutes = float(data.get("minMinutes") or 0)
    except (TypeError, ValueError):
        raise ValueError("A percek száma szám legyen.") from None
    if not 0 <= min_minutes <= 1000:
        raise ValueError("A percek száma 0 és 1000 között legyen.")

    limit_raw = data.get("limit")
    limit = None
    if limit_raw not in (None, ""):
        try:
            limit = int(limit_raw)
        except (TypeError, ValueError):
            raise ValueError("A darabszám egész szám legyen, vagy hagyd üresen.") from None
        if limit < 1:
            raise ValueError("A darabszám legalább 1 legyen, vagy hagyd üresen.")

    try:
        fragments = int(data.get("fragments") or 4)
    except (TypeError, ValueError):
        raise ValueError("A párhuzamos darabok száma egész szám legyen (1-16).") from None
    if not 1 <= fragments <= 16:
        raise ValueError("A párhuzamos darabok száma 1 és 16 között legyen.")

    try:
        rate_wait = float(30 if data.get("rateWait") in (None, "") else data.get("rateWait"))
    except (TypeError, ValueError):
        raise ValueError("A rate limit utáni várakozás percben megadott szám legyen.") from None
    if not 0 <= rate_wait <= 120:
        raise ValueError("A rate limit utáni várakozás 0 és 120 perc között legyen.")

    include = str(data.get("include") or "").strip()
    exclude = str(data.get("exclude") or "").strip()
    if len(include) > MAX_TERMS_LEN or len(exclude) > MAX_TERMS_LEN:
        raise ValueError(f"A szólisták legfeljebb {MAX_TERMS_LEN} karakteresek lehetnek.")

    browser = str(data.get("browser") or ("edge" if data.get("edge") else "")).strip().lower()
    if browser and browser not in BROWSERS:
        raise ValueError("Ismeretlen böngésző.")
    cookies_file = str(data.get("cookiesFile") or "").strip().strip('"')  # a „Másolás útvonalként” idézőjelezi
    if cookies_file:
        cookies_path = Path(cookies_file).expanduser()
        if not cookies_path.is_file():
            raise ValueError(f"A cookies.txt nem található: {cookies_path}")
        cookies_file = str(cookies_path)

    out_dir = str(data.get("outDir") or "").strip() or str(default_output_dir())
    return links, {
        "out_dir": out_dir,
        "kind": kind,
        "min_minutes": min_minutes,
        "include": include,
        "exclude": exclude,
        "search_meta": bool(data.get("searchMeta")),
        "dry_run": bool(data.get("dryRun")),
        "fragments": fragments,
        "rate_wait_minutes": rate_wait,
        "open_browser": bool(data.get("openBrowser")),
        "save_metadata": bool(data.get("saveMetadata")),
        "multi_connection": bool(data.get("fast")),
        "include_playlists": bool(data.get("playlists")),
        "retry_unavailable": bool(data.get("retryUnavailable")),
        "limit": limit,
        "compat_codec": bool(data.get("compat", True)),
        "cookies_browser": browser or None,
        "cookies_file": cookies_file or None,
    }


def open_folder(path: Path) -> None:
    if sys.platform.startswith("win"):
        import os

        os.startfile(path)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, port: int):
        super().__init__(("127.0.0.1", port), Handler)
        self.token = secrets.token_urlsafe(24)
        self.allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        self.job = Job()


class Handler(BaseHTTPRequestHandler):
    server: Server  # type: ignore[assignment]
    server_version = "VideoDownloader"

    def log_message(self, format, *args):  # noqa: A002 - csendes
        pass

    # -- segédek ---------------------------------------------------------
    def _send(self, code: int, body: bytes, ctype: str, extra: dict[str, str] | None = None) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, obj: dict) -> None:
        self._send(code, json.dumps(obj, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def _guard(self, need_token: bool = True) -> bool:
        """DNS-rebinding és idegen oldalak elleni védelem: Host + titkos token."""
        if self.headers.get("Host", "") not in self.server.allowed_hosts:
            self._json(403, {"error": "Tiltott Host."})
            return False
        if need_token and not hmac.compare_digest(self.headers.get("X-Token", ""), self.server.token):
            self._json(403, {"error": "Érvénytelen token – töltsd újra az oldalt."})
            return False
        return True

    # -- GET -------------------------------------------------------------
    def do_GET(self) -> None:  # noqa: N802
        url = urlparse(self.path)
        if url.path == "/":
            if not self._guard(need_token=False):
                return
            nonce = secrets.token_urlsafe(12)
            page = (
                PAGE.read_text(encoding="utf-8")
                .replace("__NONCE__", nonce)
                .replace("__TOKEN__", self.server.token)
                .replace("__DEFAULT_DIR__", html.escape(str(default_output_dir()), quote=True))
            )
            csp = (
                f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; "
                "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
            )
            self._send(200, page.encode(), "text/html; charset=utf-8",
                       {"Content-Security-Policy": csp, "X-Frame-Options": "DENY"})
        elif url.path == "/api/status":
            if not self._guard():
                return
            q = parse_qs(url.query)
            try:
                since, run = int(q.get("since", ["0"])[0]), int(q.get("run", ["-1"])[0])
            except ValueError:
                since, run = 0, -1
            self._json(200, self.server.job.snapshot(since, run))
        else:
            self._json(404, {"error": "Nincs ilyen oldal."})

    # -- POST ------------------------------------------------------------
    def do_POST(self) -> None:  # noqa: N802
        if not self._guard():
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = -1
        if not 0 <= length <= MAX_BODY:
            self._json(413, {"error": "Túl nagy kérés."})
            return
        try:
            data = json.loads(self.rfile.read(length) or b"{}")
            if not isinstance(data, dict):
                raise ValueError
        except ValueError:
            self._json(400, {"error": "Hibás kérés."})
            return

        path = urlparse(self.path).path
        job = self.server.job
        if path == "/api/start":
            try:
                links, kwargs = parse_config(data)
                job.start(links, kwargs)
            except ValueError as exc:
                self._json(400, {"error": str(exc)})
            except Busy:
                self._json(409, {"error": "Már fut egy letöltés."})
            else:
                self._json(200, {"ok": True, "links": len(links)})
        elif path == "/api/skip-wait":
            job.skip_wait()
            self._json(200, {"ok": True})
        elif path == "/api/cancel":
            job.cancel()
            self._json(200, {"ok": True})
        elif path == "/api/open-folder":
            folder = Path(str(data.get("outDir") or default_output_dir())).expanduser()
            if not folder.is_dir():
                self._json(400, {"error": "A mappa még nem létezik (még nem töltöttél le semmit)."})
                return
            try:
                open_folder(folder)
            except Exception as exc:
                self._json(500, {"error": f"Nem sikerült megnyitni: {exc}"})
            else:
                self._json(200, {"ok": True})
        else:
            self._json(404, {"error": "Nincs ilyen művelet."})


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Böngészős felület a YouTube letöltőhöz.")
    ap.add_argument("--port", type=int, default=8765, help="port (alapból: %(default)s)")
    ap.add_argument("--no-browser", action="store_true", help="ne nyissa meg automatikusan a böngészőt")
    args = ap.parse_args(argv)

    try:
        server = Server(args.port)
    except OSError as exc:
        print(f"Nem sikerült elindítani a szervert a(z) {args.port}-es porton: {exc}\n"
              "Próbálj másik portot: python web_app.py --port 9000", file=sys.stderr)
        return 1
    url = f"http://127.0.0.1:{args.port}/"
    print(f"Böngészős felület: {url}\nLeállítás: Ctrl+C (vagy zárd be ezt az ablakot)")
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
