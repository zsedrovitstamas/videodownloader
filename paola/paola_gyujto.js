// PAOLA PILATES gyűjtő – a https://studio.paolapilates.com oldalon futtatandó (bejelentkezve),
// a fejlesztői konzolban (F12 → Console → beillesztés → Enter).
// A teljes oldal szerkezetét és tartalmát összegyűjti:
//   • minden videó: cím, leírás, kategóriák, szint, borítókép, lejátszási link
//   • gyűjtemények / programok (pl. 7-day Foundations, Postnatal 1–3) a videók sorrendjével
//   • kategóriák (leírással, sorrendben), a főoldal és a hubok (Italian, Minimal Strength,
//     Pregnancy, Gravidanza) sorai, valamint a szöveges oldalak (FAQ stb.)
// és letölt egy paola_export.json fájlt (Letöltések mappa). Kb. 4–5 perc.
// A lejátszási linkek kb. 2–3 óráig érvényesek: a letöltőt rögtön utána indítsd. Ha közben
// lejárnak, futtasd újra ezt a szkriptet, és a letöltő ott folytatja, ahol abbahagyta.
//
// Opcionális beállítás a beillesztés ELŐTT a konzolban:
//   window.PP_LANG = 'en';   // csak angol videók ('it' = csak olasz, alapból mindkettő)
//   window.PP_LIMIT = 20;    // próbafuttatás: csak az első N program
(async () => {
  const log = (...a) => console.log('%c[paola]', 'color:#a06;font-weight:bold', ...a);
  if (location.hostname !== 'studio.paolapilates.com') { alert('Nyisd meg előbb: https://studio.paolapilates.com'); return; }
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const H = async (u, tries = 3) => {
    for (let i = 0; i < tries; i++) {
      try {
        const r = await fetch(u, { headers: { Accept: 'text/vnd.turbo-stream.html, text/html' }, credentials: 'include' });
        if (r.status === 429 || r.status >= 500) { await sleep(3000 * (i + 1)); continue; }
        const t = await r.text();
        const d = document.createElement('div');
        d.innerHTML = t;
        d.querySelectorAll('template').forEach(x => d.append(x.content.cloneNode(true)));
        d._status = r.status; d._text = t;
        return d;
      } catch (e) { await sleep(2000 * (i + 1)); }
    }
    return null;
  };
  const pool = async (items, n, fn) => {
    const q = items.slice(); let done = 0;
    await Promise.all(Array.from({ length: n }, async () => {
      while (q.length) { const it = q.shift(); try { await fn(it); } catch (e) { console.warn(e); } done++; await sleep(120); }
    }));
  };
  const txt = e => (e ? (e.innerText || e.textContent || '') : '').replace(/[ \t\r]+/g, ' ').replace(/ *\n[ \n]*/g, '\n').trim();
  const pathOf = h => { try { return new URL(h, location.href).pathname; } catch { return null; } };
  const progIdFromImg = s => ((s || '').match(/\/programs\/(\d+)\//) || [])[1] || null;
  const cleanImg = s => s ? s.replace(/\?.*$/, '') : null;
  const jwtExp = url => { try { const t = new URL(url).searchParams.get('token'); return JSON.parse(atob(t.split('.')[1].replace(/-/g, '+').replace(/_/g, '/'))).exp; } catch { return null; } };
  const ITA_CAT = /(^|-)(ita|it)$|gravidanza|programma|nuove-classi|dolce|italian/i;
  const ITA_TITLE = /\b(minuti|minuto|allungamento|gambe|glutei|addominali|schiena|corpo|lezione|per|con|di|del|della|e il)\b/i;
  const langOf = (title, cats) => /\[ENG\]/i.test(title || '') ? 'en' : /\[ITA\]/i.test(title || '') ? 'it'
    : (cats.some(c => ITA_CAT.test(c.slug || '')) || ITA_TITLE.test(title || '')) ? 'it' : 'en';
  const minsFromTitle = t => { const m = (t || '').match(/(\d+)[ -]?(?:minute|minuti|min)\b/i); return m ? Number(m[1]) : null; };
  const toSec = s => { const p = (s || '').split(':').map(Number); return p.length < 2 || p.some(isNaN) ? null : p.reduce((a, b) => a * 60 + b, 0); };
  const catSlug = h => (pathOf(h) || '').replace(/^\/categories\//, '');

  // 1) Sitemap: programok, kategóriák, hubok, oldalak
  const sm = new DOMParser().parseFromString(await (await fetch('/sitemap.xml')).text(), 'text/xml');
  const locs = [...new Set([...sm.getElementsByTagName('loc')].map(l => pathOf(l.textContent)).filter(Boolean))];
  let slugs = locs.filter(p => p.startsWith('/programs/'));
  if (window.PP_LIMIT) slugs = slugs.slice(0, window.PP_LIMIT);
  const catSlugs = new Set(locs.filter(p => p.startsWith('/categories/')).map(p => p.slice(12)));
  const hubSlugs = locs.filter(p => p.startsWith('/hubs/')).map(p => p.slice(6));
  const pageSlugs = locs.filter(p => p.startsWith('/pages/')).map(p => p.slice(7));
  log(`${slugs.length} program, ${catSlugs.size} kategória, ${hubSlugs.length} hub, ${pageSlugs.length} oldal`);

  // 2) Navigáció: főoldal és hubok sorai (kategóriák sorrendje)
  const navName = {};
  const homeDoc = await H('/');
  [document, homeDoc].forEach(doc => doc && doc.querySelectorAll('a[href*="/hubs/"]').forEach(a => {
    const p = pathOf(a.getAttribute('href')); const t = (a.textContent || '').replace(/\s+/g, ' ').trim();
    if (p && t && !navName[p]) navName[p] = t;
  }));
  const rowsOf = async base => {
    const rows = [];
    const grab = d => d && d.querySelectorAll('a[href*="/categories/"]').forEach(a => { const s = catSlug(a.getAttribute('href')); if (s && !rows.includes(s)) rows.push(s); });
    grab(await H(`${base}/initial_categories?ai_recommendations=false&continue_watching=false&my_library=false&preview=false&user=true`));
    for (let p = 2; p < 30; p++) {
      const d = await H(`${base}/more_categories?page=${p}&preview=false`);
      const n = rows.length; grab(d);
      if (!d || (rows.length === n && (d._text || '').length < 500)) break;
    }
    rows.forEach(s => catSlugs.add(s));
    return rows;
  };
  const site = { home: { title: 'English', rows: await rowsOf('/catalog') }, hubs: [], categories: {}, pages: [] };
  for (const h of hubSlugs) site.hubs.push({ slug: h, title: navName['/hubs/' + h] || h, rows: await rowsOf(`/hubs/${h}/catalog`) });
  log(`Főoldal: ${site.home.rows.length} sor; hubok: ${site.hubs.map(h => h.title + ' (' + h.rows.length + ')').join(', ')}`);

  // 3) Kategóriák: cím, leírás, programok sorrendben (40-esével lapozva)
  await pool([...catSlugs], 4, async slug => {
    const head = await H(`/categories/${slug}.turbo_stream`);
    const items = [];
    for (let next = `/categories/${slug}/search?page=1`, i = 0; next && i < 80; i++) {
      const d = await H(next); if (!d) break;
      d.querySelectorAll('a[href*="/programs/"]').forEach(a => { const p = pathOf(a.getAttribute('href')); if (p && !items.includes(p)) items.push(p); });
      const f = d.querySelector('turbo-frame[id^=category_content_page_][src]'); next = f && f.getAttribute('src');
    }
    site.categories[slug] = { slug, title: txt(head && head.querySelector('h1')) || slug, description: txt(head && head.querySelector('[class*=description]')), items };
  });
  log(`${Object.keys(site.categories).length} kategória feldolgozva`);

  // 4) Szöveges oldalak
  for (const p of pageSlugs) {
    const d = await H(`/pages/${p}`); const m = d && (d.querySelector('main') || d);
    if (m) { m.querySelectorAll('script,style,noscript,turbo-frame[src]').forEach(x => x.remove()); site.pages.push({ slug: p, title: txt(m.querySelector('h1,h2')) || p, text: txt(m) }); }
  }

  // 5) Programok: videók és gyűjtemények
  const videos = new Map(), collections = [], other = [];
  const parseVideo = async (slug, cid) => {
    const q = cid ? `?playlist_position=sidebar&cid=${cid}` : '?playlist_position=sidebar';
    const pc = await H(`${slug}/program_content${q}`);
    if (!pc) return { error: 'hálózati hiba' };
    const vp = pc.querySelector('video-player');
    const src = pc.querySelector('source[src*="stream.mux.com"]');
    // gyűjteményen belül (cid) a h1 a gyűjtemény címe, a videóé a h2.program-collection-title
    const title = txt(pc.querySelector(cid ? 'h2.program-collection-title, h1.program-title' : 'h1.program-title, h1'));
    if (!vp || !src) return { error: 'nincs lejátszó (zárolt vagy nem videó)', title };
    let sections = [];
    try { sections = JSON.parse(vp.getAttribute('data-program-video-timeline-preview-sections-value') || '[]'); } catch {}
    const hls = src.getAttribute('src');
    const rec = {
      code: vp.dataset.id, slug: cid ? null : slug, inCollection: cid ? slug : null, cid: cid || null, title,
      playbackId: (hls.match(/stream\.mux\.com\/([^.?/]+)/) || [])[1] || null,
      hls, hlsExp: jwtExp(hls),
      poster: cleanImg((pc.querySelector('video[poster]') || { getAttribute: () => null }).getAttribute('poster')),
      sections, description: '', categories: [], level: null, collections: [], mins: minsFromTitle(title), duration: null
    };
    if (!cid) {
      const dc = await H(`${slug}/description_and_comments`);
      if (dc) {
        rec.description = txt(dc.querySelector('.program-description-text, .content-description'));
        rec.categories = [...dc.querySelectorAll('[data-area=category-item]')].map(a => ({ name: txt(a), slug: catSlug(a.getAttribute('href')) }));
      }
    }
    const lv = rec.categories.find(c => /^(level|livello)\s*\d/i.test(c.name));
    if (lv) rec.level = Number(lv.name.match(/\d+/)[0]);
    return rec;
  };
  let done = 0;
  await pool(slugs, 4, async slug => {
    const s = await H(`${slug}.turbo_stream?playlist_position=sidebar`);
    const t = s ? s._text : '';
    if (/collection_homepage/.test(t)) {
      const ch = await H(`${slug}/collection_homepage?playlist_position=sidebar`);
      if (!ch) { other.push({ slug, error: 'hálózati hiba (gyűjtemény)' }); return; }
      const items = new Map();
      // Tételek és szakaszcímek (pl. "DAY 1", "Foundation Cycle · WEEKS 1, 3 & 5") dokumentumsorrendben.
      // A körhinta (swiper) másolatait kihagyjuk. A <div> tétel zárolt (külön megvásárolható).
      let section = null, parent = null, last = null, prevDivider = false, box = null;
      ch.querySelectorAll('.playlist-divider, [data-cid]').forEach(a => {
        if (a.closest('.swiper-slide')) return;
        if (a.classList.contains('playlist-divider')) {
          const t = txt(a); if (!t) return;
          if (a.parentElement !== box) { box = a.parentElement; parent = last = null; prevDivider = false; } // új lista
          if (prevDivider && last) parent = last;           // két egymás utáni cím: fő- és alszakasz
          section = parent ? `${parent} · ${t}` : t; last = t; prevDivider = true; return;
        }
        prevDivider = false;
        const cid = a.dataset.cid; if (items.has(cid)) return;
        const raw = txt(a).replace(/\s*Free preview\s*/i, ' ');
        const img = a.querySelector('img') && a.querySelector('img').getAttribute('src');
        items.set(cid, {
          cid, programId: progIdFromImg(img),
          title: txt(a.querySelector('h2, h3, [class*=title]')) || raw.replace(/^\d+:\d{2}\s*/, '').slice(0, 120),
          duration: toSec((raw.match(/^(\d+:\d{2}(?::\d{2})?)/) || [])[1]), text: raw, img: cleanImg(img),
          section, locked: a.tagName !== 'A'
        });
      });
      collections.push({
        slug, title: txt(ch.querySelector('h1.collection-title, h1')),
        description: txt(ch.querySelector('.collection-description, [class*=description]')),
        poster: cleanImg((ch.querySelector('img[src*="/images/programs/"]') || { getAttribute: () => null }).getAttribute('src')),
        items: [...items.values()]
      });
    } else if (/program_content/.test(t)) {
      const r = await parseVideo(slug);
      if (r.error) other.push({ slug, ...r }); else videos.set(r.code, r);
    } else {
      other.push({ slug, error: 'ismeretlen oldaltípus (élő/hang/zárolt?)', status: s && s._status });
    }
    if (++done % 25 === 0) log(`${done}/${slugs.length} program · ${videos.size} videó · ${collections.length} gyűjtemény`);
  });

  // 6) Csak gyűjteményben szereplő videók
  const need = new Map();
  for (const c of collections) for (const it of c.items) {
    if (it.locked || (it.programId && videos.has(it.programId))) continue;
    const k = it.programId || c.slug + '#' + it.cid; if (!need.has(k)) need.set(k, [c, it]);
  }
  log(`${need.size} további videó csak gyűjteményekben – lekérés…`);
  await pool([...need.values()], 3, async ([c, it]) => {
    const r = await parseVideo(c.slug, it.cid);
    if (r.error) { other.push({ slug: c.slug, cid: it.cid, title: it.title, error: r.error }); return; }
    if (videos.has(r.code)) return;
    r.title = it.title || r.title;
    r.description = it.text.replace(/^\d+:\d{2}(?::\d{2})?\s*/, '').replace(r.title, '').trim();
    r.duration = it.duration; r.poster = r.poster || it.img;
    videos.set(r.code, r);
  });

  // 7) Kapcsolatok: gyűjtemény-tagság, hossz, nyelv
  const bySlug = {};
  videos.forEach(v => { if (v.slug) bySlug[v.slug] = v.code; });
  for (const c of collections) {
    c.items = c.items.map(({ text, ...it }) => {
      const v = it.programId && videos.get(it.programId);
      if (v) { if (!v.collections.includes(c.slug)) v.collections.push(c.slug); if (!v.duration && it.duration) v.duration = it.duration; }
      return { ...it, code: v ? v.code : null };
    });
    const langs = c.items.map(it => it.code && videos.get(it.code)).filter(Boolean).map(v => langOf(v.title, v.categories));
    c.lang = /(-ita?|ita)$/.test(c.slug) ? 'it' : langs.length ? (langs.filter(l => l === 'it').length > langs.length / 2 ? 'it' : 'en') : langOf(c.title + ' ' + c.slug, []);
  }
  let out = [...videos.values()].map(v => ({ ...v, lang: langOf(v.title, v.categories) }));
  const nAll = out.length;
  if (window.PP_LANG) out = out.filter(v => v.lang === window.PP_LANG);
  const exps = out.map(v => v.hlsExp).filter(Boolean);
  const data = {
    source: 'studio.paolapilates.com', version: 2, exportedAt: new Date().toISOString(),
    linksExpireAt: exps.length ? new Date(Math.min(...exps) * 1000).toISOString() : null,
    lang: window.PP_LANG || 'all', videos: out, collections, site, programSlugs: bySlug, skipped: other
  };
  window.__ppExport = data;
  if (!window.PP_NODOWNLOAD) {
    const blob = new Blob([JSON.stringify(data, null, 1)], { type: 'application/json' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob); a.download = 'paola_export.json';
    document.body.appendChild(a); a.click(); a.remove();
  }
  const by = out.reduce((m, v) => (m[v.lang] = (m[v.lang] || 0) + 1, m), {});
  window.__ppSummary = { videos: out.length, all: nAll, byLang: by, collections: collections.length,
    categories: Object.keys(site.categories).length, hubs: site.hubs.length, pages: site.pages.length, skipped: other.length };
  log(`Kész: ${out.length} videó (összesen ${nAll}; ${JSON.stringify(by)}), ${collections.length} gyűjtemény, ` +
      `${Object.keys(site.categories).length} kategória, ${site.pages.length} oldal, ${other.length} kihagyott.`);
  log(`Mentve: paola_export.json (Letöltések). Linkek lejárata: ${data.linksExpireAt}`);
})();
