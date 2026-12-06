#!/usr/bin/env bash
# Letöltő indítása Linux/macOS alatt (első indításkor telepít, később frissít).
#   ./start.sh            -> grafikus (tkinter) felület
#   ./start.sh web        -> böngészős felület
#   ./start.sh media      -> média-letöltő (Facebook-posztok képei és videói, mp3)
#   ./start.sh <link...>  -> parancssori mód (pl. ./start.sh @ChrissiGlow --kind both)
set -e
cd "$(dirname "$0")"
[ -x .venv/bin/python ] || python3 -m venv .venv
.venv/bin/python -m pip install -q -U -r requirements.txt || echo "Figyelem: a frissítés nem sikerült, a meglévő verzióval folytatom."
if [ "$1" = "media" ]; then
    shift
    exec .venv/bin/python media_web.py "$@"
elif [ "$1" = "web" ]; then
    shift
    exec .venv/bin/python web_app.py "$@"
elif [ "$#" -gt 0 ]; then
    exec .venv/bin/python shorts_downloader.py "$@"
fi
exec .venv/bin/python shorts_gui.py
