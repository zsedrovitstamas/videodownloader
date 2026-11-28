#!/usr/bin/env python3
"""Hosszabb (pl. edzés) videók letöltése egy csatornáról – csak a legalább X perceseket.

    python long_videos.py @ChrissiGlow                     # legalább 5 perces videók
    python long_videos.py @ChrissiGlow --min-minutes 20 -n 10

Ugyanaz, mint a shorts_downloader.py --kind videos kapcsolóval; minden kapcsolója itt is érvényes.
"""
import sys

from shorts_downloader import main

if __name__ == "__main__":
    sys.exit(main(default_kind="videos"))
