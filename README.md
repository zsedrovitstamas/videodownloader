# YouTube és Facebook letöltő: Shortok, hosszú (edzés) videók, Reels

Egy YouTube-csatorna linkjéből letölti a **Shortokat** és/vagy a **hosszabb videókat** (például csak a legalább 5 percesek edzésvideókat), az egyes **Facebook Reels** linkeket pedig külön (lásd lent), a lehető legjobb felbontásban, rendezett fájlnevekkel. A `yt-dlp` motort használja, ezért nincs szükség a böngészőbővítményre (Video DownloadHelper): ez végigmegy a teljes csatornán, nem csak az éppen betöltött videókon.

Háromféleképpen használható, mind ugyanazt a motort használja:

| Mód | Indítás |
|---|---|
| **Böngészős oldal** (több link beillesztése, élő napló) | `start_web.bat` (Linux/macOS: `./start.sh web`) |
| Kis grafikus ablak (csak Shortok) | `start.bat` (Linux/macOS: `./start.sh`) |
| Parancssor | `python shorts_downloader.py …` vagy `python long_videos.py …` |
| **Média letöltő** (FB-csoportposztok képei, videók, mp3) | `start_media.bat` (Linux/macOS: `./start.sh media`) |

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
* **Szűrés cím alapján**: lásd lent, a „Reklámok kiszűrése, csak az edzések” részt.
* **Legfeljebb**: forrásonként legfeljebb ennyi *új* videót tölt le, a legfrissebbektől kezdve. A már letöltöttek nem számítanak bele.
* Másik portra: `python web_app.py --port 9000`.

## Média letöltő (zene, csoportos képek és videók)

Külön alkalmazás, indítása: **`start_media.bat`** (Linux/macOS: `./start.sh media`), a böngészőben a `http://127.0.0.1:8766/` címen nyílik meg. Soronként egy link, vegyesen is:

* **Facebook-csoport posztja** (`…/groups/…/posts/…`): a poszt képei (gallery-dl) és a videója (yt-dlp). Fájlnév: posztazonosító + sorszám, mappa: `Facebook\csoport_<azonosító>`.
* **Facebook watch / Reels, YouTube**: videó; `Facebook\videók`, `YouTube\<csatorna>`.
* **Mit töltsön le**: videó, csak hang (mp3, zenei felvételekhez), videó + mp3, vagy csak képek.
* Újrafuttatáskor a már letöltötteket kihagyja; a sikertelen linkek a célmappa `sikertelen_linkek.txt` fájljába kerülnek.
* Nyilvános csoporthoz nem kell bejelentkezés. Zárt csoporthoz Firefoxot vagy cookies.txt-t válassz (a Chrome/Edge sütijeit Windowson a program nem tudja kiolvasni).
* A hozzászólásokban lévő képeket nem tölti le, csak a posztét.

Parancssor: `python media_downloader.py link1 link2 --mode audio -o D:\Média` vagy `--file linkek.txt`.

## Facebook Reels

Az **egyes** Facebook Reels (és videó) linkeket a letöltő le tudja tölteni, a `Reels/` almappába kerülnek (a csatornanév mappáján belül), ugyanazzal az elnevezéssel és minőségi beállításokkal, mint a YouTube-videók:

```
https://www.facebook.com/reel/1234567890123456
https://www.facebook.com/watch/?v=1234567890
https://www.facebook.com/Oldalnev/videos/1234567890
https://fb.watch/abcDEF123/
```

**Egy profil vagy oldal „Reels” fülét** (pl. `…/profile.php?id=…&sk=reels_tab`) a letöltő **nem tudja végigjárni**, mert a yt-dlp-ben nincs hozzá lista-kinyerő. Ilyen linknél a program egyértelmű hibaüzenettel jelzi ezt, és a lista összegyűjtését a **bejelentkezett böngésződre** bízza:

1. Nyisd meg a böngészős oldalt (`start_web.bat`), és bontsd ki a **Facebook Reels linkjeinek összegyűjtése** blokkot.
2. Húzd a **Reels-linkek gyűjtése** gombot a könyvjelzősávba (Edge-ben a `Ctrl+Shift+B` kapcsolja be). Ne kattints rá az oldalon, csak húzd.
3. Nyisd meg a Facebookon a profil **Reels** fülét, és kattints a könyvjelzőre. Egy panel jelenik meg, a lap automatikusan legörög, és a panel élőben mutatja a talált Reels linkeket (egyedi `…/reel/ID` címek, a zaj és a duplikátumok kiszűrve). Az **Elég ennyi** gombbal bármikor leállíthatod.
4. A panelen kattints a **Másolás** gombra, és illeszd be a linkeket a letöltő **Linkek** mezőjébe.

Ha a könyvjelző nem működik (a Facebook védelme blokkolhatja), a blokkban lévő kódot a Facebook-oldal konzoljába is bemásolhatod (F12, Console; Edge-ben előbb be kell írnod: `allow pasting`).

Jó tudni:
* Ezt a segédet kamu „Facebook” oldalon próbáltam ki (végtelen görgetés, zajos linkek, szigorú Trusted Types és stílus-CSP mellett), **a valódi Facebookon nem**, mert innen nem érhető el. A Facebook oldalszerkezete változhat; ha a panel 0 linket talál, szólj.
* Néhány Reels csak bejelentkezve tölthető le: ilyenkor használd a **Bejelentkezés** blokkot (lásd a Hibaelhárításban).
* **curl_cffi (böngészőutánzás).** A Facebook a yt-dlp-től böngészőutánzást vár. Ha a naplóban `The extractor is attempting impersonation, but none of these impersonate targets are available: chrome-99` áll, akkor hiányzik a `curl_cffi` csomag, és a Facebook egyes videóknál (pl. „This video is age-restricted and requires authentication”) akkor is bejelentkezést kérhet, ha be vagy lépve. Javítás: `.venv\Scripts\python.exe -m pip install -U "yt-dlp[curl-cffi]"` (a `start_web.bat` ezt indításkor magától megteszi). A program Facebook-linknél figyelmeztet, ha hiányzik. Ezzel a kiegészítővel a yt-dlp listájában megjelenik a `Chrome-99` célpont (ezt a sandboxban ellenőriztem; a valódi Facebookon nem tudtam kipróbálni).
* **Korhatáros videók:** ha a curl_cffi telepítése után is marad egy-két ilyen hiba, az a fiókodtól függ (a Facebook azt a videót az adott fióknak nem adja ki). Ellenőrizd, hogy a böngészőben megnyitva megnézhető-e.
* **Fájlnevek:** a Facebook-címek elején a statisztika („373 E megtekintés · 10 E reakció |”) és a végén a feltöltő neve („| Olesia Shevchuk”) lemarad a fájlnévből; a felirat marad (200 karakterre vágva).
* **Szűrés a Facebook-letöltéseknél:** a szószűrők (**Csak ezeket** / **Ezeket nem**) a Reels-ekre és a Facebook-videókra is érvényesek: a program a **felirat** alapján dönt. A feliratból a statisztika („373 E megtekintés · 10 E reakció |”) és a feltöltő neve le van vágva, így a csatorna neve (pl. „Workout With Gina”) nem engedi át véletlenül az összes videót. A **legalább X perces** feltétel a Reels-ekre és a Facebook-videókra nem vonatkozik. Ha a Facebook csak az általános „Facebook” címet adja, a program a feliratot (leírást) használja címnek; ha a feltöltés dátumát nem adja meg, a program a videó CDN-linkjében lévő „asset_age_days” (a videó kora napokban) értékből becsli (±1 nap pontos); ha az sincs, a fájlnév elején `0000-00-00` áll. **Újrafuttatáskor** a már letöltött Facebook-linkeket a program kérés nélkül kihagyja (egyetlen összesítő sor a naplóban), a Facebook által bejelentkezést / korhatár-igazolást kérő videók linkjeit pedig a `facebook_bejelentkezest_kero_linkek.txt` fájlba gyűjti (a letöltési mappába), hogy kézzel, böngészőből is letölthetők legyenek. Ezeket a program nem jelöli elérhetetlennek, minden futáskor újra megpróbálja őket. A Facebook-felirat gyakran hosszú és hashtagekkel teli; ha a felirat nem árulja el a témát, a **Leírásban és címkékben is keressen** jelölőnégyzet a leírást is megnézi.
* A `fb.watch` és a `/share/…` rövid linkeket a program az átirányítás követésével próbálja letölteni; ezt nem tudtam kipróbálni.

## Reklámok kiszűrése, csak az edzések

A hosszú videókat és a **Shortokat** a **címük** alapján is szűrheted (a böngészős oldalon a „Szűrés cím alapján” blokk, parancssorban `--include` és `--exclude`):

```
python long_videos.py @ChrissiGlow --include "edzés*, workout*, training*" --exclude "reklám*, sponsor*, ad, promo*"
```

* **Csak ezeket**: csak azok a videók jönnek, amelyek címében szerepel legalább az egyik szó.
* **Ezeket nem**: azok kimaradnak, amelyek címében szerepel valamelyik. Ha mindkettő meg van adva, előbb a kihagyás számít.
* Vesszővel (vagy pontosvesszővel) elválasztva; több szavas kifejezés is lehet (`full body`). A kis-/nagybetű és az ékezet nem számít (`EDZES` = `edzés`).
* **A szó teljes szóra illeszkedik.** A végére tett `*` a szó elejére illeszt: az `edzés*` megtalálja az „edzések”, „edzésterv” szavakat is, az `ad` viszont csak az önálló „ad” szót (a „head”, „Adidas” kimarad). Vigyázz: a `reklám*` a „reklámmentes” szót is megfogja, ilyenkor használd csillag nélkül (`reklám`).
* **Leírásban és címkékben is keressen** (`--search-meta`): ilyenkor a leírást, a címkéket és a kategóriát is vizsgálja. Pontosabb lehet, de lassabb, mert videónként külön lekérdezés kell, és a leírásokban gyakran van reklámszöveg az edzésvideóknál is (pl. „Sponsored by…”), ezért a kihagyó szavaknál óvatosan használd.
* **Csak listázás** (`--dry-run`): nem tölt le semmit, csak kiírja, melyiket töltené le (`✔ Letöltené`) és melyiket hagyná ki, és miért. **Először ezzel próbáld ki a szólistát**, mert kihagyott videót csak ennek alapján vehetsz észre.
  * **Gyors lista**: csatorna fülénél (Shorts, Videók…) és lejátszási listánál a program **nem kérdezi le külön a videókat**, a címet és a hosszt a listából veszi. Így a listázás néhány kérésből áll, és nem kell videónként várnia. (A „letöltés előtti” szünet, 1–3 mp, bejelentkezve 5–10 mp, listázásnál amúgy sem érvényes.) Ha a **Leírásban és címkékben is keressen** be van jelölve, vagy a `…/playlists` fület listázod, videónként kell lekérdezni, ez lassabb, és bejelentkezve videónként több kérés is megy, mindegyik előtt 1 mp szünettel.
  * A gyors lista **nem ismeri fel** a tagoknak szóló, privát vagy törölt videókat (ezek csak a tényleges letöltésnél derülnek ki), így azokat is kiírhatja „Letöltené”-ként. A korábban elérhetetlennek jelöltek kimaradnak. Ha a lista nem tartalmaz hosszt, `(hossz ismeretlen)` áll a sor végén, mert a percszűrőt ilyenkor nem lehetett alkalmazni.
* A szószűrők a csatorna hosszú videóira, **Shorts-fülére** és a lejátszási listákra élnek; az egyenként megadott YouTube-videókra (és egy konkrét Short linkjére) nem, mert azt kifejezetten kérted. (A Facebook-linkekre a szószűrő érvényes, lásd a Facebook Reels részt.) A **legalább X perces** feltétel a Shortokra nem vonatkozik.
* **Metaadatok mentése** (`--save-metadata`, böngészős oldalon a „Metaadatok mentése” jelölőnégyzet): a teljesen lekérdezett videók adatai (azonosító, link, csatorna, feltöltés dátuma, hossz, nézettség, cím, leírás, címkék, kategória, és hogy letöltésre került-e vagy miért maradt ki) a célmappa `metaadatok.csv` fájljába kerülnek (Excelben megnyitható, UTF-8). Videónként egyszer írja be. Az archívum miatt kihagyott (már letöltött) videókat nem kérdezi le újra, ezért azok nem kerülnek bele.

### Javasolt szólisták (edzésvideók)

Ezek 1705 letöltött edzés-csatornás videó címéből álltak össze. Shortokra a **kihagyó** lista a biztonságosabb, mert a Shortok címe rövid, és a befogadó lista sokat kidobna belőlük; ott inkább a leírásban és címkékben keresést kapcsold be.

Befogadó (a címek ~88%-át beengedi):

```
workout*, pilates, abs, ab, core, burn*, hiit, cardio, exercise*, routine*, stretch*, yoga, booty, butt, glute*, leg, legs, arm, arms, thigh*, hips, waist*, belly, stomach, squat*, lunge*, plank*, challenge*, tone*, sculpt*, strength*, flat, mobility, flow, shred*, lean, fat, lift*, training, fitness, full body, kickbox*, dumbbell*, weights
```

Kihagyó (vlogok, receptek, interjúk, szülésélmények, leárazás):

```
vlog*, haul, recipe*, meal prep, day in my life, days in my life, full day of eating, what i eat*, interview*, birth story, birth stories, surgery, podcast, unboxing, review*, sale, discount*, black friday, sponsored, promo*, giveaway, worth it, launch party
```

Vigyázz: a `vlog*` a „VLOGMAS” edzésvideókat is kidobja (17 ilyen volt a mintában); ha ezeket kéred, hagyd ki. A hirdetésszavakat a leárazásos címekből vettem; Short-példa nem volt a naplókban.

## Parancssor

```
python long_videos.py @ChrissiGlow                       # csak a legalább 5 perces videók
python long_videos.py @ChrissiGlow --min-minutes 20 -n 10
python long_videos.py @ChrissiGlow --include "edzés*, workout*" --exclude "reklám*" --dry-run
python shorts_downloader.py @ChrissiGlow --kind both     # Shortok + hosszú videók
python shorts_downloader.py https://www.youtube.com/@ChrissiGlow/shorts
python shorts_downloader.py link1 link2 link3 -o D:\Videok
```

| Kapcsoló | Jelentés |
|---|---|
| `-o MAPPA` | célmappa (alapból `~/Videos/YouTube letöltések`) |
| `--kind shorts\|videos\|both` | csatorna főoldalánál mit töltsön (a `long_videos.py` alapja: `videos`) |
| `--min-minutes PERC` | hosszú videóknál a minimum hossz (alapból 5) |
| `--include SZAVAK` | hosszú videóknál csak a címükben ezeket tartalmazók |
| `--exclude SZAVAK` | hosszú videóknál a címükben ezeket tartalmazók kihagyása |
| `--search-meta` | a szavakat a leírásban, címkékben, kategóriában is keresse |
| `--dry-run` | csak listáz, nem tölt le semmit |
| `-N DB` / `--concurrent-fragments DB` | darabokból álló videóknál ennyi darab egyszerre (1-16, alapból 4) |
| `--aria2c` | gyors mód: aria2c-vel több kapcsolat fájlonként (külön telepítendő) |
| `-n DB` / `--limit DB` | forrásonként legfeljebb DB új videó |
| `--any-codec` | VP9/AV1 is jöhet azonos felbontásnál |
| `--no-archive` | ne jegyezze fel a letöltötteket |
| `--cookies-from-browser BÖNGÉSZŐ` | `edge`, `chrome` vagy `firefox` bejelentkezését használja |
| `--cookies FÁJL` | cookies.txt (Netscape formátum); elsőbbséget élvez |
| `--with-playlists` | csatorna főoldalánál a lejátszási listákat (`…/playlists`) is végigjárja |
| `--rate-limit-wait PERC` | rate limit esetén ennyit vár, majd újrapróbálja (alapból 30; a további várakozások dupla hosszúak; 0 = nem vár, leáll) |
| `--save-metadata` | a teljesen lekérdezett videók metaadatait is menti a célmappa `metaadatok.csv` fájljába |
| `--open-browser` | rate limit várakozásnál megnyitja az elbukott videót a böngészőben (megnézel pár reklámot); Enterrel azonnal folytatható |
| `--retry-unavailable` | a korábban elérhetetlennek jelölt videókat is újra megpróbálja |
| `--no-log-file` | ne mentse a naplót fájlba |
| `-v` | részletes napló |

Újrafuttatáskor a már letöltött videókat kihagyja (`letoltott_azonositok.txt` a célmappában), így a csatornát később is frissítheted: csak az új videókat tölti le.

## Fájlnevek

```
<célmappa>/<csatornanév>/Shorts/2025-03-14 - Szép smink #1 [AbCdEf12345].mp4
<célmappa>/<csatornanév>/Videók/2025-03-12 - 30 perces teljes test edzés [XyZ98765432].mp4
<célmappa>/<oldalnév>/Reels/0000-00-00 - Reel címe [1234567890123456].mp4   (Facebook)
```

(Ha a Facebook nem ad feltöltési dátumot, a név elején `0000-00-00` áll.)

* dátum (a feltöltés napja) → név szerint rendezve időrendben látszanak;
* a cím végi hashtagek (`#shorts #makeup`) lekerülnek, az ékezetek megmaradnak;
* a `[videó-azonosító]` miatt két azonos című videó nem írja felül egymást;
* Windowson tiltott karakterek automatikusan cserélődnek.

Más elnevezéshez használd a `--template` kapcsolót ([yt-dlp sablon](https://github.com/yt-dlp/yt-dlp#output-template); a `{kind}` helyére kerül a `Shorts`/`Videók` almappa neve).

## Minőség

Felbontás szerint a legjobbat választja (a Shorts általában 1080×1920; a hosszú videóknál ami elérhető, akár 4K is), azon belül a legnagyobb fps-t. Azonos felbontásnál a H.264/AAC-t részesíti előnyben, mert ez mindenhol lejátszható és vágóprogramba is betölthető. Ha inkább a YouTube eredeti (VP9/AV1) adatfolyamát szeretnéd, kapcsold ki a *Kompatibilis kodek* jelölőnégyzetet, illetve parancssorban használd az `--any-codec` kapcsolót. A kimenet MP4.

A hosszú videók nagyok lehetnek (egy 1080p-s óra több GB), ellenőrizd a szabad helyet.

## Sebesség

Három, egymástól független dolog számít:

1. **Deno/Node.js telepítve legyen** (lásd a gyors indítást). Ha nincs, a YouTube erősen lelassíthatja a letöltést (gyakran néhány száz KB/s-ra), mert a program nem tudja feloldani a védelmét. Ha lassúnak találod a letöltést, ezt ellenőrizd először: a napló elején szerepel egy `⚠ Nincs Deno/Node.js telepítve` figyelmeztetés, ha hiányzik.
2. **Párhuzamos darabok** (`-N`, alapból 4): a darabokból álló (HLS/DASH) videóknál egyszerre több darabot tölt. Helyi tesztben 12 darabos videónál 2–4×-es volt a gyorsulás. **A YouTube sima formátumainál nem hat**, mert azokat a yt-dlp egyetlen kapcsolaton, részletekben tölti le (helyi tesztben sima fájlnál 1,0× volt).
3. **Gyors mód** (`--aria2c`, az oldalon a „Sebesség” blokk): az `aria2c` letöltővel egy fájlt 16 kapcsolaton tölt, ez gyorsít a YouTube sima formátumainál is, ahol a kapcsolatonkénti sebesség a szűk keresztmetszet. Az `aria2c`-t külön kell telepíteni (Windows: `winget install aria2.aria2`, utána új ablak). Gyors módban egy videón belül a haladásjelző nem frissül. A bekötését (hogy csak a sima http(s)-t adja át az aria2c-nek) ellenőriztem, de éles YouTube-letöltésen nem próbáltam, ezért nem tudom megígérni, hogy mekkora lesz a gyorsulás.

Videók egyszerre több szálon nem töltődnek: ez nem gyorsítana a kapcsolatonkénti korláton, és a YouTube könnyebben letilthat.

### Haladás és sebesség követése

* **Sáv és szöveg**: egy videó képfolyama és hangja közös százalékként jelenik meg (nem ugrik vissza, amikor a hang kezdődik), mellette a letöltött/teljes méret, a sebesség és a hátralévő idő.
* **Böngészős oldal**: a sáv alatt öt szám látszik: sebesség most, átlag, csúcs, a videóból hátralévő idő és az összes letöltött adat. Alattuk egy élő sebesség-grafikon van az elmúlt ~1,5 percről (a skála a grafikon címében áll; ha föléje viszed az egeret, az adott pillanat sebességét mutatja). A szünetek (videók közt, kinyerés közben) üres szakaszként látszanak, nem nullaként.
* **Napló**: minden videó után egy sor mutatja a felbontást, a méretet és a videó átlagsebességét (`↳ 1920x1080, 44,0 MB, 3,7 MB/s`), a végén pedig az összesítést (`összesen 1,2 GB, átlag 3,5 MB/s`). Ebből közvetlenül látod, hogy tényleg a legnagyobb felbontást kaptad-e.
* **Az első másfél másodperc** sebességét megjelenítjük, de a **csúcsba és az ábra skálájába nem számít bele**: a yt-dlp induló becslése megbízhatatlan, és hamis csúcsot adna. Rövid, gyors letöltésnél (pl. Shortok) a csúcsot és az ábra pontját a videó **átlagsebessége** adja: a videó végén a „Sebesség most” helyén „Előző videó átlaga” áll, és az ábrán videónként egy szakasz jelenik meg.
* **Ha nem látsz sebességet és ábrát**, nézd meg, hogy a **Sebesség** blokkban nincs-e bejelölve a **Gyors mód (aria2c)**: az oldal megjegyzi a beállításaidat, és ez a mód nem ad élő adatot (lásd lent).
* **Gyors módban (aria2c)** a külső letöltő nem ad élő adatot. Ilyenkor a sáv mozgó, és a százalék, a sebesség a videó végén frissül; a grafikon ilyenkor üres marad, és ezt ki is írja.
* Az „átlag” a videók közti szüneteket is tartalmazza, ezért kisebb lehet, mint a „sebesség most”.

## Lejátszási listák

Egy csatorna lejátszási listáit kétféleképp töltheted:

* **Közvetlen link**: add meg a `https://www.youtube.com/@Nev/playlists` linket (a csatorna „Lejátszási listák” füle), vagy egy konkrét lista linkjét (`…/playlist?list=…`). A program végigmegy minden listán, és a bennük lévő videókat egyenként letölti.
* **Csatornához kapcsolva**: a böngészős oldalon a **A csatorna lejátszási listáit is bejárja** jelölőnégyzet (parancssorban `--with-playlists`) a csatorna főoldalához a `…/playlists` fület is hozzáadja.

Jó tudni:
* Ugyanaz a videó több listában is szerepelhet, de **csak egyszer töltődik le**: a már letöltöttek kimaradnak (`letoltott_azonositok.txt`).
* A videók a szokásos helyre, a `Videók/` mappába kerülnek, nem listánként külön mappába.
* A **perc- és szószűrők a listák videóira is érvényesek** (alapból legalább 5 perces). Ha egy lista rövidebb videókat tartalmaz, állítsd a percet 0-ra, különben kimaradnak.
* A csak listában szereplő videók (amik nincsenek a csatorna „Videók” fülén) így is megvannak.
* Helyi tesztben (listák listája, ismétlődő videókkal) minden egyedi videó pontosan egyszer töltődött le. **Valódi YouTube-csatornán nem próbáltam**, ezért az első alkalommal érdemes a **Csak listázás** módot (`--dry-run`) használni: kiírja, mit töltene le, anélkül, hogy bármit letöltene.

## Elérhetetlen videók (tagoknak szóló, privát, prémium…)

Ha egy videót nem lehet letölteni, mert csak csatorna-tagoknak szól, prémium előfizetés kell hozzá, privát, törölt vagy a te országodban nem érhető el, a program **nem hibaként** jelzi, hanem feljegyzi, és **a következő futásoknál kihagyja**, ahogy a már letöltötteket:

```
⊘ Nem tölthető le (csak csatorna-tagoknak): g7p8BJWAK14 https://www.youtube.com/watch?v=g7p8BJWAK14 – a következő futásoknál kihagyom.
```

* A lista a célmappában lévő `elerhetetlen_azonositok.txt` fájl (videó-azonosító, ok, dátum). Szerkesztheted vagy törölheted.
* A kihagyás a listázás szintjén történik, a videó adatait sem kérdezi le újra, így kevesebb kérés megy a YouTube felé.
* Ha később tag leszel, vagy más lett a bejelentkezésed, használd az **Elérhetetlen videók újrapróbálása** jelölőnégyzetet (`--retry-unavailable`): ilyenkor újra megpróbálja őket, és amelyik most már megy, kikerül a listából.
* Átmeneti hibák (bot-ellenőrzés, hálózati hiba, „próbáld újra később”) **nem** kerülnek a listára, azokat a következő futás újra megpróbálja.

## Rate limit (a YouTube korlátoz)

Ha sok videót kérsz le, a YouTube átmenetileg korlátozhatja a kéréseket. Ezt a program a napló szövegéből ismeri fel (angolul: *„This content isn't available, try again later”* / *„rate-limited by YouTube”*, magyar nyelvű válasznál: *„Ez a tartalom nem áll rendelkezésre, próbáld meg újra később”*), és **nem hibaként** számolja, a videót sem jegyzi fel véglegesen elérhetetlennek. Ilyenkor:

* ha **3 videónál egymás után** jön a jelzés, **leáll a letöltéssel, vár, majd újrakezdi** az adott forrást (a letöltöttek kimaradnak, így ott folytatja, ahol abbahagyta);
* a várakozás **30, 60, 60, 60 perc** (mindig a megelőző dupla, legfeljebb 60 perc), legfeljebb 4-szer egymás után. **Ha egy várakozás után legalább 10 videó lejött, a létra újraindul az elejéről**, így egy hosszú letöltés nem adja fel; csak az eredménytelen várakozások számítanak; a hátralévő időt a napló és a „Hátra” mező mutatja, a **Leállítás** gombbal bármikor megszakítható;
* ha a 4. várakozás után is korlátoz, **leáll** és szól, hogy várj még egy-két órát, majd indítsd újra;
* egy-két elszórt jelzésnél nem vár hosszan: a forrás végén 60 mp múlva még kétszer újrapróbálja az elbukott videókat. Ami még így sem sikerült, az összesítésben „átmenetileg elbukott” (nem hiba), a következő futás újra megpróbálja.

**Videó megnézése a várakozás alatt.** Tapasztalat szerint az is segíthet, ha ilyenkor megnyitsz egy videót a böngészőben, és megnézel pár reklámot. Ehhez kapcsold be a **Rate limit esetén nyissa meg az elbukott videót a böngészőben** jelölőnégyzetet (parancssorban `--open-browser`): a program megnyitja az elbukott videót az alapértelmezett böngésződben, hangjelzést ad, a lap címe pedig jelzi a várakozást. Miután megnézted, **zárd be a videó lapját a böngészőben** (nyitva a böngésző megújítja a sütiket, és a letöltő érvénytelent kapna), majd kattints a **Folytatás most** gombra (parancssorban nyomj Entert): a program azonnal újrakezdi a forrást, friss sütikkel. Ha nem nyomod meg, **kivárja a fenti időt** (30, 60 perc…), és magától folytatja. A nézést a program nem automatizálja: a megnyitás és a nézés a te dolgod.

A várakozás alapértéke (30 perc) a böngészős oldal **Sebesség** blokkjában (**Várakozás rate limit után**) vagy a `--rate-limit-wait PERC` kapcsolóval állítható; 0 esetén nem vár, hanem azonnal leáll. A 30–60 perces létra (a naplóid szerint a 15 perc gyakran kevés volt, a 30 többnyire elég) a yt-dlp saját tájékoztatásán alapul („akár egy órára korlátozhat”); hogy a YouTube valójában mennyi után enged vissza, az változó. Ha gyakran korlátoz, **kisebb adagokban dolgozz** (**Legfeljebb** mező), és bejelentkezett böngészővel inkább fiókot kímélj (lásd lent).

## Naplófájlok és az elbukott linkek

* Minden futás naplója **dátumozott fájlba is mentődik** a célmappában: `naplok/naplo_ÉÉÉÉ-HH-NN_óó-pp-mm.txt` (a sorok elején időponttal). A fájl útvonalát a futás első sora kiírja. Kikapcsolás: `--no-log-file`.
* Az **átmenetileg elbukott** videók (rate limit, formátumhiba) teljes linkje a célmappa `elbukott_linkek.txt` fájlába kerül, soronként egy. Ezeket kézzel, például a böngészőből (Video DownloadHelper) is letöltheted. A fájl a futások között megmarad; az a videó, amelyik később letöltődik, magától kikerül belőle, és ha üres lesz, a fájl is törlődik.

## Hibaelhárítás

* **Alacsony felbontás / „Requested format is not available”**: nincs Deno/Node telepítve, vagy elavult a yt-dlp (indítsd újra a `start_web.bat`-ot).
  Ha a naplóban `n challenge solving failed` vagy `Only images are available for download` áll, akkor a yt-dlp nem tudja megoldani a YouTube JS-védelmét: nincs telepítve a `yt-dlp-ejs` csomag (vagy a Deno/Node). A `python -m yt_dlp …` parancs a **rendszer** Pythonját használja, nem a letöltő saját `.venv` környezetét; ellenőrizni a letöltő mappájából így tudsz: `.venv\Scripts\python.exe -m yt_dlp -F --cookies-from-browser firefox LINK`. Javítás: `.venv\Scripts\python.exe -m pip install -U "yt-dlp[default]"` (a `start_web.bat` ezt indításkor is megteszi). A program a futás elején figyelmeztet, ha az ejs hiányzik.
* **„Sign in to confirm you're not a bot”**: a YouTube ilyenkor bejelentkezést kér (gyakran akkor, ha sok kérés jön egy IP-ről). A program a hiba után magától kiírja a teendőt. A megoldás a böngésződ bejelentkezésének használata:
  1. Jelentkezz be a YouTube-ra abban a böngészőben, majd **zárd be teljesen** (a háttérfolyamatait is).
  2. A böngészős oldalon nyisd ki a **Bejelentkezés** blokkot, és válaszd ki a böngészőt (parancssorban: `--cookies-from-browser firefox`). A Firefox sütijeit a program megbízhatóan ki tudja olvasni akkor is, ha a böngésző nyitva van.
  3. Ha az Edge/Chrome sütijeit nem sikerül kiolvasni (újabb Chromium-alapú böngészőknél előfordul; a napló ilyenkor külön tanácsot ad), exportáld a sütiket `cookies.txt`-be egy böngészőbővítménnyel (Netscape formátum), és add meg az útvonalát a blokkban (parancssorban: `--cookies`).
  
  **„The provided YouTube account cookies are no longer valid”**: a böngésző a háttérben megújította (forgatta) a sütiket, ezért a letöltő által beolvasott példány érvénytelenné vált (hosszú futásnál jellemző, és utána jönnek a bot-ellenőrzések). Ezért:
  * zárd be a YouTube-lapokat a böngészőben, hogy ne forgassa tovább a sütiket (ha cookies.txt-t használsz, azt privát ablakból exportáld, és utána zárd be az ablakot);
  * ha **3 hitelesítési hiba jön egymás után**, a program bejelentkezett böngészőnél **magától újraindul friss sütikkel** (legfeljebb kétszer, 10 mp szünettel), és ott folytatja, ahol abbahagyta (a letöltött és az elérhetetlen videók kimaradnak);
  * ha ez sem segít (vagy cookies.txt-t használsz, vagy nincs bejelentkezés), **megáll és útmutatást ír**, ahelyett, hogy tovább kopogtatna a YouTube-nál (ez csak ront a helyzeten). Később újraindítva ott folytatja, ahol abbahagyta.

  Bejelentkezve a program lassabb tempóra vált (5–10 mp szünet videók között), hogy ne terhelje a fiókodat. Sok letöltésnél a YouTube a fiókot is korlátozhatja, ezért kisebb adagokban dolgozz (**Legfeljebb** mező), és ha tehetsz, ne a fő fiókodat használd. Ha bejelentkezve is bot-ellenőrzést kapsz, jelentkezz be újra a böngészőben, majd várj egy kicsit.
* **Sok videónál időnként hiba**: a program kíméletes tempóval (1–3 mp szünet) dolgozik, egy hibás videó nem állítja le a többit; a végén összesítést ír.
* **Foglalt port**: `python web_app.py --port 9000`.
* **`Unable to download video: [Errno 2] No such file or directory: '….mp4.part-Frag66'`** (vagy `[WinError 32]`, `[Errno 13]`): helyi fájlhiba. A letöltő az ideiglenes (`.part`, `.part-FragN`) fájlokat írta, de mire olvasta volna, a Windows, a víruskereső vagy a OneDrive zárolta vagy törölte őket (a párhuzamos darabletöltésnél gyakoribb). A program ilyenkor magától:
  1. a hátralévő darabokat mostantól egyesével tölti (nem párhuzamosan);
  2. a forrás végén törli a hibás videó félbemaradt ideiglenes fájljait, és újra megpróbálja (ha sikerül, nem számít hibának).

  Ha gyakran előfordul: válassz célmappát a OneDrive-on és a víruskereső élő védelmén kívül (pl. `C:\Letoltesek`), vagy állítsd a **Párhuzamos darabok** értékét 1-re.

## Dátum nélküli Facebook-videók javítása

Ha a Facebook-reelek „0000-00-00 - Facebook [AZONOSÍTÓ].mp4” néven kerültek le (a media-downloader ág
2026-12-13 előtti állapotából hiányoztak a Facebook-javítások), az `fb_datum_javitas.bat` (vagy
`python fb_datum_javito.py MAPPA --browser firefox [--vegrehajt]`) újra lekérdezi őket letöltés nélkül,
kitölti a dátumot és a címet, átnevezi a fájlokat, és frissíti a metaadatok.csv-t
(a hiányzó videókhoz új sort ír).
