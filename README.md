# YouTube letöltő: Shortok és hosszú (edzés) videók

Egy YouTube-csatorna linkjéből letölti a **Shortokat** és/vagy a **hosszabb videókat** (például csak a legalább 5 percesek edzésvideókat) a lehető legjobb felbontásban, rendezett fájlnevekkel. A `yt-dlp` motort használja, ezért nincs szükség a böngészőbővítményre (Video DownloadHelper): ez végigmegy a teljes csatornán, nem csak az éppen betöltött videókon.

Háromféleképpen használható, mind ugyanazt a motort használja:

| Mód | Indítás |
|---|---|
| **Böngészős oldal** (több link beillesztése, élő napló) | `start_web.bat` (Linux/macOS: `./start.sh web`) |
| Kis grafikus ablak (csak Shortok) | `start.bat` (Linux/macOS: `./start.sh`) |
| Parancssor | `python shorts_downloader.py …` vagy `python long_videos.py …` |

> Csak olyan tartalmat tölts le, amelyhez jogod van (saját videó, engedéllyel, személyes használatra).

## Gyors indítás (Windows)

1. Telepítsd a **Python 3.10+**-t: <https://www.python.org/downloads/> (telepítéskor pipáld be az *Add python.exe to PATH* opciót).
2. Telepítsd a **Deno**-t (vagy Node.js-t): a YouTube a legjobb minőségű formátumokat ma már csak JS futtatókörnyezettel adja ki a yt-dlp-nek:
   ```
   winget install DenoLand.Deno
   ```
   (Node.js is megfelel: `winget install OpenJS.NodeJS.LTS`.) Telepítés után nyiss új ablakot.
3. Dupla kattintás a **`start_web.bat`**-ra. Első indításkor létrehozza a környezetet és telepíti a függőségeket, minden további indításkor frissíti a yt-dlp-t (a YouTube gyakran változik). Megnyílik a böngésző.
4. Illeszd be a linkeket (soronként egyet), válaszd ki, mit töltsön le, és kattints a **Letöltés indítása** gombra.

Az ffmpeg-et (videó + hang összefűzése) nem kell külön telepíteni: ha a gépen nincs, a program a beépített `imageio-ffmpeg` csomagot használja.

## Böngészős oldal

A `start_web.bat` egy helyi szervert indít, az oldal a `http://127.0.0.1:8765/` címen érhető el. **A letöltés a te gépeden fut**, az oldal csak vezérli és élőben mutatja a naplót és a haladást. A szerver kizárólag erről a gépről érhető el, és titkos tokennel védett, így egy másik weboldal nem tud letöltést indítani. Ha az ablakot bezárod, a szerver leáll. Ha a lapot újratöltöd, a futó letöltés naplója visszajön.

* **Linkek**: soronként egy. Lehet csatorna (`https://www.youtube.com/@Nev` vagy `@Nev`), lejátszási lista vagy egyetlen videó.
* **Mit töltsön le egy csatornáról**: mindkettőt, csak Shortokat, vagy csak hosszú videókat. Ha a link már konkrét fület tartalmaz (`…/shorts`, `…/videos`), azt tölti le, és ez a választás nem számít.
* **Legalább (perc)**: a hosszú videóknál ennél rövidebbeket kihagyja (alapból 5). Az élő közvetítéseket is kihagyja. A Shortokra és az egyenként megadott videókra nem vonatkozik.
* **Legfeljebb**: forrásonként legfeljebb ennyi *új* videót tölt le, a legfrissebbektől kezdve. A már letöltöttek nem számítanak bele.
* Másik portra: `python web_app.py --port 9000`.

## Parancssor

```
python long_videos.py @ChrissiGlow                       # csak a legalább 5 perces videók
python long_videos.py @ChrissiGlow --min-minutes 20 -n 10
python shorts_downloader.py @ChrissiGlow --kind both     # Shortok + hosszú videók
python shorts_downloader.py https://www.youtube.com/@ChrissiGlow/shorts
python shorts_downloader.py link1 link2 link3 -o D:\Videok
```

| Kapcsoló | Jelentés |
|---|---|
| `-o MAPPA` | célmappa (alapból `~/Videos/YouTube letöltések`) |
| `--kind shorts\|videos\|both` | csatorna főoldalánál mit töltsön (a `long_videos.py` alapja: `videos`) |
| `--min-minutes PERC` | hosszú videóknál a minimum hossz (alapból 5) |
| `-n DB` / `--limit DB` | forrásonként legfeljebb DB új videó |
| `--any-codec` | VP9/AV1 is jöhet azonos felbontásnál |
| `--no-archive` | ne jegyezze fel a letöltötteket |
| `--cookies-from-browser edge` | az Edge bejelentkezését használja |
| `--cookies FÁJL` | cookies.txt (Netscape formátum) |
| `-v` | részletes napló |

Újrafuttatáskor a már letöltött videókat kihagyja (`letoltott_azonositok.txt` a célmappában), így a csatornát később is frissítheted: csak az új videókat tölti le.

## Fájlnevek

```
<célmappa>/<csatornanév>/Shorts/2025-03-14 - Szép smink #1 [AbCdEf12345].mp4
<célmappa>/<csatornanév>/Videók/2025-03-12 - 30 perces teljes test edzés [XyZ98765432].mp4
```

* dátum (a feltöltés napja) → név szerint rendezve időrendben látszanak;
* a cím végi hashtagek (`#shorts #makeup`) lekerülnek, az ékezetek megmaradnak;
* a `[videó-azonosító]` miatt két azonos című videó nem írja felül egymást;
* Windowson tiltott karakterek automatikusan cserélődnek.

Más elnevezéshez használd a `--template` kapcsolót ([yt-dlp sablon](https://github.com/yt-dlp/yt-dlp#output-template); a `{kind}` helyére kerül a `Shorts`/`Videók` almappa neve).

## Minőség

Felbontás szerint a legjobbat választja (a Shorts általában 1080×1920; a hosszú videóknál ami elérhető, akár 4K is), azon belül a legnagyobb fps-t. Azonos felbontásnál a H.264/AAC-t részesíti előnyben, mert ez mindenhol lejátszható és vágóprogramba is betölthető. Ha inkább a YouTube eredeti (VP9/AV1) adatfolyamát szeretnéd, kapcsold ki a *Kompatibilis kodek* jelölőnégyzetet, illetve parancssorban használd az `--any-codec` kapcsolót. A kimenet MP4.

A hosszú videók nagyok lehetnek (egy 1080p-s óra több GB), ellenőrizd a szabad helyet.

## Hibaelhárítás

* **Alacsony felbontás / „Requested format is not available”**: nincs Deno/Node telepítve, vagy elavult a yt-dlp (indítsd újra a `start_web.bat`-ot).
* **„Sign in to confirm you're not a bot”**: jelöld be az *Edge bejelentkezés használata* opciót (előbb zárd be az Edge-et, és legyél bejelentkezve YouTube-ra). Ha az Edge sütijeit nem tudja kiolvasni (újabb Chromium-alapú böngészőknél előfordul), exportáld a sütiket `cookies.txt`-be egy bővítménnyel, és add meg a `--cookies` kapcsolóval.
* **Sok videónál időnként hiba**: a program kíméletes tempóval (1–3 mp szünet) dolgozik, egy hibás videó nem állítja le a többit; a végén összesítést ír.
* **Foglalt port**: `python web_app.py --port 9000`.
