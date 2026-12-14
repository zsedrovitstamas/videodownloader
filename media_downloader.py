#!/usr/bin/env python3
"""Média-letöltő: zenei felvételek, iskolai (csoportos) képek és videók.

Kezelt linkek (soronként egy, vegyesen is):
    https://www.facebook.com/groups/CSOPORT/posts/POSZT/   -> a poszt képei ÉS videója
    https://www.facebook.com/watch/?v=…                     -> videó
    https://www.facebook.com/reel/…                         -> videó
    https://www.youtube.com/watch?v=…  (lejátszási lista is) -> videó
    (minden egyéb, amit a yt-dlp vagy a gallery-dl ismer)

Mit töltsön le:
    video  – videó a legjobb minőségben (mp4)
    audio  – csak a hang, mp3-ban (zenei felvételekhez)
    both   – a videó és mellé egy mp3 is
    images – csak a posztok képei, videó nélkül

A képeket a gallery-dl, a videókat a yt-dlp tölti le. A már letöltötteket újrafuttatáskor kihagyja.

    python media_downloader.py link1 link2 -o D:\\Média --mode audio
    python media_downloader.py --file linkek.txt
Böngészős felület: media_web.py (start_media.bat).
"""
from __future__ import annotations

import argparse
import os
import random
import re
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable
from urllib.parse import parse_qs, urlparse

import yt_dlp
from yt_dlp.postprocessor.metadataparser import MetadataParserPP
from yt_dlp.utils import DownloadCancelled

from shorts_downloader import (BROWSERS, FB_GENERIC_TITLE, FB_TITLE_STATS, FORMAT, SORT_COMPAT, _FbDatePP,
                               find_ffmpeg, find_js_runtimes, fmt_size)

MODES = ("video", "audio", "both", "images")
MODE_NAMES = {"video": "videó", "audio": "csak hang (mp3)", "both": "videó + mp3", "images": "csak képek"}

YT_ARCHIVE = "letoltott_videok.txt"
IMG_ARCHIVE = "letoltott_kepek.sqlite3"
FAILED_FILE = "sikertelen_linkek.txt"

_URL = re.compile(r"https?://\S+|(?:www\.|m\.)?(?:facebook\.com|fb\.watch|youtube\.com|youtu\.be)/\S+", re.I)
_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
_SAFE = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')

# yt-dlp: a posztban nincs videó (ez képes posztnál normális, nem hiba)
_NO_VIDEO = re.compile(r"no video formats found|cannot parse data|unsupported url|"
                       r"there.s no video in this post|no video|unable to extract", re.I)
# gallery-dl: a poszt set-oldalán nincs fotó (csak videós poszt) -> üres fbid-del kér, és 404-et kap
_NO_PHOTO = re.compile(r"photo/\?fbid=&|fbid=&set=", re.I)
_HAVE_ID = re.compile(r"\[([^\[\]]+)\]\.(mp4|mkv|webm|mov|m4a|mp3|opus)$", re.I)
_LOGIN = re.compile(r"log ?in|logged[- ]in|cookies|authenticat|private|not available to you|"
                    r"content isn.t available|checkpoint", re.I)


def default_output_dir() -> Path:
    videos = Path.home() / "Videos"
    return (videos if videos.is_dir() else Path.home()) / "Média letöltések"


def safe_name(text: str, fallback: str = "ismeretlen") -> str:
    text = _SAFE.sub("_", text or "").strip(" ._")
    return text[:80] or fallback


# -- linkek felismerése --------------------------------------------------------
@dataclass
class Link:
    url: str
    kind: str  # youtube | fb_video | fb_post | other
    folder: str  # a célmappán belüli almappa
    post_id: str = ""


def parse_links(text: str) -> list[str]:
    """Linkek kigyűjtése tetszőleges szövegből (soronként, szóközzel, vesszővel elválasztva), sorrendben, duplikátum nélkül."""
    seen, out = set(), []
    for m in _URL.finditer(text or ""):
        url = m.group(0).rstrip(".,;)]>\"'")
        if not url.lower().startswith("http"):
            url = "https://" + url
        key = url.rstrip("/")
        if key not in seen:
            seen.add(key)
            out.append(url)
    return out


def classify(url: str) -> Link:
    p = urlparse(url)
    host = (p.hostname or "").lower()
    if host.startswith(("m.", "mbasic.", "web.")) and "facebook.com" in host:
        url = url.replace(p.netloc, "www.facebook.com", 1)
        p = urlparse(url)
        host = "www.facebook.com"
    path = p.path

    if host.endswith(("youtube.com", "youtu.be")):
        return Link(url, "youtube", "YouTube")

    if host.endswith("fb.watch"):
        return Link(url, "fb_video", "Facebook/videók")
    if host.endswith("facebook.com"):
        if re.match(r"/(reel|watch)\b", path) or "/videos/" in path or path.startswith("/share/v/") \
                or path.startswith("/share/r/"):
            return Link(url, "fb_video", "Facebook/videók")
        m = re.match(r"/groups/([^/]+)/(?:posts|permalink)/(?:[\da-f]+/)?(\d+)", path)
        if m:
            return Link(url, "fb_post", f"Facebook/csoport_{safe_name(m.group(1))}", m.group(2))
        m = re.match(r"/[^/]+/posts/([^/?#]+)", path)
        if m:
            return Link(url, "fb_post", "Facebook/posztok", safe_name(m.group(1)))
        q = parse_qs(p.query)
        if path.startswith(("/photo", "/media/set", "/permalink.php", "/story.php", "/share/p/", "/share/")):
            pid = (q.get("story_fbid") or q.get("fbid") or q.get("set") or [path.strip("/").split("/")[-1]])[0]
            return Link(url, "fb_post", "Facebook/posztok", safe_name(pid))
        return Link(url, "fb_post", "Facebook/egyéb")
    return Link(url, "other", safe_name(host.removeprefix("www."), "egyéb"))


# -- összesítés ---------------------------------------------------------------
@dataclass
class Summary:
    videos: int = 0
    audios: int = 0
    images: int = 0
    skipped: int = 0  # már korábban letöltött fájlok
    bytes: int = 0
    failed: list[str] = field(default_factory=list)
    empty: list[str] = field(default_factory=list)  # nem találtunk benne letölthetőt
    cancelled: bool = False
    ok_links: int = 0


class _Cancelled(Exception):
    pass


class _YtLogger:
    def __init__(self, dl: "MediaDownloader"):
        self.dl = dl
        self.errors: list[str] = []

    def debug(self, msg: str) -> None:
        if msg.startswith("[download] ") and "has already been recorded in the archive" in msg:
            self.dl._yt_skipped += 1
        if self.dl.verbose and not msg.startswith("[debug]"):
            self.dl.log("  " + _ANSI.sub("", msg))

    info = debug

    def warning(self, msg: str) -> None:
        if self.dl.verbose:
            self.dl.log("  ⚠ " + _ANSI.sub("", msg))

    def error(self, msg: str) -> None:
        msg = _ANSI.sub("", msg).removeprefix("ERROR: ")
        self.errors.append(re.split(r";? please report this issue|\(caused by ", msg)[0].strip())


class MediaDownloader:
    def __init__(
        self,
        out_dir: str | Path | None = None,
        mode: str = "video",
        images: bool = True,
        cookies_browser: str | None = None,
        cookies_file: str | None = None,
        use_archive: bool = True,
        verbose: bool = False,
        log: Callable[[str], None] = print,
        progress: Callable[[float, str], None] | None = None,
    ):
        if mode not in MODES:
            raise ValueError(f"Ismeretlen mód: {mode}")
        self.out_dir = Path(out_dir or default_output_dir()).expanduser()
        self.mode = mode
        self.images = images
        self.cookies_browser = cookies_browser
        self.cookies_file = cookies_file
        self.use_archive = use_archive
        self.verbose = verbose
        self._user_log = log
        self._log_fh = None
        self.progress = progress or (lambda p, t: None)
        self._cancel = threading.Event()
        self._proc: subprocess.Popen | None = None
        self._yt_skipped = 0
        self._ids_cache: dict[str, set[str]] = {}
        self._i = 0
        self._n = 1

    def log(self, msg: str) -> None:
        """A felületre és a célmappa naplófájljába is (így a hibák a futás után is visszanézhetők)."""
        self._user_log(msg)
        if self._log_fh:
            try:
                self._log_fh.write(msg + "\n")
                self._log_fh.flush()
            except OSError:
                self._log_fh = None

    def cancel(self) -> None:
        self._cancel.set()
        proc = self._proc
        if proc and proc.poll() is None:
            try:
                proc.terminate()
            except OSError:
                pass

    # -- fő ciklus -------------------------------------------------------------
    def run(self, urls: list[str]) -> Summary:
        links = [classify(u) for u in urls]
        self._n = max(1, len(links))
        self.out_dir.mkdir(parents=True, exist_ok=True)
        try:
            log_dir = self.out_dir / "naplok"
            log_dir.mkdir(exist_ok=True)
            self._log_fh = open(log_dir / time.strftime("media_%Y-%m-%d_%H%M%S.txt"), "w", encoding="utf-8")
        except OSError:
            self._log_fh = None
        try:
            return self._run(links)
        finally:
            if self._log_fh:
                self._log_fh.close()
                self._log_fh = None

    def _run(self, links: list[Link]) -> Summary:
        s = Summary()
        self.log(time.strftime("Indítás: %Y-%m-%d %H:%M:%S"))
        self.log(f"Célmappa: {self.out_dir}")
        self.log(f"{len(links)} link · mód: {MODE_NAMES[self.mode]} · képek: {'igen' if self.images else 'nem'}")
        if self.cookies_file:
            self.log(f"Bejelentkezés: cookies.txt ({self.cookies_file})")
        elif self.cookies_browser:
            self.log(f"Bejelentkezés: a(z) {self.cookies_browser} böngésző sütijeivel")
        if not find_ffmpeg():
            self.log("⚠ Nincs ffmpeg: a videó és a hang nem fűzhető össze, mp3 sem készíthető.")

        for i, link in enumerate(links):
            if self._cancel.is_set():
                s.cancelled = True
                break
            self._i = i
            # menet közben a még hátralévők is benne vannak: ha az ablak bezárul, innen folytatható
            self._write_failed(s, [x.url for x in links[i:]])
            self.progress(100 * i / self._n, f"{i + 1}/{len(links)}: {link.url}")
            self.log(f"\n▶ [{i + 1}/{len(links)}] {link.url}")
            try:
                got = self._one(link, s)
            except _Cancelled:
                s.cancelled = True
                break
            except Exception as exc:  # egy link hibája ne állítsa le a többit
                self.log(f"  ✖ Váratlan hiba: {exc}")
                got = None
            if got is None:
                s.failed.append(link.url)
            elif got == 0:
                s.empty.append(link.url)
            else:
                s.ok_links += 1
            if i + 1 < len(links) and link.kind.startswith("fb") and not self._cancel.is_set():
                self._cancel.wait(random.uniform(2, 5))  # kíméletes tempó a Facebooknál

        self._write_failed(s, [x.url for x in links[len(s.failed) + len(s.empty) + s.ok_links:]]
                           if s.cancelled else [])
        self.log(time.strftime("Vége: %Y-%m-%d %H:%M:%S"))
        self.progress(100.0, "Kész." if not s.cancelled else "Megszakítva.")
        self.log("\n" + self.describe(s))
        return s

    def describe(self, s: Summary) -> str:
        parts = []
        if s.videos:
            parts.append(f"{s.videos} videó")
        if s.audios:
            parts.append(f"{s.audios} mp3")
        if s.images:
            parts.append(f"{s.images} kép")
        text = ("✔ Letöltve: " + ", ".join(parts)) if parts else "Nem töltöttem le új fájlt."
        if s.bytes:
            text += f" ({fmt_size(s.bytes)})"
        if s.skipped:
            text += f"\n• {s.skipped} fájl már korábban le volt töltve, kihagytam."
        if s.empty:
            text += f"\n• {len(s.empty)} linkben nem találtam letölthető képet vagy videót."
        if s.failed:
            text += (f"\n✖ {len(s.failed)} link nem sikerült; a listájuk: {self.out_dir / FAILED_FILE} "
                     "(újra beillesztheted őket).")
        if s.cancelled:
            text += (f"\n■ Megszakítva. A még le nem töltött linkek: {self.out_dir / FAILED_FILE} "
                     "(ezt beillesztve folytathatod).")
        return text

    def _write_failed(self, s: Summary, pending: list[str]) -> None:
        """A sikertelen (és menet közben/megszakításkor a még fel nem dolgozott) linkek listája."""
        path = self.out_dir / FAILED_FILE
        urls = list(dict.fromkeys(s.failed + pending))
        try:
            if urls:
                path.write_text("\n".join(urls) + "\n", encoding="utf-8")
            elif path.exists():
                path.unlink()
        except OSError:
            pass

    # -- egy link --------------------------------------------------------------
    def _one(self, link: Link, s: Summary) -> int | None:
        """A letöltött (vagy már meglévő) fájlok száma; None, ha hiba történt."""
        if self.mode == "images":
            return self._gallery_fb(link, s) if link.kind.startswith("fb") else self._gallery(link, s)
        if link.kind == "fb_post":
            imgs = self._gallery_fb(link, s) if self.images else 0
            vids = self._ytdlp(link, s, quiet_no_video=True)
            if (imgs is None and not vids) or (vids is None and not imgs):
                return None
            return (imgs or 0) + (vids or 0)
        got = self._ytdlp(link, s)
        if got is None and link.kind == "other" and self.images:
            return self._gallery(link, s)  # pl. képes oldal, amit csak a gallery-dl ismer
        return got

    # -- videó / hang: yt-dlp ---------------------------------------------------
    def _have_ids(self, folder: Path) -> set[str]:
        """A mappában (almappákkal) már meglévő médiafájlok [azonosítói] – archívum nélkül is felismeri őket.
        Csak hang módban csak az mp3-akat számolja (a videó mellé még kellhet mp3)."""
        key = f"{folder}|{self.mode == 'audio'}"
        if key not in self._ids_cache:
            ids = set()
            for _root, _dirs, names in os.walk(folder):
                for name in names:
                    m = _HAVE_ID.search(name)
                    if m and (self.mode != "audio" or m.group(2).lower() == "mp3"):
                        ids.add(m.group(1))
            self._ids_cache[key] = ids
        return self._ids_cache[key]

    def _yt_filter(self, link: Link):
        def check(info, *, incomplete=False):
            if incomplete or not info.get("id"):
                return None
            if str(info["id"]) in self._have_ids(self.out_dir / link.folder):
                self._yt_skipped += 1
                return "már megvan a mappában"
            return None
        return check

    def _yt_options(self, link: Link, logger: _YtLogger, done: list[str], cookies: bool = True) -> dict:
        folder = self.out_dir / link.folder
        if link.kind == "youtube":
            folder = folder / "%(uploader,channel|ismeretlen).80B"
        prefix = f"{link.post_id}_" if link.post_id else ""
        tmpl = f"%(upload_date>%Y-%m-%d|)s_{prefix}%(title).70B [%(id)s].%(ext)s"
        opts: dict = {
            "outtmpl": str(folder / tmpl),
            "windowsfilenames": True,
            "noplaylist": True,  # watch?v=…&list=… csak a videó; a /playlist link a teljes lista
            "ignoreerrors": "only_download",
            "retries": 10,
            "fragment_retries": 10,
            "concurrent_fragment_downloads": 4,
            "quiet": True,
            "noprogress": True,
            "logger": logger,
            "progress_hooks": [self._on_progress],
            "post_hooks": [done.append],
            "match_filter": self._yt_filter(link),
            "postprocessors": [
                {"key": "MetadataParser", "when": "pre_process",
                 # a Facebook néha csak „Facebook” címet ad (a felirat a leírásban van), vagy statisztikával kezdi
                 "actions": [(MetadataParserPP.interpretter, "%(title)s\n%(description)s", FB_GENERIC_TITLE),
                             (MetadataParserPP.replacer, "title", FB_TITLE_STATS, r"\1"),
                             (MetadataParserPP.replacer, "title", r"\s{2,}", " "),
                             (MetadataParserPP.replacer, "title", r"^\s+|\s+$", "")]},
                {"key": "FFmpegMetadata", "add_metadata": True},
            ],
        }
        if self.mode == "audio":
            opts["format"] = "ba/b"
        else:
            opts["format"] = FORMAT
            opts["format_sort"] = SORT_COMPAT
            opts["merge_output_format"] = "mp4"
        if self.mode in ("audio", "both"):
            opts["postprocessors"].insert(1, {"key": "FFmpegExtractAudio", "preferredcodec": "mp3",
                                              "preferredquality": "0"})
            opts["keepvideo"] = self.mode == "both"
        ffmpeg = find_ffmpeg()
        if ffmpeg:
            opts["ffmpeg_location"] = ffmpeg
        js = find_js_runtimes()
        if js:
            opts["js_runtimes"] = js
        if self.use_archive:
            # mód szerint külön archívum: ami videóként megvan, az mp3-ként még letölthető
            name = YT_ARCHIVE if self.mode != "audio" else YT_ARCHIVE.replace(".txt", "_mp3.txt")
            opts["download_archive"] = str(self.out_dir / name)
        if cookies and self.cookies_file:
            opts["cookiefile"] = self.cookies_file
        elif cookies and self.cookies_browser:
            opts["cookiesfrombrowser"] = (self.cookies_browser,)
        return opts

    def _on_progress(self, d: dict) -> None:
        if self._cancel.is_set():
            raise DownloadCancelled("megszakítva")
        if d.get("status") == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            part = (d.get("downloaded_bytes") or 0) / total if total else 0
            self.progress(100 * (self._i + part) / self._n,
                          f"{self._i + 1}/{self._n}: videó {int(part * 100)}% ({fmt_size(total)})")

    def _has_cookies(self) -> bool:
        return bool(self.cookies_file or self.cookies_browser)

    def _ytdlp(self, link: Link, s: Summary, quiet_no_video: bool = False) -> int | None:
        # Facebook: előbb bejelentkezés nélkül. Bejelentkezve a Facebook más oldalt ad, és a yt-dlp abból
        # néha egy egészen másik videót tölt le (a hírfolyamból); a sütiket csak akkor használjuk, ha nélkülük nem megy.
        if link.kind.startswith("fb") and self._has_cookies():
            got = self._ytdlp_once(link, s, quiet_no_video, cookies=False, final=False)
            if got is not None:
                return got
            self.log("  ↻ Újra próbálom bejelentkezve (a böngésző sütijeivel). Ellenőrizd, hogy a jó videó jött-e le!")
        return self._ytdlp_once(link, s, quiet_no_video, cookies=True)

    def _ytdlp_once(self, link: Link, s: Summary, quiet_no_video: bool, cookies: bool,
                    final: bool = True) -> int | None:
        logger = _YtLogger(self)
        done: list[str] = []
        self._yt_skipped = 0
        try:
            with yt_dlp.YoutubeDL(self._yt_options(link, logger, done, cookies)) as ydl:
                ydl.add_post_processor(_FbDatePP(), when="pre_process")
                ydl.download([link.url])
        except DownloadCancelled:
            raise _Cancelled from None
        except Exception as exc:
            logger.errors.append(str(exc))
        if self._cancel.is_set():
            raise _Cancelled

        files: list[Path] = []
        for path in done:
            p = Path(path)
            files.append(p)
            if self.mode == "both":  # a megtartott videó a kész mp3 mellett (a hook csak az mp3-at látja)
                for ext in (".mp4", ".mkv", ".webm", ".mov", ".m4a"):
                    if p.with_suffix(ext).exists():
                        files.append(p.with_suffix(ext))
        for p in files:
            try:
                s.bytes += p.stat().st_size
            except OSError:
                pass
            if p.suffix.lower() == ".mp3":
                s.audios += 1
            else:
                s.videos += 1
            self.log(f"  ✔ {p.name}")
        for p in files:
            m = _HAVE_ID.search(p.name)
            if m and (self.mode != "audio" or m.group(2).lower() == "mp3"):
                self._have_ids(self.out_dir / link.folder).add(m.group(1))
        s.skipped += self._yt_skipped
        if self._yt_skipped:
            self.log(f"  • már letöltve korábban ({self._yt_skipped})")
        got = len(done) + self._yt_skipped

        if got:
            return got
        if not logger.errors:
            return 0
        err = logger.errors[-1]
        if quiet_no_video and _NO_VIDEO.search(err):
            self.log("  • videó nincs a posztban")
            return 0
        self.log(f"  {'✖' if final else '⚠'} {err}")
        if final and _LOGIN.search(err) and not self._has_cookies():
            self.log("  ℹ Lehet, hogy bejelentkezés kell hozzá: válassz böngészőt (Firefox) "
                     "vagy adj meg cookies.txt fájlt a Bejelentkezés résznél.")
        return None

    # -- képek: gallery-dl ------------------------------------------------------
    def _gallery_fb(self, link: Link, s: Summary) -> int | None:
        """Facebook: előbb bejelentkezés nélkül (mint a videóknál), csak hiba esetén a sütikkel."""
        if not self._has_cookies():
            return self._gallery(link, s)
        got = self._gallery(link, s, cookies=False)
        if got is not None:
            return got
        self.log("  ↻ A képeket újra próbálom bejelentkezve.")
        return self._gallery(link, s)

    def _gallery(self, link: Link, s: Summary, cookies: bool = True) -> int | None:
        folder = self.out_dir / link.folder
        folder.mkdir(parents=True, exist_ok=True)
        prefix = f"{link.post_id}_" if link.post_id else ""
        cmd = [
            sys.executable, "-m", "gallery_dl", "--config-ignore",
            "-D", str(folder),
            "-f", prefix + "{num:?/_/>02}{id}.{extension}",
            "-o", "extractor.facebook.videos=false",  # a videót a yt-dlp tölti le, jobb minőségben
            "--sleep-request", "1-2",
        ]
        if self.use_archive:
            cmd += ["--download-archive", str(self.out_dir / IMG_ARCHIVE)]
        if cookies and self.cookies_file:
            cmd += ["--cookies", self.cookies_file]
        elif cookies and self.cookies_browser:
            cmd += ["--cookies-from-browser", self.cookies_browser]
        if self.verbose:
            cmd.append("-v")
        cmd.append(link.url)

        new = old = 0
        errors: list[str] = []
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
        flags = 0x08000000 if sys.platform.startswith("win") else 0  # CREATE_NO_WINDOW
        try:
            self._proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                          encoding="utf-8", errors="replace", env=env, creationflags=flags)
        except OSError as exc:
            self.log(f"  ✖ A gallery-dl nem indítható: {exc}")
            return None
        assert self._proc.stdout
        for raw in self._proc.stdout:
            line = _ANSI.sub("", raw).rstrip()
            if not line:
                continue
            if line.startswith("# "):
                old += 1
            elif "][error]" in line or "][warning]" in line:
                msg = line.split("] ", 1)[-1]
                if "][error]" in line:
                    errors.append(msg)  # a végén írjuk ki: a csak videós posztok 404-e nem hiba
                elif self.verbose:
                    self.log(f"  ⚠ {msg}")
            elif not line.startswith("[") and Path(line).is_file():
                path = Path(line)
                new += 1
                try:
                    s.bytes += path.stat().st_size
                except OSError:
                    pass
                self.log(f"  ✔ {path.name}")
                self.progress(100 * self._i / self._n, f"{self._i + 1}/{self._n}: {new} kép")
            elif self.verbose:
                self.log("  " + line)
        code = self._proc.wait()
        if not new and not old and errors and all(_NO_PHOTO.search(e) for e in errors):
            errors = []  # csak videós poszt: nincs benne fotó, ez nem hiba
            code = 4
        for e in errors:
            self.log(f"  ✖ {e}")
        self._proc = None
        if self._cancel.is_set():
            raise _Cancelled
        s.images += new
        s.skipped += old
        if old:
            self.log(f"  • {old} kép már letöltve korábban")
        if new or old:
            return new + old
        if code in (0, 4) and not errors:  # 4: nem talált semmit – pl. csak videós poszt
            self.log("  • kép nincs a posztban")
            return 0
        if any(_LOGIN.search(e) for e in errors) and not self._has_cookies():
            self.log("  ℹ Lehet, hogy bejelentkezés kell hozzá (Bejelentkezés rész: Firefox vagy cookies.txt).")
        elif not errors:
            self.log(f"  ✖ A képek letöltése nem sikerült (gallery-dl kilépési kód: {code}).")
        return None


# -- parancssor ---------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="Zenei felvételek, csoportos képek és videók letöltése.")
    ap.add_argument("links", nargs="*", help="linkek (Facebook poszt, watch, reel, YouTube…)")
    ap.add_argument("--file", help="szövegfájl a linkekkel (soronként egy)")
    ap.add_argument("-o", "--out", help=f"célmappa (alapból: {default_output_dir()})")
    ap.add_argument("--mode", choices=MODES, default="video", help="video, audio (mp3), both (videó + mp3) vagy images (csak képek)")
    ap.add_argument("--no-images", action="store_true", help="a posztok képeit ne töltse le")
    ap.add_argument("--cookies-from-browser", choices=BROWSERS, metavar="BÖNGÉSZŐ", help="pl. firefox")
    ap.add_argument("--cookies", metavar="FÁJL", help="cookies.txt (Netscape formátum)")
    ap.add_argument("--no-archive", action="store_true", help="a korábban letöltötteket is töltse le újra")
    ap.add_argument("-v", "--verbose", action="store_true")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    text = " ".join(args.links)
    if args.file:
        text += "\n" + Path(args.file).read_text(encoding="utf-8-sig")
    links = parse_links(text)
    if not links:
        print("Adj meg legalább egy linket.", file=sys.stderr)
        return 2
    dl = MediaDownloader(args.out, args.mode, not args.no_images, args.cookies_from_browser, args.cookies,
                         not args.no_archive, args.verbose)
    try:
        s = dl.run(links)
    except KeyboardInterrupt:
        dl.cancel()
        return 130
    return 1 if s.failed else 0


if __name__ == "__main__":
    sys.exit(main())
