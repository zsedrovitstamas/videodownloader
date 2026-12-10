# Paola Pilates videótár letöltő (teljes oldal)

A saját előfizetéssel elérhető https://studio.paolapilates.com tartalmának letöltése személyes, otthoni használatra (NAS, TV), az oldal szerkezetét követő helyi, böngészhető tükörrel.

## Mit tölt le

* **Minden videót** (2026-12-10-én 598 db: 321 angol, 277 olasz), alapból 1080p-ben, borítóképpel és `.info.json` metaadattal (leírás, szint, kategóriák, gyűjtemények).
* **Gyűjteményeket és programokat** (76 db, pl. 7-day Foundations, 30-Day Daily Pilates, Postnatal 1–3) a videók eredeti sorrendjével.
* **Az oldal szerkezetét**: a főoldal sorai, a hubok (Italian, Minimal Strength, Pregnancy, Gravidanza), mind a 32 kategória leírással és sorrenddel, valamint a szöveges oldalak (FAQ, feltételek stb.).

Nem tölti le a közösségi részt (Community), a hozzászólásokat és a naptárat: ezek más felhasználók bejegyzései, illetve a saját fiókod adatai.

Méret: 1080p-ben kb. 290 óra, ~450 GB (csak angol: ~230 GB). `--max 720`-szal kb. a fele.

## Hogyan működik

1. **Gyűjtő (`paola_gyujto.js`)**: a bejelentkezett böngészőben fut. Bejárja a sitemapet, a kategóriákat, a hubokat és a gyűjteményeket, és összegyűjti a videók adatait és lejátszási linkjeit (Mux HLS). Eredmény: `paola_export.json` a Letöltések mappában. Kb. 4–5 perc. A linkek kb. **2,5 óráig** érvényesek.
2. **Letöltő (`paola_letolto.py`, `paola_letolt.bat`)**: ffmpeg-gel letölti a videókat, menti az oldal szerkezetét (`site.json`) és a borítókat, majd létrehozza a tükör-oldalt. A lejárt linkű videókat kihagyja és szól.
3. **Tükör-oldal (`paola_index.html` sablon → `<cél>/index.html`)**: főoldal-sorok, hubok, kategóriák, gyűjtemények sorrendben („Következő →”, automatikus továbblépés), keresés és szűrés (kategória, szint, nyelv, hossz), lejátszó lassítással (0,5× / 0,75×) és A–B szakaszismétléssel. Relatív utakat használ, így NAS-ról, más gépről vagy TV böngészőjéből is működik.

## Használat

1. Edge/Chrome: nyisd meg a `https://studio.paolapilates.com` oldalt (bejelentkezve), F12, Console fül, illeszd be a `paola_gyujto.js` tartalmát, Enter. (Ha az Edge kéri, előbb írd be: `allow pasting`.) Csak angol videókhoz előtte: `window.PP_LANG = 'en'`.
2. Dupla kattintás a `paola_letolt.bat`-ra: célmappa (pl. `\\NAS\video\Paola`) és nyelv (Enter = mind, vagyis a teljes oldal). Parancssorból:
   ```
   python paola_letolto.py paola_export.json D:\Paola                 (teljes oldal)
   python paola_letolto.py paola_export.json D:\Paola --lang en --max 720
   ```
3. Mivel a teljes tár letöltése a linkek érvényességénél tovább tart, a letöltő a lejárt linkeket kihagyja. Ilyenkor futtasd újra az 1–2. lépést: a már letöltött videókat kihagyja, és onnan folytatja.

Az ffmpeg a gépen lévőt használja, ennek hiányában a repó `imageio-ffmpeg` csomagját (a `start_web.bat` telepíti a `.venv`-be).

## Kimenet

```
<cél>/
  index.html, library.json, site.json
  _kepek/            gyűjtemény-borítók
  English/
    4334114 - 25-Minute Glutes & Core.mp4
    4334114 - 25-Minute Glutes & Core.jpg
    4334114 - 25-Minute Glutes & Core.info.json
  Italiano/
    ...
```

A szám a videó azonosítója az oldalon. Az `.info.json` és a `site.json` tartalmazza a teljes metaadatot, ebből később a Postgres-adatbázis is feltölthető.

> Csak a saját, előfizetéssel elérhető tartalmat töltsd le, személyes használatra; ne oszd meg tovább.
