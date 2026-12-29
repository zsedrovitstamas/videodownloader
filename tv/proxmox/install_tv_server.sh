#!/usr/bin/env bash
# A TV-SZERVER KONTÉNERBEN/VM-BEN futtasd (Debian/Ubuntu, root). Telepíti a Pythont és a repót,
# a NAS-mappát figyelve felismeri a tárakat, és szolgáltatásként (automatikus indulással) elindítja a szervert.
#   bash install_tv_server.sh [NAS-mappa]      # alapból /mnt/nas/torna
# Újrafuttatva frissíti a kódot (git pull) és újraindítja a szolgáltatást.
set -euo pipefail
REPO=https://github.com/zsedrovitstamas/videodownloader.git
BRANCH=${BRANCH:-claude/tv-platform}
DIR=/opt/edzes-tv
MEDIA=${1:-/mnt/nas/torna}
PORT=${PORT:-8800}
[ "$(id -u)" = 0 ] || { echo "Rootként futtasd."; exit 1; }

apt-get update -qq && apt-get install -y -qq python3 git ca-certificates ffmpeg >/dev/null
# ha az ág már be lett olvasztva és törölve, a repó alapértelmezett ága
if ! git ls-remote --exit-code --heads "$REPO" "$BRANCH" >/dev/null 2>&1; then
  BRANCH=$(git ls-remote --symref "$REPO" HEAD | awk '/^ref:/ {sub("refs/heads/", "", $2); print $2}')
fi
if [ -d "$DIR/.git" ]; then
  git -C "$DIR" fetch -q origin "$BRANCH" && git -C "$DIR" checkout -q "$BRANCH" && git -C "$DIR" reset -q --hard "origin/$BRANCH"
else
  git clone -q --depth 1 -b "$BRANCH" "$REPO" "$DIR"
fi
id edzestv >/dev/null 2>&1 || useradd -r -s /usr/sbin/nologin -d "$DIR" edzestv
mkdir -p /var/lib/edzes-tv && chown edzestv: /var/lib/edzes-tv
CFG=/var/lib/edzes-tv/tv_config.json

[ -d "$MEDIA" ] || { echo "Nem látom a NAS-mappát: $MEDIA  (a hoston előbb futtasd a nas_mount_host.sh-t)"; exit 1; }
# a szerver a MEDIA mappát figyeli: a tárakat (Lexfit, Paola, Kineto, egyéb mappák) magától felismeri,
# új mappák és videók újraindítás nélkül megjelennek
[ -f "$CFG" ] || printf '{"port": %s, "progress_file": "tv_progress.json", "sources": []}\n' "$PORT" > "$CFG"
LANG=C.UTF-8 python3 "$DIR/tv/tv_server.py" --config "$CFG" --scan "$MEDIA"
chown edzestv: "$CFG"

cat > /etc/systemd/system/edzes-tv.service <<UNIT
[Unit]
Description=Otthoni edzés – TV-szerver
After=network-online.target remote-fs.target
Wants=network-online.target

[Service]
User=edzestv
WorkingDirectory=$DIR/tv
ExecStart=/usr/bin/python3 $DIR/tv/tv_server.py --config $CFG
Restart=always
RestartSec=5
Environment=PYTHONUNBUFFERED=1
Environment=LANG=C.UTF-8
Environment=PYTHONUTF8=1

[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload
systemctl enable -q edzes-tv
systemctl restart edzes-tv
sleep 3
systemctl --no-pager --lines=12 status edzes-tv || true
IP=$(hostname -I | awk '{print $1}')
echo
echo "Kész. A szerver címe: http://$IP:$PORT"
echo "A TV-s app átállítása a Windows gépen:  tv_app_telepit.bat --url http://$IP:$PORT"
echo "Napló: journalctl -u edzes-tv -f   ·   Kódfrissítés: bash $0 $MEDIA"
