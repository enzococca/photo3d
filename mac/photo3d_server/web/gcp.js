/* I punti di controllo segnati a mano sulle foto: la pagina /gcp del server.
 *
 * Il server vuole, per ogni segno, la foto e il punto toccato in coordinate normalizzate (0–1)
 * sulla foto RADDRIZZATA — che è come il browser la mostra, e come la mostra l'anteprima che il
 * server stesso prepara. Quindi qui non si parla mai di pixel: si può guardare l'anteprima o la
 * foto intera, e il segno resta lo stesso.
 */
(() => {
  'use strict';
  const IT = (navigator.language || 'it').toLowerCase().startsWith('it');
  const TESTI = {
    titolo: ['Punti di controllo (GCP)', 'Ground control points (GCP)'],
    passo1: ['I punti misurati', 'The measured points'],
    passo1Spiega: ['Le coordinate prese sul campo. Importa il file del GNSS, usa i target del piano, o scrivile a mano.',
      'The coordinates taken in the field. Import the GNSS file, use the plan targets, or type them in.'],
    sistema: ['Sistema', 'System'], importa: ['Importa CSV…', 'Import CSV…'],
    daiTarget: ['Usa i target del piano', 'Use the plan targets'], piuPunto: ['+ Punto', '+ Point'],
    passo2: ['Segnali sulle foto', 'Mark them on the photos'],
    passo2Spiega: ['Scegli un punto qui sopra, poi una foto: ingrandisci e tocca il centro del segnale. Ogni punto va segnato su almeno due foto, meglio tre o quattro.',
      'Pick a point above, then a photo: zoom in and tap the centre of the mark. Each point must be marked on at least two photos, better three or four.'],
    passo3: ['Salva ed elabora', 'Save and process'], salva: ['Salva i GCP', 'Save the GCPs'],
    elabora: ['Salva e rielabora', 'Save and reprocess'], svuota: ['Togli tutti', 'Remove all'],
    togliSegno: ['Togli il segno', 'Remove the mark'], intera: ['Tutta la foto', 'Whole photo'], tutte: ['tutte le foto', 'all photos'],
    vuoto: ['Scegli un punto a sinistra e una foto qui sotto.', 'Pick a point on the left and a photo below.'],
    scegliSessione: ['Cambia sessione…', 'Switch session…'],
    sceltaTitolo: ['Su quale sessione vuoi segnare i punti di controllo?', 'Which session do you want to mark control points on?'],
    sceltaSpiega: ['Sono le sessioni che stanno su questo computer, dalla più recente. Le foto si segnano qui, poi si salva e si rielabora.',
      'These are the sessions on this computer, newest first. Mark the photos here, then save and reprocess.'],
    nessunaSessione: ['Su questo computer non c’è ancora nessuna sessione: prima invia le foto dall’app.', 'There is no session on this computer yet: send the photos from the app first.'],
    sessioneRiga: ['%1 foto · %2 · %3', '%1 photos · %2 · %3'],
    st_done: ['elaborata', 'processed'], st_failed: ['fallita', 'failed'], st_processing: ['in elaborazione', 'processing'],
    st_queued: ['in coda', 'queued'], st_uploading: ['in arrivo', 'uploading'], st_created: ['creata', 'created'],
    est: ['Est / lon', 'East / lon'], nord: ['Nord / lat', 'North / lat'], quota: ['Quota', 'Height'],
    nFoto: ['%1 foto', '%1 photos'], togli: ['Togli', 'Remove'],
    riepilogo: ['%1 punti, %2 segni. ', '%1 points, %2 marks. '],
    servonoTre: ['Servono almeno tre punti segnati.', 'At least three marked points are needed.'],
    servonoDue: ['%1: segnalo su almeno due foto.', '%1: mark it on at least two photos.'],
    senzaCoordinate: ['%1: mancano le coordinate.', '%1: coordinates are missing.'],
    pronto: ['Pronto: si può salvare.', 'Ready: you can save.'],
    salvato: ['Salvati %1 segni. Alla prossima elaborazione il modello viene messo nelle tue coordinate.', 'Saved %1 marks. The next processing will place the model in your coordinates.'],
    tolti: ['GCP tolti da questa sessione.', 'GCPs removed from this session.'],
    inCoda: ['Salvati e messa in coda: l’elaborazione riparte.', 'Saved and queued: processing restarts.'],
    automatici: ['Questa sessione ha già i target automatici: i GCP a mano si aggiungono a quelli.', 'This session already has automatic targets: manual GCPs are added to them.'],
    odm: ['Con WebODM i GCP a mano sono l’unico modo di georeferenziare con punti misurati.', 'With WebODM manual GCPs are the only way to georeference with measured points.'],
    errore: ['Errore: %1', 'Error: %1'],
    metri: ['%1 m', '%1 m'], nessunaFoto: ['Questa sessione non ha foto.', 'This session has no photos.'],
    avv_ordine_incerto: ['Non so se le colonne sono lat,lon o lon,lat: controlla.', 'Cannot tell lat,lon from lon,lat: please check.'],
    avv_zona_dedotta: ['Coordinate in metri: ho preso la zona UTM delle foto.', 'Coordinates in metres: I assumed the UTM zone of the photos.'],
    avv_senza_quota: ['Qualche punto non ha la quota: va scritta.', 'Some points have no height: type it in.'],
    avv_lontani_dal_sito: ['I punti cadono lontano dalle foto: controlla il sistema di coordinate.', 'The points fall far from the photos: check the coordinate system.'],
  };
  const t = (k, ...a) => { let s = (TESTI[k] || [k, k])[IT ? 0 : 1]; a.forEach((v, i) => { s = s.replace('%' + (i + 1), v); }); return s; };
  const $ = id => document.getElementById(id);
  document.querySelectorAll('[data-t]').forEach(el => { el.textContent = t(el.dataset.t); });
  document.documentElement.lang = IT ? 'it' : 'en';

  // ---------------------------------------------------------------- token e fetch
  const params = new URLSearchParams(location.search);
  if (params.get('token')) {
    try { sessionStorage.setItem('photo3d.token', params.get('token')); } catch (e) { /* in privato non si salva */ }
    params.delete('token');
    history.replaceState(null, '', location.pathname + (params.toString() ? '?' + params : ''));
  }
  let token = '';
  try { token = sessionStorage.getItem('photo3d.token') || ''; } catch (e) { token = ''; }
  const conToken = url => token ? url + (url.includes('?') ? '&' : '?') + 'token=' + encodeURIComponent(token) : url;
  async function api(percorso, opzioni = {}) {
    const r = await fetch(percorso, Object.assign({}, opzioni, { headers: Object.assign({}, opzioni.headers, token ? { Authorization: 'Bearer ' + token } : {}) }));
    if (!r.ok) {
      let dettaglio = r.status + '';
      try { const j = await r.json(); dettaglio = typeof j.detail === 'string' ? j.detail : JSON.stringify(j.detail); } catch (e) { /* non era JSON */ }
      throw new Error(dettaglio);
    }
    return r.json();
  }
  const manda = (percorso, corpo, metodo = 'POST') => api(percorso, { method: metodo, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(corpo) });
  const messaggio = (testo, male = false) => { const m = $('messaggio'); m.textContent = testo || ''; m.className = male ? 'avviso' : 'bene'; };

  // ---------------------------------------------------------------- stato
  const COLORI = ['#e53935', '#1e88e5', '#43a047', '#fb8c00', '#8e24aa', '#00acc1', '#d81b60', '#6d4c41', '#c0ca33', '#5e35b1'];
  let sessione = params.get('sessione') || '';
  let info = null;            // quel che dice il server della sessione: foto, gcp salvati, punti noti
  let punti = [];             // {nome, est, nord, quota, lat, lon, segni: {foto: {x, y}}}
  let scelto = -1;
  let fotoScelta = null;
  let avvisiFile = [];

  const numero = v => { const n = parseFloat(String(v).replace(',', '.')); return isNaN(n) ? null : n; };
  const metriFra = (a, b) => {
    const R = 6371000, r = Math.PI / 180, dLat = (b[0] - a[0]) * r, dLon = (b[1] - a[1]) * r;
    const h = Math.sin(dLat / 2) ** 2 + Math.cos(a[0] * r) * Math.cos(b[0] * r) * Math.sin(dLon / 2) ** 2;
    return 2 * R * Math.asin(Math.sqrt(h));
  };
  const centroFoto = () => {
    const con = (info ? info.foto : []).filter(f => f.lat != null);
    return con.length ? [con.reduce((s, f) => s + f.lat, 0) / con.length, con.reduce((s, f) => s + f.lon, 0) / con.length] : null;
  };

  // ---------------------------------------------------------------- i punti
  function rendiPunti() {
    const ul = $('punti');
    ul.innerHTML = punti.map((p, i) => {
      const quanti = Object.keys(p.segni).length;
      const campo = (k, etichetta) => `<label><span>${etichetta}</span><input type="text" inputmode="decimal" data-i="${i}" data-k="${k}" value="${p[k] ?? ''}"></label>`;
      return `<li class="${i === scelto ? 'scelto' : ''}" data-i="${i}">
        <div class="testa"><span class="pallino" style="background:${COLORI[i % COLORI.length]}"></span>
          <input class="nome" type="text" data-i="${i}" data-k="nome" value="${String(p.nome || '').replace(/"/g, '&quot;')}">
          <span class="conto">${t('nFoto', quanti)}</span>
          <button data-togli="${i}" class="pericolo" title="${t('togli')}">✕</button></div>
        ${i === scelto ? `<div class="campi">${campo('est', t('est'))}${campo('nord', t('nord'))}${campo('quota', t('quota'))}</div>` : ''}
      </li>`;
    }).join('');
    riepiloga();
  }
  $('punti').addEventListener('click', e => {
    const togli = e.target.dataset.togli;
    if (togli != null) { punti.splice(+togli, 1); scelto = Math.min(scelto, punti.length - 1); rendiPunti(); rendiStriscia(); disegnaSegni(); return; }
    if (e.target.tagName === 'INPUT') return;
    const li = e.target.closest('li');
    if (li && +li.dataset.i !== scelto) { scelto = +li.dataset.i; rendiPunti(); rendiStriscia(); disegnaSegni(); }
  });
  $('punti').addEventListener('focusin', e => {
    const i = +e.target.dataset.i;
    if (!isNaN(i) && i !== scelto && e.target.dataset.k === 'nome') { scelto = i; rendiPunti(); rendiStriscia(); disegnaSegni(); }
  });
  $('punti').addEventListener('change', async e => {
    const i = +e.target.dataset.i, k = e.target.dataset.k;
    if (isNaN(i) || !k || !punti[i]) return;
    punti[i][k] = k === 'nome' ? e.target.value : numero(e.target.value);
    if (k === 'est' || k === 'nord') await posizionaPunto(punti[i]);
    riepiloga(); rendiStriscia(); disegnaSegni();
  });
  /** Dove sta il punto sulla Terra, per ordinare le foto: il server sa passare da UTM a gradi. */
  async function posizionaPunto(p) {
    p.lat = p.lon = null;
    if (p.est == null || p.nord == null) return;
    const crs = $('crs').value.trim().toUpperCase();
    if (crs === 'EPSG:4326') { p.lat = p.nord; p.lon = p.est; return; }
    try {
      const r = await manda('/api/gcp/leggi', { testo: `nome,est,nord,quota\nx,${p.est},${p.nord},${p.quota ?? 0}`, epsg: parseInt(crs.split(':')[1], 10) || null, vicino: centroFoto() });
      p.lat = r.punti[0].lat; p.lon = r.punti[0].lon;
    } catch (e) { /* senza posizione le foto restano in ordine di nome */ }
  }
  $('crs').addEventListener('change', async () => { for (const p of punti) await posizionaPunto(p); rendiStriscia(); });
  $('piuPunto').onclick = () => {
    punti.push({ nome: `GCP ${punti.length + 1}`, est: null, nord: null, quota: null, lat: null, lon: null, segni: {} });
    scelto = punti.length - 1; rendiPunti(); rendiStriscia(); disegnaSegni();
  };
  function prendi(letti) {
    // i punti che ci sono già tengono i loro segni: si aggiornano le coordinate di quelli con lo stesso nome
    $('crs').value = letti.crs || 'EPSG:4326';
    (letti.punti || []).forEach(n => {
      const gia = punti.find(p => p.nome === n.nome);
      const voce = { nome: n.nome, est: n.est, nord: n.nord, quota: n.quota, lat: n.lat, lon: n.lon };
      if (gia) Object.assign(gia, voce); else punti.push(Object.assign(voce, { segni: {} }));
    });
    if (scelto < 0 && punti.length) scelto = 0;
    rendiPunti(); rendiStriscia(); disegnaSegni();
  }
  $('importa').onclick = () => $('file').click();
  $('file').addEventListener('change', async e => {
    const f = e.target.files[0]; e.target.value = '';
    if (!f) return;
    try {
      const letti = await manda('/api/gcp/leggi', { testo: await f.text(), vicino: centroFoto() });
      avvisiFile = letti.avvisi || [];
      prendi(letti);
    } catch (err) { messaggio(t('errore', err.message), true); }
  });
  $('daiTarget').onclick = () => { if (info && info.misurati) prendi(info.misurati); };

  // ---------------------------------------------------------------- la striscia delle foto
  function distanzaDalPunto(f) {
    const p = punti[scelto];
    return p && p.lat != null && f.lat != null ? metriFra([p.lat, p.lon], [f.lat, f.lon]) : null;
  }
  function rendiStriscia() {
    if (!info) return;
    const p = punti[scelto];
    let foto = info.foto.map(f => ({ f, d: distanzaDalPunto(f) }));
    const ordinabili = foto.some(x => x.d != null);
    if (ordinabili) foto.sort((a, b) => (a.d ?? 1e9) - (b.d ?? 1e9));
    // le foto già segnate per questo punto stanno sempre in vista, in cima
    if (p) foto.sort((a, b) => (p.segni[b.f.nome] ? 1 : 0) - (p.segni[a.f.nome] ? 1 : 0));
    if (!$('tutte').checked && ordinabili) foto = foto.slice(0, 40);
    $('striscia').innerHTML = foto.map(({ f, d }) => `<figure data-foto="${f.nome}" class="${f.nome === fotoScelta ? 'scelta' : ''} ${d != null && d < 45 ? 'vicina' : ''}">
        <img loading="lazy" src="${conToken(`/api/sessions/${sessione}/foto/${encodeURIComponent(f.nome)}?lato=240`)}" alt="">
        ${p && p.segni[f.nome] ? '<span class="fatto">✓</span>' : ''}
        <figcaption>${d != null ? t('metri', Math.round(d)) + ' · ' : ''}${f.nome}</figcaption></figure>`).join('')
      || `<p class="nota">${t('nessunaFoto')}</p>`;
  }
  $('striscia').addEventListener('click', e => { const fig = e.target.closest('figure'); if (fig) apriFoto(fig.dataset.foto); });
  $('tutte').addEventListener('change', rendiStriscia);

  // ---------------------------------------------------------------- la foto: zoom, trascinamento, tocco
  const vista = $('vista'), tela = $('tela'), img = $('foto');
  const v = { s: 1, x: 0, y: 0, base: 1, w: 0, h: 0, piena: false };
  function applica() {
    tela.style.transform = `translate(${v.x}px, ${v.y}px) scale(${v.s})`;
    // oltre il doppio della grandezza vera si mostrano i pixel netti: è lì che si sceglie il pixel
    tela.classList.toggle('netta', v.w > 0 && v.s * v.w / (img.naturalWidth || v.w) > 2); tela.querySelectorAll('.segno').forEach(el => { el.style.transform = `scale(${1 / v.s})`; }); }
  function adatta() {
    if (!v.w) return;
    const r = vista.getBoundingClientRect();
    v.s = Math.min(r.width / v.w, r.height / v.h);
    v.x = (r.width - v.w * v.s) / 2; v.y = (r.height - v.h * v.s) / 2;
    applica();
  }
  function zooma(fattore, cx, cy) {
    const nuovo = Math.min(Math.max(v.s * fattore, 0.02), 40);
    v.x = cx - (cx - v.x) * (nuovo / v.s); v.y = cy - (cy - v.y) * (nuovo / v.s); v.s = nuovo;
    applica();
    // ingrandendo oltre l'anteprima si passa alla foto intera: il segno è lo stesso, in 0–1
    if (!v.piena && fotoScelta && v.s * v.w > 2400 * 1.3) caricaPiena();
  }
  function caricaPiena() {
    v.piena = true;
    const nome = fotoScelta, piena = new Image();
    piena.onload = () => { if (nome === fotoScelta) img.src = piena.src; };
    piena.src = conToken(`/api/sessions/${sessione}/foto/${encodeURIComponent(nome)}`);
  }
  function apriFoto(nome) {
    const f = info.foto.find(x => x.nome === nome);
    if (!f) return;
    fotoScelta = nome; v.piena = false;
    $('vuoto').hidden = true; $('nomeFoto').textContent = nome;
    img.onload = () => {
      // la tela ha sempre le dimensioni della foto raddrizzata a 2400 di lato lungo: cambiare
      // risoluzione non sposta niente
      const lungo = Math.max(img.naturalWidth, img.naturalHeight);
      if (!v.w || v.nome !== nome) {
        v.w = img.naturalWidth * 2400 / lungo; v.h = img.naturalHeight * 2400 / lungo; v.nome = nome;
        img.style.width = v.w + 'px'; img.style.height = v.h + 'px';
        adatta();
      }
      disegnaSegni();
    };
    v.w = 0;
    img.src = conToken(`/api/sessions/${sessione}/foto/${encodeURIComponent(nome)}?lato=2400`);
    rendiStriscia();
  }
  function disegnaSegni() {
    tela.querySelectorAll('.segno').forEach(el => el.remove());
    if (!fotoScelta || !v.w) { $('togliSegno').disabled = true; $('ritocco').hidden = true; return; }
    punti.forEach((p, i) => {
      const s = p.segni[fotoScelta];
      if (!s) return;
      const el = document.createElement('div');
      el.className = 'segno' + (i === scelto ? '' : ' altro');
      el.style.cssText = `left:${s.x * v.w}px; top:${s.y * v.h}px; --c:${COLORI[i % COLORI.length]}; transform: scale(${1 / v.s})`;
      el.innerHTML = `<i></i><b>${String(p.nome || '').replace(/</g, '&lt;')}</b>`;
      tela.appendChild(el);
    });
    const mio = punti[scelto] && punti[scelto].segni[fotoScelta];
    $('togliSegno').disabled = !mio; $('ritocco').hidden = !mio;
  }
  function segna(clientX, clientY) {
    const p = punti[scelto];
    if (!p || !fotoScelta || !v.w) return;
    const r = vista.getBoundingClientRect();
    const x = ((clientX - r.left) - v.x) / v.s / v.w, y = ((clientY - r.top) - v.y) / v.s / v.h;
    if (x < 0 || y < 0 || x > 1 || y > 1) return;
    p.segni[fotoScelta] = { x, y };
    rendiPunti(); rendiStriscia(); disegnaSegni();
  }
  $('togliSegno').onclick = () => { const p = punti[scelto]; if (p && fotoScelta) { delete p.segni[fotoScelta]; rendiPunti(); rendiStriscia(); disegnaSegni(); } };
  $('intera').onclick = adatta;
  // il ritocco fine: un pixel della foto vera alla volta, per chi segna col dito
  $('ritocco').addEventListener('click', e => {
    const n = e.target.dataset.n, p = punti[scelto];
    if (!n || !p || !p.segni[fotoScelta]) return;
    const f = info.foto.find(x => x.nome === fotoScelta) || {};
    const [dx, dy] = n.split(',').map(Number);
    const lungo = Math.max(f.larghezza || 4000, f.altezza || 3000), lato = Math.max(v.w, v.h);
    const s = p.segni[fotoScelta];
    s.x = Math.min(1, Math.max(0, s.x + dx / (v.w * lungo / lato))); s.y = Math.min(1, Math.max(0, s.y + dy / (v.h * lungo / lato)));
    disegnaSegni();
  });

  const dita = new Map();
  let mosso = 0, pizzico = 0;
  vista.addEventListener('pointerdown', e => {
    if (e.target.closest('#ritocco')) return;
    vista.setPointerCapture(e.pointerId);
    dita.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (dita.size === 1) mosso = 0;
    if (dita.size === 2) { const [a, b] = [...dita.values()]; pizzico = Math.hypot(a.x - b.x, a.y - b.y); mosso = 99; }
  });
  vista.addEventListener('pointermove', e => {
    const prima = dita.get(e.pointerId);
    if (!prima) return;
    const ora = { x: e.clientX, y: e.clientY };
    if (dita.size === 1) {
      v.x += ora.x - prima.x; v.y += ora.y - prima.y; mosso += Math.abs(ora.x - prima.x) + Math.abs(ora.y - prima.y);
      applica();
    }
    dita.set(e.pointerId, ora);
    if (dita.size === 2) {
      const [a, b] = [...dita.values()], d = Math.hypot(a.x - b.x, a.y - b.y), r = vista.getBoundingClientRect();
      if (pizzico > 0) zooma(d / pizzico, (a.x + b.x) / 2 - r.left, (a.y + b.y) / 2 - r.top);
      pizzico = d;
    }
  });
  const su = e => {
    if (!dita.has(e.pointerId)) return;
    const solo = dita.size === 1;
    dita.delete(e.pointerId);
    if (solo && mosso < 6 && e.type === 'pointerup') segna(e.clientX, e.clientY);     // un tocco, non un trascinamento
  };
  vista.addEventListener('pointerup', su);
  vista.addEventListener('pointercancel', su);
  vista.addEventListener('wheel', e => {
    e.preventDefault();
    const r = vista.getBoundingClientRect();
    zooma(Math.exp(-e.deltaY * 0.0015), e.clientX - r.left, e.clientY - r.top);
  }, { passive: false });
  window.addEventListener('resize', () => { if (fotoScelta && v.s * v.w < vista.clientWidth * 1.05) adatta(); });

  // ---------------------------------------------------------------- salvare
  function problemi() {
    const out = [];
    const segnati = punti.filter(p => Object.keys(p.segni).length > 0);
    segnati.forEach(p => {
      if (p.est == null || p.nord == null || p.quota == null) out.push(t('senzaCoordinate', p.nome));
      else if (Object.keys(p.segni).length < 2) out.push(t('servonoDue', p.nome));
    });
    if (segnati.length < 3) out.unshift(t('servonoTre'));
    return out;
  }
  function riepiloga() {
    const segni = punti.reduce((s, p) => s + Object.keys(p.segni).length, 0);
    const guai = problemi();
    const note = avvisiFile.map(a => t('avv_' + a)).concat(info && info.targetAutomatici ? [t('automatici')] : [], info && info.motore === 'odm' ? [t('odm')] : []);
    $('riepilogo').innerHTML = t('riepilogo', punti.length, segni) +
      (guai.length ? guai.map(g => `<div class="avviso">⚠ ${g}</div>`).join('') : `<div class="bene">✓ ${t('pronto')}</div>`) +
      note.map(n => `<div class="nota">${n}</div>`).join('');
    const pronti = punti.some(p => Object.keys(p.segni).length && p.est != null && p.nord != null && p.quota != null);
    $('salva').disabled = $('elabora').disabled = $('salvaQui').disabled = !pronti;
  }
  function corpo() {
    const points = [];
    punti.forEach(p => {
      if (p.est == null || p.nord == null || p.quota == null) return;
      Object.entries(p.segni).forEach(([photo, s]) => points.push({ photo, x: s.x, y: s.y, east: p.est, north: p.nord, alt: p.quota, name: p.nome }));
    });
    return { crs: $('crs').value.trim() || 'EPSG:4326', points };
  }
  async function salva() {
    const c = corpo();
    const r = await manda(`/api/sessions/${sessione}/gcp-points`, c, 'PUT');
    return r.gcpLines;
  }
  $('salva').onclick = $('salvaQui').onclick = async () => {
    try {
      const quanti = await salva();
      messaggio(t('salvato', quanti));
      $('nomeFoto').textContent = `✓ ${t('salvato', quanti).split('.')[0]}`;          // sul telefono il messaggio sta fuori vista
      setTimeout(() => { if (fotoScelta) $('nomeFoto').textContent = fotoScelta; }, 2500);
    } catch (e) { messaggio(t('errore', e.message), true); $('nomeFoto').textContent = t('errore', e.message); }
  };
  $('elabora').onclick = async () => {
    try {
      await salva();
      await manda(`/api/sessions/${sessione}/finish`, { expectedPhotoCount: info.foto.length });
      messaggio(t('inCoda'));
    } catch (e) { messaggio(t('errore', e.message), true); }
  };
  $('svuota').onclick = async () => {
    try {
      await manda(`/api/sessions/${sessione}/gcp-points`, { crs: $('crs').value, points: [] }, 'PUT');
      punti.forEach(p => { p.segni = {}; });
      rendiPunti(); rendiStriscia(); disegnaSegni(); messaggio(t('tolti'));
    } catch (e) { messaggio(t('errore', e.message), true); }
  };

  // ---------------------------------------------------------------- avvio
  async function apriSessione(id) {
    sessione = id;
    info = await api(`/api/sessions/${id}/foto`);
    $('nomeSessione').textContent = info.nome || id;
    punti = []; scelto = -1; fotoScelta = null; avvisiFile = [];
    $('daiTarget').hidden = !(info.misurati && info.misurati.punti && info.misurati.punti.length);
    // i GCP già salvati tornano come erano: raggruppati per coordinate, col loro nome se c'era
    if (info.gcp && info.gcp.points && info.gcp.points.length) {
      $('crs').value = info.gcp.crs || 'EPSG:4326';
      info.gcp.points.forEach(g => {
        let p = punti.find(x => x.est === g.east && x.nord === g.north && x.quota === g.alt);
        if (!p) { p = { nome: g.name || `GCP ${punti.length + 1}`, est: g.east, nord: g.north, quota: g.alt, lat: null, lon: null, segni: {} }; punti.push(p); }
        p.segni[g.photo] = { x: g.x, y: g.y };
      });
      for (const p of punti) await posizionaPunto(p);
      scelto = 0;
    }
    rendiPunti(); rendiStriscia(); disegnaSegni();
    if (info.foto.length) apriFoto((punti[0] && Object.keys(punti[0].segni)[0]) || info.foto[0].nome);
  }
  /** La scelta della sessione, in grande: aperta dal computer la pagina non sa su quale lavorare, e un
   *  menu piccolo in un angolo non lo vedeva nessuno («non mi compaiono le foto», 2026-09-21). */
  async function mostraScelta(inGrande = true) {
    if (inGrande) { document.body.classList.add('senza-sessione'); $('scelta').hidden = false; }
    const elenco = await api('/api/sessions');
    const sessioni = Array.isArray(elenco) ? elenco : (elenco.sessions || []);
    const pulito = x => String(x ?? '').replace(/</g, '&lt;');
    $('elencoSessioni').innerHTML = sessioni.length ? sessioni.map(x =>
      `<button data-id="${x.id}"><b>${pulito(x.name || x.id)}</b><span>${t('sessioneRiga', x.photoCount ?? 0,
        t('st_' + (x.status || 'created')), pulito(x.device || (x.createdAt || '').slice(0, 10)))}</span></button>`).join('')
      : `<p class="avviso">${t('nessunaSessione')}</p>`;
    const sel = $('sessioni');
    sel.innerHTML = `<option value="">${t('scegliSessione')}</option>` +
      sessioni.map(x => `<option value="${x.id}">${pulito(x.name || x.id)} · ${x.photoCount ?? 0} foto</option>`).join('');
    sel.hidden = !sessioni.length;
  }
  async function scegli(id) {
    if (!id) return;
    try {
      await apriSessione(id);
      $('scelta').hidden = true;
      document.body.classList.remove('senza-sessione');
      // l'indirizzo ricorda la sessione: ricaricando la pagina si resta dov'era
      history.replaceState(null, '', location.pathname + '?sessione=' + encodeURIComponent(id));
      $('sessioni').value = id;
    } catch (e) { messaggio(t('errore', e.message), true); }
  }
  $('elencoSessioni').addEventListener('click', e => { const b = e.target.closest('button[data-id]'); if (b) scegli(b.dataset.id); });
  $('sessioni').onchange = () => scegli($('sessioni').value);
  (async () => {
    try {
      if (sessione) {
        await apriSessione(sessione);
        mostraScelta(false).then(() => { $('sessioni').value = sessione; }).catch(() => {});      // solo il menu, per cambiare
        return;
      }
      await mostraScelta();
      riepiloga();
    } catch (e) { messaggio(t('errore', e.message), true); }
  })();
})();
