#!/usr/bin/env bash
# A PROXMOX HOSTON futtasd (root): felcsatolja a NAS SMB-megosztását csak olvashatóan, és átadja a konténernek.
#   bash nas_mount_host.sh            # kérdez: NAS IP, megosztás, felhasználó, jelszó, konténer-ID
# Eredmény: host: /mnt/nas-video  ->  konténerben: /mnt/nas
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "Rootként futtasd a Proxmox hoston."; exit 1; }
command -v pct >/dev/null || { echo "Ez nem Proxmox host (nincs pct)."; exit 1; }

read -rp "NAS IP-címe (pl. 192.168.1.10): " NAS_IP
read -rp "Megosztás neve [video]: " SHARE; SHARE=${SHARE:-video}
read -rp "NAS felhasználó (olvasási joggal a megosztáshoz): " SMB_USER
read -rsp "Jelszó: " SMB_PASS; echo
read -rp "A TV-szerver konténer azonosítója (CT ID, pl. 120; üresen hagyva csak felcsatol): " CTID

MNT=/mnt/nas-video
CRED=/root/.smb-nas-video
apt-get install -y -qq cifs-utils >/dev/null
umask 077
printf 'username=%s\npassword=%s\n' "$SMB_USER" "$SMB_PASS" > "$CRED"
mkdir -p "$MNT"
# uid/gid 100000 = a nem privilegizált konténer rootja; a fájlok csak olvashatók
LINE="//$NAS_IP/$SHARE $MNT cifs credentials=$CRED,ro,vers=3.0,iocharset=utf8,uid=100000,gid=100000,file_mode=0444,dir_mode=0555,_netdev,nofail,x-systemd.automount 0 0"
grep -v " $MNT cifs " /etc/fstab > /etc/fstab.tmp || true
echo "$LINE" >> /etc/fstab.tmp && mv /etc/fstab.tmp /etc/fstab
systemctl daemon-reload
mount "$MNT" 2>/dev/null || mount -a
ls "$MNT" >/dev/null && echo "Felcsatolva: //$NAS_IP/$SHARE -> $MNT" && ls "$MNT" | head -20

if [ -n "${CTID}" ]; then
  pct set "$CTID" -mp0 "$MNT,mp=/mnt/nas,ro=1"
  echo "Átadva a $CTID konténernek: /mnt/nas  (a konténer újraindítása után látszik)"
  pct reboot "$CTID" 2>/dev/null || true
fi
