// LEXFIT gyűjtő – a https://www.lexfit.hu/app/library oldalon futtatandó (bejelentkezve).
// Összegyűjti:
//   - a videótár összes videóját (cím, kategória, szint, fejezetek),
//   - a programokat (leírás, jellemzők, a videók sorrendje),
//   - a kihívásokat (napok és a hozzájuk tartozó videók),
// majd az oldal saját lejátszó-kérésein keresztül a lejátszási linkeket, és letölt egy
// lexfit_export.json fájlt. A linkek kb. 6 óráig érvényesek: utána futtasd a letöltőt.
(async () => {
  const log = (...a) => console.log('%c[lexfit]', 'color:#0a0;font-weight:bold', ...a);
  if (!location.pathname.startsWith('/app/library')) { alert('Nyisd meg előbb: https://www.lexfit.hu/app/library'); return; }
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const router = window.next && window.next.router;
  if (!router) { alert('Nem érem el az oldal navigációját.'); return; }
  const ts = t => (t && t.seconds ? new Date(t.seconds * 1000).toISOString() : null);

  // React állapot bejárása: minden tömb/objektum, amire a feltétel illik
  const collect = (rootSel, test, maxNodes = 800) => {
    const found = [], seen = new WeakSet();
    const scan = (val, d) => {
      if (!val || typeof val !== 'object' || d > 7 || seen.has(val) || val.$$typeof) return;
      seen.add(val);
      if (test(val)) { found.push(val); return; }
      if (Array.isArray(val)) { val.slice(0, 60).forEach(x => scan(x, d + 1)); return; }
      for (const k of Object.keys(val).slice(0, 60)) { try { scan(val[k], d + 1); } catch {} }
    };
    [...document.querySelectorAll(rootSel)].slice(0, maxNodes).forEach(el => {
      const fk = Object.keys(el).find(k => k.startsWith('__reactFiber'));
      let f = el[fk];
      for (let i = 0; f && i < 10; i++, f = f.return) {
        let s = f.memoizedState, j = 0;
        while (s && j < 60) { try { scan(s.memoizedState, 0); } catch {} s = s.next; j++; }
        try { scan(f.memoizedProps, 0); } catch {}
      }
    });
    return found;
  };
  const arrOf = pred => v => Array.isArray(v) && v.length && v[0] && typeof v[0] === 'object' && pred(v[0]);
  const waitFor = async (fn, ms = 15000) => { const t0 = Date.now(); let r; while (!(r = fn()) && Date.now() - t0 < ms) await sleep(400); return r; };

  // 1) Videótár + programok (a Videótár oldalon mindkettő betöltődik)
  const libVideos = new Map(), programs = new Map();
  await waitFor(() => {
    collect('main, main *', arrOf(o => 'code' in o && 'muxPlaybackId' in o)).forEach(a => a.forEach(v => v && v.code && libVideos.set(v.code, v)));
    collect('main, main *', arrOf(o => 'slug' in o && 'codes' in o)).forEach(a => a.forEach(p => p && p.slug && programs.set(p.slug, p)));
    return libVideos.size && programs.size;
  });
  // "A hét válogatása" (kiemelt sáv a Videótár tetején)
  const featured = (await waitFor(() => { const f = collect('main, main *', v => !Array.isArray(v) && 'blurb' in v && 'filter' in v && 'title' in v, 8000); return f.length && f; }, 6000) || []).map(f => ({
    eyebrow: f.ey, title: f.title, blurb: f.blurb, theme: f.theme, play: f.play, filter: f.filter
  }));
  if (!libVideos.size) { alert('Nem találom a videólistát. Várd meg, amíg a Videótár betölt, és próbáld újra.'); return; }
  log(`${libVideos.size} videó, ${programs.size} program`);

  // 2) Kihívások listája és napjai
  const challenges = [];
  router.push('/app/challenges');
  const chList = await waitFor(() => {
    const a = collect('main, main *', arrOf(o => 'slug' in o && 'monthLabel' in o));
    return a.sort((x, y) => y.length - x.length)[0];
  });
  for (const c of chList || []) {
    router.push('/app/challenges/' + encodeURIComponent(c.slug));
    const st = await waitFor(() => collect('.ch-page, main', v => !Array.isArray(v) && v.challenge && v.days && v.challenge.slug === c.slug, 50)[0]);
    if (!st) { log('kihívás kihagyva (nem töltött be):', c.slug); continue; }
    challenges.push({
      slug: c.slug, title: c.title, series: c.series, monthLabel: c.monthLabel, sortDate: c.sortDate,
      bodyPart: c.bodyPart, equipment: c.equipment, synopsis: c.synopsis, totalDays: c.totalDays,
      days: st.days.slice().sort((a, b) => (a.order ?? 0) - (b.order ?? 0)).map(d => ({ order: d.order, code: d.videoCode, dayTitle: d.dayTitle, video: d.video }))
    });
    log(`kihívás: ${c.title} (${st.days.length} nap)`);
  }

  // 3) Lejátszási tokenek: az oldal saját /api/mux/token kérését figyeljük
  const cap = window.__lxCap = window.__lxCap || {};
  // korábbi futásból maradt (lejárt) tokenek törlése – ugyanazt az objektumot ürítjük,
  // mert egy korábbi futás figyelője is ebbe ír
  for (const k of Object.keys(cap)) delete cap[k];
  const tokenExp = c => { try { const p = c.j.tokens.playback.split('.')[1].replace(/-/g, '+').replace(/_/g, '/'); return JSON.parse(atob(p)).exp * 1000; } catch { return 0; } };
  const fresh = c => c && c.j && c.j.tokens && tokenExp(c) > Date.now() + 60 * 60 * 1000;
  if (!window.__lxHooked2) {
    window.__lxHooked2 = true;
    const of = window.fetch;
    window.fetch = async function (input) {
      const res = await of.apply(this, arguments);
      try {
        const url = new URL(typeof input === 'string' ? input : (input.url || String(input)), location.href);
        if (url.pathname === '/api/mux/token' && url.searchParams.get('code')) {
          const code = url.searchParams.get('code');
          res.clone().json().then(j => { cap[code] = { status: res.status, j }; }).catch(() => {});
        }
      } catch {}
      return res;
    };
  }
  const pauseAll = () => document.querySelectorAll('mux-player, video').forEach(m => { try { m.muted = true; m.pause(); } catch {} });
  const getToken = async (code, path) => {
    for (let attempt = 0; attempt < 2 && !fresh(cap[code]); attempt++) {
      delete cap[code];
      router.push(path);
      await waitFor(() => { pauseAll(); return cap[code]; }, 15000);
      pauseAll();
      if (!fresh(cap[code])) { router.push('/app/library'); await sleep(1500); }
    }
    if (cap[code] && !fresh(cap[code])) return { status: 'lejárt token', j: null };
    return cap[code];
  };
  const links = (c, fallbackPid, dur) => {
    const tk = c && c.j && c.j.tokens; const pid = (c && c.j && c.j.playbackId) || fallbackPid;
    return {
      hls: tk && tk.playback ? `https://stream.mux.com/${pid}.m3u8?token=${tk.playback}` : null,
      thumb: tk && tk.thumbnail ? `https://image.mux.com/${pid}/thumbnail.jpg?token=${tk.thumbnail}&time=${Math.min(30, Math.floor((dur || 60) / 3))}&width=640` : null,
      error: tk ? null : ('nincs lejátszási jog / hiba' + (c ? ' (' + c.status + ')' : ''))
    };
  };

  const videos = [];
  const lib = [...libVideos.values()].filter(v => v.published !== false && v.muxStatus !== 'errored');
  const chDays = challenges.flatMap(ch => ch.days.map((d, i) => ({ ch, d, i })));
  const total = lib.length + chDays.length;
  let n = 0;
  for (const v of lib) {
    const c = await getToken(v.code, '/player/' + encodeURIComponent(v.code));
    videos.push({
      source: 'library', code: v.code, title: v.title, theme: v.theme, series: v.series, kind: v.kind, format: v.format,
      level: v.level, mins: v.mins, duration: v.muxDuration, types: v.types || [], phase: v.phase, blocks: v.blocks || [],
      programs: [...programs.values()].filter(p => (p.codes || []).includes(v.code)).map(p => p.slug),
      createdAt: ts(v.createdAt), updatedAt: ts(v.updatedAt), ...links(c, v.muxPlaybackId, v.muxDuration)
    });
    window.__lxProgress = `${++n}/${total}`; log(`${n}/${total} ${v.code} ${videos.at(-1).hls ? 'OK' : 'HIBA'} – ${v.title}`);
  }
  for (const { ch, d, i } of chDays) {
    const v = d.video || {};
    const code = d.code || v.code;
    const c = await getToken(code, `/challenge/${encodeURIComponent(ch.slug)}/${encodeURIComponent(code)}`);
    videos.push({
      source: 'challenge', code, title: v.title || d.dayTitle || `${i + 1}. nap`, challenge: ch.slug, challengeTitle: ch.title,
      day: i + 1, theme: v.bodyPart || ch.bodyPart, level: v.level, mins: v.mins, duration: v.muxDuration,
      orientation: v.orientation, blocks: v.blocks || [], types: [],
      createdAt: ts(v.createdAt), updatedAt: ts(v.updatedAt), ...links(c, v.muxPlaybackId, v.muxDuration)
    });
    window.__lxProgress = `${++n}/${total}`; log(`${n}/${total} ${code} ${videos.at(-1).hls ? 'OK' : 'HIBA'} – ${ch.title}: ${videos.at(-1).title}`);
  }
  pauseAll();
  router.push('/app/library');

  const progOut = [...programs.values()].sort((a, b) => (a.order ?? 0) - (b.order ?? 0)).map(p => ({
    slug: p.slug, title: p.title, eyebrow: p.eyebrow, category: p.category, level: p.level, goal: p.goal,
    equipment: p.equipment, defaultMins: p.defaultMins, synopsis: p.synopsis, facts: p.facts || [], phases: p.phases || [],
    codes: p.codes || [], order: p.order
  }));
  const chOut = challenges.map(c => ({ ...c, days: c.days.map(d => ({ order: d.order, code: d.code, dayTitle: d.dayTitle, title: d.video && d.video.title })) }));
  const data = { source: 'lexfit.hu', exportedAt: new Date().toISOString(), linksValidHours: 6, videos, programs: progOut, challenges: chOut, featured };
  const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob); a.download = 'lexfit_export.json';
  document.body.appendChild(a); a.click(); a.remove();
  const ok = videos.filter(x => x.hls).length;
  if (ok < videos.length) log('Néhány videóhoz nem jött friss link: töltsd újra az oldalt (F5), és futtasd újra a gyűjtőt.');
  log(`Kész: ${ok}/${videos.length} videó link, ${progOut.length} program, ${chOut.length} kihívás. Mentve: lexfit_export.json (Letöltések mappa).`);
  window.__lxExportSummary = { total: videos.length, ok, programs: progOut.length, challenges: chOut.length, failed: videos.filter(x => !x.hls).map(x => x.code) };
})();
