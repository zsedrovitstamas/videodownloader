#!/usr/bin/env bash
# YouTube Shorts letöltő indítása Linux/macOS alatt (első indításkor telepít, később frissít).
set -e
cd "$(dirname "$0")"
[ -x .venv/bin/python ] || python3 -m venv .venv
.venv/bin/python -m pip install -q -U -r requirements.txt || echo "Figyelem: a frissítés nem sikerült, a meglévő verzióval folytatom."
if [ "$#" -gt 0 ]; then
    exec .venv/bin/python shorts_downloader.py "$@"   # parancssori mód: ./start.sh <link>
fi
exec .venv/bin/python shorts_gui.py
