/* Il modello ricostruito, girabile col dito: mesh con la sua texture, e la nuvola di punti se la
 * si chiede. Gira dentro l'app Android (WebView) e in qualunque browser sulla rete di casa, così
 * il modello si guarda senza scaricare nulla. Niente framework: three.js e basta. */
(() => {
  'use strict';
  const IT = navigator.language && navigator.language.toLowerCase().startsWith('it');
  const T = {
    carico: ['Carico il modello…', 'Loading the model…'],
    caricoNuvola: ['Scarico la nuvola di punti…', 'Downloading the point cloud…'],
    pronto: ['%1 facce · trascina per girare, due dita per ingrandire', '%1 faces · drag to rotate, pinch to zoom'],
    prontoNuvola: ['%1 punti · trascina per girare, due dita per ingrandire', '%1 points · drag to rotate, pinch to zoom'],
    nessunModello: ['Il modello non c’è ancora: finisci l’elaborazione sul computer.', 'No model yet: finish the processing on the computer.'],
    erroreNuvola: ['Nuvola non disponibile: %1', 'Point cloud not available: %1'],
    errore: ['Non si apre: %1', 'Cannot open it: %1'],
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
        scena.add(mesh);
        inquadra(mesh);
        messaggio(t('pronto', numero(facce(mesh))), null);
      }, avanzamento, guasto);
    });
  }

  const avanzamento = e => {
    if (e && e.lengthComputable) messaggio(t('carico'), e.loaded / e.total);
    else messaggio(t('carico'), null);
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
