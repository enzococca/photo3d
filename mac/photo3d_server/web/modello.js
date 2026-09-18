/* Il modello ricostruito, girabile col dito: mesh con la sua texture, e la nuvola di punti se la
 * si chiede. Gira dentro l'app Android (WebView) e in qualunque browser sulla rete di casa, così
 * il modello si guarda senza scaricare nulla. Niente framework: three.js e basta. */
(() => {
  'use strict';
  const IT = navigator.language && navigator.language.toLowerCase().startsWith('it');
  const T = {
    carico: ['Carico il modello… (%1 MB)', 'Loading the model… (%1 MB)'],
    preparo: ['Preparo il modello: su uno grande ci vuole qualche secondo…',
              'Preparing the model: a big one takes a few seconds…'],
    caricoNuvola: ['Scarico la nuvola di punti…', 'Downloading the point cloud…'],
    pronto: ['%1 facce · trascina per girare, due dita per ingrandire', '%1 faces · drag to rotate, pinch to zoom'],
    prontoNuvola: ['%1 punti · trascina per girare, due dita per ingrandire', '%1 points · drag to rotate, pinch to zoom'],
    nessunModello: ['Il modello non c’è ancora: finisci l’elaborazione sul computer.', 'No model yet: finish the processing on the computer.'],
    erroreNuvola: ['Nuvola non disponibile: %1', 'Point cloud not available: %1'],
    errore: ['Non si apre: %1', 'Cannot open it: %1'],
    ditoRuota: ['👆 Ruota', '👆 Rotate'], ditoSposta: ['👆 Sposta', '👆 Pan'],
    niente3d: ['Questo telefono non apre il 3D nel browser: scarica il modello e aprilo sul computer.',
               'This phone cannot show 3D in the browser: download the model and open it on the computer.'],
  };
  const t = (k, ...a) => { let s = (T[k] || [k, k])[IT ? 0 : 1]; a.forEach((v, i) => { s = s.replace('%' + (i + 1), v); }); return s; };
  const $ = id => document.getElementById(id);
  const params = new URLSearchParams(location.search);
  const sessione = params.get('sessione') || '';
  const token = params.get('token') || '';
  const nome = params.get('nome') || sessione;
  const coda = token ? `?token=${encodeURIComponent(token)}` : '';
  // I caricatori 3D chiedono da soli i file citati dentro l'.mtl (la texture!) e non sanno mettere
  // intestazioni: senza questo la texture tornava 401 e il modello si vedeva tutto nero.
  if (token) {
    THREE.DefaultLoadingManager.setURLModifier(url => {
      if (!url || url.startsWith('data:') || url.startsWith('blob:') || url.includes('token=')) return url;
      return url + (url.includes('?') ? '&' : '?') + 'token=' + encodeURIComponent(token);
    });
  }
  $('nome').textContent = nome;
  document.documentElement.lang = IT ? 'it' : 'en';

  const tela = $('tela');
  // senza WebGL (WebView vecchia, 3D disattivato) meglio dirlo che lasciare uno schermo nero
  let renderer;
  try {
    renderer = new THREE.WebGLRenderer({ canvas: tela, antialias: true });
  } catch (e) {
    $('messaggio').textContent = '';
    $('barraCarico').style.display = 'none';
    $('errore').textContent = t('niente3d');
    return;
  }
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  const scena = new THREE.Scene();
  let sfondoChiaro = true;
  scena.background = new THREE.Color(0xf2f2f2);
  const camera = new THREE.PerspectiveCamera(50, 1, 0.01, 5000);
  const controlli = new THREE.OrbitControls(camera, renderer.domElement);
  controlli.enableDamping = true;
  controlli.dampingFactor = 0.12;
  controlli.rotateSpeed = 0.5;          // col dito la rotazione di serie è nervosa
  controlli.zoomSpeed = 0.8;
  controlli.panSpeed = 0.8;
  controlli.screenSpacePanning = true;  // lo spostamento segue il dito, non il piano del terreno
  controlli.touches = { ONE: THREE.TOUCH.ROTATE, TWO: THREE.TOUCH.DOLLY_PAN };
  scena.add(new THREE.AmbientLight(0xffffff, 0.75));
  const sole = new THREE.DirectionalLight(0xffffff, 0.8);
  sole.position.set(1, 2, 1.5);
  scena.add(sole);

  let mesh = null, nuvola = null, mostraNuvola = false;
  const numero = n => n.toLocaleString(IT ? 'it-IT' : 'en-GB');
  const messaggio = (testo, frazione) => {
    $('messaggio').textContent = testo || '';
    $('barraCarico').style.visibility = frazione === null ? 'hidden' : 'visible';
    if (frazione != null) $('barraCarico').value = frazione;
  };
  const errore = testo => { $('errore').textContent = testo || ''; };

  function ridimensiona() {
    const l = window.innerWidth, h = window.innerHeight;
    renderer.setSize(l, h, false);
    camera.aspect = l / Math.max(h, 1);
    camera.updateProjectionMatrix();
  }
  window.addEventListener('resize', ridimensiona);

  // il modello arriva in metri ma può stare ovunque nello spazio: si centra e si inquadra tutto
  function inquadra(oggetto) {
    const scatola = new THREE.Box3().setFromObject(oggetto);
    const centro = scatola.getCenter(new THREE.Vector3());
    const misura = scatola.getSize(new THREE.Vector3()).length() || 1;
    oggetto.position.sub(centro);
    controlli.target.set(0, 0, 0);
    camera.position.set(misura * 0.6, misura * 0.5, misura * 0.8);
    camera.near = misura / 1000;
    camera.far = misura * 50;
    controlli.minDistance = misura / 50;      // più vicino di così si finisce dentro al modello
    controlli.maxDistance = misura * 8;       // più lontano si perde di vista
    camera.updateProjectionMatrix();
    controlli.update();
  }

  function facce(oggetto) {
    let n = 0;
    oggetto.traverse(o => { if (o.isMesh && o.geometry) {
      const g = o.geometry;
      n += g.index ? g.index.count / 3 : (g.attributes.position ? g.attributes.position.count / 3 : 0);
    } });
    return Math.round(n);
  }

  /**
   * I modelli di Metashape hanno due sorprese: l'.obj porta un colore per ogni vertice, che three.js
   * MOLTIPLICA per la texture (colori scuri per texture scura = modello quasi nero), e ogni tanto il
   * materiale resta senza texture. Qui si sistemano tutti e due, come fa il visore dell'iPhone.
   */
  function sistemaMateriali(oggetto, base) {
    const senzaTexture = [];
    oggetto.traverse(o => {
      if (!o.isMesh) return;
      const g = o.geometry;
      if (g && !g.attributes.normal) g.computeVertexNormals();
      const lista = Array.isArray(o.material) ? o.material : [o.material];
      lista.forEach(m => {
        if (!m) return;
        m.side = THREE.DoubleSide;
        if (m.color && m.color.getHex() === 0x000000) m.color.setHex(0xffffff);
        // con la texture i colori per vertice si spengono: moltiplicati insieme fanno buio
        m.vertexColors = !m.map && !!(g && g.attributes.color);
        m.needsUpdate = true;
        if (!m.map) senzaTexture.push(m);
      });
    });
    if (!senzaTexture.length) return;
    // Il materiale non cita nessuna texture: si prova quella che Metashape scrive sempre, e la si
    // mette solo quando è ARRIVATA. Una texture assegnata e mai caricata rende il modello nero:
    // è così che il cubo di prova veniva una sagoma nera.
    new THREE.TextureLoader().load(base + 'model.jpg', tex => {
      senzaTexture.forEach(m => { m.map = tex; m.vertexColors = false; m.needsUpdate = true; });
    }, undefined, () => { /* niente texture: restano i colori del materiale */ });
  }

  function caricaModello() {
    const base = `/api/sessions/${encodeURIComponent(sessione)}/model/`;
    const mtl = new THREE.MTLLoader();
    mtl.setPath(base);
    mtl.setResourcePath(base);
    // i file passano dal token come tutto il resto dell'API
    mtl.setRequestHeader?.({});
    mtl.load('model.mtl' + coda, materiali => {
      materiali.preload();
      // Metashape scrive materiali neri senza luce propria: senza questo il modello esce scuro
      Object.values(materiali.materials || {}).forEach(m => {
        if (m.color && m.color.getHex() === 0x000000) m.color.setHex(0xffffff);
        m.side = THREE.DoubleSide;
      });
      const obj = new THREE.OBJLoader();
      obj.setMaterials(materiali);
      obj.setPath(base);
      obj.load('model.obj' + coda, oggetto => {
        mesh = oggetto;
        sistemaMateriali(mesh, base);
        scena.add(mesh);
        inquadra(mesh);
        messaggio(t('pronto', numero(facce(mesh))), null);
      }, avanzamento, guasto);
    }, undefined, () => {
      // senza .mtl si prova lo stesso: meglio un modello grigio che niente
      const obj = new THREE.OBJLoader();
      obj.setPath(base);
      obj.load('model.obj' + coda, oggetto => {
        mesh = oggetto;
        sistemaMateriali(mesh, base);
        scena.add(mesh);
        inquadra(mesh);
        messaggio(t('pronto', numero(facce(mesh))), null);
      }, avanzamento, guasto);
    });
  }

  const avanzamento = e => {
    if (e && e.lengthComputable && e.loaded < e.total) {
      messaggio(t('carico', numero(Math.round(e.total / 1e6))), e.loaded / e.total);
    } else {
      // scaricato: ora il telefono deve digerirlo, e su un modello grosso ci mette qualche secondo
      messaggio(t('preparo'), null);
    }
  };
  const guasto = e => {
    const stato = (e && (e.status || (e.target && e.target.status))) || 0;
    messaggio('', null);
    errore(stato === 404 ? t('nessunModello') : t('errore', stato || (e && e.message) || '?'));
  };

  function caricaNuvola(poi) {
    if (nuvola) { poi(); return; }
    messaggio(t('caricoNuvola'), 0);
    new THREE.PLYLoader().load(`/api/sessions/${encodeURIComponent(sessione)}/pointcloud${coda}`, geometria => {
      geometria.computeVertexNormals();
      const materiale = new THREE.PointsMaterial({ size: 0.02, vertexColors: !!geometria.attributes.color });
      if (!geometria.attributes.color) materiale.color.setHex(0x90caf9);
      nuvola = new THREE.Points(geometria, materiale);
      // i punti sono in metri: una dimensione che si vede ma non impasta
      const misura = new THREE.Box3().setFromObject(nuvola).getSize(new THREE.Vector3()).length() || 1;
      materiale.size = misura / 600;
      scena.add(nuvola);
      nuvola.visible = false;
      poi();
    }, avanzamento, e => { messaggio('', null); errore(t('erroreNuvola', (e && e.message) || '?')); mostra(false); });
  }

  function mostra(conNuvola) {
    mostraNuvola = conNuvola;
    $('mesh').classList.toggle('attivo', !conNuvola);
    $('nuvola').classList.toggle('attivo', conNuvola);
    if (mesh) mesh.visible = !conNuvola;
    if (nuvola) nuvola.visible = conNuvola;
    if (conNuvola && nuvola) {
      inquadra(nuvola);
      messaggio(t('prontoNuvola', numero(nuvola.geometry.attributes.position.count)), null);
    } else if (!conNuvola && mesh) {
      messaggio(t('pronto', numero(facce(mesh))), null);
    }
  }

  // Un dito ruota, due spostano e ingrandiscono. Chi preferisce spostare con un dito lo cambia qui:
  // sul telefono, con un dito solo, è la cosa che si cerca subito (detto sul campo il 2026-09-18).
  let dito = 'ruota';
  function aggiornaDito() {
    const ruota = dito === 'ruota';
    controlli.touches = { ONE: ruota ? THREE.TOUCH.ROTATE : THREE.TOUCH.PAN, TWO: THREE.TOUCH.DOLLY_PAN };
    controlli.mouseButtons = {
      LEFT: ruota ? THREE.MOUSE.ROTATE : THREE.MOUSE.PAN,
      MIDDLE: THREE.MOUSE.DOLLY,
      RIGHT: ruota ? THREE.MOUSE.PAN : THREE.MOUSE.ROTATE,
    };
    $('dito').textContent = t(ruota ? 'ditoRuota' : 'ditoSposta');
  }
  $('dito').onclick = () => { dito = dito === 'ruota' ? 'sposta' : 'ruota'; aggiornaDito(); };
  aggiornaDito();

  $('mesh').onclick = () => mostra(false);
  $('nuvola').onclick = () => { errore(''); caricaNuvola(() => mostra(true)); };
  $('sfondo').onclick = () => {
    sfondoChiaro = !sfondoChiaro;
    scena.background = new THREE.Color(sfondoChiaro ? 0xf2f2f2 : 0x111111);
  };
  $('ricentra').onclick = () => inquadra(mostraNuvola && nuvola ? nuvola : mesh);

  function gira() {
    requestAnimationFrame(gira);
    controlli.update();
    renderer.render(scena, camera);
  }
  ridimensiona();
  gira();
  caricaModello();
})();
