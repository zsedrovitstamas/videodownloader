#!/usr/bin/env python3
"""YouTube Shorts letöltő – egy csatorna (vagy egyetlen Short) összes videóját
letölti a lehető legjobb felbontásban, rendezett fájlnevekkel.

Használat (parancssor):
    python shorts_downloader.py https://www.youtube.com/@ChrissiGlow/shorts
    python shorts_downloader.py @ChrissiGlow -o D:\\Shorts --limit 20

A grafikus felület a shorts_gui.py fájlban van, ugyanezt a motort használja.
"""
from __future__ import annotations

import argparse
import re
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable
from urllib.parse import urlparse, urlunparse

import yt_dlp
from yt_dlp.postprocessor.metadataparser import MetadataParserPP
from yt_dlp.utils import DownloadCancelled

# Fájlnév: <csatorna>/<feltöltés dátuma> - <cím> [<videó-azonosító>].<kiterjesztés>
# A cím max. 90 karakter; az azonosító garantálja, hogy két azonos című Short se írja felül egymást.
DEFAULT_TEMPLATE = (
    "%(uploader|ismeretlen)s/"
    "%(upload_date>%Y-%m-%d|0000-00-00)s - %(title).90s [%(id)s].%(ext)s"
)

# A cím végén lévő hashtagek levágása ("Szép smink #shorts #makeup" -> "Szép smink").
# A (?<=\S) miatt a csak hashtagekből álló cím érintetlen marad.
TRAILING_HASHTAGS = r"(?<=\S)(\s+#\S+)+\s*$"

# Legjobb felbontás, azon belül fps; azonos felbontásnál az elterjedtebb H.264/AAC kodek
# (ez minden lejátszón és vágóprogramban működik). A --any-codec ezt kikapcsolja.
FORMAT = "bv*+ba/b"
SORT_COMPAT = ["res", "fps", "vcodec:h264", "acodec:aac"]
SORT_ANY = ["res", "fps"]

JS_RUNTIMES = ("deno", "node", "bun", "quickjs")


def default_output_dir() -> Path:
    return Path.home() / "Videos" / "YouTube Shorts"


def normalize_url(text: str) -> str:
    """Elfogadja a '@csatorna' alakot és a csatorna főoldalát is; ezekből a /shorts fület csinálja."""
    t = text.strip()
    if not t:
        raise ValueError("Nincs megadva link.")
    if t.startswith("@"):
        t = "https://www.youtube.com/" + t
    if not re.match(r"https?://", t, re.I):
        t = "https://" + t
    p = urlparse(t)
    path = p.path.rstrip("/")
    if p.netloc.lower().endswith("youtube.com") and re.fullmatch(
        r"/(@[^/]+|channel/[^/]+|c/[^/]+|user/[^/]+)", path
    ):
        path += "/shorts"
    return urlunparse(p._replace(path=path, fragment=""))


def find_ffmpeg() -> str | None:
    """Rendszer ffmpeg, ennek hiányában az imageio-ffmpeg csomagban lévő."""
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def find_js_runtimes() -> dict[str, dict]:
    """A YouTube a jelenlegi yt-dlp-vel csak JS futtatókörnyezettel ad ki minden formátumot."""
    return {name: {} for name in JS_RUNTIMES if shutil.which(name)}


@dataclass
class Summary:
    downloaded: list[str] = field(default_factory=list)
    skipped: int = 0
    errors: int = 0
    cancelled: bool = False


class _Logger:
    """A yt-dlp üzeneteit a mi log-függvényünkbe vezeti, zajszűréssel."""

    def __init__(self, log: Callable[[str], None], summary: Summary, verbose: bool):
        self.log, self.summary, self.verbose = log, summary, verbose

    def debug(self, msg: str) -> None:
        if "has already been recorded in the archive" in msg or "has already been downloaded" in msg:
            self.summary.skipped += 1
            self.log("↷ Már letöltve, kihagyom.")
        elif self.verbose:
            self.log(msg)

    def info(self, msg: str) -> None:
        self.log(msg)

    def warning(self, msg: str) -> None:
        self.log("⚠ " + msg)

    def error(self, msg: str) -> None:
        self.summary.errors += 1
        self.log("✖ " + msg)


class ShortsDownloader:
    def __init__(
        self,
        out_dir: Path | str,
        *,
        log: Callable[[str], None] = print,
        progress: Callable[[float, str], None] | None = None,
        limit: int | None = None,
        compat_codec: bool = True,
        use_archive: bool = True,
        cookies_browser: str | None = None,
        cookies_file: str | None = None,
        template: str = DEFAULT_TEMPLATE,
        verbose: bool = False,
    ):
        self.out_dir = Path(out_dir).expanduser()
        self.log = log
        self.progress = progress or (lambda pct, text: None)
        self.limit = limit
        self.compat_codec = compat_codec
        self.use_archive = use_archive
        self.cookies_browser = cookies_browser
        self.cookies_file = cookies_file
        self.template = template
        self.verbose = verbose
        self._cancelled = False
        self._announced: set[str] = set()

    def cancel(self) -> None:
        self._cancelled = True

    # -- yt-dlp beállítások -------------------------------------------------
    def build_options(self, summary: Summary) -> dict:
        opts: dict = {
            "format": FORMAT,
            "format_sort": SORT_COMPAT if self.compat_codec else SORT_ANY,
            "merge_output_format": "mp4",
            "outtmpl": str(self.out_dir / self.template),
            "windowsfilenames": True,  # Windows-on tiltott karakterek cseréje, minden rendszeren
            "restrictfilenames": False,  # ékezetek maradhatnak
            "trim_file_name": 200,
            "writethumbnail": False,
            "ignoreerrors": "only_download",  # egy hibás videó ne állítsa le az egész csatornát
            "retries": 10,
            "fragment_retries": 10,
            "sleep_interval": 1,  # kíméletes tempó, kisebb esély a kitiltásra
            "max_sleep_interval": 3,
            "noprogress": True,
            "quiet": True,
            "no_warnings": False,
            "logger": _Logger(self.log, summary, self.verbose),
            "progress_hooks": [self._on_progress],
            "post_hooks": [lambda path: self._on_done(path, summary)],
            "match_filter": self._check_cancel,
            "postprocessors": [
                {
                    "key": "MetadataParser",
                    "when": "pre_process",
                    "actions": [(MetadataParserPP.replacer, "title", TRAILING_HASHTAGS, "")],
                }
            ],
        }
        ffmpeg = find_ffmpeg()
        if ffmpeg:
            opts["ffmpeg_location"] = ffmpeg
        js = find_js_runtimes()
        if js:
            opts["js_runtimes"] = js
        if self.limit:
            opts["playlistend"] = self.limit
        if self.use_archive:
            opts["download_archive"] = str(self.out_dir / "letoltott_azonositok.txt")
        if self.cookies_file:
            opts["cookiefile"] = self.cookies_file
        elif self.cookies_browser:
            opts["cookiesfrombrowser"] = (self.cookies_browser,)
        return opts

    # -- hookok ---------------------------------------------------------------
    def _check_cancel(self, info, *, incomplete=False):
        if self._cancelled:
            raise DownloadCancelled()
        return None

    def _on_progress(self, d: dict) -> None:
        if self._cancelled:
            raise DownloadCancelled()
        info = d.get("info_dict") or {}
        idx, total = info.get("playlist_index"), info.get("n_entries")
        if total and self.limit:
            total = min(total, self.limit)
        prefix = f"[{idx}/{total}] " if idx and total else ""
        title = info.get("title") or ""
        if d["status"] == "downloading":
            done = d.get("downloaded_bytes") or 0
            size = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            pct = 100 * done / size if size else 0
            speed = d.get("speed")
            speed_txt = f" – {speed / 1_048_576:.1f} MB/s" if speed else ""
            key = info.get("id") or title
            if key and key not in self._announced:
                self._announced.add(key)
                res = info.get("resolution") or ""
                self.log(f"⬇ {prefix}{title}" + (f" ({res})" if res else ""))
            self.progress(pct, f"{prefix}{title[:60]} – {pct:.0f}%{speed_txt}")
        elif d["status"] == "finished":
            self.progress(100, f"{prefix}{title[:60]} – feldolgozás…")

    def _on_done(self, path: str, summary: Summary) -> None:
        summary.downloaded.append(path)
        try:
            shown = str(Path(path).relative_to(self.out_dir))
        except ValueError:
            shown = path
        self.log(f"✔ Mentve: {shown}")

    # -- futtatás -----------------------------------------------------------
    def run(self, url: str) -> Summary:
        url = normalize_url(url)
        self.out_dir.mkdir(parents=True, exist_ok=True)
        summary = Summary()
        if not find_ffmpeg():
            self.log("⚠ Nincs ffmpeg: a legjobb minőség (külön videó+hang) nem fűzhető össze, "
                     "ezért csak az egyben elérhető formátum tölthető le. Lásd a README-t.")
        if not find_js_runtimes():
            self.log("⚠ Nincs Deno/Node.js telepítve: a YouTube a legjobb formátumokat enélkül "
                     "gyakran nem adja ki (alacsony felbontás). Lásd a README-t.")
        self.log(f"Forrás: {url}")
        self.log(f"Célmappa: {self.out_dir}")
        with yt_dlp.YoutubeDL(self.build_options(summary)) as ydl:
            try:
                ydl.download([url])
            except DownloadCancelled:
                summary.cancelled = True
                self.log("■ Megszakítva.")
            except yt_dlp.utils.DownloadError as exc:
                summary.errors += 1
                self.log(f"✖ {exc}")
        self.log(
            f"Kész: {len(summary.downloaded)} új videó, {summary.skipped} kihagyva, {summary.errors} hiba."
        )
        return summary


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="YouTube Shorts letöltése legjobb felbontásban.")
    ap.add_argument("url", help="csatorna Shorts-linkje (https://www.youtube.com/@Nev/shorts), @Nev, vagy egy Short linkje")
    ap.add_argument("-o", "--output", default=str(default_output_dir()), help="célmappa (alapból: %(default)s)")
    ap.add_argument("-n", "--limit", type=int, help="legfeljebb ennyi (legfrissebb) videót tölt le")
    ap.add_argument("--any-codec", action="store_true",
                    help="azonos felbontásnál ne részesítse előnyben a H.264-et (VP9/AV1 is jöhet)")
    ap.add_argument("--no-archive", action="store_true",
                    help="ne jegyezze fel a letöltötteket (újra letölt mindent)")
    ap.add_argument("--cookies-from-browser", metavar="BÖNGÉSZŐ", help="pl. edge, chrome, firefox")
    ap.add_argument("--cookies", metavar="FÁJL", help="cookies.txt (Netscape formátum)")
    ap.add_argument("--template", default=DEFAULT_TEMPLATE, help="yt-dlp kimeneti sablon (a célmappán belül)")
    ap.add_argument("-v", "--verbose", action="store_true", help="részletes yt-dlp napló")
    args = ap.parse_args(argv)

    dl = ShortsDownloader(
        args.output,
        limit=args.limit,
        compat_codec=not args.any_codec,
        use_archive=not args.no_archive,
        cookies_browser=args.cookies_from_browser,
        cookies_file=args.cookies,
        template=args.template,
        verbose=args.verbose,
    )
    try:
        summary = dl.run(args.url)
    except KeyboardInterrupt:
        print("\nMegszakítva.")
        return 130
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 2
    return 1 if summary.errors and not summary.downloaded else 0


if __name__ == "__main__":
    sys.exit(main())
