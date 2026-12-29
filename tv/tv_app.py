#!/usr/bin/env python3
"""LG TV-re telepíthető app ("Otthoni edzés") csomagolása és telepítése.

Az app csak egy indító: megnyitja a gépen (később a NAS-on) futó tv_server.py felületét. Ezért új videó
letöltésekor nem kell újratelepíteni, csak a szerver címének változásakor (pl. NAS-ra költözés).

Kell hozzá:
  * a TV-n az LG "Developer Mode" app, bejelentkezve, Dev Mode Status = ON, Key Server = ON
  * a gépen Node.js és a webOS CLI:  npm install -g @webos-tools/cli

    python tv_app.py                      # első alkalommal a TV címét is kéri, aztán csomagol + telepít + indít
    python tv_app.py --tv 192.168.1.50    # TV (újra)párosítása
    python tv_app.py --url http://192.168.1.10:8800   # más szervercím (pl. NAS)
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE / "webos"
BUILD = HERE / "webos_build"
CONFIG = HERE / "tv_config.json"
DEVICE = "lgtv"


def ares(cmd: str, *args, check=True, capture=False):
    exe = shutil.which(cmd)
    if not exe:
        sys.exit(f"Nem találom a(z) {cmd} parancsot. Telepítsd a webOS CLI-t:\n"
                 "    1) Node.js: https://nodejs.org (LTS)\n"
                 "    2) új parancssorban: npm install -g @webos-tools/cli")
    print(">", cmd, *args)
    res = subprocess.run([exe, *args], text=True, capture_output=capture)
    if check and res.returncode:
        sys.exit(f"Hiba: {cmd} ({res.returncode}). " + ((res.stderr or res.stdout or "").strip() if capture else ""))
    return res


def load_cfg() -> dict:
    try:
        return json.loads(CONFIG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_cfg(cfg: dict):
    CONFIG.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")


def default_url(cfg: dict) -> str:
    sys.path.insert(0, str(HERE))
    from tv_server import lan_ips  # noqa: E402
    main, other = lan_ips()
    ip = (main or other or ["127.0.0.1"])[0]
    return f"http://{ip}:{cfg.get('port', 8800)}"


def pair(tv_ip: str):
    listed = ares("ares-setup-device", "--list", capture=True, check=False).stdout or ""
    action = "--modify" if any(line.split()[:1] == [DEVICE] for line in listed.splitlines()) else "--add"
    ares("ares-setup-device", action, DEVICE, "-i", f"host={tv_ip}", "-i", "port=9922", "-i", "username=prisoner")
    print("\nA TV-n a Developer Mode appban kapcsold be a Key Servert, és írd be ide a bal alsó sarokban látható kódot.")
    ares("ares-novacom", "--device", DEVICE, "--getkey")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tv", help="a TV IP-címe (párosítás)")
    ap.add_argument("--url", help="a tv_server.py címe, amit az app megnyit")
    args = ap.parse_args()

    cfg = load_cfg()
    app = cfg.setdefault("tv_app", {})
    tv_ip = args.tv or (None if app.get("tv_ip") else input("A TV IP-címe (a Developer Mode app is mutatja): ").strip())
    if tv_ip:
        pair(tv_ip)
        app["tv_ip"] = tv_ip
    url = (args.url or app.get("url") or default_url(cfg)).rstrip("/")
    app["url"] = url
    save_cfg(cfg)

    # csomag összeállítása a beégetett szervercímmel
    if BUILD.exists():
        shutil.rmtree(BUILD)
    shutil.copytree(SRC, BUILD / "app")
    page = BUILD / "app" / "index.html"
    page.write_text(page.read_text(encoding="utf-8").replace("__SERVER_URL__", url), encoding="utf-8")
    info = json.loads((BUILD / "app" / "appinfo.json").read_text(encoding="utf-8"))
    ares("ares-package", "-o", str(BUILD), str(BUILD / "app"))
    ipk = next(BUILD.glob("*.ipk"))
    ares("ares-install", "--device", DEVICE, str(ipk))
    ares("ares-launch", "--device", DEVICE, info["id"])
    print(f"\nKész: az \"{info['title']}\" app a TV-n van, és ezt a címet nyitja meg: {url}"
          "\nA tv_start.bat-nak futnia kell a gépen. A Developer Mode app munkamenetét havonta hosszabbítsd (EXTEND).")


if __name__ == "__main__":
    main()
