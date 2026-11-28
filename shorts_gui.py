#!/usr/bin/env python3
"""Grafikus felület a YouTube Shorts letöltőhöz (tkinter, nincs külön függőség)."""
from __future__ import annotations

import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from shorts_downloader import ShortsDownloader, default_output_dir

EXAMPLE_URL = "https://www.youtube.com/@ChrissiGlow/shorts"


class App(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("YouTube Shorts letöltő")
        self.geometry("760x560")
        self.minsize(620, 420)
        self.events: queue.Queue = queue.Queue()
        self.downloader: ShortsDownloader | None = None
        self.worker: threading.Thread | None = None

        self.url = tk.StringVar(value=EXAMPLE_URL)
        self.folder = tk.StringVar(value=str(default_output_dir()))
        self.limit = tk.StringVar(value="")
        self.compat = tk.BooleanVar(value=True)
        self.edge_cookies = tk.BooleanVar(value=False)
        self._build()
        self.after(100, self._pump)

    def _build(self) -> None:
        pad = {"padx": 10, "pady": 4}
        frm = ttk.Frame(self)
        frm.pack(fill="x", **pad)
        frm.columnconfigure(1, weight=1)

        ttk.Label(frm, text="Csatorna Shorts-linkje:").grid(row=0, column=0, sticky="w", pady=3)
        ttk.Entry(frm, textvariable=self.url).grid(row=0, column=1, columnspan=2, sticky="ew", pady=3)

        ttk.Label(frm, text="Mentés ide:").grid(row=1, column=0, sticky="w", pady=3)
        ttk.Entry(frm, textvariable=self.folder).grid(row=1, column=1, sticky="ew", pady=3)
        ttk.Button(frm, text="Tallózás…", command=self._browse).grid(row=1, column=2, padx=(6, 0))

        opts = ttk.Frame(frm)
        opts.grid(row=2, column=0, columnspan=3, sticky="w", pady=3)
        ttk.Label(opts, text="Legfeljebb (üres = mind):").pack(side="left")
        ttk.Entry(opts, textvariable=self.limit, width=6).pack(side="left", padx=(4, 16))
        ttk.Checkbutton(opts, text="Kompatibilis kodek (H.264)", variable=self.compat).pack(side="left", padx=(0, 16))
        ttk.Checkbutton(opts, text="Edge bejelentkezés használata", variable=self.edge_cookies).pack(side="left")

        btns = ttk.Frame(self)
        btns.pack(fill="x", **pad)
        self.start_btn = ttk.Button(btns, text="Letöltés indítása", command=self._start)
        self.start_btn.pack(side="left")
        self.stop_btn = ttk.Button(btns, text="Megszakítás", command=self._stop, state="disabled")
        self.stop_btn.pack(side="left", padx=6)
        ttk.Button(btns, text="Mappa megnyitása", command=self._open_folder).pack(side="right")

        self.bar = ttk.Progressbar(self, maximum=100)
        self.bar.pack(fill="x", **pad)
        self.status = ttk.Label(self, text="Készen áll.")
        self.status.pack(fill="x", padx=10)

        logfrm = ttk.Frame(self)
        logfrm.pack(fill="both", expand=True, **pad)
        self.log = tk.Text(logfrm, wrap="word", state="disabled", height=12)
        sb = ttk.Scrollbar(logfrm, command=self.log.yview)
        self.log.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.log.pack(side="left", fill="both", expand=True)

    # -- gombok -------------------------------------------------------------
    def _browse(self) -> None:
        d = filedialog.askdirectory(initialdir=self.folder.get() or str(Path.home()))
        if d:
            self.folder.set(d)

    def _open_folder(self) -> None:
        path = Path(self.folder.get()).expanduser()
        path.mkdir(parents=True, exist_ok=True)
        if sys.platform.startswith("win"):
            os.startfile(path)  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path)])

    def _start(self) -> None:
        url = self.url.get().strip()
        if not url:
            messagebox.showwarning("Hiányzó link", "Add meg a csatorna Shorts-linkjét.")
            return
        limit_txt = self.limit.get().strip()
        if limit_txt and not (limit_txt.isdigit() and int(limit_txt) > 0):
            messagebox.showwarning("Hibás szám", "A darabszám pozitív egész szám legyen, vagy hagyd üresen.")
            return
        self.downloader = ShortsDownloader(
            self.folder.get(),
            log=lambda m: self.events.put(("log", m)),
            progress=lambda pct, text: self.events.put(("progress", (pct, text))),
            limit=int(limit_txt) if limit_txt else None,
            compat_codec=self.compat.get(),
            cookies_browser="edge" if self.edge_cookies.get() else None,
        )
        self.start_btn.configure(state="disabled")
        self.stop_btn.configure(state="normal")
        self.bar["value"] = 0
        self.worker = threading.Thread(target=self._work, args=(url,), daemon=True)
        self.worker.start()

    def _work(self, url: str) -> None:
        assert self.downloader is not None
        try:
            self.downloader.run(url)
        except Exception as exc:  # a GUI ne omoljon össze
            self.events.put(("log", f"✖ {exc}"))
        self.events.put(("done", None))

    def _stop(self) -> None:
        if self.downloader:
            self.downloader.cancel()
            self.status.configure(text="Megszakítás…")

    # -- szálak közti üzenetek ----------------------------------------------
    def _pump(self) -> None:
        try:
            while True:
                kind, data = self.events.get_nowait()
                if kind == "log":
                    self.log.configure(state="normal")
                    self.log.insert("end", data + "\n")
                    self.log.see("end")
                    self.log.configure(state="disabled")
                elif kind == "progress":
                    pct, text = data
                    self.bar["value"] = pct
                    self.status.configure(text=text)
                elif kind == "done":
                    self.start_btn.configure(state="normal")
                    self.stop_btn.configure(state="disabled")
                    self.status.configure(text="Kész.")
        except queue.Empty:
            pass
        self.after(100, self._pump)


if __name__ == "__main__":
    App().mainloop()
