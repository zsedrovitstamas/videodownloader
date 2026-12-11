# LEXFIT videótár letöltő

Saját előfizetéssel elérhető LEXFIT videók letöltése személyes, otthoni használatra (NAS, TV), egy helyi, böngészhető könyvtároldallal.

## Hogyan működik

1. **Gyűjtő (`lexfit_gyujto.js`)** – a bejelentkezett böngészőben fut a https://www.lexfit.hu/app/library oldalon. Kiolvassa a videótár adatait (cím, kategória, sorozat, szint, típus, blokkok és gyakorlatok kezdőidővel), a **programokat** (leírás, jellemzők, a videók sorrendje) és a **kihívásokat** (napok és saját, álló formátumú videóik), majd az oldal saját lejátszó-kérésein keresztül összegyűjti a lejátszási linkeket. Eredmény: `lexfit_export.json` a Letöltések mappában. A linkek kb. **6 óráig** érvényesek.
2. **Letöltő (`lexfit_letolto.py`, `lexfit_letolt.bat`)** – ffmpeg-gel letölti a videókat 1080p-ben, a gyakorlatokat fejezetként beleírja az mp4-be, és a célmappában létrehozza a könyvtároldalt.
3. **Könyvtároldal (`lexfit_index.html` sablon → `<cél>/index.html`)** – három nézet: Videótár, Programok (sorrendben), Kihívások (napok szerint); keresés és szűrés (kategória, sorozat, szint, típus, hossz), lejátszó fejezetlistával, lassítással (0,5× / 0,75×) és gyakorlat-ismétléssel. Relatív utakat használ, így NAS-ról, más gépről vagy TV böngészőjéből is működik.

## Használat

1. Edge/Chrome: nyisd meg a `https://www.lexfit.hu/app/library` oldalt (bejelentkezve), nyomj F12-t, Console fül, illeszd be a `lexfit_gyujto.js` tartalmát, Enter. (Ha az Edge kéri, előbb írd be: `allow pasting`.) Kb. 2 perc, a végén letöltődik a `lexfit_export.json`.
2. Dupla kattintás a `lexfit_letolt.bat`-ra, és add meg a célmappát (pl. `\\NAS\video\Lexfit`). A Letöltések mappa legfrissebb `lexfit_export*.json` fájlját használja. Parancssorból: `python lexfit_letolto.py lexfit_export.json D:\Lexfit`.

A már letöltött videókat kihagyja, így új videók vagy lejárt linkek esetén elég újra futtatni mindkét lépést.

## Kimenet

```
<cél>/
  index.html, library.json, lexfit_struktura.json (programok, kihívások)
  Teljes test/
    C002 - Csendes cardio 2. nap - AMRAP, saját tempó.mp4
    C002 - Csendes cardio 2. nap - AMRAP, saját tempó.jpg
    C002 - Csendes cardio 2. nap - AMRAP, saját tempó.info.json
  ...
  Kihívások/
    Core hét/
      01. nap - SZM8-31 - 1.Nap Hasizom.mp4
```

A személyes adatok (haladás, sorozat, kedvencek) nem kerülnek bele.

Az `.info.json` tartalmazza a teljes metaadatot és a fejezetlistát, ebből később a Postgres-adatbázis is feltölthető.

> Csak a saját, előfizetéssel elérhető tartalmat töltsd le, személyes használatra; ne oszd meg tovább.
