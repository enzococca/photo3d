/* Il pianificatore di volo: blocchi (griglie, anelli, percorsi) disegnati sulla mappa, numeri
 * calcolati dal server (stessa logica dell'app Android), file KML/GeoJSON/KMZ e piani salvati
 * sul server, da cui l'app Android li scarica. Niente framework: DOM e fetch. */
(() => {
  'use strict';

  // ---------------------------------------------------------------- lingua
  const IT = navigator.language && navigator.language.toLowerCase().startsWith('it');
  const T = {
    titolo: ['Piano di volo', 'Flight plan'], salva: ['Salva sul server', 'Save on the server'],
    nuovo: ['Nuovo', 'New'], nuovoTitolo: ['Ricomincia da un piano vuoto', 'Start again from an empty plan'],
    confermaNuovo: ['Ricominciare da zero? Il piano sullo schermo va perso se non è salvato sul server.', 'Start from scratch? The plan on screen is lost unless it is saved on the server.'],
    pianoNuovo: ['Piano nuovo: aggiungi una griglia, un anello o un percorso.', 'New plan: add a grid, an orbit or a route.'],
    pianiSalvati: ['Piani salvati sul server…', 'Plans saved on the server…'], apri: ['Apri', 'Open'],
    elimina: ['Elimina', 'Delete'], camera: ['Drone / camera', 'Drone / camera'],
    minutiBatteria: ['Minuti per batteria', 'Minutes per battery'],
    importa: ['Importa KML / KMZ / GeoJSON', 'Import KML / KMZ / GeoJSON'], esporta: ['Esporta:', 'Export:'],
    kmzZip: ['KMZ per DJI (zip)', 'KMZ for DJI (zip)'], blocchi: ['Blocchi', 'Blocks'],
    piuGriglia: ['+ Griglia', '+ Grid'], piuAnello: ['+ Anello', '+ Orbit'],
    nomePiano: ['Nome del piano (es. Tell Tuqan)', 'Plan name (e.g. Tell Tuqan)'], vai: ['Vai a: lat, lon', 'Go to: lat, lon'],
    pie: ['I file KMZ sono scritti come li scrive DJI Fly per il Mini 4 Pro. Sul telefono: Photo3D → Drone → Importa piano, oppure scaricali dal server.',
          'KMZ files are written the way DJI Fly writes them for the Mini 4 Pro. On the phone: Photo3D → Drone → Import plan, or fetch them from the server.'],
    griglia: ['griglia', 'grid'], anello: ['anello', 'orbit'], percorso: ['percorso', 'route'],
    quota: ['Quota (m)', 'Altitude (m)'], inclinazione: ['Camera (°)', 'Camera (°)'], avanti: ['Sovrapp. avanti %', 'Front overlap %'],
    lato: ['Sovrapp. laterale %', 'Side overlap %'], orientamento: ['Direzione strisciate (°)', 'Strip direction (°)'],
    raggio: ['Raggio (m)', 'Radius (m)'], velocita: ['Velocità (m/s)', 'Speed (m/s)'], modo: ['Scatto', 'Shooting'],
    intervallo: ['a intervallo', 'timed'], perPunto: ['uno per punto', 'one per point'],
    disegna: ['Disegna l’area', 'Draw the area'], fine: ['Fine', 'Done'], cancella: ['Cancella l’area', 'Clear the area'],
    centro: ['Centro sulla mappa', 'Centre on the map'], duplica: ['Duplica', 'Duplicate'], togli: ['Togli', 'Remove'],
    istruzioneArea: ['Clicca sulla mappa gli angoli dell’area, poi «Fine». I punti si trascinano.', 'Click the corners of the area on the map, then “Done”. Points can be dragged.'],
    istruzioneCentro: ['Clicca sulla mappa il centro dell’anello.', 'Click the centre of the orbit on the map.'],
    scatti: ['scatti', 'shots'], min: ['min', 'min'], batterie: ['batterie', 'batteries'], tratte: ['tratte', 'legs'],
    waypoint: ['waypoint', 'waypoints'], ogni: ['Scatto ogni %1 s a %2 m/s, una foto ogni %3 m', 'A shot every %1 s at %2 m/s, one photo every %3 m'],
    unoPerPunto: ['Uno scatto per punto a %1 m/s', 'One shot per point at %1 m/s'],
    quota_oltre_120: ['Quota sopra i 120 m dal terreno: oltre il limite normativo.', 'Altitude above 120 m AGL: over the legal ceiling.'],
    velocita_ridotta: ['La camera non scatta più spesso: velocità ridotta.', 'The camera cannot shoot faster: speed reduced.'],
    piu_tratte: ['Non sta in una batteria: diviso in più tratte.', 'Does not fit one battery: split into legs.'],
    punti_pochi: ['Disegna l’area: servono almeno tre angoli.', 'Draw the area: at least three corners.'],
    totale: ['Totale: %1 scatti · %2 min · %3 batterie · %4 km · %5 tratte', 'Total: %1 shots · %2 min · %3 batteries · %4 km · %5 legs'],
    salvato: ['Piano salvato: %1', 'Plan saved: %1'], eliminato: ['Piano eliminato', 'Plan deleted'],
    importato: ['Letti %1 percorsi e %2 aree da %3', 'Read %1 routes and %2 areas from %3'],
    vuoto: ['Nel file non c’è nessuna traccia né area', 'No track or area in the file'],
    serveNome: ['Dai un nome al piano prima di salvarlo', 'Give the plan a name before saving'],
    confermaElimina: ['Eliminare il piano «%1» dal server?', 'Delete plan “%1” from the server?'],
    errore: ['Errore: %1', 'Error: %1'], calcolo: ['Calcolo…', 'Computing…'],
    nuovaGriglia: ['Griglia', 'Grid'], nuovoAnello: ['Anello', 'Orbit'], area: ['Area', 'Area'],
    spento: ['spento: non vola, non conta, non si esporta', 'off: not flown, not counted, not exported'],
    piuPercorso: ['+ Percorso a mano', '+ Route by hand'], nuovoPercorso: ['Percorso', 'Route'],
    disegnaPunti: ['Disegna i punti', 'Draw the points'], cancellaPunti: ['Cancella i punti', 'Clear the points'],
    chiuso: ['Chiudi ad anello', 'Close into a loop'], versoCentro: ['Muso verso il centro', 'Nose toward the centre'],
    mira: ['Punto di mira sulla mappa', 'Aim point on the map'], togliMira: ['Togli la mira', 'Remove the aim point'],
    istruzionePunti: ['Clicca sulla mappa i punti del percorso nell’ordine di volo, poi «Fine». I punti si trascinano, col tasto destro si tolgono.',
                      'Click the route points on the map in flight order, then “Done”. Points can be dragged; right-click removes them.'],
    istruzioneMira: ['Clicca sulla mappa il punto verso cui deve guardare la camera.', 'Click the point the camera must look at.'],
    accendi: ['Acceso: vola, conta nei totali, finisce nei file', 'On: flown, counted in the totals, written to the files'],
    coordinateNo: ['Scrivi «lat, lon», per esempio 35.8277, 36.9588', 'Type “lat, lon”, for example 35.8277, 36.9588'],
  };
  const t = (k, ...a) => { let s = (T[k] || [k, k])[IT ? 0 : 1]; a.forEach((v, i) => { s = s.replace('%' + (i + 1), v); }); return s; };
  document.querySelectorAll('[data-t]').forEach(el => { el.textContent = t(el.dataset.t); });
  document.querySelectorAll('[data-ph]').forEach(el => { el.placeholder = t(el.dataset.ph); });
  document.documentElement.lang = IT ? 'it' : 'en';

  // ---------------------------------------------------------------- token e fetch
  const params = new URLSearchParams(location.search);
  if (params.get('token')) {
    sessionStorage.setItem('photo3d.token', params.get('token'));
    history.replaceState(null, '', location.pathname);
  }
  const token = sessionStorage.getItem('photo3d.token') || '';
  async function api(percorso, opzioni = {}) {
    const intestazioni = Object.assign({}, opzioni.headers || {});
    if (token) intestazioni['X-Photo3D-Token'] = token;
    const r = await fetch(percorso, Object.assign({}, opzioni, { headers: intestazioni }));
    if (!r.ok) {
      let dettaglio = r.statusText;
      try { dettaglio = (await r.json()).detail || dettaglio; } catch (e) { /* non era JSON */ }
      throw new Error(dettaglio);
    }
    return r;
  }
  const json = async (percorso, corpo, metodo = 'POST') =>
    (await api(percorso, { method: metodo, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(corpo) })).json();

  // ---------------------------------------------------------------- stato
  const COLORI = ['#e53935', '#1e88e5', '#43a047', '#fb8c00', '#8e24aa', '#00acc1', '#6d4c41', '#c0ca33'];
  const $ = id => document.getElementById(id);
  let piano = { nome: '', camera: 'mini4pro', alta: false, minutiBatteria: 18, blocchi: [] };
  let risultato = null;
  let scelto = -1;
  let modoMappa = null;          // {tipo: 'area'|'centro', i}
  let camere = [];
  try { const bozza = JSON.parse(localStorage.getItem('photo3d.piano.bozza') || 'null'); if (bozza && bozza.blocchi) piano = bozza; } catch (e) { /* bozza rotta */ }

  const acceso = b => b.attivo !== false;
  const messaggio = (testo, errore = false) => { const m = $('messaggio'); m.textContent = testo || ''; m.classList.toggle('errore', !!errore); };
  const num = (x, d = 1) => (Math.round(x * 10 ** d) / 10 ** d).toLocaleString(IT ? 'it-IT' : 'en-GB');

  // ---------------------------------------------------------------- mappa
  const mappa = L.map('mappa', { zoomControl: true });
  const satellite = L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',
    { maxZoom: 20, attribution: '© Esri, Maxar, Earthstar Geographics' });
  const strade = L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', { maxZoom: 19, attribution: '© OpenStreetMap' });
  satellite.addTo(mappa);
  L.control.layers({ 'Satellite': satellite, 'OpenStreetMap': strade }).addTo(mappa);
  L.control.scale({ imperial: false }).addTo(mappa);
  const livello = L.layerGroup().addTo(mappa);          // tutto quel che si ridisegna
  const vertici = L.layerGroup().addTo(mappa);          // i punti trascinabili del blocco scelto
  try {
    const v = JSON.parse(localStorage.getItem('photo3d.piano.vista') || 'null');
    if (v) mappa.setView([v.lat, v.lon], v.zoom); else mappa.setView([41.9, 12.5], 5);
  } catch (e) { mappa.setView([41.9, 12.5], 5); }
  mappa.on('moveend', () => {
    const c = mappa.getCenter();
    localStorage.setItem('photo3d.piano.vista', JSON.stringify({ lat: c.lat, lon: c.lng, zoom: mappa.getZoom() }));
  });
  mappa.on('click', e => {
    if (!modoMappa) return;
    const b = piano.blocchi[modoMappa.i];
    if (!b) { modoMappa = null; return; }
    if (modoMappa.tipo === 'area') { b.area = b.area || []; b.area.push([e.latlng.lat, e.latlng.lng]); }
    else if (modoMappa.tipo === 'punti') { b.punti = b.punti || []; b.punti.push([e.latlng.lat, e.latlng.lng]); }
    else if (modoMappa.tipo === 'centro') { b.centro = [e.latlng.lat, e.latlng.lng]; modoMappa = null; istruzione(); rendi(); }
    else if (modoMappa.tipo === 'mira') { b.poi = [e.latlng.lat, e.latlng.lng]; modoMappa = null; istruzione(); rendi(); }
    ricalcola();
  });

  function istruzione() {
    const p = $('istruzione');
    if (!modoMappa) { p.hidden = true; return; }
    p.hidden = false;
    p.textContent = { area: t('istruzioneArea'), centro: t('istruzioneCentro'), punti: t('istruzionePunti'), mira: t('istruzioneMira') }[modoMappa.tipo];
  }

  function disegna() {
    livello.clearLayers();
    vertici.clearLayers();
    piano.blocchi.forEach((b, i) => {
      const colore = COLORI[i % COLORI.length];
      const r = risultato && risultato.blocchi[i];
      const alfa = acceso(b) ? 1 : 0.3;                 // un blocco spento resta visibile, ma sbiadito
      if (b.tipo === 'griglia' && b.area && b.area.length >= 2) {
        (b.area.length >= 3 ? L.polygon(b.area, { color: colore, weight: 2, opacity: alfa, fillOpacity: 0.08 * alfa })
                            : L.polyline(b.area, { color: colore, weight: 2, opacity: alfa })).addTo(livello);
      }
      if (b.tipo === 'anello' && b.centro) {
        L.circleMarker(b.centro, { radius: 6, color: colore, opacity: alfa, fillColor: '#fff', fillOpacity: alfa }).addTo(livello);
      }
      if (b.tipo === 'percorso' && b.punti && b.punti.length >= 1 && !(r && r.punti && r.punti.length >= 2)) {
        // mentre si disegna il server non ha ancora una rotta: si mostra quel che c'è
        if (b.punti.length >= 2) L.polyline(b.punti, { color: colore, weight: 2, opacity: alfa, dashArray: '4 4' }).addTo(livello);
        L.circleMarker(b.punti[0], { radius: 4, color: colore, fillColor: colore, fillOpacity: alfa }).addTo(livello);
      }
      if (r && r.punti && r.punti.length >= 2) {
        const tratte = r.tratte && r.tratte.length > 1 ? r.tratte : [{ da: 0, a: r.punti.length - 1 }];
        tratte.forEach((tr, k) => {
          L.polyline(r.punti.slice(tr.da, tr.a + 1), { color: colore, weight: i === scelto ? 4 : 2.5,
            opacity: 0.9 * alfa, dashArray: !acceso(b) ? '3 6' : (k % 2 ? '8 6' : null) }).addTo(livello)
            .bindTooltip(`${b.nome || t(b.tipo)}${tratte.length > 1 ? ` · ${t('tratte')} ${tr.numero || k + 1}` : ''}`, { sticky: true });
        });
        L.circleMarker(r.punti[0], { radius: 4, color: colore, opacity: alfa, fillColor: colore, fillOpacity: alfa }).addTo(livello);
      }
      if (r && r.poi) L.circleMarker(r.poi, { radius: 5, color: '#ff9800', opacity: alfa, fillColor: '#ff9800', fillOpacity: alfa }).addTo(livello);
      // i punti del blocco scelto si trascinano
      if (i === scelto) {
        if (b.tipo === 'griglia' && b.area) {
          b.area.forEach((p, k) => {
            const m = L.marker(p, { draggable: true, icon: pallino(colore) }).addTo(vertici);
            m.on('dragend', () => { b.area[k] = [m.getLatLng().lat, m.getLatLng().lng]; ricalcola(); });
            m.on('contextmenu', () => { b.area.splice(k, 1); ricalcola(); });
          });
        }
        if (b.tipo === 'anello' && b.centro) {
          const m = L.marker(b.centro, { draggable: true, icon: pallino(colore) }).addTo(vertici);
          m.on('dragend', () => { b.centro = [m.getLatLng().lat, m.getLatLng().lng]; ricalcola(); });
        }
        if (b.tipo === 'percorso' && b.punti) {
          b.punti.forEach((p, k) => {
            const m = L.marker(p, { draggable: true, icon: pallino(colore) }).addTo(vertici);
            m.on('dragend', () => { b.punti[k] = [m.getLatLng().lat, m.getLatLng().lng]; ricalcola(); });
            m.on('contextmenu', () => { b.punti.splice(k, 1); ricalcola(); });
          });
          if (b.poi) {
            const m = L.marker(b.poi, { draggable: true, icon: pallino('#ff9800') }).addTo(vertici);
            m.on('dragend', () => { b.poi = [m.getLatLng().lat, m.getLatLng().lng]; ricalcola(); });
          }
        }
      }
    });
  }
  const pallino = colore => L.divIcon({ className: '', iconSize: [14, 14], iconAnchor: [7, 7],
    html: `<div style="width:14px;height:14px;border-radius:50%;background:${colore};border:2px solid #fff;box-shadow:0 0 2px #000"></div>` });

  function inquadra() {
    const punti = [];
    piano.blocchi.forEach(b => { (b.area || []).forEach(p => punti.push(p)); if (b.centro) punti.push(b.centro); (b.punti || []).forEach(p => punti.push(p)); });
    if (punti.length) mappa.fitBounds(L.latLngBounds(punti).pad(0.2));
  }

  // ---------------------------------------------------------------- blocchi
  function nuovoBlocco(tipo) {
    const n = piano.blocchi.length + 1;
    const c = mappa.getCenter();
    const base = { tipo, nome: `${tipo === 'anello' ? t('nuovoAnello') : t('nuovaGriglia')} ${n}`, quota: tipo === 'anello' ? 75 : 60,
                   inclinazione: tipo === 'anello' ? -35 : -90, avanti: 80, lato: 65, velocita: 5, modo: 'intervallo' };
    if (tipo === 'griglia') { base.orientamento = 0; base.area = []; modoMappa = { tipo: 'area', i: piano.blocchi.length }; }
    if (tipo === 'anello') { base.centro = [c.lat, c.lng]; base.raggio = 150; }
    if (tipo === 'percorso') { base.nome = `${t('nuovoPercorso')} ${n}`; base.inclinazione = -45; base.punti = []; base.poi = null; base.chiuso = false; base.versoCentro = false; modoMappa = { tipo: 'punti', i: piano.blocchi.length }; }
    piano.blocchi.push(base);
    scelto = piano.blocchi.length - 1;
    istruzione();
    rendi();
    ricalcola();
  }

  function campo(i, nome, etichetta, attributi) {
    return `<label><span>${etichetta}</span><input type="number" data-i="${i}" data-campo="${nome}" value="${piano.blocchi[i][nome] ?? ''}" ${attributi}></label>`;
  }

  function rendi() {
    const cont = $('blocchi');
    cont.innerHTML = piano.blocchi.map((b, i) => {
      const colore = COLORI[i % COLORI.length];
      let campi = campo(i, 'quota', t('quota'), 'min="5" max="500" step="5"') +
                  campo(i, 'inclinazione', t('inclinazione'), 'min="-90" max="0" step="5"') +
                  campo(i, 'velocita', t('velocita'), 'min="0.5" max="15" step="0.5"') +
                  campo(i, 'avanti', t('avanti'), 'min="30" max="95" step="5"');
      if (b.tipo === 'griglia') campi += campo(i, 'lato', t('lato'), 'min="30" max="95" step="5"') +
                                         campo(i, 'orientamento', t('orientamento'), 'min="0" max="179" step="5"');
      if (b.tipo === 'anello') campi += campo(i, 'raggio', t('raggio'), 'min="10" max="2000" step="10"');
      if (b.tipo === 'percorso') campi += `<label class="spunta dentro"><input type="checkbox" data-i="${i}" data-campo="chiuso" ${b.chiuso ? 'checked' : ''}><span>${t('chiuso')}</span></label>
                                          <label class="spunta dentro"><input type="checkbox" data-i="${i}" data-campo="versoCentro" ${b.versoCentro ? 'checked' : ''} ${b.poi ? 'disabled' : ''}><span>${t('versoCentro')}</span></label>`;
      campi += `<label><span>${t('modo')}</span><select data-i="${i}" data-campo="modo">
                  <option value="intervallo" ${b.modo !== 'per_punto' ? 'selected' : ''}>${t('intervallo')}</option>
                  <option value="per_punto" ${b.modo === 'per_punto' ? 'selected' : ''}>${t('perPunto')}</option></select></label>`;
      let azioni = '';
      if (b.tipo === 'griglia') {
        const attivo = modoMappa && modoMappa.tipo === 'area' && modoMappa.i === i;
        azioni += `<button data-az="area" data-i="${i}" class="${attivo ? 'attivo' : ''}">${attivo ? t('fine') : t('disegna')}</button>
                   <button data-az="cancella" data-i="${i}">${t('cancella')}</button>`;
      }
      if (b.tipo === 'anello') azioni += `<button data-az="centro" data-i="${i}">${t('centro')}</button>`;
      if (b.tipo === 'percorso') {
        const attivo = modoMappa && modoMappa.tipo === 'punti' && modoMappa.i === i;
        azioni += `<button data-az="punti" data-i="${i}" class="${attivo ? 'attivo' : ''}">${attivo ? t('fine') : t('disegnaPunti')}</button>
                   <button data-az="cancellaPunti" data-i="${i}">${t('cancellaPunti')}</button>
                   <button data-az="mira" data-i="${i}">${t('mira')}</button>
                   ${b.poi ? `<button data-az="togliMira" data-i="${i}">${t('togliMira')}</button>` : ''}`;
      }
      azioni += `<button data-az="duplica" data-i="${i}">${t('duplica')}</button><button data-az="togli" data-i="${i}" class="pericolo">${t('togli')}</button>`;
      return `<div class="blocco ${i === scelto ? 'scelto' : ''} ${acceso(b) ? '' : 'spento'}" data-i="${i}" style="--colore:${colore}">
        <div class="testa"><input type="checkbox" class="interruttore" data-i="${i}" data-campo="attivo" ${acceso(b) ? 'checked' : ''} title="${t(acceso(b) ? 'accendi' : 'spento')}"><span class="tipo">${t(b.tipo)}</span><input type="text" data-i="${i}" data-campo="nome" value="${(b.nome || '').replace(/"/g, '&quot;')}"></div>
        <div class="campi">${campi}</div>
        <div class="azioni">${azioni}</div>
        <p class="stats" data-stats="${i}"></p>
      </div>`;
    }).join('');
    mostraNumeri();
  }

  function mostraNumeri() {
    if (!risultato) return;
    risultato.blocchi.forEach((r, i) => {
      const p = document.querySelector(`[data-stats="${i}"]`);
      if (!p) return;
      const riga1 = `≈ <b>${r.scatti}</b> ${t('scatti')} · <b>${num(r.minuti, 0)}</b> ${t('min')} · <b>${num(r.batterie)}</b> ${t('batterie')} · ${r.tratte.length} ${t('tratte')} · GSD <b>${num(r.gsdCm, 2)}</b> cm/px · ${r.waypoint} ${t('waypoint')}`;
      const riga2 = r.intervallo ? t('ogni', num(r.intervallo, 0), num(r.velocitaEffettiva), num(r.passo, 0)) : t('unoPerPunto', num(r.velocitaEffettiva));
      const avvisi = (r.avvisi || []).map(a => `<div class="avviso">⚠ ${t(a)}</div>`).join('');
      const spento = r.attivo === false ? `<div class="spento-riga">⏻ ${t('spento')}</div>` : '';
      p.innerHTML = `${riga1}<br>${riga2}${avvisi}${spento}`;
    });
    const tot = risultato.totale;
    $('totale').textContent = piano.blocchi.length ? t('totale', tot.scatti, num(tot.minuti, 0), num(tot.batterie), num(tot.km), tot.tratte) : '';
  }

  let attesa = null;
  function ricalcola() {
    localStorage.setItem('photo3d.piano.bozza', JSON.stringify(piano));
    disegna();
    clearTimeout(attesa);
    attesa = setTimeout(async () => {
      try {
        risultato = await json('/api/piano/calcola', piano);
        messaggio('');
        mostraNumeri();
        disegna();
      } catch (e) { messaggio(t('errore', e.message), true); }
    }, 250);
  }

  // eventi dei blocchi: campi e azioni
  $('blocchi').addEventListener('input', e => {
    const i = +e.target.dataset.i, campo = e.target.dataset.campo;
    if (isNaN(i) || !campo) return;
    const b = piano.blocchi[i];
    if (e.target.type === 'checkbox') {
      b[campo] = e.target.checked;
      if (campo === 'attivo') {
        e.target.closest('.blocco').classList.toggle('spento', !e.target.checked);
        e.target.title = t(e.target.checked ? 'accendi' : 'spento');
      }
    } else {
      b[campo] = e.target.type === 'number' ? parseFloat(e.target.value) : e.target.value;
      if (e.target.type === 'number' && isNaN(b[campo])) return;
    }
    ricalcola();
  });
  $('blocchi').addEventListener('click', e => {
    const card = e.target.closest('.blocco');
    if (card && +card.dataset.i !== scelto) { scelto = +card.dataset.i; rendi(); disegna(); }
    const az = e.target.dataset.az;
    if (!az) return;
    const i = +e.target.dataset.i, b = piano.blocchi[i];
    if (az === 'area') { modoMappa = (modoMappa && modoMappa.i === i) ? null : { tipo: 'area', i }; }
    if (az === 'cancella') { b.area = []; modoMappa = { tipo: 'area', i }; }
    if (az === 'centro') { modoMappa = { tipo: 'centro', i }; }
    if (az === 'punti') { modoMappa = (modoMappa && modoMappa.tipo === 'punti' && modoMappa.i === i) ? null : { tipo: 'punti', i }; }
    if (az === 'cancellaPunti') { b.punti = []; modoMappa = { tipo: 'punti', i }; }
    if (az === 'mira') { modoMappa = { tipo: 'mira', i }; }
    if (az === 'togliMira') { b.poi = null; }
    if (az === 'duplica') { piano.blocchi.splice(i + 1, 0, JSON.parse(JSON.stringify(Object.assign({}, b, { nome: b.nome + ' 2' })))); scelto = i + 1; }
    if (az === 'togli') { piano.blocchi.splice(i, 1); scelto = Math.min(scelto, piano.blocchi.length - 1); modoMappa = null; }
    istruzione();
    rendi();
    ricalcola();
  });
  $('piuGriglia').onclick = () => nuovoBlocco('griglia');
  $('piuAnello').onclick = () => nuovoBlocco('anello');
  $('piuPercorso').onclick = () => nuovoBlocco('percorso');

  // ---------------------------------------------------------------- testa: nome, camera, batteria
  $('nome').value = piano.nome || '';
  $('nome').oninput = () => { piano.nome = $('nome').value; ricalcola(); };
  $('minuti').value = piano.minutiBatteria;
  $('minuti').oninput = () => { piano.minutiBatteria = parseFloat($('minuti').value) || 18; ricalcola(); };
  $('alta').checked = !!piano.alta;
  $('alta').onchange = () => { piano.alta = $('alta').checked; ricalcola(); };
  $('camera').onchange = () => { piano.camera = $('camera').value; const c = camere.find(x => x.id === piano.camera); $('alta').disabled = !(c && c.altaRisoluzione); ricalcola(); };
  $('vai').addEventListener('keydown', e => {
    if (e.key !== 'Enter') return;
    const m = $('vai').value.match(/(-?\d+(?:[.,]\d+)?)\s*[,; ]\s*(-?\d+(?:[.,]\d+)?)/);
    if (!m) { messaggio(t('coordinateNo'), true); return; }
    mappa.setView([parseFloat(m[1].replace(',', '.')), parseFloat(m[2].replace(',', '.'))], 16);
    messaggio('');
  });

  // ---------------------------------------------------------------- file: importa ed esporta
  $('importa').onclick = () => $('file').click();
  $('file').onchange = async () => {
    const f = $('file').files[0];
    if (!f) return;
    try {
      const q = new URLSearchParams({ nome: f.name, camera: piano.camera, avanti: 80, alta: piano.alta ? 'true' : 'false', quota: 60 });
      const letto = await (await api('/api/piano/importa?' + q, { method: 'POST', body: await f.arrayBuffer(),
                                      headers: { 'Content-Type': 'application/octet-stream' } })).json();
      if (!letto.percorsi.length && !letto.aree.length) { messaggio(t('vuoto'), true); return; }
      letto.aree.forEach((area, k) => piano.blocchi.push({ tipo: 'griglia', nome: `${t('area')} ${k + 1}`, area, quota: 60,
        inclinazione: -90, avanti: 80, lato: 65, orientamento: 0, velocita: 5, modo: 'intervallo' }));
      letto.percorsi.forEach(p => piano.blocchi.push({ tipo: 'percorso', nome: p.nome, punti: p.punti, poi: p.poi, chiuso: false, versoCentro: false,
        quota: p.quota, inclinazione: p.inclinazione, avanti: 80, velocita: p.velocita, modo: 'intervallo' }));
      if (!piano.nome) { piano.nome = f.name.replace(/\.[^.]+$/, ''); $('nome').value = piano.nome; }
      scelto = piano.blocchi.length - 1;
      modoMappa = null; istruzione();
      rendi(); ricalcola(); inquadra();
      messaggio(t('importato', letto.percorsi.length, letto.aree.length, f.name));
    } catch (e) { messaggio(t('errore', e.message), true); }
    $('file').value = '';
  };
  document.querySelectorAll('[data-esporta]').forEach(btn => {
    btn.onclick = async () => {
      try {
        const r = await api('/api/piano/esporta/' + btn.dataset.esporta, { method: 'POST',
          headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(piano) });
        const nome = (r.headers.get('Content-Disposition') || '').match(/filename="([^"]+)"/);
        const url = URL.createObjectURL(await r.blob());
        const a = Object.assign(document.createElement('a'), { href: url, download: nome ? nome[1] : 'piano' });
        document.body.appendChild(a); a.click(); a.remove();
        setTimeout(() => URL.revokeObjectURL(url), 2000);
      } catch (e) { messaggio(t('errore', e.message), true); }
    };
  });

  // ---------------------------------------------------------------- piani sul server
  async function elencaSalvati() {
    try {
      const voci = await (await api('/api/piani')).json();
      const sel = $('salvati');
      sel.innerHTML = `<option value="">${t('pianiSalvati')}</option>` +
        voci.map(v => `<option value="${v.id}">${v.nome} · ${v.blocchi} ${t('blocchi').toLowerCase()}${v.scatti ? ` · ${v.scatti} ${t('scatti')}` : ''}</option>`).join('');
    } catch (e) { messaggio(t('errore', e.message), true); }
  }
  // ricominciare da zero: la pagina altrimenti riapre sempre l'ultimo piano lasciato sullo schermo
  $('nuovo').title = t('nuovoTitolo');
  $('nuovo').onclick = () => {
    if (piano.blocchi.length && !confirm(t('confermaNuovo'))) return;
    piano = { nome: '', camera: piano.camera, alta: piano.alta, minutiBatteria: piano.minutiBatteria, blocchi: [] };
    risultato = null; scelto = -1; modoMappa = null; istruzione();
    $('nome').value = ''; $('salvati').value = '';
    rendi(); $('totale').textContent = ''; livello.clearLayers(); vertici.clearLayers();
    localStorage.setItem('photo3d.piano.bozza', JSON.stringify(piano));
    messaggio(t('pianoNuovo'));
  };
  $('salva').onclick = async () => {
    if (!piano.nome.trim()) { messaggio(t('serveNome'), true); $('nome').focus(); return; }
    try {
      const r = await json('/api/piani/' + encodeURIComponent(piano.nome.trim()), piano, 'PUT');
      messaggio(t('salvato', r.id));
      await elencaSalvati();
      $('salvati').value = r.id;
    } catch (e) { messaggio(t('errore', e.message), true); }
  };
  $('apri').onclick = async () => {
    const id = $('salvati').value;
    if (!id) return;
    try {
      piano = await (await api('/api/piani/' + encodeURIComponent(id))).json();
      delete piano.riassunto; delete piano.salvato;
      $('nome').value = piano.nome || ''; $('minuti').value = piano.minutiBatteria || 18;
      $('alta').checked = !!piano.alta; $('camera').value = piano.camera || 'mini4pro';
      scelto = piano.blocchi.length ? 0 : -1; modoMappa = null; istruzione();
      rendi(); ricalcola(); inquadra();
    } catch (e) { messaggio(t('errore', e.message), true); }
  };
  $('elimina').onclick = async () => {
    const id = $('salvati').value;
    if (!id || !confirm(t('confermaElimina', $('salvati').selectedOptions[0].textContent))) return;
    try { await api('/api/piani/' + encodeURIComponent(id), { method: 'DELETE' }); messaggio(t('eliminato')); await elencaSalvati(); }
    catch (e) { messaggio(t('errore', e.message), true); }
  };

  // ---------------------------------------------------------------- avvio
  (async () => {
    try {
      camere = await (await api('/api/piano/camere')).json();
      $('camera').innerHTML = camere.map(c => `<option value="${c.id}" ${c.id === piano.camera ? 'selected' : ''}>${c.nome}</option>`).join('');
      const c = camere.find(x => x.id === piano.camera);
      $('alta').disabled = !(c && c.altaRisoluzione);
    } catch (e) { messaggio(t('errore', e.message), true); }
    await elencaSalvati();
    scelto = piano.blocchi.length ? 0 : -1;
    rendi();
    ricalcola();
    if (piano.blocchi.length) inquadra();
  })();
})();
