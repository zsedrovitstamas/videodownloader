/* KINETO-FLEX kurzus gyűjtő – a courses.kineto-flex.com oldalon, bejelentkezve, a böngésző konzoljában (F12 → Console) futtasd.
 *
 * Mit csinál: a kurzus teljes szerkezetét (szekciók, leckék sorrendben), a videók Wistia-adatait (MP4 változatok,
 * borítókép), az olvasnivaló leckék (ebook) szövegét képekkel, és a PDF-eket (beágyazva) egy fájlba menti:
 * kineto_export.json (Letöltések mappa). Ebből dolgozik a kineto_letolto.py.
 *
 * Alapból a megnyitott kurzust gyűjti (az URL ?courseid= része), ennek hiányában a The Ultimate Flexibility Bundle-t.
 * Másik kurzushoz előtte:  window.KF_COURSE = 'kurzus-azonosito'
 * A videólinkek (Wistia) nem járnak le, így a letöltés bármikor később is futtatható.
 */
(async () => {
  const COURSE = window.KF_COURSE || new URLSearchParams(location.search).get('courseid') || 'the-ultimate-flexibility-bundle';
  const log = (...a) => console.log('%c[KF]', 'color:#c06', ...a);
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const abs = u => { try { return new URL(u, location.origin).href; } catch { return null; } };

  log('Kurzus:', COURSE);
  const res = await fetch(`/api/course/${encodeURIComponent(COURSE)}?contents&path-player`, { credentials: 'include' }).then(r => r.json());
  if (!res.success || !res.course) { console.error('[KF] Nem sikerült a kurzus lekérése. Be vagy jelentkezve, és ez a kurzus a tiéd?', res.errors); return; }
  const c = res.course;
  const objOf = id => (c.objects || {})[id] || (c.denormalizedUnitDataMap || {})[id] || {};

  // Wistia: a média adatai (MP4 változatok, borítókép) – nyilvános végpont, nem jár le
  async function wistia(sid) {
    for (let i = 0; i < 3; i++) {
      try {
        const w = await fetch(`https://fast.wistia.com/embed/medias/${sid}.json`).then(r => r.json());
        const m = w.media;
        return {
          hashedId: m.hashedId, name: m.name, duration: m.duration, aspectRatio: m.aspectRatio,
          assets: (m.assets || []).filter(a => a.url && (/mp4|original|still_image/.test(a.type)))
            .map(a => ({ type: a.type, name: a.display_name, width: a.width, height: a.height, size: a.size, bitrate: a.bitrate, ext: a.ext, url: a.url })),
        };
      } catch (e) { await sleep(800 * (i + 1)); }
    }
    return null;
  }

  // Ebook (olvasnivaló lecke): a tartalmat tiszta HTML-lé alakítja (csak szöveg-formázás, listák, táblázatok, képek, linkek)
  const KEEP = new Set(['H1', 'H2', 'H3', 'H4', 'H5', 'H6', 'P', 'UL', 'OL', 'LI', 'STRONG', 'B', 'EM', 'I', 'U', 'BR', 'A', 'IMG',
    'TABLE', 'THEAD', 'TBODY', 'TR', 'TD', 'TH', 'BLOCKQUOTE', 'HR', 'SUP', 'SUB']);
  const BLOCK = new Set(['DIV', 'SECTION', 'ARTICLE', 'HEADER', 'FOOTER', 'FIGURE', 'FIGCAPTION']);
  function clean(node, images, embeds) {
    let out = '';
    for (const n of node.childNodes) {
      if (n.nodeType === 3) { out += n.textContent.replace(/\s+/g, ' ').replace(/[&<>]/g, ch => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' })[ch]); continue; }
      if (n.nodeType !== 1) continue;
      const t = n.tagName;
      if (['SCRIPT', 'STYLE', 'NOSCRIPT', 'BUTTON', 'svg', 'SVG', 'FORM', 'INPUT'].includes(t)) continue;
      if (t === 'IFRAME' || t === 'VIDEO' || /wistia/i.test(n.className || '')) {
        const m = (n.outerHTML.match(/wistia[^"']*?(?:medias\/|embed\/iframe\/|wistia_async_)([a-z0-9]{8,})/i) || [])[1];
        if (m && !embeds.includes(m)) { embeds.push(m); out += `<div class="kf-video" data-wistia="${m}"></div>`; }
        continue;
      }
      if (t === 'IMG') {
        const src = abs(n.getAttribute('src') || n.dataset.src || '');
        if (src && !src.startsWith('data:')) { images.push(src); out += `<img src="${src}" alt="${(n.alt || '').replace(/"/g, '&quot;')}">`; }
        continue;
      }
      // háttérképként beállított kép (pl. képblokk)
      const bg = (n.getAttribute('style') || '').match(/background-image:\s*url\(["']?([^"')]+)/);
      if (bg && !n.textContent.trim()) { const src = abs(bg[1]); if (src) { images.push(src); out += `<img src="${src}" alt="">`; } continue; }
      const inner = clean(n, images, embeds);
      if (KEEP.has(t)) {
        if (t === 'BR' || t === 'HR') { out += `<${t.toLowerCase()}>`; continue; }
        if (t === 'A') { const h = abs(n.getAttribute('href') || ''); out += h ? `<a href="${h}" target="_blank" rel="noopener">${inner}</a>` : inner; continue; }
        if (!inner.trim() && !/^(TD|TH)$/.test(t)) continue;
        out += `<${t.toLowerCase()}>${inner}</${t.toLowerCase()}>`;
      } else if (BLOCK.has(t)) {
        out += inner.trim() ? `<div>${inner}</div>` : '';
      } else out += inner;
    }
    return out;
  }
  async function ebook(slug) {
    const html = await fetch(`/ebook/${slug}?preview`, { credentials: 'include' }).then(r => r.text());
    const d = new DOMParser().parseFromString(html, 'text/html');
    const main = d.querySelector('main') || d.body;
    const images = [], embeds = [];
    const body = clean(main, images, embeds).replace(/(<div>\s*<\/div>)+/g, '').replace(/<(h[1-6])>\s*<p>([\s\S]*?)<\/p>\s*<\/\1>/g, '<$1>$2</$1>').replace(/<br>\s*(<\/h[1-6]>)/g, '$1').replace(/<div>\s*(<div>[\s\S]*?<\/div>)\s*<\/div>/g, '$1');
    return { html: body, text: (main.innerText || main.textContent || '').replace(/[ \t]+/g, ' ').replace(/\n\s*\n+/g, '\n\n').trim(), images: [...new Set(images)], embeds };
  }

  async function pdfData(url) {
    const r0 = await fetch(url); // külső tárhely: süti nélkül (a link maga tartalmazza a jogosultságot)
    if (!r0.ok) throw new Error('PDF HTTP ' + r0.status);
    const b = await r0.blob();
    return await new Promise(r => { const fr = new FileReader(); fr.onload = () => r(String(fr.result).split(',')[1]); fr.readAsDataURL(b); });
  }

  const sections = [];
  const units = Object.values(c.sections || {});
  let nv = 0, ne = 0, np = 0, bytes1080 = 0, total = units.reduce((a, s) => a + (s.learningPath || []).length, 0), done = 0;
  for (const [si, s] of units.entries()) {
    const sec = { id: s.titleId, title: s.title, description: s.description || '', image: s.image || null, access: s.access, units: [] };
    for (const u of s.learningPath || []) {
      done++;
      const o = objOf(u.id);
      const item = { id: u.id, type: u.type, title: u.unitTitle || o.title, subtitle: u.subtitle, optional: !!u.isOptional };
      try {
        if (u.type === 'ivideo') {
          const v = (c.videos || {})[u.id] || {};
          Object.assign(item, { videoType: v.type, sourceId: v.sourceid, duration: v.duration, description: v.description && v.description !== 'video' ? v.description : '' });
          if (v.type === 'wistia' && v.sourceid) { item.wistia = await wistia(v.sourceid); nv++;
            const best = (item.wistia?.assets || []).filter(a => /mp4/.test(a.type) && a.height <= 1080).sort((a, b) => b.height - a.height)[0];
            bytes1080 += best?.size || 0; }
          else if (v.type === 'youtube' || v.type === 'vimeo') item.externalId = v.vimeoid || v.sourceid;
        } else if (u.type === 'pbEbook' || u.type === 'ebook') {
          const slug = o.data?.pageSlug || o.pageSlug;
          if (slug) { Object.assign(item, { pageSlug: slug, readTime: o.data?.readTime }, await ebook(slug)); ne++;
            for (const sid of item.embeds) { (item.embedded ||= {})[sid] = await wistia(sid); } }
        } else if (u.type === 'pdf') {
          const url = o.data?.pdf_full;
          item.pdfName = o.data?.pdf_name || (o.data?.pdf || 'dokumentum.pdf').split('/').pop();
          if (url) { item.pdfBase64 = await pdfData(url); np++; }
        } else if (u.type === 'newSurvey') {
          Object.assign(item, { questionsCount: o.questionsCount, note: 'Önértékelő kérdőív – csak az oldalon tölthető ki, nem mentjük.' });
        } else {
          item.note = 'Ez a lecketípus nincs letöltve.';
        }
      } catch (e) { item.error = String(e); console.warn('[KF] hiba:', item.title, e); }
      sec.units.push(item);
      if (done % 10 === 0) log(`${done}/${total} lecke…`);
    }
    sections.push(sec);
  }

  const out = {
    source: 'kineto-flex', site: location.origin, exportedAt: new Date().toISOString(),
    course: {
      id: c.titleId, title: c.title, description: c.description || '', image: c.courseImage?.url || null,
      introImage: c.introVideoImage?.url || null, courseType: c.courseType,
    },
    sections,
  };
  const json = JSON.stringify(out);
  if (!window.KF_NODOWNLOAD) {
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([json], { type: 'application/json' }));
  a.download = 'kineto_export.json';
  document.body.appendChild(a); a.click(); a.remove();
  }
  window.KF_EXPORT = out;
  const dur = sections.flatMap(s => s.units).reduce((t, u) => t + (u.duration || 0), 0);
  log(`KÉSZ: ${sections.length} szekció, ${nv} videó (${(dur / 3600).toFixed(1)} óra, 1080p-ben kb. ${(bytes1080 / 1e9).toFixed(1)} GB), ${ne} olvasnivaló, ${np} PDF → kineto_export.json (${(json.length / 1e6).toFixed(1)} MB)`);
})();
