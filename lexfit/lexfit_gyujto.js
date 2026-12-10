// LEXFIT gyűjtő – a https://www.lexfit.hu/app/library oldalon futtatandó (bejelentkezve).
// Összegyűjti a videótár összes videójának adatait (cím, kategória, szint, fejezetek)
// és a lejátszási linkeket (az oldal saját kérésein keresztül), majd letölt egy
// lexfit_export.json fájlt. A linkek kb. 6 óráig érvényesek: utána futtasd a letöltőt.
(async () => {
  const log = (...a) => console.log('%c[lexfit]', 'color:#0a0;font-weight:bold', ...a);
  if (!location.pathname.startsWith('/app/library')) { alert('Nyisd meg előbb: https://www.lexfit.hu/app/library'); return; }
  const sleep = ms => new Promise(r => setTimeout(r, ms));

  // 1) Katalógus a React állapotból (minden olyan tömb, amiben code + muxPlaybackId van)
  const findCatalog = () => {
    const byCode = new Map(), seen = new WeakSet();
    const scan = (val, d) => {
      if (!val || typeof val !== 'object' || d > 6 || seen.has(val) || val.$$typeof) return;
      seen.add(val);
      if (Array.isArray(val)) {
        if (val.length && val[0] && typeof val[0] === 'object' && 'code' in val[0] && 'muxPlaybackId' in val[0]) {
          val.forEach(v => v && v.code && byCode.set(v.code, v)); return;
        }
        val.slice(0, 50).forEach(x => scan(x, d + 1)); return;
      }
      for (const k of Object.keys(val).slice(0, 60)) { try { scan(val[k], d + 1); } catch {} }
    };
    document.querySelectorAll('.lib-grid, .lib-page, main').forEach(el => {
      const fk = Object.keys(el).find(k => k.startsWith('__reactFiber'));
      let f = el[fk];
      for (let i = 0; f && i < 60; i++, f = f.return) {
        let s = f.memoizedState, j = 0;
        while (s && j < 60) { try { scan(s.memoizedState, 0); } catch {} s = s.next; j++; }
        try { scan(f.memoizedProps, 0); } catch {}
      }
    });
    return [...byCode.values()];
  };
  let catalog = [];
  for (let i = 0; i < 20 && !catalog.length; i++) { catalog = findCatalog(); if (!catalog.length) await sleep(500); }
  if (!catalog.length) { alert('Nem találom a videólistát. Várd meg, amíg a Videótár betölt, és próbáld újra.'); return; }
  catalog = catalog.filter(v => v.published !== false && v.muxStatus !== 'errored');
  log(`${catalog.length} videó a katalógusban`);

  // 2) Lejátszási tokenek: az oldal saját /api/mux/token kérését figyeljük
  const cap = window.__lxCap = window.__lxCap || {};
  if (!window.__lxHooked) {
    window.__lxHooked = true;
    const of = window.fetch;
    window.fetch = async function (input) {
      const res = await of.apply(this, arguments);
      try {
        const url = typeof input === 'string' ? input : (input.url || String(input));
        const m = url.match(/\/api\/mux\/token\?code=([^&]+)/);
        if (m) res.clone().json().then(j => { cap[decodeURIComponent(m[1])] = { status: res.status, j }; }).catch(() => {});
      } catch {}
      return res;
    };
  }
  const router = window.next && window.next.router;
  if (!router) { alert('Nem érem el az oldal navigációját.'); return; }
  const back = location.pathname + location.search;
  const pauseAll = () => document.querySelectorAll('mux-player, video').forEach(m => { try { m.muted = true; m.pause(); } catch {} });

  const out = [];
  for (const [i, v] of catalog.entries()) {
    if (!cap[v.code]) {
      router.push('/player/' + encodeURIComponent(v.code));
      const t0 = Date.now();
      while (!cap[v.code] && Date.now() - t0 < 20000) { await sleep(300); pauseAll(); }
      pauseAll();
      if (!cap[v.code]) { router.push(back); await sleep(1500); } // egyszer újrapróbáljuk
      const t1 = Date.now();
      while (!cap[v.code] && Date.now() - t1 < 4000) { router.push('/player/' + encodeURIComponent(v.code)); await sleep(2500); pauseAll(); }
    }
    const c = cap[v.code];
    const tk = c && c.j && c.j.tokens;
    const pid = (c && c.j && c.j.playbackId) || v.muxPlaybackId;
    const rec = {
      code: v.code, title: v.title, theme: v.theme, series: v.series, kind: v.kind, format: v.format,
      level: v.level, mins: v.mins, duration: v.muxDuration, types: v.types || [], phase: v.phase,
      blocks: v.blocks || [],
      createdAt: v.createdAt && v.createdAt.seconds ? new Date(v.createdAt.seconds * 1000).toISOString() : null,
      updatedAt: v.updatedAt && v.updatedAt.seconds ? new Date(v.updatedAt.seconds * 1000).toISOString() : null,
      hls: tk && tk.playback ? `https://stream.mux.com/${pid}.m3u8?token=${tk.playback}` : null,
      thumb: tk && tk.thumbnail ? `https://image.mux.com/${pid}/thumbnail.jpg?token=${tk.thumbnail}&time=${Math.min(30, Math.floor((v.muxDuration || 60) / 3))}&width=640` : null,
      error: tk ? null : ('nincs lejátszási jog / hiba' + (c ? ' (' + c.status + ')' : ''))
    };
    out.push(rec);
    log(`${i + 1}/${catalog.length} ${v.code} ${rec.hls ? 'OK' : 'HIBA'} – ${v.title}`);
  }
  pauseAll();
  router.push(back);

  const data = { source: 'lexfit.hu', exportedAt: new Date().toISOString(), linksValidHours: 6, videos: out };
  const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob); a.download = 'lexfit_export.json';
  document.body.appendChild(a); a.click(); a.remove();
  const ok = out.filter(x => x.hls).length;
  log(`Kész: ${ok}/${out.length} videó link. Mentve: lexfit_export.json (Letöltések mappa).`);
  window.__lxExportSummary = { total: out.length, ok, failed: out.filter(x => !x.hls).map(x => x.code) };
})();
