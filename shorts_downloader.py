#!/usr/bin/env python3
"""YouTube/Facebook letöltő – egy YouTube-csatorna Shortjait és/vagy hosszabb (pl. edzés) videóit,
valamint egyes Facebook Reels/videó linkeket tölt le a lehető legjobb felbontásban,
rendezett fájlnevekkel.

Használat (parancssor):
    python shorts_downloader.py https://www.youtube.com/@ChrissiGlow/shorts
    python shorts_downloader.py @ChrissiGlow --kind both --min-minutes 5
    python shorts_downloader.py link1 link2 link3 -o D:\\Videok

Csak a hosszú videókra: long_videos.py. Böngészős felület: web_app.py.
A grafikus (tkinter) felület a shorts_gui.py fájlban van; mind ugyanezt a motort használja.
"""
from __future__ import annotations

import argparse
import base64
import json
import re
import shutil
import sys
import threading
import time
import unicodedata
import webbrowser
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Callable
from urllib.parse import ParseResult, parse_qs, urlencode, urlparse, urlunparse

import yt_dlp
from yt_dlp.cookies import CookieLoadError
from yt_dlp.postprocessor.common import PostProcessor
from yt_dlp.postprocessor.metadataparser import MetadataParserPP
from yt_dlp.utils import DownloadCancelled, MaxDownloadsReached

_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")  # terminál színkódok, amik a naplóban olvashatatlanok
_BOT_CHECK = re.compile(r"confirm you.{1,3}re not a bot", re.I)
_COOKIES_INVALID = re.compile(r"cookies are no longer valid", re.I)
_ERR_ID = re.compile(r"^\[[^\]]+\]\s+([^\s:]+):\s*(.*)$", re.S)  # "[youtube] ID: üzenet"

# Tartósan nem letölthető videók: nem érdemes minden futásnál újra próbálni. (minta, magyar ok)
# A magyar nyelvű fióknál a YouTube magyarul válaszol: az ismert magyar szövegeket is felismerjük.
_UNAVAILABLE = [
    (re.compile(r"members[- ]only|channel.s members|join this channel", re.I), "csak csatorna-tagoknak"),
    (re.compile(r"premium|requires payment|purchase|\brent\b", re.I), "fizetős / prémium előfizetés kell"),
    (re.compile(r"private video|priv[aá]t vide[oó]", re.I), "privát videó"),
    (re.compile(r"not available in your country|blocked it in your country|"
                r"has not made this video available in your country", re.I), "a te országodban nem érhető el"),
    (re.compile(r"video unavailable|has been removed|no longer available|been deleted|"
                r"account .{0,60}terminated|does not exist|copyright|"
                r"a vide[oó] nem [aá]ll rendelkez[eé]sre", re.I), "törölt vagy elérhetetlen videó"),
]

# Átmeneti jelzések (nem a videó hibája), angolul és magyarul:
# * rate limit: a YouTube korlátozza a kéréseket (a yt-dlp szerint akár egy órára)
#   "This content isn't available, try again later" / "Ez a tartalom nem áll rendelkezésre, próbáld meg újra később."
# * "nincs letölthető formátum": gyakran ugyanennek a korlátozásnak a mellékhatása
_RATE_LIMIT = re.compile(r"rate-limited by youtube|this content isn.t available, try again later|"
                         r"pr[oó]b[aá]ld meg [uú]jra k[eé]s[oő]bb", re.I)
_SOFT_FAIL = re.compile(r"requested format is not available|drm protected and only images", re.I)
_NO_TAB = re.compile(r"does not have an? (\w+) tab", re.I)  # "This channel does not have a videos tab"

# Zaj a naplóban: videónként többször is megjelenő, nem használható figyelmeztetések (részletes módban látszanak)
_NOISE_WARN = re.compile(
    r"formats have been skipped as they are (?:DRM protected|missing a URL)|"
    r"drm protected and only images are available|"
    r"Unsupported lockup view model content type|"
    r"YouTube said: INFO", re.I)

# Ártalmatlan hibasor (pl. az ffmpeg indexképes lépése): a videó ettől még elkészül
_FB_AUTH = re.compile(r"age-restricted and requires authentication|requires authentication", re.I)
_NOISE_ERR = re.compile(r"Did not get any data blocks", re.I)

# Helyi fájlhiba letöltés közben (Windowson víruskereső, OneDrive vagy zárolás okozhatja):
# "Unable to download video: [Errno 2] No such file or directory: '….mp4.part-Frag66'"
_LOCAL_ERR = re.compile(r"Unable to download video: \[(?:Errno|WinError) \d+\]")
_PART_ID = re.compile(r"\[([^\[\]\\/]+)\]\.[A-Za-z0-9]+\.part")  # a videó azonosítója az ideiglenes fájl nevéből

UNAVAILABLE_FILE = "elerhetetlen_azonositok.txt"
AUTH_STREAK_LIMIT = 3  # ennyi egymás utáni hitelesítési hiba után megáll / újraindul
MAX_RESTARTS = 2
RATE_STREAK_LIMIT = 3  # ennyi egymás utáni rate limit jelzés után várakozik
RATE_PRODUCTIVE_MIN = 10  # ennyi videó letöltése egy várakozás után: a várakozás sikeres volt, a létra újraindul
MAX_RATE_WAITS = 4  # forrásonként legfeljebb ennyiszer vár rate limit miatt, utána megáll
RATE_WAIT_CAP_MIN = 60  # a várakozás felső határa (a yt-dlp szerint a korlátozás akár egy óra)
MAX_EXTRA_PASSES = 2  # az átmenetileg elbukott videók újrapróbálásának köre egy forráson
EXTRA_PASS_PAUSE = 60  # másodperc két kör között


_LISTING = re.compile(r"/(shorts|videos|streams|live|featured|releases)$|^/playlist$")


def is_listing(url: str) -> bool:
    """Videólistát adó link (csatorna Shorts/Videók/… füle, lejátszási lista); a …/playlists fül nem, mert
    annak a bejegyzései maguk is listák, amiket be kell járni."""
    return bool(_LISTING.search(urlparse(url).path.rstrip("/")))


def classify_unavailable(text: str) -> str | None:
    """Ha a hibaüzenet tartósan elérhetetlen videóról szól, a magyar okot adja vissza."""
    if classify_transient(text):  # átmeneti hiba (rate limit stb.), nem jegyezzük fel
        return None
    for pattern, reason in _UNAVAILABLE:
        if pattern.search(text):
            return reason
    return None


def classify_transient(text: str) -> str | None:
    """'rate': a YouTube korlátoz; 'soft': nincs letölthető formátum (átmeneti); különben None."""
    if _RATE_LIMIT.search(text):
        return "rate"
    if _SOFT_FAIL.search(text):
        return "soft"
    if "try again" in text.lower():
        return "rate"
    return None


class _RestartNeeded(DownloadCancelled):
    """A sütik valószínűleg elévültek: az aktuális forrást friss sütikkel újra kell kezdeni."""


class _RateLimited(DownloadCancelled):
    """A YouTube korlátoz: várni kell, majd az aktuális forrást újra kell kezdeni."""


# Facebook-címek: „373 E megtekintés · 10 E reakció | felirat | Feltöltő” -> „felirat”
_FB_STAT = (r"\d[\d.,\s]*\s*(?:[EMKB]|ezer|millió)?\s*(?:megtekintés|megosztás|hozzászólás|reakció|"
            r"views?|reactions?|comments?|shares?|plays?)")
# A Facebook néha csak az általános oldalcímet ("Facebook") adja, a valódi felirat a leírásban van: azt használjuk címnek.
FB_GENERIC_TITLE = r"(?s)\A(?:Facebook|NA|)\n(?P<title>(?!NA\Z)[^\n]+)"
FB_TITLE_STATS = rf"^\s*{_FB_STAT}(?:\s*·\s*{_FB_STAT})*\s*\|\s*(.*?)(?:\s*\|\s*[^|]+)?$"

BROWSERS = ("edge", "chrome", "firefox")

HINT_CURL_CFFI = (
    "A Facebook böngészőutánzást vár, ehhez telepítened kell a curl_cffi csomagot: "
    "python -m pip install -U \"yt-dlp[curl-cffi]\" (a start_web.bat ezt indításkor megteszi)."
)
HINT_FB_AUTH = (
    "ℹ A Facebook ennél a videónál bejelentkezést (vagy korhatár-igazolást) kér. Ellenőrizd, hogy a Bejelentkezés "
    "blokkban az a böngésző van kiválasztva, amelyikbe a Facebookra beléptél, és hogy ott a videó megnyitva "
    "megnézhető-e. Egy-egy korhatáros videó a fiókodtól függően hibát adhat akkor is, ha a többi megy."
)

HINT_BOT_NO_COOKIES = (
    "ℹ A YouTube bot-ellenőrzést kér (bejelentkezés kell hozzá). Megoldás: válaszd ki a „Böngésző "
    "bejelentkezése” listában azt a böngészőt, amelyben be vagy jelentkezve a YouTube-ra (előbb zárd be "
    "teljesen), vagy add meg egy cookies.txt fájl útvonalát. Bejelentkezve a program lassabb tempóra vált, "
    "hogy kevésbé terhelje a fiókodat."
)
HINT_BOT_WITH_COOKIES = (
    "ℹ Bejelentkezett sütikkel is bot-ellenőrzést kapott. Lehet, hogy a sütik lejártak: jelentkezz be újra "
    "a YouTube-ra a böngészőben, és próbáld újra. Ha sokat töltöttél, a YouTube ideiglenesen korlátozhat: "
    "várj egy kicsit, és használd a „Legfeljebb” mezőt kisebb adagokhoz."
)
HINT_COOKIES_INVALID = (
    "ℹ A YouTube érvénytelennek jelölte a sütiket: a böngésző a háttérben megújította őket (ez biztonsági "
    "védelem). Tipp: zárd be a YouTube-lapokat a böngészőben, hogy ne forgassa tovább a sütiket; a letöltő "
    "bejelentkezett böngészőnél friss sütikkel újraindul."
)
HINT_LOCAL_FILE = (
    "ℹ Helyi fájlhiba az ideiglenes (.part) fájlokkal: a Windows, a víruskereső vagy a OneDrive zárolhatta vagy "
    "törölhette őket. A letöltő a hátralévő darabokat mostantól egyesével tölti, és a hibás videót a forrás végén "
    "újra megpróbálja. Ha gyakran előfordul: válassz célmappát a OneDrive-on és a víruskereső élő védelmén kívül "
    "(pl. C:\\Letoltesek), és állítsd a „Párhuzamos darabok” értékét 1-re."
)
HINT_COOKIE_LOAD = (
    "ℹ A böngésző sütijeit nem sikerült kiolvasni. Zárd be teljesen a böngészőt (a háttérfolyamatait is), "
    "vagy válassz másik böngészőt (Firefoxnál nem kell bezárni), vagy add meg egy cookies.txt fájl útvonalát."
)

KIND_SHORTS = "Shorts"
KIND_VIDEOS = "Videók"
KINDS = ("shorts", "videos", "both")

# Fájlnév: <csatorna>/<Shorts|Videók>/<feltöltés dátuma> - <cím> [<azonosító>].<kiterjesztés>
# A cím max. 90 karakter; az azonosító garantálja, hogy két azonos című videó se írja felül egymást.
DEFAULT_TEMPLATE = (
    "%(uploader|ismeretlen)s/{kind}/"
    "%(upload_date>%Y-%m-%d,release_date>%Y-%m-%d,timestamp>%Y-%m-%d|0000-00-00)s - %(title).90s [%(id)s].%(ext)s"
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
    return Path.home() / "Videos" / "YouTube letöltések"


# -- linkek ------------------------------------------------------------------
@dataclass(frozen=True)
class Target:
    url: str
    folder: str  # KIND_SHORTS vagy KIND_VIDEOS (almappa a csatorna mappáján belül)
    apply_filters: bool  # élnek-e rá a szűrők (szavak; hosszú YouTube-videóknál a min. hossz is): csatorna-fülek,
    # lejátszási listák, Shorts-fül, Facebook Reels/videók


_CHANNEL_ROOT = re.compile(r"/(@[^/]+|channel/[^/]+|c/[^/]+|user/[^/]+)")
_SINGLE_VIDEO = re.compile(r"/(shorts|live|embed|v)/[^/]+")


def parse_links(text: str) -> list[str]:
    """Szóközzel, vesszővel vagy sortöréssel elválasztott linkek, duplikátumok nélkül."""
    seen: dict[str, None] = {}
    for tok in re.split(r"[\s,]+", text.strip()):
        if tok:
            seen.setdefault(tok)
    return list(seen)


def _parse(text: str) -> ParseResult:
    t = text.strip()
    if not t:
        raise ValueError("Nincs megadva link.")
    if t.startswith("@"):
        t = "https://www.youtube.com/" + t
    if not re.match(r"https?://", t, re.I):
        t = "https://" + t
    p = urlparse(t)
    host = p.hostname or ""
    if " " in t or not ("." in host or host == "localhost"):
        raise ValueError(f"Hibás link: {text}")
    return p


KIND_REELS = "Reels"

FB_LIST_HELP = (
    "A Facebook profil/oldal Reels (vagy Videók) fülét a letöltő nem tudja végigjárni, mert a yt-dlp-ben "
    "nincs hozzá lista-kinyerő; csak az egyes Reels/videó linkeket (…/reel/12345…) tölti le. "
    "Gyűjtsd ki a Reels linkeket a böngészőből (a böngészős oldalon a „Facebook Reels linkjeinek "
    "gyűjtése” blokk), és illeszd be őket soronként a Linkek mezőbe."
)


def _plan_facebook(p: ParseResult, path: str) -> Target:
    """Egyetlen Facebook Reel/videó; a profil- és oldalfüleket nem tudjuk listázni."""
    from yt_dlp.extractor.facebook import FacebookIE, FacebookReelIE

    url = urlunparse(p._replace(fragment=""))
    host = p.netloc.lower()
    is_reel = path.startswith("/reel/") or path.startswith("/share/r/")
    if FacebookReelIE.suitable(url):
        return Target(urlunparse(p._replace(query="", fragment="")), KIND_REELS, True)
    if FacebookIE.suitable(url):
        return Target(url, KIND_VIDEOS, True)
    # rövid/megosztott linkek: a yt-dlp általános kinyerője követi az átirányítást a valódi videóra
    if host == "fb.watch" or re.match(r"/share/(v|r|p)/[^/]+", path):
        return Target(urlunparse(p._replace(query="", fragment="")), KIND_REELS if is_reel else KIND_VIDEOS, True)
    raise ValueError(f"{FB_LIST_HELP} (Link: {url})")


def plan(text: str, kind: str = "shorts", playlists: bool = False) -> list[Target]:
    """Egy linkből letöltési célokat készít.

    * csatorna főoldala / @név  -> a kiválasztott fül(ek): shorts, videos, vagy mindkettő;
      playlists=True esetén a …/playlists fül is (a listák videóit egyenként tölti)
    * csatorna fül (/shorts, /videos, /streams…) vagy lejátszási lista -> úgy, ahogy van
    * egyetlen videó (watch?v=, youtu.be, /shorts/ID) -> úgy, ahogy van, perc-szűrő nélkül
    """
    if kind not in KINDS:
        raise ValueError(f"Ismeretlen típus: {kind} (lehet: {', '.join(KINDS)})")
    p = _parse(text)
    host = p.netloc.lower()
    path = p.path.rstrip("/")
    yt = host.endswith("youtube.com") or host == "youtu.be"

    if host == "fb.watch" or host == "facebook.com" or host.endswith(".facebook.com"):
        return [_plan_facebook(p, path)]

    if yt and _CHANNEL_ROOT.fullmatch(path):
        tabs = {"shorts": ["shorts"], "videos": ["videos"], "both": ["shorts", "videos"]}[kind]
        if playlists:
            tabs = tabs + ["playlists"]
        return [
            Target(
                urlunparse(p._replace(path=f"{path}/{t}", query="", fragment="")),
                KIND_SHORTS if t == "shorts" else KIND_VIDEOS,
                True,  # a csatorna-fülekre és a lejátszási listákra élnek a szűrők (a Shortokra csak a szószűrő)
            )
            for t in tabs
        ]

    url = urlunparse(p._replace(path=path, fragment=""))
    is_short = path.endswith("/shorts") or path.startswith("/shorts/")
    single = (
        not yt  # nem YouTube link: egyetlen videóként kezeljük
        or host == "youtu.be"
        or path == "/watch"
        or bool(_SINGLE_VIDEO.fullmatch(path))
    )
    if is_short:
        # a csatorna Shorts-füle szűrhető; egy konkrét Short linkje (/shorts/ID) nem: azt kifejezetten kérted
        return [Target(url, KIND_SHORTS, path.endswith("/shorts"))]
    if single and yt:
        # Egy videó linkjében lévő lejátszási lista-paramétert (list=, index=…) eldobjuk, különben a
        # yt-dlp az egész listát letöltené.
        query = ""
        if path == "/watch":
            v = parse_qs(p.query).get("v", [""])[0]
            query = urlencode({"v": v}) if v else p.query
        url = urlunparse(p._replace(path=path, query=query, fragment=""))
    return [Target(url, KIND_VIDEOS, not single)]


def normalize_url(text: str) -> str:
    """Visszafelé kompatibilis: az első cél linkje (alapból a csatorna /shorts fülje)."""
    return plan(text, "shorts")[0].url


# -- külső eszközök -----------------------------------------------------------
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


def has_ejs() -> bool:
    """A yt-dlp-ejs csomag a YouTube JS-védelmét (n challenge) oldja meg; nélküle csak storyboard képek maradnak."""
    import importlib.util
    try:
        return importlib.util.find_spec("yt_dlp_ejs") is not None
    except (ImportError, ValueError):
        return False


def has_curl_cffi() -> bool:
    """A Facebook a yt-dlp-től böngészőutánzást (impersonation) vár; ehhez kell a curl_cffi csomag."""
    import importlib.util
    try:
        return importlib.util.find_spec("curl_cffi") is not None
    except (ImportError, ValueError):
        return False


_FB_VIDEO_ID = re.compile(r"facebook\.com/(?:reel/|[^?#]*?/videos/(?:[^/?#]+/)?|watch/?\?(?:[^#]*&)?v=)(\d+)", re.I)


def _fb_video_id(url: str) -> str | None:
    """A Facebook-link videóazonosítója (a yt-dlp archívumában „facebook AZONOSÍTÓ” néven), ha egyértelmű."""
    m = _FB_VIDEO_ID.search(url)
    return m.group(1) if m else None


def _fb_asset_age_days(info: dict) -> int | None:
    """A Facebook-videó CDN-linkjének „efg” paraméterében (base64 JSON) szerepel az „asset_age_days”: hány napja töltötték fel."""
    for fmt in info.get("formats") or []:
        try:
            token = parse_qs(urlparse(fmt.get("url") or "").query).get("efg", [""])[0]
            data = json.loads(base64.urlsafe_b64decode(token + "=" * (-len(token) % 4)))
            days = data.get("asset_age_days")
            if isinstance(days, int) and days >= 0:
                return days
        except (ValueError, TypeError, KeyError, AttributeError):
            continue
    return None


class _FbDatePP(PostProcessor):
    """Ha a Facebook nem ad feltöltési dátumot (szegényes oldal), a CDN-link korából becsüli (±1 nap)."""

    def run(self, info):
        if str(info.get("extractor_key") or "").startswith("Facebook") and not (
                info.get("upload_date") or info.get("timestamp") or info.get("release_date")):
            days = _fb_asset_age_days(info)
            if days is not None:
                ts = int(info.get("epoch") or time.time()) - days * 86400
                info["timestamp"] = ts
                info["upload_date"] = time.strftime("%Y%m%d", time.gmtime(ts))
        return [], info


def is_facebook_url(url: str) -> bool:
    host = urlparse(url).netloc.lower()
    return host == "fb.watch" or host == "facebook.com" or host.endswith(".facebook.com")


def find_aria2c() -> str | None:
    """Több kapcsolatos (gyors) letöltéshez; külön telepítendő (winget install aria2.aria2)."""
    return shutil.which("aria2c")


def fmt_duration(seconds: float) -> str:
    m, s = divmod(int(seconds), 60)
    h, m = divmod(m, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def fmt_size(n: float | None) -> str:
    """Bájtok emberi alakban, tizedesvesszővel: 28 311 552 -> '27,0 MB'."""
    if not n:
        return "?"
    unit = "B"
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            break
        n /= 1024
    text = f"{n:.0f}" if unit == "B" else f"{n:.1f}"
    return f"{text.replace('.', ',')} {unit}"


def fmt_speed(bytes_per_sec: float | None) -> str:
    return f"{fmt_size(bytes_per_sec)}/s" if bytes_per_sec else "?"


# -- szószűrők ----------------------------------------------------------------
def _norm(text: str) -> str:
    """Kis-/nagybetű és ékezet nélküli alak: 'Edzés' és 'EDZES' ugyanaz."""
    folded = unicodedata.normalize("NFKD", text.casefold())
    return "".join(c for c in folded if not unicodedata.combining(c))


def compile_terms(spec: str | list[str] | None) -> list[tuple[str, re.Pattern]]:
    """'edzés*, workout, #ad' -> [(megjelenített szó, minta), …]

    A szó teljes szóra illeszkedik; a végére tett '*' a szó elejére illeszkedést jelent
    (az 'edzés*' megtalálja az 'edzések', 'edzésterv' szavakat is). Vessző, pontosvessző vagy
    sortörés választja el őket. Több szavas kifejezés is lehet ('full body').
    """
    if not spec:
        return []
    items = re.split(r"[,;\n]+", spec) if isinstance(spec, str) else list(spec)
    terms: list[tuple[str, re.Pattern]] = []
    for raw in items:
        raw = raw.strip()
        prefix = raw.endswith("*")
        norm = _norm(raw.rstrip("*").strip())
        if not norm:
            continue
        pattern = r"(?<!\w)" + re.escape(norm) + ("" if prefix else r"(?!\w)")
        terms.append((raw, re.compile(pattern)))
    return terms


# -- motor --------------------------------------------------------------------
@dataclass
class Summary:
    downloaded: list[str] = field(default_factory=list)
    skipped: int = 0  # már letöltött, vagy élő közvetítés
    too_short: int = 0
    filtered: int = 0  # a szószűrő miatt kihagyott
    unavailable: int = 0  # most derült ki, hogy tartósan nem tölthető le (tagoknak szóló, privát…)
    known_unavailable: int = 0  # korábbról ismert elérhetetlen, ezért kihagyott
    would_download: int = 0  # csak listázás módban: ennyit töltene le
    bytes: int = 0  # a futás alatt letöltött adatmennyiség
    avg_speed: float | None = None  # átlagsebesség (B/s), a videók közti szünetekkel együtt
    rate_limited: int = 0  # ennyi videónál jelzett rate limitet a YouTube
    soft_failed: int = 0  # átmenetileg nem volt letölthető formátum
    unresolved: int = 0  # az újrapróbálások után is átmenetileg elbukott videók
    errors: int = 0
    cancelled: bool = False


class _Logger:
    """A yt-dlp üzeneteit a mi log-függvényünkbe vezeti: zajszűrés, az ismétlődő „kihagyva” sorok összevonása."""

    def __init__(self, raw_log: Callable[[str], None], summary: Summary, verbose: bool,
                 using_cookies: bool = False,
                 on_unavailable: Callable[[str, str], None] | None = None,
                 on_auth_problem: Callable[[], None] | None = None,
                 on_local_error: Callable[[str | None], None] | None = None,
                 on_rate_limit: Callable[[str], None] | None = None,
                 on_soft_fail: Callable[[str], None] | None = None,
                 on_video_failed: Callable[[str], None] | None = None):
        self._raw, self.summary, self.verbose = raw_log, summary, verbose
        self.using_cookies = using_cookies
        self.on_local_error = on_local_error  # (videó-azonosító vagy None): helyi fájlhiba letöltés közben
        self.on_unavailable = on_unavailable  # (videó-azonosító, ok): tartósan nem letölthető videó
        self.on_auth_problem = on_auth_problem  # bot-ellenőrzés vagy érvénytelen sütik
        self.on_rate_limit = on_rate_limit  # (videó-azonosító): a YouTube korlátoz
        self.on_soft_fail = on_soft_fail  # (videó-azonosító): átmenetileg nincs letölthető formátum
        self.on_video_failed = on_video_failed  # (videó-azonosító): bármilyen hiba egy videónál
        self._local_hint_shown = False
        self._bot_hint_shown = False
        self._cookie_hint_shown = False
        self.shared_hints: set[str] = set()
        self.on_fb_auth: Callable[[str], None] | None = None  # (videó-azonosító): a Facebook bejelentkezést kér
        self._skips: dict[str, int] = {}

    # -- kimenet --------------------------------------------------------------
    def log(self, msg: str) -> None:
        self.flush()  # a felgyűlt „kihagyva” számlálót előbb kiírjuk, hogy a sorrend helyes maradjon
        self._raw(_ANSI.sub("", msg))

    def _skip(self, kind: str) -> None:
        self._skips[kind] = self._skips.get(kind, 0) + 1

    def flush(self) -> None:
        """A kihagyott videók (már letöltve, túl rövid…) egyetlen összesítő sorban jelennek meg."""
        if not self._skips:
            return
        names = {"already": "már letöltve", "short": "túl rövid", "filtered": "a szűrő miatt",
                 "known": "korábban elérhetetlen", "deferred": "ebben a körben már hibázott", "other": "egyéb"}
        parts = [f"{n} {names[k]}" for k, n in self._skips.items() if n]
        self._skips = {}
        self._raw("↷ Kihagyva: " + ", ".join(parts))

    # -- a yt-dlp logger felülete ----------------------------------------------
    def debug(self, msg: str) -> None:
        msg = _ANSI.sub("", msg)
        if "has already been recorded in the archive" in msg or "has already been downloaded" in msg:
            self.summary.skipped += 1
            self._skip("already")
        elif "Kihagyva (" in msg:  # a saját szűrőnk üzenete
            if "túl rövid" in msg:
                self.summary.too_short += 1
                self._skip("short")
            elif "Kihagyva (szűrő" in msg:
                self.summary.filtered += 1
                self._skip("filtered")
            elif "korábban elérhetetlen" in msg:
                self.summary.known_unavailable += 1
                self._skip("known")
            elif "ebben a körben már hibázott" in msg:
                self._skip("deferred")
            else:
                self.summary.skipped += 1
                self._skip("other")
            if self.verbose:
                self.log("   " + msg.removeprefix("[download] "))
        elif self.verbose:
            self.log(msg)

    def info(self, msg: str) -> None:
        self.log(msg)

    def warning(self, msg: str) -> None:
        msg = _ANSI.sub("", msg)
        if _NOISE_WARN.search(msg) and not self.verbose:
            return  # videónként ismétlődő, a letöltést nem érintő figyelmeztetés
        self.log("⚠ " + msg)
        if _COOKIES_INVALID.search(msg):
            if not self._cookie_hint_shown:
                self._cookie_hint_shown = True
                self.log(HINT_COOKIES_INVALID)
            if self.on_auth_problem:
                self.on_auth_problem()

    def error(self, msg: str) -> None:
        msg = _ANSI.sub("", msg).removeprefix("ERROR: ")
        if not msg.strip() or (_NOISE_ERR.search(msg) and not self.verbose):
            return  # üres vagy ártalmatlan (a videó ettől még letöltődik) hibasor: nem számoljuk hibának
        m = _ERR_ID.match(msg)
        vid, text = (m.group(1), m.group(2)) if m else (None, msg)

        no_tab = _NO_TAB.search(msg)
        if no_tab:  # nem hiba: a csatornának egyszerűen nincs ilyen füle
            self.log(f"ℹ A csatornának nincs „{no_tab.group(1)}” füle, kihagyom.")
            return

        kind = classify_transient(text)
        if kind and vid:
            # nem a videó hibája: nem jegyezzük fel véglegesen, később újra próbáljuk
            if kind == "rate":
                self.summary.rate_limited += 1
                n = self.summary.rate_limited
                if n == 1 or n % 10 == 0:
                    self.log(f"⏳ A YouTube korlátozza a kéréseket (rate limit), {n} videónál jelezte eddig; "
                             f"legutóbb: {vid}")
                if self.on_rate_limit:
                    self.on_rate_limit(vid)
            else:
                self.summary.soft_failed += 1
                n = self.summary.soft_failed
                if n == 1 or n % 10 == 0:
                    self.log(f"⏳ {vid}: most nincs letölthető formátum (átmeneti), később újra próbálom "
                             f"({n}. ilyen).")
                if self.on_soft_fail:
                    self.on_soft_fail(vid)
            if self.verbose:
                self.log("   " + msg)
            return

        reason = classify_unavailable(text) if vid else None
        if vid and reason:
            # nem valódi hiba: a videó tartósan nem tölthető le. Feljegyezzük, hogy legközelebb ne próbálkozzunk.
            self.summary.unavailable += 1
            link = (f" https://www.youtube.com/watch?v={vid}" if msg.startswith("[youtube]")
                    else f" https://www.facebook.com/watch/?v={vid}" if msg.startswith("[facebook") else "")
            self.log(f"⊘ Nem tölthető le ({reason}): {vid}{link} – a következő futásoknál kihagyom.")
            if self.verbose:
                self.log("   " + msg)
            if self.on_unavailable:
                self.on_unavailable(vid, reason)
            return

        self.summary.errors += 1
        self.log("✖ " + msg)
        if vid and msg.startswith("[facebook") and _FB_AUTH.search(msg) and self.on_fb_auth:
            self.on_fb_auth(vid)
        if msg.startswith("[facebook") and _FB_AUTH.search(msg) and "fb_auth" not in self.shared_hints:
            self.shared_hints.add("fb_auth")  # futásonként egyszer (a naplózó forrásonként új)
            self.log(HINT_FB_AUTH if has_curl_cffi() else HINT_FB_AUTH + " " + HINT_CURL_CFFI)
        if vid and self.on_video_failed:
            self.on_video_failed(vid)
        if _LOCAL_ERR.search(msg):
            if not self._local_hint_shown:
                self._local_hint_shown = True
                self.log(HINT_LOCAL_FILE)
            if self.on_local_error:
                part = _PART_ID.search(msg)
                self.on_local_error(part.group(1) if part else None)
        if _BOT_CHECK.search(msg):
            if not self._bot_hint_shown:  # a tanácsot elég egyszer kiírni
                self._bot_hint_shown = True
                self.log(HINT_BOT_WITH_COOKIES if self.using_cookies else HINT_BOT_NO_COOKIES)
            if self.on_auth_problem:
                self.on_auth_problem()


class Downloader:
    def __init__(
        self,
        out_dir: Path | str,
        *,
        log: Callable[[str], None] = print,
        progress: Callable[[float, str], None] | None = None,
        stats: Callable[[dict], None] | None = None,
        kind: str = "shorts",
        min_minutes: float = 0,
        include: str | list[str] | None = None,
        exclude: str | list[str] | None = None,
        search_meta: bool = False,
        dry_run: bool = False,
        fragments: int = 4,
        multi_connection: bool = False,
        limit: int | None = None,
        compat_codec: bool = True,
        use_archive: bool = True,
        cookies_browser: str | None = None,
        cookies_file: str | None = None,
        template: str = DEFAULT_TEMPLATE,
        verbose: bool = False,
        include_playlists: bool = False,
        retry_unavailable: bool = False,
        rate_wait_minutes: float = 30,
        save_log: bool = True,
        open_browser: bool = False,
        save_metadata: bool = False,
        on_rate_wait: Callable[[], None] | None = None,
    ):
        if kind not in KINDS:
            raise ValueError(f"Ismeretlen típus: {kind}")
        self.out_dir = Path(out_dir).expanduser()
        self._log_cb = log
        self._user_log = self._tee_log  # a sorok a megadott kimenetre és (ha be van kapcsolva) a naplófájlba mennek
        self.save_log = save_log
        # Rate limit várakozásnál megnyitja az elbukott videót a böngészőben (a felhasználó megnézi), és a
        # skip_wait() hívásra azonnal folytatja; különben kivárja az időt.
        self.open_browser = open_browser
        self.save_metadata = save_metadata
        self._meta_ids: set[str] = set()
        self.on_rate_wait = on_rate_wait
        self.wait_hint = ""  # a felületek ide írják, hogyan lehet azonnal folytatni
        self._skip_wait = threading.Event()
        self._last_rl_vid: str | None = None
        self._log_file = None
        self.log_path: Path | None = None  # az utolsó futás naplófájlja
        self._shared_hints: set[str] = set()
        self._fb_auth_links: dict[str, str] = {}  # a Facebook által bejelentkezést kérő videók: azonosító -> link
        self._fb_done: set[str] = set()  # az archívumból: már letöltött Facebook-azonosítók
        self._pre_skipped = 0
        self._last_filter_key: tuple | None = None
        self._logger: _Logger | None = None  # az éppen futó forrás naplózója (a felgyűlt „kihagyva” sorokhoz)
        self.progress = progress or (lambda pct, text: None)
        # Rate limit (a YouTube korlátoz) esetén ennyi percet vár először; utána duplázza, legfeljebb egy óráig.
        self.rate_wait_minutes = max(0.0, float(rate_wait_minutes if rate_wait_minutes is not None else 30))
        self.kind = kind
        self.min_minutes = max(0.0, float(min_minutes or 0))
        self.include = compile_terms(include)
        self.exclude = compile_terms(exclude)
        self.search_meta = search_meta  # a leírásban, címkékben, kategóriában is keressen
        self.dry_run = dry_run  # csak listáz, nem tölt le
        # Ennyi darabot tölt egyszerre a darabokból álló (HLS/DASH) videóknál. A YouTube sima
        # formátumaira nem hat: azokat a yt-dlp egy kapcsolaton, részletekben tölti le.
        self.fragments = max(1, min(16, int(fragments or 1)))
        # aria2c-vel 16 kapcsolaton tölt egy fájlt (ez gyorsít a YouTube sima formátumainál is)
        self.multi_connection = multi_connection
        self.limit = limit
        self.compat_codec = compat_codec
        self.use_archive = use_archive
        self.cookies_browser = cookies_browser
        self.cookies_file = cookies_file
        self.template = template
        self.verbose = verbose
        # a csatorna főoldalánál a …/playlists fület is végigjárja (a lista videóit egyenként tölti le)
        self.include_playlists = include_playlists
        # a korábban elérhetetlennek talált (tagoknak szóló, privát…) videókat is újra megpróbálja
        self.retry_unavailable = retry_unavailable
        self._unavail: dict[str, str] = {}  # videó-azonosító -> "ok\tdátum"
        self._cancelled = False
        self.stats = stats  # részletes haladás (sebesség, hátralévő idő, összmennyiség…) szótárként
        self._fatal = False  # a futás végleges leállítása (pl. nem olvashatók a böngésző sütijei)
        self._bot_streak = 0  # egymás utáni hitelesítési hibák (bot-ellenőrzés, érvénytelen sütik)
        self._stale = False  # a sütik elévültnek tűnnek: a forrást újra kell kezdeni
        self._limit_left: int | None = None
        self._flat_dry = False  # listázásnál az éppen futó forrást gyors listaként járja-e be
        self._dry_seen: set = set()  # listázásnál már kiírt videók (a duplikált szűrő-hívások ellen)
        self._seq_fragments = False  # helyi fájlhiba után: a darabokat egyesével tölti
        self._local_failed: list[str] = []  # helyi fájlhiba miatt elbukott videók (újrapróbáljuk)
        self._curl_warned = False
        self._err_ids: set[str] = set()  # hibaként számolt videók (ha később letöltődnek, a hiba visszavonódik)
        self._unresolved_links: dict[str, str] = {}  # átmenetileg elbukott videók: azonosító -> link
        self._vid_urls: dict[str, str] = {}  # videó-azonosító -> link (az újrapróbáláshoz)
        self._ydl: yt_dlp.YoutubeDL | None = None  # az éppen futó yt-dlp példány
        self._rl_streak = 0  # egymás utáni rate limit jelzések
        self._rl_hit = False  # elég sok volt egymás után: várni kell, és a forrást újra kell kezdeni
        self._failed_ids: set[str] = set()  # ebben a körben már hibázott videók: nem kérdezzük le újra (pl. másik listán)
        self._transient_ids: set[str] = set()  # átmenetileg elbukott videók: a kör végén újra próbáljuk
        self._reset_stats()
        self._active_min = 0  # másodperc; az éppen futó célra érvényes szűrő
        self._apply_words = False  # az éppen futó célra élnek-e a szószűrők
        self._summary = Summary()

    def _tee_log(self, msg: str) -> None:
        self._log_cb(msg)
        if self._log_file is not None:
            try:
                stamp = time.strftime("%H:%M:%S")
                self._log_file.write("\n".join(f"{stamp} {ln}" if i == 0 else f"         {ln}"
                                               for i, ln in enumerate(str(msg).split("\n"))) + "\n")
            except (OSError, ValueError):
                self._log_file = None  # a naplófájl hibája ne állítsa meg a letöltést

    def _open_log_file(self) -> None:
        self._log_file = self.log_path = None
        if not self.save_log:
            return
        try:
            folder = self.out_dir / "naplok"
            folder.mkdir(parents=True, exist_ok=True)
            self.log_path = folder / f"naplo_{time.strftime('%Y-%m-%d_%H-%M-%S')}.txt"
            self._log_file = open(self.log_path, "a", encoding="utf-8", buffering=1)
        except OSError:
            self._log_file = self.log_path = None

    def log(self, msg: str) -> None:
        """Naplósor; előtte kiírja a felgyűlt „kihagyva” összesítőt, hogy a sorrend helyes maradjon."""
        if self._logger is not None:
            self._logger.flush()
        self._user_log(msg)

    def cancel(self) -> None:
        self._cancelled = True

    def _make_logger(self, summary: Summary) -> _Logger:
        self._logger = _Logger(
            self._user_log, summary, self.verbose, self._using_cookies(),
            on_unavailable=self._on_unavailable, on_auth_problem=self._on_auth_problem,
            on_local_error=self._on_local_error, on_rate_limit=self._on_rate_limit,
            on_soft_fail=self._on_soft_fail, on_video_failed=self._on_video_failed)
        self._logger.on_fb_auth = self._on_fb_auth
        self._logger.shared_hints = self._shared_hints
        return self._logger

    # -- yt-dlp beállítások -------------------------------------------------
    def build_options(self, summary: Summary, target: Target) -> dict:
        opts: dict = {
            "format": FORMAT,
            "format_sort": SORT_COMPAT if self.compat_codec else SORT_ANY,
            "merge_output_format": "mp4",
            "outtmpl": str(self.out_dir / self.template.replace("{kind}", target.folder)),
            "windowsfilenames": True,  # Windowson tiltott karakterek cseréje, minden rendszeren
            "restrictfilenames": False,  # ékezetek maradhatnak
            "trim_file_name": 200,
            "writethumbnail": False,
            "ignoreerrors": "only_download",  # egy hibás videó ne állítsa le az egész csatornát
            "retries": 10,
            "fragment_retries": 10,
            "concurrent_fragment_downloads": 1 if self._seq_fragments else self.fragments,
            # kíméletes tempó, kisebb esély a kitiltásra; bejelentkezett sütikkel még lassabb, hogy a fiókot
            # ne terhelje (a yt-dlp is ezt javasolja)
            "sleep_interval": 5 if self._using_cookies() else 1,
            "max_sleep_interval": 10 if self._using_cookies() else 3,
            "sleep_interval_requests": 1 if self._using_cookies() else 0,
            "noprogress": True,
            "quiet": True,
            "no_warnings": False,
            "logger": self._make_logger(summary),
            "progress_hooks": [self._on_progress],
            "post_hooks": [lambda path: self._on_done(path, summary)],
            "match_filter": self._filter,
            "postprocessors": [
                {
                    "key": "MetadataParser",
                    "when": "pre_process",
                    "actions": [(MetadataParserPP.interpretter, "%(title)s", r"(?P<fb_generic>\AFacebook\Z)"),
                                (MetadataParserPP.interpretter, "%(title)s\n%(description)s", FB_GENERIC_TITLE),
                                (MetadataParserPP.replacer, "title", FB_TITLE_STATS, r"\1"),
                                (MetadataParserPP.replacer, "title", TRAILING_HASHTAGS, "")],
                }
            ],
        }
        ffmpeg = find_ffmpeg()
        if ffmpeg:
            opts["ffmpeg_location"] = ffmpeg
        js = find_js_runtimes()
        if js:
            opts["js_runtimes"] = js
        if self.multi_connection and find_aria2c():
            # csak a sima http(s) letöltéseket adja át az aria2c-nek (a yt-dlp 'http' kulcsa a https-t is jelenti)
            opts["external_downloader"] = {"http": "aria2c"}
        if self.dry_run:
            opts["simulate"] = True  # a szűrők lefutnak, de nem tölt le és nem ír archívumot
            if self._flat_dry:
                # gyors lista: a videókat nem kérdezi le külön (a cím és a hossz a lista-bejegyzésben benne van)
                opts["extract_flat"] = "in_playlist"
        limit = self._limit_left if self._limit_left is not None else self.limit
        if limit:
            opts["max_downloads"] = limit  # csak az ÚJ letöltéseket számolja
        if self.use_archive:
            opts["download_archive"] = str(self.out_dir / "letoltott_azonositok.txt")
        if self.cookies_file:
            opts["cookiefile"] = self.cookies_file
        elif self.cookies_browser:
            opts["cookiesfrombrowser"] = (self.cookies_browser,)
        return opts

    # -- hookok ---------------------------------------------------------------
    META_FILE = "metaadatok.csv"
    META_COLUMNS = ("azonosito", "link", "csatorna", "feltoltve", "hossz_mp", "nezettseg", "tetszik", "cim",
                    "leiras", "cimkek", "kategoriak", "dontes")

    def _load_meta_ids(self) -> None:
        import csv
        self._meta_ids = set()
        if not self.save_metadata:
            return
        try:
            with open(self.out_dir / self.META_FILE, encoding="utf-8-sig", newline="") as fh:
                self._meta_ids = {row[0] for row in csv.reader(fh) if row and row[0] != self.META_COLUMNS[0]}
        except OSError:
            pass

    def _record_meta(self, info, decision: str | None) -> None:
        """A teljesen lekérdezett videó metaadatai egy sorban a metaadatok.csv-be (videónként egyszer)."""
        import csv
        vid = info.get("id")
        if not vid or vid in self._meta_ids:
            return
        self._meta_ids.add(vid)
        path = self.out_dir / self.META_FILE
        try:
            new = not path.exists() or path.stat().st_size == 0
            with open(path, "a", encoding="utf-8-sig" if new else "utf-8", newline="") as fh:
                w = csv.writer(fh)
                if new:
                    w.writerow(self.META_COLUMNS)
                w.writerow([
                    vid, info.get("webpage_url") or "", info.get("channel") or info.get("uploader") or "",
                    info.get("upload_date") or "", info.get("duration") or "", info.get("view_count") or "",
                    info.get("like_count") or "", info.get("title") or "", info.get("description") or "",
                    ", ".join(info.get("tags") or []), ", ".join(info.get("categories") or []),
                    decision or "letöltésre kerül",
                ])
        except OSError:
            self.save_metadata = False  # a fájl hibája ne állítsa meg a letöltést

    def _filter(self, info, *, incomplete=False):
        reason = self._filter_inner(info, incomplete=incomplete)
        if self.save_metadata and not incomplete:
            self._record_meta(info, reason)
        return reason

    def _filter_inner(self, info, *, incomplete=False):
        """Megszakítás + szűrés. Szöveget ad vissza, ha ki kell hagyni a videót."""
        if self._cancelled:
            raise DownloadCancelled()
        if self._stale:
            raise _RestartNeeded()  # az aktuális yt-dlp példány megáll; a _run_target újraindítja
        if self._rl_hit:
            raise _RateLimited()  # a _run_target várakozik, majd újrakezdi a forrást
        if not info.get("id") and not info.get("title"):
            return None  # a lista egészére vonatkozó hívás: nincs mit megítélni
        title = info.get("title") or info.get("id") or "?"
        vid = info.get("id")
        if vid and vid in self._failed_ids:
            # ugyanaz a videó egy másik listán is szerepel: ebben a körben nem kérdezzük le újra (kímélet)
            return f"Kihagyva (ebben a körben már hibázott): {title}"
        if vid and not self.retry_unavailable and vid in self._unavail:
            reason = self._unavail[vid].split("\t")[0]
            return f"Kihagyva (korábban elérhetetlen: {reason}): {title}"
        if info.get("live_status") in ("is_live", "is_upcoming") or info.get("is_live"):
            return f"Kihagyva (élő/közelgő közvetítés): {title}"
        duration = info.get("duration")
        if self._active_min and duration is not None and duration < self._active_min:
            return (f"Kihagyva (túl rövid: {fmt_duration(duration)}, "
                    f"minimum {fmt_duration(self._active_min)}): {title}")
        reason = self._word_filter(info, info.get("title") or "", incomplete)
        if reason:
            return reason
        if self.dry_run:
            # gyors listánál a lista-bejegyzés (incomplete), egyébként a videó teljes lekérdezése dönt
            key = vid or info.get("title")
            if incomplete == self._flat_dry and key not in self._dry_seen:  # a yt-dlp többször is kérdezhet ugyanarra
                self._dry_seen.add(key)
                self._summary.would_download += 1
                if duration:
                    length = f" ({fmt_duration(duration)})"
                elif self._flat_dry and self._active_min:
                    length = " (hossz ismeretlen)"  # a gyors listában nincs hossz, így a percszűrőt nem láthattuk
                else:
                    length = ""
                self.log(f"✔ Letöltené: {title}{length}")
        elif not incomplete:
            self._begin_video(info)  # innentől letöltésre kerül
        return None

    def _word_filter(self, info, title: str, incomplete: bool) -> str | None:
        """Szószűrő a címen (és kérésre a leírás/címkék/kategória alapján)."""
        if not self._apply_words or not (self.include or self.exclude):
            return None
        if not title:  # cím nélküli (pl. burkoló) bejegyzést nincs mi alapján megítélni
            return None
        title = re.sub(FB_TITLE_STATS, r"\1", title)  # Facebook: a statisztika és a feltöltő neve ne számítson
        parts = [title]
        if info.get("fb_generic"):
            # a Facebook csak az általános „Facebook” címet adta: a leírás egésze számít a döntésnél
            parts.append(info.get("description") or "")
        if self.search_meta and not incomplete:  # ezek csak a teljes lekérdezés után ismertek
            parts += [info.get("description") or "", " ".join(info.get("tags") or []),
                      " ".join(info.get("categories") or [])]
        text = _norm("\n".join(parts))
        for term, pat in self.exclude:
            if pat.search(text):
                return f"Kihagyva (szűrő: tiltott szó „{term}”): {title}"
        if self.include and not any(pat.search(text) for _, pat in self.include):
            if self.search_meta and incomplete:
                return None  # a leírás/címkék még nem ismertek: később döntünk
            return f"Kihagyva (szűrő: egyik keresett szót sem tartalmazza): {title}"
        return None

    # -- haladás és sebesség ----------------------------------------------
    def _reset_stats(self) -> None:
        self._count = 0  # az adott forrásból eddig elkezdett videók száma
        self._vid_id: str | None = None
        self._vid_res = ""  # a most töltődő videó képfolyamának felbontása
        self._vid_title = ""
        self._vid_done = 0  # a jelenlegi videó már kész adatfolyamainak bájtjai (kép, hang)
        self._vid_expected = 0  # a videó becsült teljes mérete
        self._vid_streams = 1
        self._vid_streams_done = 0
        self._vid_pct = 0.0
        self._vid_t0 = time.monotonic()
        self._cur_bytes = 0  # a most töltődő adatfolyam eddigi bájtjai
        self._finished_bytes = 0  # a futás alatt kész adatfolyamok összes bájtja
        self._t_first: float | None = None
        self._peak = 0.0

    def _using_cookies(self) -> bool:
        return bool(self.cookies_file or self.cookies_browser)

    # -- tartósan elérhetetlen videók nyilvántartása ----------------------------
    def _unavail_path(self) -> Path:
        return self.out_dir / UNAVAILABLE_FILE

    def _load_unavailable(self) -> None:
        self._unavail = {}
        try:
            text = self._unavail_path().read_text(encoding="utf-8")
        except OSError:
            return
        for line in text.splitlines():
            if line.strip() and not line.startswith("#"):
                vid, _, rest = line.partition("\t")
                self._unavail[vid.strip()] = rest.strip()

    def _on_unavailable(self, vid: str, reason: str) -> None:
        if vid in self._unavail:
            return
        row = f"{reason}\t{date.today().isoformat()}"
        self._unavail[vid] = row
        try:
            with open(self._unavail_path(), "a", encoding="utf-8") as f:
                f.write(f"{vid}\t{row}\n")
        except OSError as exc:
            self.log(f"⚠ Nem sikerült feljegyezni az elérhetetlen videót: {exc}")

    def _forget_unavailable(self, vid: str) -> None:
        """Ha egy korábban elérhetetlennek jelölt videó most letölthető, kivesszük a listából."""
        if self._unavail.pop(vid, None) is None:
            return
        try:
            self._unavail_path().write_text(
                "".join(f"{k}\t{v}\n" for k, v in self._unavail.items()), encoding="utf-8")
        except OSError:
            pass

    def _on_auth_problem(self) -> None:
        self._bot_streak += 1
        if self._bot_streak >= AUTH_STREAK_LIMIT:
            self._stale = True

    # -- rate limit és átmeneti hibák ---------------------------------------------
    def skip_wait(self) -> None:
        """A rate limit miatti várakozás azonnali befejezése (ha éppen nem vár, nincs hatása)."""
        self._skip_wait.set()

    def _on_rate_limit(self, vid: str) -> None:
        self._last_rl_vid = vid
        self._failed_ids.add(vid)
        self._transient_ids.add(vid)
        self._rl_streak += 1
        if self._rl_streak >= RATE_STREAK_LIMIT:
            self._rl_hit = True  # a következő bejegyzésnél leáll az aktuális kör (lásd _filter)

    def _on_soft_fail(self, vid: str) -> None:
        self._failed_ids.add(vid)
        self._transient_ids.add(vid)

    def _on_video_failed(self, vid: str) -> None:
        self._failed_ids.add(vid)
        self._err_ids.add(vid)

    def _sleep_cancelable(self, seconds: float, on_tick: Callable[[float], None] | None = None,
                          skippable: bool = False) -> bool:
        """Megszakítható várakozás; False, ha közben megszakították. Skippable esetén a skip_wait() lerövidíti."""
        end = time.monotonic() + seconds
        last_tick = -1e9
        while True:
            now = time.monotonic()
            left = end - now
            if left <= 0:
                return True
            if self._cancelled:
                return False
            if skippable and self._skip_wait.is_set():
                return True
            if on_tick and now - last_tick >= 5:
                on_tick(left)
                last_tick = now
            time.sleep(min(0.5, left))

    def _wait_rate_limit(self, n: int) -> bool:
        """Rate limit után vár (30, 60, 60, 60 perc…), True = utána újrakezdhetjük a forrást."""
        if self._cancelled:
            return False
        if n >= MAX_RATE_WAITS or self.rate_wait_minutes <= 0:
            self.log("■ A YouTube továbbra is korlátoz, ezért leállok, hogy ne rontsam a helyzetet. Várj egy-két "
                     "órát, majd indítsd újra: a már letöltött videók kimaradnak, ott folytatja, ahol abbahagyta.")
            return False
        minutes = min(RATE_WAIT_CAP_MIN, self.rate_wait_minutes * (2 ** n))
        seconds = minutes * 60
        self.log(f"⏳ A YouTube egymás után {RATE_STREAK_LIMIT} videónál rate limitet jelzett. Várok {minutes:g} "
                 f"percet ({n + 1}/{MAX_RATE_WAITS}. várakozás), utána újrakezdem ezt a forrást; ami már megvan, "
                 "kimarad, ami elbukott, újra próbálkozik.")

        def tick(left: float) -> None:
            self.progress(0, f"⏳ Rate limit miatti várakozás – hátra: {fmt_duration(left)}")
            self._emit(phase="waiting", indeterminate=True, percent=100 * (1 - left / seconds), speed=None,
                       eta=left, done=0, total=None)

        self._skip_wait.clear()  # korábbi, elkésett gombnyomás ne számítson
        if self.wait_hint:
            self.log("ℹ Ha közben megnézted a videót a böngészőben: előbb zárd be a videó lapját (nyitva a böngésző "
                     "megújítja a sütiket, és a letöltő érvénytelent kapna), utána a várakozás lerövidíthető: "
                     f"{self.wait_hint}.")
        if self.open_browser and self._last_rl_vid:
            url = self._vid_urls.get(self._last_rl_vid) or f"https://www.youtube.com/watch?v={self._last_rl_vid}"
            try:
                webbrowser.open(url)
                self.log(f"🌐 Megnyitottam a böngészőben: {url} – nézz meg pár reklámot, utána folytathatod.")
            except Exception:  # böngésző nélküli környezet: a várakozás ettől még működik
                self.log(f"ℹ A böngészőt nem sikerült megnyitni; nyisd meg kézzel: {url}")
        if self.on_rate_wait:
            try:
                self.on_rate_wait()
            except Exception:
                pass
        tick(seconds)
        if not self._sleep_cancelable(seconds, tick, skippable=True):
            return False
        if self._skip_wait.is_set():
            self._skip_wait.clear()
            self.log("▶ Folytatom a várakozás letelte előtt (kérésre).")
        else:
            self.log("▶ A várakozás letelt, folytatom.")
        return True

    # -- helyi fájlhiba: egyesével tölt, és újrapróbálja a hibás videót ---------------
    def _on_local_error(self, vid: str | None) -> None:
        self._seq_fragments = True
        if self._ydl is not None:  # a futó példány paraméterét a darabok letöltése minden darabnál újra olvassa
            self._ydl.params["concurrent_fragment_downloads"] = 1
        if vid and vid not in self._local_failed:
            self._local_failed.append(vid)

    def _clean_partials(self, vid: str) -> None:
        """A videó félbemaradt ideiglenes fájljainak (.part, .part-FragN, .ytdl) törlése."""
        for p in self.out_dir.rglob("*"):
            if f"[{vid}]" in p.name and (".part" in p.name or p.name.endswith(".ytdl")) and p.is_file():
                try:
                    p.unlink()
                except OSError:
                    pass

    def _retry_local(self, target: Target, summary: Summary) -> None:
        ids, self._local_failed = list(self._local_failed), []
        if not ids or self._cancelled:
            return
        self.log(f"↻ {len(ids)} videó letöltése helyi fájlhiba miatt elbukott: újrapróbálom egyesével "
                 "(a darabokat nem párhuzamosan tölti).")
        for vid in ids:
            if self._cancelled:
                break
            url = self._vid_urls.get(vid) or (
                f"https://www.youtube.com/watch?v={vid}" if re.fullmatch(r"[\w-]{11}", vid) else "")
            if not url:
                self.log(f"   {vid}: nincs link az újrapróbáláshoz, kihagyom.")
                continue
            self._clean_partials(vid)
            before = len(summary.downloaded)
            self.log(f"   újrapróbálás: {url}")
            self._active_min, self._apply_words = 0, False
            try:
                with yt_dlp.YoutubeDL(self.build_options(summary, Target(url, target.folder, False))) as ydl:
                    self._ydl = ydl
                    try:
                        ydl.download([url])
                    except MaxDownloadsReached:
                        pass
                    except DownloadCancelled:
                        summary.cancelled = True
                    except yt_dlp.utils.DownloadError:
                        pass  # a naplózó már kiírta és megszámolta
            except CookieLoadError:
                self._fatal = True
            finally:
                self._ydl = None

    def _fast_active(self) -> bool:
        return self.multi_connection and find_aria2c() is not None

    def _prefix(self) -> str:
        if not self._count:
            return ""
        return f"[{self._count}/{self.limit}] " if self.limit else f"[{self._count}] "

    def _session_bytes(self) -> int:
        return self._finished_bytes + self._cur_bytes

    def _session_avg(self) -> float | None:
        if self._t_first is None:
            return None
        elapsed = time.monotonic() - self._t_first
        return self._session_bytes() / elapsed if elapsed > 0.5 else None

    def _emit(self, **fields) -> None:
        if not self.stats:
            return
        data = {
            "title": self._vid_title,
            "index": self._count,
            "limit": self.limit,
            "session_bytes": self._session_bytes(),
            "session_avg": self._session_avg(),
            "peak": self._peak,
        }
        data.update(fields)
        self.stats(data)

    def _begin_video(self, info: dict) -> None:
        """Egy videó letöltésének kezdete (többször hívható ugyanarra: csak az első számít)."""
        vid = info.get("id") or info.get("title") or ""
        if not vid or vid == self._vid_id:
            return
        self._vid_id = vid
        self._vid_title = info.get("title") or vid
        self._vid_urls[vid] = info.get("webpage_url") or info.get("original_url") or ""
        self._count += 1
        self._bot_streak = 0  # ez a videó sikeresen kinyerhető volt: véget ér a hitelesítési hibák sorozata
        self._rl_streak = 0  # ...és a rate limit jelzések sorozata is
        if vid in self._unavail:  # újrapróbálás módban: mostantól letölthető, kivesszük a listából
            self._forget_unavailable(vid)
        self._vid_done = self._cur_bytes = 0
        self._vid_streams_done = 0
        self._vid_res = ""
        self._vid_pct = 0.0
        self._vid_t0 = time.monotonic()
        if self._t_first is None:
            self._t_first = self._vid_t0
        fmts = info.get("requested_formats") or [info]
        self._vid_streams = max(1, len(fmts))
        self._vid_expected = sum((f.get("filesize") or f.get("filesize_approx") or 0) for f in fmts)
        self.log(f"⬇ {self._prefix()}{self._vid_title}")
        fast = self._fast_active()
        text = "letöltés folyamatban (gyors mód: a százalék a végén frissül)…" if fast else "indul…"
        self.progress(0, f"{self._prefix()}{self._vid_title[:60]} – {text}")
        self._emit(phase="starting", indeterminate=fast, percent=0, speed=None, eta=None,
                   done=0, total=self._vid_expected or None)

    def _on_progress(self, d: dict) -> None:
        if self._cancelled:
            raise DownloadCancelled()
        info = d.get("info_dict") or {}
        self._begin_video(info)  # a szűrő már meghívhatta; ilyenkor nem csinál semmit
        if info.get("vcodec") not in (None, "none") and info.get("resolution") not in (None, "", "audio only"):
            self._vid_res = info["resolution"]  # a képfolyam felbontása; a hangfolyam adata ezt nem írhatja felül
        title = self._vid_title
        prefix = self._prefix()

        if d["status"] == "downloading":
            stream_done = d.get("downloaded_bytes") or 0
            stream_total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            self._cur_bytes = stream_done
            done = self._vid_done + stream_done
            total = max(self._vid_expected, self._vid_done + stream_total, done)
            # a százalék ne ugorjon vissza, amikor a képfolyam után a hang kezdődik
            self._vid_pct = max(self._vid_pct, 100 * done / total if total else 0)
            speed = d.get("speed")
            stream_elapsed = d.get("elapsed")
            # az első másfél másodperc becslése megbízhatatlan (indulási löket): megjelenítjük, de a csúcsba és az
            # ábra skálájába nem számít bele (különben a rövid/gyors letöltések sebessége teljesen eltűnne)
            early = stream_elapsed is not None and stream_elapsed < 1.5
            eta = (total - done) / speed if speed and total else d.get("eta")
            if speed and not early:
                self._peak = max(self._peak, speed)
            parts = [f"{self._vid_pct:.0f}%", f"{fmt_size(done)} / {fmt_size(total)}"]
            if speed:
                parts.append(fmt_speed(speed))
            if eta is not None:
                parts.append(f"hátra {fmt_duration(eta)}")
            self.progress(self._vid_pct, f"{prefix}{title[:50]} – " + " · ".join(parts))
            self._emit(phase="downloading", indeterminate=False, percent=self._vid_pct,
                       speed=speed, early=early, eta=eta, done=done, total=total)

        elif d["status"] == "finished":
            size = d.get("total_bytes") or d.get("downloaded_bytes") or 0
            self._vid_done += size
            self._finished_bytes += size
            self._cur_bytes = 0
            self._vid_streams_done += 1
            if self._vid_streams_done >= self._vid_streams:  # kép és hang is megvan
                elapsed = time.monotonic() - self._vid_t0
                video_avg = self._vid_done / elapsed if elapsed > 0.5 else None
                if video_avg:  # a rövid letöltéseknél (nincs 1,5 mp feletti mérés) ez adja a csúcsot
                    self._peak = max(self._peak, video_avg)
                res = self._vid_res or info.get("resolution") or ""
                detail = ", ".join(x for x in (res, fmt_size(self._vid_done), fmt_speed(video_avg) if video_avg else "") if x)
                self.log(f"   ↳ {detail}")
                self.progress(100, f"{prefix}{title[:50]} – feldolgozás…")
                self._emit(phase="finished", indeterminate=False, percent=100, speed=None, eta=None,
                           done=self._vid_done, total=self._vid_done, video_size=self._vid_done,
                           video_avg=video_avg)
            else:
                self._emit(phase="downloading", indeterminate=self._fast_active(), percent=self._vid_pct,
                           speed=None, eta=None, done=self._vid_done, total=self._vid_expected or None)

    def _on_done(self, path: str, summary: Summary) -> None:
        summary.downloaded.append(path)
        m = re.search(r"\[([^\[\]]+)\]\.[A-Za-z0-9]+$", path)
        if m and m.group(1) in self._err_ids:  # korábban hibásnak számolt videó most mégis megvan
            self._err_ids.discard(m.group(1))
            summary.errors = max(0, summary.errors - 1)
        try:
            shown = str(Path(path).relative_to(self.out_dir))
        except ValueError:
            shown = path
        self.log(f"✔ Mentve: {shown}")

    # -- futtatás -----------------------------------------------------------
    def _run_target(self, target: Target, summary: Summary) -> None:
        # a minimum hossz a hosszú YouTube-videókra vonatkozik (Shortokra, Reels-ekre nem); a szószűrő mindegyikre
        long_youtube = target.folder == KIND_VIDEOS and not is_facebook_url(target.url)
        self._active_min = int(self.min_minutes * 60) if target.apply_filters and long_youtube else 0
        self._apply_words = target.apply_filters
        self._summary = summary
        self._count, self._vid_id = 0, None  # az új forrásnál újraindul a számláló
        extra = f", legalább {self.min_minutes:g} perces" if self._active_min else ""
        self.log(f"▶ {target.folder}{extra}: {target.url}")
        if self._apply_words and (self.include or self.exclude):
            key = (tuple(t for t, _ in self.include), tuple(t for t, _ in self.exclude))
            if key == self._last_filter_key:  # ugyanaz a szűrő, mint az előző forrásnál: nem ismételjük
                self.log("  (a szűrők ugyanazok, mint fent)")
            else:
                self._last_filter_key = key
                if self.include:
                    self.log("  csak ezeket tartalmazza: " + ", ".join(t for t, _ in self.include))
                if self.exclude:
                    self.log("  ezeket nem tartalmazhatja: " + ", ".join(t for t, _ in self.exclude))
        # listázásnál nem kérdezzük le külön a videókat (gyors, kíméli a YouTube-ot), kivéve ha a leírásban/címkékben
        # is keresni kell, vagy a bejegyzések maguk is listák (…/playlists)
        self._dry_seen = set()
        self._flat_dry = self.dry_run and not self.search_meta and is_listing(target.url)
        if self.dry_run:
            self.log("  (csak listázás: nem tölt le semmit" +
                     ("; gyors lista: a videókat nem kérdezi le külön, a cím és a hossz a listából jön)"
                      if self._flat_dry else ")"))
        done_before = len(summary.downloaded)
        restarts = rl_waits = extra_passes = 0
        dl_at_wait = len(summary.downloaded)
        while True:
            self._bot_streak, self._stale = 0, False
            self._rl_streak, self._rl_hit = 0, False
            # új kör: ami nincs meg, azt újra lehet próbálni (az archívum a megvalókat kihagyja)
            self._failed_ids, self._transient_ids = set(), set()
            self._limit_left = None
            if self.limit:  # újraindításkor csak a hátralévő darabszámot engedjük
                self._limit_left = self.limit - (len(summary.downloaded) - done_before)
                if self._limit_left <= 0:
                    break
            counts_before = (summary.errors, summary.unavailable)
            try:
                with yt_dlp.YoutubeDL(self.build_options(summary, target)) as ydl:
                    self._ydl = ydl
                    ydl.add_post_processor(_FbDatePP(), when="pre_process")
                    try:
                        ydl.download([target.url])
                    except (_RestartNeeded, _RateLimited):  # a DownloadCancelled alosztályai, ezért előbb kell
                        raise
                    except MaxDownloadsReached:
                        self.log(f"Elértem a {self.limit} videós korlátot.")
                    except DownloadCancelled:
                        summary.cancelled = True
                        self.log("■ Megszakítva.")
                    except yt_dlp.utils.DownloadError as exc:
                        if (summary.errors, summary.unavailable) == counts_before:  # különben a logger már kiírta
                            summary.errors += 1
                            self.log("✖ " + _ANSI.sub("", str(exc)).removeprefix("ERROR: "))
            except _RestartNeeded:
                if self._handle_stale(restarts):
                    restarts += 1
                    continue
                self._fatal = True
                if self._cancelled:
                    summary.cancelled = True
                    self.log("■ Megszakítva.")
            except _RateLimited:
                gained = len(summary.downloaded) - dl_at_wait
                dl_at_wait = len(summary.downloaded)
                if rl_waits and gained >= RATE_PRODUCTIVE_MIN:
                    self.log(f"✔ Az előző várakozás után {gained} videó lejött: a várakozás hatásos volt, "
                             "a várakozási létra újraindul.")
                    rl_waits = 0
                if self._wait_rate_limit(rl_waits):
                    rl_waits += 1
                    continue
                self._fatal = True
                if self._cancelled and not summary.cancelled:
                    summary.cancelled = True
                    self.log("■ Megszakítva.")
            except CookieLoadError:
                # a yt-dlp már kiírta az okot; minden további forrás ugyanígy elbukna, ezért megállunk
                self._fatal = True
                self.log(HINT_COOKIE_LOAD)
            finally:
                self._ydl = None
            # normál vég: az átmenetileg elbukott videókat (rate limit, formátumhiba) még egyszer megpróbáljuk
            if (self._transient_ids and not self._fatal and not self._cancelled
                    and extra_passes < MAX_EXTRA_PASSES):
                extra_passes += 1
                self.log(f"↻ {len(self._transient_ids)} videó átmenetileg nem volt letölthető (rate limit / formátumhiba). "
                         f"{EXTRA_PASS_PAUSE:g} mp múlva újra próbálom ({extra_passes}/{MAX_EXTRA_PASSES}).")
                if not self._sleep_cancelable(EXTRA_PASS_PAUSE):
                    break
                continue
            break
        if self._transient_ids and not self.dry_run:
            summary.unresolved += len(self._transient_ids)
            for vid in self._transient_ids:
                self._unresolved_links[vid] = self._vid_urls.get(vid) or f"https://www.youtube.com/watch?v={vid}"
            self.log(f"⚠ {len(self._transient_ids)} videó átmenetileg nem volt letölthető, ezért kimaradt. Indítsd újra "
                     "később: a már letöltöttek kimaradnak, ezeket újra megpróbálja.")
        if self._logger is not None:
            self._logger.flush()
        if not self._fatal:
            self._retry_local(target, summary)  # helyi fájlhiba miatt elbukottak újrapróbálása

    FAILED_LINKS_FILE = "elbukott_linkek.txt"

    def _write_failed_links(self, summary: Summary) -> None:
        """Az átmenetileg elbukott videók linkjei egy fájlba (pl. kézi letöltéshez a böngészőből).

        A korábbi futások bejegyzései megmaradnak, amíg a videó le nem töltődik (archívum vagy ez a futás)."""
        if self.dry_run:
            return
        path = self.out_dir / self.FAILED_LINKS_FILE
        links: dict[str, str] = {}
        try:
            for line in path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if line and not line.startswith("#"):
                    m = re.search(r"[?&]v=([\w-]+)", line)
                    links[m.group(1) if m else line] = line
        except OSError:
            pass
        links.update(self._unresolved_links)
        done: set[str] = set()
        if self.use_archive:
            try:
                for line in (self.out_dir / "letoltott_azonositok.txt").read_text(encoding="utf-8").splitlines():
                    if line.strip():
                        done.add(line.split()[-1])  # "youtube AZONOSÍTÓ"
            except OSError:
                pass
        keep = {vid: url for vid, url in links.items()
                if vid not in done and not any(f"[{vid}]" in d for d in summary.downloaded)}
        try:
            if keep:
                path.write_text("\n".join(keep.values()) + "\n", encoding="utf-8")
                if self._unresolved_links:
                    self.log(f"📝 Az átmenetileg elbukott videók linkjei: {path} ({len(keep)} db) – kézzel, pl. "
                             "böngészőből is letölthetők.")
            elif path.exists():
                path.unlink()
        except OSError:
            pass

    FB_AUTH_FILE = "facebook_bejelentkezest_kero_linkek.txt"

    def _on_fb_auth(self, vid: str) -> None:
        url = getattr(self, "_cur_target_url", "")
        self._fb_auth_links[vid] = url if _fb_video_id(url) == vid else f"https://www.facebook.com/reel/{vid}"

    def _write_fb_auth_links(self, summary: "Summary") -> None:
        """A Facebook által korhatár-/bejelentkezés-igazolást kérő linkek egy fájlba (kézzel, böngészőből letölthetők)."""
        if not self._fb_auth_links:
            return
        path = self.out_dir / self.FB_AUTH_FILE
        links: dict[str, str] = {}
        try:
            for line in path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if line and (vid := _fb_video_id(line)):
                    links[vid] = line
        except OSError:
            pass
        links.update(self._fb_auth_links)
        links = {v: u for v, u in links.items()
                 if v not in self._fb_done and not any(f"[{v}]" in d for d in summary.downloaded)}
        try:
            if links:
                path.write_text("\n".join(links.values()) + "\n", encoding="utf-8")
                self.log(f"📝 A Facebook által bejelentkezést/korhatár-igazolást kérő linkek: {path} ({len(links)} db) – "
                         "ezek böngészőből kézzel is letölthetők.")
        except OSError:
            pass

    def _flush_pre_skipped(self) -> None:
        if self._pre_skipped:
            self.log(f"↷ Kihagyva: {self._pre_skipped} már letöltött Facebook-link (kérés nélkül)")
            self._pre_skipped = 0

    def _load_fb_done(self) -> None:
        self._fb_done = set()
        if not self.use_archive:
            return
        try:
            for line in (self.out_dir / "letoltott_azonositok.txt").read_text(encoding="utf-8").splitlines():
                parts = line.split()
                if len(parts) == 2 and parts[0] in ("facebook", "facebookreel"):
                    self._fb_done.add(parts[1])
        except OSError:
            pass

    RESTART_PAUSE = 10  # másodperc az újraindítás előtt (a böngésző kiírhatja az új sütiket)

    def _handle_stale(self, restarts: int) -> bool:
        """Többször egymás után hitelesítési hiba. True = újrakezdjük friss sütikkel."""
        if self._cancelled:
            return False
        if self.cookies_browser and not self.cookies_file and restarts < MAX_RESTARTS:
            self.log(f"↻ Többször egymás után hitelesítési hiba: {self.RESTART_PAUSE} mp múlva újraindítom friss "
                     f"sütikkel ({restarts + 1}/{MAX_RESTARTS}). A már letöltött és az elérhetetlen videók kimaradnak.")
            for _ in range(int(self.RESTART_PAUSE * 2)):
                if self._cancelled:
                    return False
                time.sleep(0.5)
            return True
        if self.cookies_file:
            why = "A cookies.txt sütik érvénytelenek: exportálj újat (privát ablakból), vagy használd a böngészőt."
        elif self.cookies_browser:
            why = "Friss sütikkel sem megy: jelentkezz be újra a YouTube-ra a böngészőben, és várj egy kicsit."
        else:
            why = "Bejelentkezés nélkül a YouTube nem engedi tovább: használd a Bejelentkezés beállítást."
        self.log("■ Leállok, hogy ne terheljem tovább a YouTube-ot, és ne rontsam a helyzetet. " + why +
                 " Újraindítva a már letöltött videók kimaradnak, ott folytatja, ahol abbahagyta.")
        return False

    def run(self, links: str | list[str]) -> Summary:
        """Egy vagy több link (szövegként elválasztva, vagy listaként) letöltése.

        A napló dátumozott fájlba is mentődik: <célmappa>/naplok/naplo_ÉÉÉÉ-HH-NN_óó-pp-mm.txt"""
        items = parse_links(links) if isinstance(links, str) else list(links)
        if not items:
            raise ValueError("Nincs megadva link.")
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self._open_log_file()
        try:
            if self.log_path:
                self._user_log(f"Napló mentése: {self.log_path}")
            return self._run(items)
        finally:
            if self._log_file is not None:
                try:
                    self._log_file.close()
                except OSError:
                    pass
                self._log_file = None

    def _run(self, items: list[str]) -> Summary:
        summary = Summary()
        self._reset_stats()
        self._seq_fragments, self._local_failed, self._vid_urls = False, [], {}
        self._unresolved_links = {}
        self._fb_auth_links = {}
        self._shared_hints = set()
        self._err_ids = set()
        self._curl_warned = False
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self._load_unavailable()
        self._load_meta_ids()
        self._load_fb_done()
        if not find_ffmpeg():
            self.log("⚠ Nincs ffmpeg: a legjobb minőség (külön videó+hang) nem fűzhető össze, "
                     "ezért csak az egyben elérhető formátum tölthető le. Lásd a README-t.")
        if not has_ejs():
            self.log("⚠ Hiányzik a yt-dlp-ejs csomag, ezért a YouTube védelmét (n challenge) nem tudja megoldani: "
                     "sok videónál „Requested format is not available” hiba lesz (csak képek érhetők el). "
                     "Javítás: python -m pip install -U \"yt-dlp[default]\" (a start_web.bat ezt magától megteszi, "
                     "ha azzal indítod).")
        if not find_js_runtimes():
            self.log("⚠ Nincs Deno/Node.js telepítve: a YouTube a legjobb formátumokat enélkül "
                     "gyakran nem adja ki (alacsony felbontás). Lásd a README-t.")
        if self.multi_connection:
            if find_aria2c():
                self.log("⚡ Gyors mód: aria2c, több kapcsolat fájlonként "
                         "(a haladásjelző ilyenkor egy videón belül nem frissül).")
            else:
                self.log("⚠ Gyors módhoz aria2c kell, de nincs telepítve (Windows: winget install aria2.aria2, "
                         "utána új ablak). Addig a normál letöltővel megy.")
        self.log(f"Célmappa: {self.out_dir}")
        if self._unavail:
            if self.retry_unavailable:
                self.log(f"Korábban elérhetetlennek jelölt videók: {len(self._unavail)} – most újra megpróbálja őket.")
            else:
                self.log(f"Korábban elérhetetlennek jelölt videók: {len(self._unavail)} – kihagyja őket "
                         f"(újrapróbálás: „Elérhetetlenek újrapróbálása” / --retry-unavailable).")
        if self.cookies_file:
            self.log(f"Bejelentkezés: cookies.txt ({self.cookies_file}); lassabb tempóval dolgozik, "
                     "hogy kímélje a fiókot.")
        elif self.cookies_browser:
            self.log(f"Bejelentkezés: a(z) {self.cookies_browser} böngésző sütijeivel; lassabb tempóval "
                     "dolgozik, hogy kímélje a fiókot.")
        self._fatal = False
        for item in items:
            if self._cancelled:
                summary.cancelled = True
                break
            if self._fatal:
                break
            try:
                targets = plan(item, self.kind, self.include_playlists)
            except ValueError as exc:
                summary.errors += 1
                self.log(f"✖ {exc}")
                continue
            for target in targets:
                if self._cancelled:
                    summary.cancelled = True
                    break
                if self._fatal:
                    break
                if is_facebook_url(target.url) and not self._curl_warned and not has_curl_cffi():
                    self._curl_warned = True
                    self.log("⚠ Facebook-link: hiányzik a curl_cffi csomag (böngészőutánzás), ezért a Facebook egyes "
                             "videóknál bejelentkezést vagy korhatár-igazolást kérhet akkor is, ha be vagy lépve. " + HINT_CURL_CFFI)
                fb_id = _fb_video_id(target.url) if is_facebook_url(target.url) else None
                if fb_id and fb_id in self._fb_done:
                    # már letöltve: kérés nélkül kihagyjuk (kíméli a fiókot, és nem tölti tele a naplót)
                    summary.skipped += 1
                    self._pre_skipped += 1
                    continue
                self._flush_pre_skipped()
                self._cur_target_url = target.url
                self._run_target(target, summary)
        self._flush_pre_skipped()
        self._write_fb_auth_links(summary)
        self._write_failed_links(summary)
        if self._cancelled:
            summary.cancelled = True
        if self.dry_run:
            parts = [f"{summary.would_download} videót töltene le"]
        else:
            parts = [f"{len(summary.downloaded)} új videó"]
        parts.append(f"{summary.skipped} már megvolt")
        if self.min_minutes:
            parts.append(f"{summary.too_short} túl rövid")
        if self.include or self.exclude:
            parts.append(f"{summary.filtered} a szűrő miatt kihagyva")
        if summary.unavailable or summary.known_unavailable:
            parts.append(f"{summary.unavailable} új + {summary.known_unavailable} korábbi elérhetetlen kihagyva")
        if summary.rate_limited or summary.soft_failed:
            parts.append(f"{summary.rate_limited} rate limit jelzés, {summary.soft_failed} átmeneti formátumhiba")
        if summary.unresolved:
            parts.append(f"{summary.unresolved} videó átmenetileg elbukott (futtasd újra később)")
        parts.append(f"{summary.errors} hiba")
        summary.bytes = self._finished_bytes
        summary.avg_speed = self._session_avg()
        if summary.bytes:
            parts.append(f"összesen {fmt_size(summary.bytes)}, átlag {fmt_speed(summary.avg_speed)}")
        self.log(("Kész (csak listázás): " if self.dry_run else "Kész: ") + ", ".join(parts) + ".")
        return summary


ShortsDownloader = Downloader  # régi név (a shorts_gui.py használja)


def build_parser(default_kind: str = "shorts") -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="YouTube Shorts és hosszú videók letöltése legjobb felbontásban.")
    ap.add_argument("urls", nargs="+", metavar="LINK",
                    help="csatorna (https://www.youtube.com/@Nev, @Nev, /shorts vagy /videos fül), "
                         "lejátszási lista vagy egy videó linkje; több is megadható")
    ap.add_argument("-o", "--output", default=str(default_output_dir()), help="célmappa (alapból: %(default)s)")
    ap.add_argument("--kind", choices=KINDS, default=default_kind,
                    help="csatorna főoldalánál mit töltsön: shorts, videos (hosszú videók) vagy both "
                         "(alapból: %(default)s)")
    ap.add_argument("--min-minutes", type=float, default=5, metavar="PERC",
                    help="a hosszú videóknál csak a legalább ennyi perceseket tölti le (alapból: %(default)s; "
                         "a Shortokra nem vonatkozik)")
    ap.add_argument("--include", metavar="SZAVAK",
                    help="hosszú videóknál csak azok, amelyek címében szerepel valamelyik szó; vesszővel elválasztva, "
                         "pl. \"edzés*, workout*, training*\" (a * szó elejére illeszt; ékezet és kis-/nagybetű nem számít)")
    ap.add_argument("--exclude", metavar="SZAVAK",
                    help="hosszú videóknál azok kihagyása, amelyek címében szerepel valamelyik szó, "
                         "pl. \"reklám*, sponsor*, ad, promo*\"")
    ap.add_argument("--search-meta", action="store_true",
                    help="a szavakat a leírásban, címkékben és kategóriában is keresse (lassabb: videónként külön lekérdezés)")
    ap.add_argument("--dry-run", action="store_true",
                    help="csak listázza, mit töltene le (és mit hagy ki), nem tölt le semmit")
    ap.add_argument("--with-playlists", action="store_true",
                    help="csatorna főoldalánál a lejátszási listákat (…/playlists) is végigjárja")
    ap.add_argument("--retry-unavailable", action="store_true",
                    help="a korábban elérhetetlennek jelölt (tagoknak szóló, privát…) videókat is újra megpróbálja")
    ap.add_argument("-N", "--concurrent-fragments", type=int, default=4, metavar="DB",
                    help="darabokból álló (HLS/DASH) videóknál ennyi darabot tölt egyszerre, 1-16 "
                         "(alapból: %(default)s); a YouTube sima formátumaira nem hat, ahhoz --aria2c kell")
    ap.add_argument("--aria2c", action="store_true",
                    help="gyors mód: aria2c-vel több kapcsolaton tölt egy fájlt (az aria2c-t külön kell telepíteni)")
    ap.add_argument("-n", "--limit", type=int, help="forrásonként legfeljebb ennyi ÚJ (legfrissebb) videó")
    ap.add_argument("--any-codec", action="store_true",
                    help="azonos felbontásnál ne részesítse előnyben a H.264-et (VP9/AV1 is jöhet)")
    ap.add_argument("--no-archive", action="store_true",
                    help="ne jegyezze fel a letöltötteket (újra letölt mindent)")
    ap.add_argument("--rate-limit-wait", type=float, default=30, metavar="PERC",
                    help="ha a YouTube rate limitet jelez, ennyi percet vár, majd újrapróbálja; minden újabb "
                         "várakozás dupla hosszú (30, 60, 60, 60 perc), legfeljebb 4-szer egymás után (ha egy várakozás "
                         "után sok videó lejött, újraindul az 1. lépésről; alapból: %(default)s; 0 = nem vár, leáll)")
    ap.add_argument("--save-metadata", action="store_true",
                    help="a teljesen lekérdezett videók metaadatait (cím, leírás, címkék, dátum, hossz, nézettség, "
                         "döntés) a célmappa metaadatok.csv fájljába is menti")
    ap.add_argument("--open-browser", action="store_true",
                    help="rate limit várakozásnál nyissa meg az elbukott videót a böngészőben (nézz meg pár reklámot); "
                         "Enterrel azonnal folytatható")
    ap.add_argument("--cookies-from-browser", metavar="BÖNGÉSZŐ", help="pl. edge, chrome, firefox")
    ap.add_argument("--cookies", metavar="FÁJL", help="cookies.txt (Netscape formátum)")
    ap.add_argument("--template", default=DEFAULT_TEMPLATE,
                    help="yt-dlp kimeneti sablon a célmappán belül; a {kind} a Shorts/Videók almappa")
    ap.add_argument("--no-log-file", action="store_true",
                    help="ne mentse a naplót dátumozott fájlba (alapból: <célmappa>/naplok/naplo_….txt)")
    ap.add_argument("-v", "--verbose", action="store_true", help="részletes yt-dlp napló")
    return ap


def main(argv: list[str] | None = None, default_kind: str = "shorts") -> int:
    args = build_parser(default_kind).parse_args(argv)
    dl = Downloader(
        args.output,
        kind=args.kind,
        min_minutes=args.min_minutes,
        include=args.include,
        exclude=args.exclude,
        search_meta=args.search_meta,
        dry_run=args.dry_run,
        fragments=args.concurrent_fragments,
        multi_connection=args.aria2c,
        include_playlists=args.with_playlists,
        retry_unavailable=args.retry_unavailable,
        limit=args.limit,
        compat_codec=not args.any_codec,
        use_archive=not args.no_archive,
        cookies_browser=args.cookies_from_browser,
        cookies_file=args.cookies,
        template=args.template,
        rate_wait_minutes=args.rate_limit_wait,
        save_log=not args.no_log_file,
        open_browser=args.open_browser,
        save_metadata=args.save_metadata,
        on_rate_wait=lambda: print("\a", end="", flush=True),  # hangjelzés
        verbose=args.verbose,
    )
    if sys.stdin is not None and sys.stdin.isatty():
        dl.wait_hint = "nyomj Entert"

        def _enter_listener() -> None:
            try:
                for _ in sys.stdin:
                    dl.skip_wait()
            except (OSError, ValueError):
                pass

        threading.Thread(target=_enter_listener, daemon=True).start()
    try:
        summary = dl.run(args.urls)
    except KeyboardInterrupt:
        print("\nMegszakítva.")
        return 130
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 2
    return 1 if summary.errors and not summary.downloaded else 0


if __name__ == "__main__":
    sys.exit(main())
