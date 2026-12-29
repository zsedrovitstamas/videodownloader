# Otthoni edzés – közös TV-s felület

A letöltött edzésvideó-tárakat (Lexfit, Paola Pilates, később YouTube/Reels) egy főoldalon kínálja az LG TV böngészőjében, távirányítós vezérléssel. Külön app nem kell: a gépen (később a NAS-on) futó kis szerver kiadja az oldalt és a videókat a helyi hálózaton.

## Indítás

1. Dupla kattintás a `tv_start.bat`-ra. Első indításkor létrejön a `tv_config.json` (alapból `F:\Lexfit`, `D:\Paola` és `D:\Kineto`). Ha már megvan, az új forrást kézzel kell beleírni (lásd lent).
2. A Windows tűzfal rákérdezhet: engedélyezd a **magánhálózaton**.
3. Az ablak kiírja a címet, pl. `http://192.168.1.20:8800`. Ezt nyisd meg a TV **Webböngésző** alkalmazásában, és tedd könyvjelzőbe (vagy a TV kezdőképernyőjére).

Csak a Python beépített moduljait használja, telepíteni nem kell semmit.

## Távirányító

| Gomb | Böngészés | Lejátszás közben |
|---|---|---|
| Nyilak | választás | ◀ ▶ 10 mp vissza/előre, ▲ ▼ előző/következő gyakorlat (Lexfit), fejezet nélkül 1 perc |
| OK | megnyitás / indítás | szünet / folytatás |
| Vissza | vissza | kilépés (a hely mentődik) |
| 🔴 Piros | | ismétlés: Lexfitnél az aktuális gyakorlat ismétlődik; máshol 1. nyomás = kezdőpont, 2. = végpont, 3. = ki |
| 🟢 Zöld | | lassítás: 0,75× → 0,5× → 1× |
| 🟡 Sárga | | vissza normál tempóra |
| 🔵 Kék | | következő videó (programban, sorban) |
| ⏪ ⏩ | | 30 mp vissza/előre |

A gépen billentyűzettel is kipróbálható: nyilak, Enter, Esc, és R/G/Y/B a színes gombok helyett.

A TV megjegyzi, hol tartasz (a szerveren, `tv_progress.json`): a félbehagyott videók a főoldal **Folytatás** sorában vannak, a kész videókon pipa, a programoknál „Folytatás: N. videó” gomb.

## Ki edz most? és emlékeztető az órához

Az edzés első videója előtt a TV megkérdezi, ki edz (többen is bejelölhetők, a legutóbbi választás van előre bejelölve), és emlékeztet, hogy indítsd el az órán az edzést. OK-ra indul a videó. Ha 20 másodpercig senki nem nyúl a távirányítóhoz, név nélkül indul. 5 perc szünet után újra kérdez: ha mások folytatják, az új edzés a naplóban.

A neveket a `/naplo` oldalon, a „Kik edzenek?” résznél lehet felvenni (`tv_people.json`, csak a szerveren). Amíg nincs név, csak az emlékeztető jelenik meg 8 másodpercre. Ugyanitt utólag is javítható, ki edzett.

## Edzésnapló

A szerver a lejátszásból magától naplózza az edzéseket (`tv_workouts.json`, a `tv_progress.json` mellett). Legalább 5 perc tényleges lejátszás számít edzésnek; a 15 percnél rövidebb szünettel egymás után nézett videók egy edzésbe kerülnek, a szünet nem számít aktív időnek. A lezárult edzések: `http://<szerver>:8800/api/workouts` (`?since=<unix idő>` = csak az újabbak).

**Napló oldal:** `http://<szerver>:8800/naplo` (gépről vagy telefonról, a helyi hálózaton). Ha a Withings össze van kötve, az órával mért edzések mellett ott a pulzus, a kalória és az, hogy közben melyik videó ment. A párosítás időbeli átfedés alapján történik. Az összekötés lépései az oldalon vannak; a szerver csak olvas a Withingsből, félóránként. A kulcsok a `tv_withings.json`-ban vannak, ezt ne oszd meg.

## Források (`tv_config.json`)

```json
{
  "port": 8800,
  "sources": [
    {"id": "lexfit", "type": "lexfit", "title": "Lexfit",        "path": "F:\\Lexfit"},
    {"id": "paola",  "type": "paola",  "title": "Paola Pilates", "path": "D:\\Paola"},
    {"id": "kineto", "type": "kineto", "title": "Kineto-flex",   "path": "D:\\Kineto"},
    {"id": "yt",     "type": "folder", "title": "YouTube",       "path": "E:\\Letoltesek\\YouTube"}
  ]
}
```

* `lexfit`, `paola`: a letöltők által készített tükör (`library.json`). Programok, kihívások, gyűjtemények és kategóriák az eredeti sorrendben; csak a ténylegesen letöltött videók jelennek meg.
* `kineto`: a `kineto_letolto.py` tükre (a célmappa, benne a kurzus mappájával és `kurzus.json`-nal; több kurzus is lehet egymás mellett). Soronként egy kurzusrész (Hip Mobility, Pancake, Front Split, Middle Split): az edzések csoportként (a gyakorlatok külön videóban, sorrendben, a leírás a bevezető szöveg), mellettük a follow-along változat. Külön sor: **Follow-along edzések**, és a bevezető, alapozó videók.
* `folder`: bármilyen videómappa (YouTube, Reels). Almappánként egy sor; ha a videó mellett van yt-dlp `.info.json`, abból jön a cím, a leírás és a fejezetek, az azonos nevű kép pedig a borító.

**NAS-ra költözéskor** csak a `path` értékeket kell átírni (pl. `\\NAS\video\Lexfit`, a JSON-ban dupla perjellel: `"\\\\NAS\\video\\Lexfit"`), mert minden videó relatív úttal szerepel. Ha a szerver maga is a NAS-ra/Proxmoxra kerül, ott ugyanígy `python3 tv_server.py` indítja, és a TV-n a könyvjelzőt kell az új címre állítani.

`id` ne változzon, mert a mentett haladás ehhez kötődik. Új forrástípushoz a `tv_adapters.py` `ADAPTERS` táblájába kell egy függvény.

## Megjegyzések

* A felület 1920 és 3840 (4K) széles nézetre is arányosan méreteződik.
* A szerver csak a helyi hálózaton érdemes, jelszó nincs rajta.
* A katalógus a `library.json` változásakor magától frissül; mappás forrás új videóihoz indítsd újra a szervert.

## Telepíthető app az LG TV-re

Az „Otthoni edzés” app a TV alkalmazásai között jelenik meg, ikonnal. Csak egy indító: a gépen futó `tv_server.py` felületét nyitja meg (`?app=1`-gyel), ezért **új videóhoz nem kell újratelepíteni**. Elég, ha a letöltő frissíti a tár `library.json`-ját. A szerver ezt észreveszi, az app pedig újranyitáskor (vagy amikor a háttérből visszahozod) betölti az új tartalmat.

Egyszeri előkészítés:

1. Regisztrálj ingyenes fiókot a https://webostv.developer.lge.com oldalon.
2. A TV-n az LG Content Store-ból telepítsd a **Developer Mode** appot, jelentkezz be, kapcsold be a **Dev Mode Status**-t (a TV újraindul), majd a **Key Server**-t.
3. A gépre telepítsd a Node.js-t (https://nodejs.org, LTS), aztán egy új parancssorban: `npm install -g @webos-tools/cli`

Telepítés: dupla kattintás a `tv_app_telepit.bat`-ra. Első alkalommal kéri a TV IP-címét és a Developer Mode appban látható 6 karakteres kódot, aztán becsomagolja, telepíti és elindítja az appot. A beállításokat a `tv_config.json` `tv_app` részébe menti.

* A Developer Mode munkamenete korlátozott ideig él: a Developer Mode appban időnként nyomd meg az **EXTEND** gombot. Ha lejár, a TV törli az appot. Ilyenkor kapcsold vissza a fejlesztői módot, és futtasd újra a `tv_app_telepit.bat`-ot.
* Ha a szerver címe változik (NAS), futtasd újra: `tv_app_telepit.bat --url http://<új cím>:8800`. Érdemes a routerben fix IP-t adni a szervernek.
* Az appban a főoldalon a Vissza gomb kilépést kínál fel. A Home gomb a háttérbe teszi az appot.

## Szerver Proxmoxon, videók a NAS-ról

Így a Windows gépnek nem kell bekapcsolva lennie. A szerver egy kis Debian konténerben (LXC) fut, a videókat a NAS SMB-megosztásáról, csak olvasva éri el.

1. **Konténer:** a Proxmox felületén *Create CT*, Debian 12 sablon, 1 mag, 512 MB RAM, 4 GB lemez, hálózat DHCP-vel (vagy fix IP-vel). Nem privilegizált lehet. Jegyezd fel a CT ID-t (pl. 120).
2. **NAS felcsatolása (a Proxmox hoston, Shell):**
   ```
   curl -fsSLO https://raw.githubusercontent.com/zsedrovitstamas/videodownloader/claude/tv-platform/tv/proxmox/nas_mount_host.sh
   bash nas_mount_host.sh
   ```
   Kéri a NAS IP-címét, a megosztás nevét (`video`), egy NAS-felhasználót (elég az olvasási jog) és a CT ID-t. A jelszót a hoston egy csak root által olvasható fájlba (`/root/.smb-nas-video`) teszi. A megosztás a konténerben `/mnt/nas` alatt látszik, a tárak tehát `/mnt/nas/torna/...` alatt lesznek.
3. **Szerver telepítése (a konténer konzolján):**
   ```
   apt-get update && apt-get install -y curl
   curl -fsSLO https://raw.githubusercontent.com/zsedrovitstamas/videodownloader/claude/tv-platform/tv/proxmox/install_tv_server.sh
   bash install_tv_server.sh /mnt/nas/torna
   ```
   A szerver a `torna` mappát figyeli: a Lexfit, Paola és Kineto tükröt bárhol megtalálja a fában (pl. `Pilates/Paola`), a többi felső szintű mappa (Callanetics, Pilates, Shorts…) saját fület kap, benne almappánként egy sor. Szolgáltatásként indul (újraindítás után is), és kiírja a címét.
4. **Eddigi haladás átvitele (nem kötelező):** másold át a Windows gépről a `tv\tv_progress.json`-t a konténer `/var/lib/edzes-tv/` mappájába (pl. WinSCP-vel, vagy a hoston: `pct push 120 tv_progress.json /var/lib/edzes-tv/tv_progress.json`), majd `systemctl restart edzes-tv`.
5. **TV-s app átállítása** a Windows gépen: `tv_app_telepit.bat --url http://<konténer IP>:8800`. Érdemes a routerben fix IP-t adni a konténernek.

Utána:
* Új videó: a letöltők közvetlenül a NAS-ra (`\\DS218\video\torna\...`) mentsenek. A szerver a `library.json` változását magától észreveszi.
* Új mappa vagy videó a `torna`-ban: magától megjelenik (fél percen belül, az app újranyitásakor), nem kell semmit futtatni.
* Kódfrissítés: `bash install_tv_server.sh /mnt/nas/torna` (git pull + újraindítás).
* Napló: `journalctl -u edzes-tv -f`
* Miniatűrök: a szerver ffmpeg-gel kicsinyített (640 px) képeket készít és tárol a saját lemezén (`/var/lib/edzes-tv/tv_thumbs`), a kép nélküli videókhoz (YouTube/Reels) egy képkockát a 30. másodpercből. Induláskor és új videóknál a háttérben készülnek, a TV 30 napig tárolja őket. A tár bármikor törölhető, újra elkészül.
