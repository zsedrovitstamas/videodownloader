#!/usr/bin/env bash
# A PROXMOX HOSTON futtasd (root): felcsatolja a NAS SMB-megosztását csak olvashatóan, és átadja a konténernek.
#   bash nas_mount_host.sh            # kérdez: NAS IP, megosztás, felhasználó, jelszó, konténer-ID
# Eredmény: host: /mnt/nas-video  ->  konténerben: /mnt/nas
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "Rootként futtasd a Proxmox hoston."; exit 1; }
command -v pct >/dev/null || { echo "Ez nem Proxmox host (nincs pct)."; exit 1; }

read -rp "NAS IP-címe (pl. 192.168.1.10): " NAS_IP
read -rp "Megosztás neve [video]: " SHARE; SHARE=${SHARE:-video}
CRED=/root/.smb-nas-video
if [ -f "$CRED" ]; then
  read -rp "NAS felhasználó (Enter = a korábban megadott): " SMB_USER
else
  read -rp "NAS felhasználó (olvasási joggal a megosztáshoz): " SMB_USER
fi
[ -n "$SMB_USER" ] && { read -rsp "Jelszó: " SMB_PASS; echo; }
read -rp "A TV-szerver konténer azonosítója (CT ID, pl. 120; üresen hagyva csak felcsatol): " CTID

MNT=/mnt/nas-video
apt-get install -y -qq cifs-utils >/dev/null
umask 077
[ -n "$SMB_USER" ] && printf 'username=%s\npassword=%s\n' "$SMB_USER" "$SMB_PASS" > "$CRED"
umask 022
mkdir -p "$MNT"
# régi bejegyzés és felcsatolás eltávolítása (újrafuttatáskor)
grep -v " $MNT cifs " /etc/fstab > /etc/fstab.tmp || true; mv /etc/fstab.tmp /etc/fstab
systemctl daemon-reload
umount -l "$MNT" 2>/dev/null || true

# uid/gid 100000 = a nem privilegizált konténer rootja; a fájlok csak olvashatók
OPTS="credentials=$CRED,ro,iocharset=utf8,uid=100000,gid=100000,file_mode=0444,dir_mode=0555"
VERS=""
for v in 3.1.1 3.0 2.1 2.0 1.0; do   # a Synology beállításától függ, melyik SMB-verziót fogadja
  if mount -t cifs "//$NAS_IP/$SHARE" "$MNT" -o "$OPTS,vers=$v" 2>/tmp/nas_mount.err; then VERS=$v; break; fi
done
if [ -z "$VERS" ]; then
  echo "Nem sikerült felcsatolni. Az utolsó hiba:"; cat /tmp/nas_mount.err
  echo "Ellenőrizd: a NAS-on be van-e kapcsolva az SMB (Vezérlőpult > Fájlszolgáltatások > SMB),"
  echo "a felhasználónak van-e joga a '$SHARE' megosztáshoz, és jó-e a jelszó. Részletek: dmesg | tail"
  exit 1
fi
echo "Felcsatolva (SMB $VERS): //$NAS_IP/$SHARE -> $MNT"
ls "$MNT" | head -20
echo "//$NAS_IP/$SHARE $MNT cifs $OPTS,vers=$VERS,_netdev,nofail 0 0" >> /etc/fstab
systemctl daemon-reload

if [ -n "${CTID}" ]; then
  pct set "$CTID" -mp0 "$MNT,mp=/mnt/nas,ro=1"
  echo "Átadva a $CTID konténernek: /mnt/nas  (a konténer újraindítása után látszik)"
  pct reboot "$CTID" 2>/dev/null || true
fi
