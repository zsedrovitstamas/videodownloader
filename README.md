# YouTube Shorts letöltő

Egy YouTube-csatorna **Shorts** oldalának linkjéből letölti az összes videót a lehető legjobb felbontásban, rendezett fájlnevekkel. A `yt-dlp` motort használja, ezért nincs szükség a böngészőbővítményre (Video DownloadHelper): ez végigmegy a teljes csatornán, nem csak az éppen betöltött videókon.

> Csak olyan tartalmat tölts le, amelyhez jogod van (saját videó, engedéllyel, személyes használatra).

## Gyors indítás (Windows)

1. Telepítsd a **Python 3.10+**-t: <https://www.python.org/downloads/> (telepítéskor pipáld be az *Add python.exe to PATH* opciót).
2. Telepítsd a **Deno**-t (vagy Node.js-t) – a YouTube a legjobb minőségű formátumokat ma már csak JS futtatókörnyezettel adja ki a yt-dlp-nek:
   ```
   winget install DenoLand.Deno
   ```
   (Node.js is megfelel: `winget install OpenJS.NodeJS.LTS`.) Telepítés után nyiss új ablakot.
3. Dupla kattintás a **`start.bat`**-ra. Első indításkor létrehozza a környezetet és telepíti a függőségeket, minden további indításkor frissíti a yt-dlp-t (a YouTube gyakran változik).
4. A megnyíló ablakban illeszd be a linket, pl. `https://www.youtube.com/@ChrissiGlow/shorts`, válassz mappát, és kattints a **Letöltés indítása** gombra.

Az ffmpeg-et (videó + hang összefűzése) nem kell külön telepíteni: ha a gépen nincs, a program a beépített `imageio-ffmpeg` csomagot használja.

## Fájlnevek

```
<célmappa>/<csatornanév>/2025-03-14 - Szép smink #1 [AbCdEf12345].mp4
```

* dátum (a feltöltés napja) → név szerint rendezve időrendben látszanak;
* a cím végi hashtagek (`#shorts #makeup`) lekerülnek, az ékezetek megmaradnak;
* a `[videó-azonosító]` miatt két azonos című Short nem írja felül egymást;
* Windowson tiltott karakterek automatikusan cserélődnek.

Más elnevezéshez használd a `--template` kapcsolót ([yt-dlp sablon](https://github.com/yt-dlp/yt-dlp#output-template)).

## Minőség

Felbontás szerint a legjobbat választja (a Shorts általában 1080×1920; ha van 4K, azt), azon belül a legnagyobb fps-t. Azonos felbontásnál a H.264/AAC-t részesíti előnyben, mert ez mindenhol lejátszható és vágóprogramba is betölthető. Ha inkább a YouTube eredeti (VP9/AV1) adatfolyamát szeretnéd, kapcsold ki a *Kompatibilis kodek* jelölőnégyzetet, illetve parancssorban használd az `--any-codec` kapcsolót. A kimenet MP4.

## Parancssor

```
python shorts_downloader.py https://www.youtube.com/@ChrissiGlow/shorts
python shorts_downloader.py @ChrissiGlow -o D:\Shorts --limit 20
```

| Kapcsoló | Jelentés |
|---|---|
| `-o MAPPA` | célmappa (alapból `~/Videos/YouTube Shorts`) |
| `-n DB` / `--limit DB` | csak a legfrissebb DB videó |
| `--any-codec` | VP9/AV1 is jöhet azonos felbontásnál |
| `--no-archive` | ne jegyezze fel a letöltötteket |
| `--cookies-from-browser edge` | az Edge bejelentkezését használja |
| `--cookies FÁJL` | cookies.txt (Netscape formátum) |
| `-v` | részletes napló |

Újrafuttatáskor a már letöltött videókat kihagyja (`letoltott_azonositok.txt` a célmappában), így a csatornát később is frissítheted: csak az új Shortokat tölti le.

## Hibaelhárítás

* **Alacsony felbontás / „Requested format is not available”** – nincs Deno/Node telepítve, vagy elavult a yt-dlp (indítsd újra a `start.bat`-ot).
* **„Sign in to confirm you're not a bot”** – jelöld be az *Edge bejelentkezés használata* opciót (előbb zárd be az Edge-et, és legyél bejelentkezve YouTube-ra). Ha az Edge sütijeit nem tudja kiolvasni (újabb Chromium-alapú böngészőknél előfordul), exportáld a sütiket `cookies.txt`-be egy bővítménnyel, és add meg a `--cookies` kapcsolóval.
* **Sok videónál időnként hiba** – a program kíméletes tempóval (1–3 mp szünet) dolgozik, egy hibás videó nem állítja le a többit; a végén összesítést ír.
