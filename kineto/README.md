# Kineto-flex kurzus letöltő (The Ultimate Flexibility Bundle)

A saját, megvásárolt kurzusod (https://courses.kineto-flex.com) teljes tartalmának letöltése személyes, otthoni használatra (NAS, TV), a kurzus szerkezetét követő helyi, böngészhető tükörrel.

## Mit tölt le

* **Mind a 146 videót** (kb. 9,1 óra), alapból 1080p-ben, borítóképpel és `.info.json` metaadattal. Méret: kb. **6 GB** (720p-ben kb. 3 GB).
* **A kurzus szerkezetét**: 58 szekció a lecke-sorrenddel (Hip Mobility, Pancake, Front Split, Middle Split; szintenként Workout 1–2, gyakorlatonként külön videó és a „Follow-along” változat).
* **Az olvasnivaló leckéket** (40 db: használati útmutató, anatómia, módosítások, tesztek leírása) képekkel együtt, külön `.html` fájlként is.
* **A PDF-eket** (Progress Tracker és a teljes kurzus PDF-változata).

A 4 önértékelő kérdőívet nem menti, mert az csak az oldalon tölthető ki (a helyi tükörben a helyükön szerepelnek).

## Hogyan működik

1. **Gyűjtő (`kineto_gyujto.js`)**: a bejelentkezett böngészőben fut, kb. 1 perc. Lekéri a kurzus szerkezetét, a videók Wistia-adatait, az olvasnivalók szövegét és a PDF-eket. Eredmény: `kineto_export.json` a Letöltések mappában (kb. 10–15 MB a beágyazott PDF-ek miatt).
2. **Letöltő (`kineto_letolto.py`, `kineto_letolt.bat`)**: letölti a videókat és a képeket, kibontja a PDF-eket, és elkészíti a tükör-oldalt. A videólinkek **nem járnak le**, így a letöltés bármikor futtatható, megszakítás után onnan folytatja. ffmpeg nem kell.
3. **Tükör-oldal (`kineto_index.html` sablon → `<cél>/<kurzus>/index.html`)**: bal oldalt a szekciók és leckék, mint az eredeti lejátszóban; videó lassítással (0,5× / 0,75×), A–B szakaszismétléssel, automatikus továbblépéssel a szekció következő gyakorlatára; olvasnivalók és PDF-ek; haladás jelölése (✓). Relatív utakat használ, így NAS-ról vagy TV böngészőjéből is működik.

## Használat

1. Edge/Chrome: nyisd meg a kurzust (`https://courses.kineto-flex.com/path-player?courseid=the-ultimate-flexibility-bundle`), bejelentkezve. F12, Console fül, illeszd be a `kineto_gyujto.js` tartalmát, Enter. (Ha az Edge kéri, előbb írd be: `allow pasting`.) A végén a konzol kiírja: `KÉSZ: 58 szekció, 146 videó…`, és letölti a `kineto_export.json`-t.
2. Dupla kattintás a `kineto_letolt.bat`-ra, és add meg a célmappát (pl. `\\NAS\video\Kineto` vagy `D:\Kineto`). Parancssorból:
   ```
   python kineto_letolto.py kineto_export.json D:\Kineto              (1080p)
   python kineto_letolto.py kineto_export.json D:\Kineto --max 720    (helytakarékos)
   python kineto_letolto.py kineto_export.json D:\Kineto --eredeti    (feltöltött eredeti fájl, ~27 GB)
   python kineto_letolto.py kineto_export.json D:\Kineto --csak-szoveg (szerkezet, olvasnivalók, PDF, videó nélkül)
   ```
3. Nyisd meg: `D:\Kineto\The Ultimate Flexibility Bundle\index.html`.

Ha a kurzus később bővül, futtasd újra mindkét lépést: csak az újakat tölti le, az átnevezett vagy áthelyezett leckéket átmozgatja.

Más saját kurzushoz ugyanezen az oldalon: a gyűjtő előtt `window.KF_COURSE = 'kurzus-azonosito'` (az URL `courseid=` része), vagy egyszerűen azon a kurzuson futtasd.

## Kimenet

```
<cél>/The Ultimate Flexibility Bundle/
  index.html, kurzus.json
  _kepek/
  01 - Welcome!/
  02 - How to use this program - IMPORTANT!/
    01 - How you can use this program.html
    1-The Ultimate Flexibility Bundle - Progress Tracker.pdf
  06 - Hip Mobility Beginner - workout 1/
    01 - Hip Mobility Beginner - workout 1.html
    02 - Cat-cow hip tilt.mp4  (.jpg, .info.json)
    ...
  07 - Follow-along version Hip Mobility Beginner - workout 1/
    01 - ....mp4
```

A `kurzus.json` és az `.info.json` fájlok tartalmazzák a teljes metaadatot (azonosító, szekció, sorrend, hossz), ebből később a Postgres-adatbázis is feltölthető.

> Csak a saját, megvásárolt tartalmat töltsd le, személyes használatra; ne oszd meg tovább.
