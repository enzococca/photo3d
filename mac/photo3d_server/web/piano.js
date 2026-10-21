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
    pie: ['I file KMZ sono scritti come li scrive DJI Fly: li volano Mini 4 Pro, Mini 5 Pro, Air 3 e 3S, Mavic 3 e Mavic 4 Pro, copiati nel telecomando. Sul telefono: Photo3D → Drone → Importa piano, oppure scaricali dal server.',
          'KMZ files are written the way DJI Fly writes them: Mini 4 Pro, Mini 5 Pro, Air 3 and 3S, Mavic 3 and Mavic 4 Pro fly them once copied to the controller. On the phone: Photo3D → Drone → Import plan, or fetch them from the server.'],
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
    terreno_oltre_120: ['Seguendo il terreno si sale oltre 120 m sopra il decollo: il drone di serie si ferma lì. Alza l’altezza massima in DJI Fly (Sicurezza) o decolla da più in alto.',
                        'Following the terrain climbs past 120 m above take-off: a stock drone stops there. Raise the max altitude in DJI Fly (Safety) or take off from higher up.'],
    terrenoLimite: ['⚠ Il piano sale fino a %1 m sopra il decollo; il drone di serie si ferma a 120. Se non alzi il limite, lassù passerebbe a %2 m dal suolo.',
                    '⚠ The plan climbs to %1 m above take-off; a stock drone stops at 120. If you leave the limit, up there it would pass %2 m above ground.'],
    terrenoPericolo: ['⛔ PERICOLO: il piano sale fino a %1 m sopra il decollo. Col limite di serie a 120 m il drone passerebbe a %2 m dal suolo: alza l’altezza massima in DJI Fly o decolla da più in alto, prima di volare.',
                      '⛔ DANGER: the plan climbs to %1 m above take-off. With the stock 120 m limit the drone would pass %2 m above ground: raise the max altitude in DJI Fly or take off from higher up before flying.'],
    velocita_ridotta: ['La camera non scatta più spesso: velocità ridotta.', 'The camera cannot shoot faster: speed reduced.'],
    piu_tratte: ['Non sta in una batteria: diviso in più tratte.', 'Does not fit one battery: split into legs.'],
    punti_pochi: ['Disegna l’area: servono almeno tre angoli.', 'Draw the area: at least three corners.'],
    totale: ['Totale: %1 scatti · %2 min · %3 batterie · %4 km · %5 tratte', 'Total: %1 shots · %2 min · %3 batteries · %4 km · %5 legs'],
    salvato: ['Piano salvato: %1', 'Plan saved: %1'],
    salvatoTerreno: ['Piano salvato: %1 — quote del terreno rifatte su %2 blocchi che erano cambiati',
                     'Plan saved: %1 — terrain heights recomputed on %2 blocks that had changed'],
    salvatoSenzaTerreno: ['Piano salvato: %1, ma le quote del terreno NON si sono potute rifare (%2): quel blocco vola a quota fissa',
                          'Plan saved: %1, but terrain heights could NOT be recomputed (%2): that block flies at fixed height'], eliminato: ['Piano eliminato', 'Plan deleted'],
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
    doveSono: ['Dove sono', 'Where am I'],
    s_doveSono: ['Porta la mappa dove si trova questo computer (chiede il permesso di posizione al browser)', 'Moves the map to where this computer is (the browser asks for location permission)'],
    posizioneCerco: ['Cerco la posizione…', 'Locating…'],
    posizioneTrovata: ['Sei qui, a ±%1 m', 'You are here, ±%1 m'],
    posizioneNegata: ['Posizione negata dal browser: consentila nelle impostazioni del sito, o scrivi le coordinate in «Vai a»', 'Location denied by the browser: allow it in the site settings, or type the coordinates in “Go to”'],
    posizioneNo: ['Posizione non disponibile: il browser la dà solo su http://127.0.0.1 o https, e serve un Wi‑Fi o un GPS. Scrivi le coordinate in «Vai a»', 'Location unavailable: browsers provide it only on http://127.0.0.1 or https, and a Wi‑Fi or GPS is needed. Type the coordinates in “Go to”'],
    // i suggerimenti al passaggio del mouse
    s_nome: ['Il nome del piano: diventa il nome della cartella sul server e dei file esportati', 'The plan name: it becomes the folder name on the server and the exported file names'],
    s_salva: ['Salva il piano nella cartella «piani» del server, con KML, GeoJSON e KMZ: il telefono lo scarica con «Piano dal server»', 'Saves the plan in the server’s “piani” folder, with KML, GeoJSON and KMZ: the phone fetches it with “Plan from the server”'],
    s_salvati: ['I piani già salvati sul server', 'Plans already saved on the server'],
    s_apri: ['Carica sullo schermo il piano scelto qui a sinistra', 'Loads the plan chosen on the left'],
    s_elimina: ['Cancella dal server il piano scelto qui a sinistra', 'Deletes from the server the plan chosen on the left'],
    s_camera: ['Il drone: il suo sensore e la sua focale danno l’impronta a terra, il passo fra gli scatti e il GSD', 'The drone: its sensor and focal length give the ground footprint, the photo spacing and the GSD'],
    s_minuti: ['I minuti di volo che affidi a una batteria: il percorso si spezza in tratte di questa durata (18 per il Mini 4 Pro)', 'The flight minutes you trust one battery with: the route is split into legs of this length (18 for the Mini 4 Pro)'],
    s_alta: ['Scatti in alta risoluzione (48, 50 o 100 MP secondo il drone): dettaglio doppio, ma la camera regge al più uno scatto ogni 5 s e si vola più piano', 'High-resolution shots (48, 50 or 100 MP depending on the drone): twice the detail, but the camera manages at most one shot every 5 s, so you fly slower'],
    flyTitolo: ['Copia in DJI Fly', 'Copy into DJI Fly'], flyCerca: ['Cerca il dispositivo', 'Find the device'],
    flySpiega: ['Telecomando con lo schermo o telefono collegato via USB: ogni tratta va al posto di una missione fittizia salvata in DJI Fly, col nome della sua cartella.', 'Screen controller or phone connected over USB: each leg replaces a placeholder mission saved in DJI Fly, taking its folder name.'],
    flyCartella: ['Cartella dei waypoint del dispositivo', 'Waypoint folder on the device'], flyApri: ['Guarda', 'Look'],
    flyPercorso: ['…oppure incolla un percorso (scheda SD, dispositivo montato, cartella waypoint)', '…or paste a path (SD card, mounted device, waypoint folder)'],
    flyCopia: ['Copia nel dispositivo', 'Copy to the device'], flyZip: ['Scarica le cartelle pronte', 'Download the ready folders'],
    flyNessuna: ['Nessun dispositivo visto come cartella. Su Windows collega il telecomando o il telefono via USB; su Linux monta il dispositivo; su Mac serve OpenMTP: scrivi i nomi delle missioni fittizie e scarica le cartelle pronte da trascinare.', 'No device visible as a folder. On Windows connect the controller or phone over USB; on Linux mount the device; on a Mac you need OpenMTP: type the placeholder mission names and download the ready folders to drag in.'],
    flyTrovate: ['%1 cartelle trovate', '%1 folders found'], flyMissioniN: ['%1 missioni', '%1 missions'],
    flyPunti: ['%1 punti', '%1 points'], flyNienteTratte: ['Nessuna tratta: accendi un blocco con una rotta.', 'No legs: switch on a block with a route.'],
    flyContenitore: ['nome della missione fittizia (cartella)', 'placeholder mission name (folder)'],
    flyNomi: ['Nomi delle cartelle create da DJI Fly, uno per riga (sul Mac li leggi in iDroid o OpenMTP): ogni tratta prende la prima libera', 'Names of the folders DJI Fly created, one per line (on a Mac read them in iDroid or OpenMTP): each leg takes the first free one'],
    flyNomiPh: ['550E8400-E29B-41D4-A716-446655440000\n…', '550E8400-E29B-41D4-A716-446655440000\n…'],
    flyDoppioni: ['La stessa missione fittizia è assegnata a più tratte: %1', 'The same placeholder mission is assigned to several legs: %1'],
    flyCopio: ['Copio %1 di %2: %3…', 'Copying %1 of %2: %3…'],
    flyEsito: ['%1 → %2 (%3 byte, riletti %4)', '%1 → %2 (%3 bytes, read back %4)'],
    flyFine: ['Copiate e verificate %1 tratte su %2. Riapri DJI Fly: le trovi nella libreria delle missioni.', 'Copied and verified %1 legs out of %2. Reopen DJI Fly: they are in the mission library.'],
    flyFineMale: ['Copiate %1 tratte su %2, ma %3 non tornano alla rilettura: ricopiale.', 'Copied %1 legs out of %2, but %3 do not match on read-back: copy them again.'],
    flyFermato: ['Fermato alla tratta %1: %2', 'Stopped at leg %1: %2'],
    flySolaLettura: ['copia di iDroid sul Mac, solo per i nomi', 'iDroid copy on the Mac, names only'],
    flySolaLetturaSpiega: ['Questa è la copia che iDroid tiene sul Mac: i nomi delle missioni si leggono da qui, ma la copia non arriva al telecomando. Assegna le tratte, poi «Scarica le cartelle pronte» e trascina le cartelle con iDroid.', 'This is the copy iDroid keeps on the Mac: mission names are read from here, but copying does not reach the controller. Assign the legs, then “Download the ready folders” and drag the folders with iDroid.'],
    flyNomeDji: ['in DJI Fly: %1', 'in DJI Fly: %1'],
    flyMacNiente: ['Nessuna cartella del dispositivo: sul Mac il telecomando non si monta. Incolla i nomi delle cartelle e usa «Scarica le cartelle pronte», poi trascina con iDroid o OpenMTP.', 'No device folder: on a Mac the controller does not mount. Paste the folder names and use “Download the ready folders”, then drag with iDroid or OpenMTP.'],
    flyCopiato: ['Copiate %1 tratte in %2. Riapri DJI Fly: le trovi nella libreria delle missioni.', 'Copied %1 legs into %2. Reopen DJI Fly: they are in the mission library.'],
    flyServeCartella: ['Scegli la cartella dei waypoint del dispositivo, o incolla un percorso.', 'Pick the waypoint folder of the device, or paste a path.'],
    flyServeNomi: ['Scrivi il nome della missione fittizia per ogni tratta.', 'Type the placeholder mission name for every leg.'],
    s_flyCerca: ['Cerca la cartella dei waypoint di DJI Fly: dispositivi USB su Windows, dispositivi montati su Linux, schede SD ovunque', 'Looks for DJI Fly’s waypoint folder: USB devices on Windows, mounted devices on Linux, SD cards everywhere'],
    s_flyCopia: ['Scrive il KMZ di ogni tratta al posto del file della missione fittizia scelta, col nome della sua cartella', 'Writes each leg’s KMZ over the chosen placeholder mission file, with its folder name'],
    s_flyZip: ['Uno zip con <cartella>/<cartella>.kmz per ogni tratta, da trascinare in Android/data/dji.go.v5/files/waypoint con OpenMTP o Android File Transfer', 'A zip with <folder>/<folder>.kmz per leg, to drag into Android/data/dji.go.v5/files/waypoint with OpenMTP or Android File Transfer'],
    s_flyPercorso: ['La radice del dispositivo o della scheda basta: la cartella Android/data/dji.go.v5/files/waypoint si trova da sola', 'The root of the device or card is enough: the Android/data/dji.go.v5/files/waypoint folder is found by itself'],
    planZip: ['QGroundControl (.plan)', 'QGroundControl (.plan)'], mavlinkZip: ['Parrot (.mavlink)', 'Parrot (.mavlink)'], litchiZip: ['Litchi (.csv)', 'Litchi (.csv)'],
    areeKml: ['Area per DJI Pilot / GS Pro (sperimentale)', 'Area for DJI Pilot / GS Pro (experimental)'],
    s_aree: ['SPERIMENTALE, non ancora provato in volo. Il contorno di ogni griglia accesa in KML (un file per area): si importa in una missione di mappatura di DJI Pilot (Mavic 2 Enterprise Advanced) o di GS Pro su iPad (Phantom 4 Multispectral). Le strisciate le calcola l’app DJI: quota, sovrapposizioni e camera vanno rimesse a mano, i valori del piano sono nella descrizione dell’area',
             'EXPERIMENTAL, not flight-tested yet. The outline of each active grid as KML (one file per area): import it in a mapping mission of DJI Pilot (Mavic 2 Enterprise Advanced) or GS Pro on iPad (Phantom 4 Multispectral). The DJI app computes the lines: altitude, overlaps and camera must be set again by hand; the plan values are in the area description'],
    s_plan: ['Un piano QGroundControl per tratta (zip): droni ArduPilot e PX4, si carica da QGroundControl o Mission Planner; scatto a distanza dall’autopilota', 'One QGroundControl plan per leg (zip): ArduPilot and PX4 drones, uploaded from QGroundControl or Mission Planner; distance triggering by the autopilot'],
    s_mavlink: ['Un piano Parrot per tratta (zip): Anafi e Anafi Ai, da condividere con FreeFlight 7; foto in GPS-lapse, una ogni tot metri', 'One Parrot plan per leg (zip): Anafi and Anafi Ai, to share with FreeFlight 7; GPS-lapse photos, one every N metres'],
    s_litchi: ['Una missione Litchi per tratta (zip): i DJI senza waypoint in DJI Fly (Mini 2, Air 2S, Mavic 2, Phantom 4), da importare nel Mission Hub', 'One Litchi mission per leg (zip): the DJI models without waypoints in DJI Fly (Mini 2, Air 2S, Mavic 2, Phantom 4), to import in the Mission Hub'],
    gruppoAltro: ['Altri droni: con l’app del produttore, QGroundControl o Litchi', 'Other drones: with the maker’s app, QGroundControl or Litchi'],
    decolliTitolo: ['Decollo per tratta', 'Take-off per leg'],
    decolliSpiega: ['Se fra una batteria e l’altra ti sposti, dai alla tratta il suo punto di decollo: andata, rientro e batteria si contano da lì, e il KML lo segna.', 'If you move between batteries, give the leg its own take-off point: outbound, return and battery are counted from there, and the KML marks it.'],
    decolliNiente: ['Nessuna tratta ancora.', 'No legs yet.'],
    decolloTratta: ['Decollo sulla mappa', 'Take-off on the map'], decolloTogli: ['Togli', 'Remove'],
    decolloGenerale: ['decollo: H generale', 'take-off: main H'], decolloPrimo: ['decollo: primo punto', 'take-off: first point'], decolloProprio: ['decollo proprio', 'own take-off'],
    istruzioneDecolloTratta: ['Clicca sulla mappa il punto di decollo di %1.', 'Click the take-off point of %1 on the map.'],
    trattaDi: ['%1 · tratta %2 di %3', '%1 · leg %2 of %3'],
    decolliOttimizza: ['Ottimizza i decolli', 'Optimise take-offs'], decolliTogliTutti: ['Togli tutti', 'Remove all'],
    s_decolliOttimizza: ['Per ogni tratta il punto a metà fra primo e ultimo waypoint (andata e ritorno più corti); le tratte con punti vicini, entro 150 m, condividono il decollo, così ci si sposta di rado. I punti stanno fuori dagli anelli, che girano attorno al rilievo. I marcatori restano trascinabili', 'For each leg the point halfway between first and last waypoint (shortest outbound and return); legs whose points fall within 150 m share the take-off, so you move rarely. Points stay outside the orbits, which circle the mound. Markers stay draggable'],
    s_decolliTogliTutti: ['Toglie i decolli per tratta: si torna all’H generale', 'Removes the per-leg take-offs: back to the main H'],
    decolliOttimizzati: ['%1 punti di decollo per %2 tratte: andata e ritorno accorciati di %3 km in tutto. Controlla che siano posti dove puoi stare, allo stesso livello del terreno.', '%1 take-off points for %2 legs: outbound and return shortened by %3 km in all. Check they are places you can stand, at the same ground level.'],
    decolliGiaOttimi: ['I decolli sono già i più corti possibili.', 'Take-offs are already as short as they get.'],
    simRegistra: ['🎥 registra il video', '🎥 record the video'], videoScarica: ['Scarica il video', 'Download the video'],
    s_simRegistra: ['Registra la simulazione come video (mappa, rotte, drone, scatti e la riga di stato): un file da mandare a chi vuole vedere il volo prima che avvenga', 'Records the simulation as a video (map, routes, drone, shots and the status line): a file to send to whoever wants to see the flight before it happens'],
    s_videoMp4: ['Il server converte il video in MP4 con ffmpeg, che si apre ovunque', 'The server converts the video to MP4 with ffmpeg, which opens anywhere'],
    videoInCorso: ['Registrazione in corso…', 'Recording…'], videoPronto: ['Video pronto: %1 (%2 MB)', 'Video ready: %1 (%2 MB)'],
    videoNiente: ['Il browser non sa registrare video (serve Chrome, Edge o Safari recente)', 'This browser cannot record video (Chrome, Edge or a recent Safari needed)'],
    videoConverto: ['Conversione in MP4 sul server…', 'Converting to MP4 on the server…'],
    xlsxTratte: ['Excel delle tratte', 'Legs spreadsheet'],
    s_xlsx: ['Un foglio Excel con una riga per tratta: quota, camera, velocità, sovrapposizioni, direzione, scatto, waypoint, scatti, minuti, batterie, GSD, decollo; più i blocchi, il piano, tutti i waypoint e un foglio per tratta con la mappa della sola sua rotta', 'A spreadsheet with one row per leg: altitude, camera, speed, overlaps, direction, shooting, waypoints, shots, minutes, batteries, GSD, take-off; plus the blocks, the plan, every waypoint and one sheet per leg with the map of its route alone'],
    htmlScheda: ['Scheda HTML', 'HTML report'],
    s_html: ['La stessa scheda in una sola pagina HTML con le mappe dentro: si apre ovunque, si stampa, si manda a chi vola', 'The same report as a single HTML page with the maps inside: opens anywhere, prints, goes to whoever flies'],
    immaginiTratte: ['Mappe delle tratte (zip)', 'Leg maps (zip)'],
    s_immagini: ['Una immagine satellitare per tratta con la sola rotta che la riguarda, il decollo, primo e ultimo punto e i numeri', 'One satellite image per leg with only its route, take-off, first and last point and the figures'],
    esportoMappe: ['Preparo le mappe delle tratte, qualche secondo…', 'Rendering the leg maps, a few seconds…'],
    gruppoSdk: ['Pilotabili dall’app Android (Mobile SDK)', 'Flown by the Android app (Mobile SDK)'],
    gruppoFly: ['Solo con DJI Fly: KMZ copiato nel telecomando', 'Only with DJI Fly: KMZ copied to the controller'],
    s_importa: ['Legge un KML, KMZ o GeoJSON: le tracce diventano percorsi, i poligoni aree per la griglia', 'Reads a KML, KMZ or GeoJSON: tracks become routes, polygons become grid areas'],
    s_vai: ['Porta la mappa a queste coordinate: scrivi «lat, lon» e premi Invio', 'Moves the map to these coordinates: type “lat, lon” and press Enter'],
    s_kml: ['Scarica il piano come KML, per Google Earth e QGIS e per l’app Android', 'Downloads the plan as KML, for Google Earth, QGIS and the Android app'],
    s_geojson: ['Scarica il piano come GeoJSON con tutti gli attributi, per il GIS', 'Downloads the plan as GeoJSON with all attributes, for the GIS'],
    s_kmz: ['Scarica uno zip con un KMZ per ogni tratta, scritto come lo scrive DJI Fly: si carica sul drone da Photo3D o si copia nella cartella dei waypoint di DJI Fly', 'Downloads a zip with one KMZ per leg, written the way DJI Fly writes it: upload it from Photo3D or copy it into DJI Fly’s waypoint folder'],
    s_piuGriglia: ['Un blocco a strisciate parallele dentro un’area: clicchi gli angoli sulla mappa', 'A block of parallel strips inside an area: click the corners on the map'],
    s_piuAnello: ['Un giro circolare attorno a un centro, con la camera puntata al centro: per i versanti di un tell', 'A circular orbit around a centre, camera toward the centre: for the slopes of a tell'],
    s_piuPercorso: ['Un percorso disegnato punto per punto: una strada, o il contorno del tell chiuso ad anello', 'A route drawn point by point: a road, or the outline of the tell closed into a loop'],
    s_nuovo: ['Ricomincia da un piano vuoto', 'Start again from an empty plan'],
    s_quota: ['Metri sopra il punto di decollo. Sopra i 120 m dal terreno si esce dal limite normativo', 'Metres above the take-off point. Above 120 m AGL you exceed the legal ceiling'],
    s_inclinazione: ['Inclinazione della camera: −90 a picco per ortofoto e DEM, −45/−35 per i versanti, verso 0 per le facciate', 'Camera pitch: −90 straight down for orthophoto and DEM, −45/−35 for slopes, toward 0 for façades'],
    s_avanti: ['Sovrapposizione fra una foto e la seguente lungo la rotta: 80% consigliato', 'Overlap between a photo and the next along the route: 80% recommended'],
    s_lato: ['Sovrapposizione fra due strisciate vicine: 65% per gli scavi, 70% per la topografia', 'Overlap between neighbouring strips: 65% for excavations, 70% for topography'],
    s_orientamento: ['Direzione delle strisciate, in gradi da nord: allineale al lato lungo dell’area per fare meno svolte', 'Strip direction, degrees from north: align it with the long side of the area to turn less'],
    s_raggio: ['Raggio dell’anello attorno al centro, in metri', 'Radius of the orbit around the centre, in metres'],
    s_velocita: ['Velocità richiesta. L’app la abbassa da sola se la camera non regge la cadenza degli scatti', 'Requested speed. The app lowers it by itself if the camera cannot keep up with the shots'],
    s_modo: ['A intervallo: la camera scatta a tempo e i waypoint sono solo le svolte (consigliato). Uno per punto: un waypoint per foto, con lo scatto dentro il file, che DJI Fly esegue senza toccare la camera', 'Timed: the camera shoots on a timer and the waypoints are only the turns (recommended). One per point: one waypoint per photo, with the shot inside the file, which DJI Fly runs without touching the camera'],
    s_chiuso: ['Richiude il percorso sul primo punto: un anello sul contorno che hai disegnato', 'Closes the route on the first point: a loop along the outline you drew'],
    s_versoCentro: ['La camera resta puntata al centro della figura per tutto il giro', 'The camera stays pointed at the centre of the shape all the way round'],
    s_area: ['Clicca gli angoli dell’area sulla mappa; «Fine» chiude. I punti si trascinano, col tasto destro si tolgono', 'Click the corners of the area on the map; “Done” closes it. Points can be dragged; right-click removes them'],
    s_cancella: ['Toglie tutti gli angoli e riapre il disegno', 'Removes all corners and reopens drawing'],
    s_centro: ['Un click sulla mappa mette lì il centro dell’anello; il pallino si può anche trascinare', 'One click on the map places the orbit centre there; the dot can also be dragged'],
    s_punti: ['Clicca i punti del percorso nell’ordine di volo; «Fine» chiude. I punti si trascinano, col tasto destro si tolgono', 'Click the route points in flight order; “Done” closes it. Points can be dragged; right-click removes them'],
    s_cancellaPunti: ['Toglie tutti i punti e riapre il disegno', 'Removes all points and reopens drawing'],
    s_mira: ['Un click sulla mappa sceglie il punto verso cui la camera resta puntata lungo tutto il percorso, per esempio la cima del tell', 'One click on the map picks the point the camera stays aimed at along the whole route, for example the top of the tell'],
    s_togliMira: ['La camera torna a guardare avanti lungo la rotta', 'The camera looks ahead along the route again'],
    s_duplica: ['Copia il blocco con gli stessi parametri: comodo per la stessa area a un’altra quota o inclinazione', 'Copies the block with the same parameters: handy for the same area at another altitude or pitch'],
    s_togli: ['Elimina il blocco dal piano', 'Removes the block from the plan'],
    s_stats: ['Scatti, minuti e batterie di questo blocco; le tratte sono i pezzi che stanno in una batteria', 'Shots, minutes and batteries of this block; legs are the pieces that fit one battery'],
    // la procedura a passi
    passiSpiega: ['Segui i passi dall’alto in basso: quello da fare adesso è aperto, quelli fatti hanno la spunta.',
                  'Follow the steps top to bottom: the one to do now is open, the done ones are ticked.'],
    passo1: ['Dove si vola', 'Where to fly'],
    passo1Spiega: ['Porta la mappa sul sito: scrivi le coordinate, usa la tua posizione, oppure apri un piano o un file che hai già.',
                   'Bring the map to the site: type the coordinates, use your position, or open a plan or a file you already have.'],
    passo2: ['Con che drone', 'Which drone'],
    passo2Spiega: ['Il drone decide impronta a terra, dettaglio e quanto dura una batteria.',
                   'The drone sets the ground footprint, the detail and how long a battery lasts.'],
    passo4Spiega: ['Ogni blocco è un pezzo di volo: ritocca quota, sovrapposizioni e direzione, o aggiungine a mano.',
                   'Each block is a piece of flight: adjust altitude, overlaps and direction, or add more by hand.'],
    passo5: ['Il terreno', 'The terrain'],
    passo5Spiega: ['Se il terreno sale e scende, il drone può seguirlo per tenere lo stesso dettaglio. Guarda le quote prima di fidartene.',
                   'If the ground rises and falls, the drone can follow it to keep the same detail. Look at the elevations before trusting them.'],
    progSeguiTutto: ['segui il terreno su tutti i blocchi', 'follow the terrain on every block'],
    passo6: ['Decollo e prova', 'Take-off and rehearsal'],
    passo6Spiega: ['Metti il punto di decollo e guarda il volo prima di farlo: tratta per tratta, con scatti e cambi batteria.',
                   'Set the take-off point and watch the flight before flying it: leg by leg, with shots and battery swaps.'],
    passo7: ['Salva ed esporta', 'Save and export'],
    passo7Spiega: ['Salvato sul server, il piano lo scarica il telefono con «Piano dal server». I file servono per DJI Fly, Google Earth, QGIS e per la scheda da stampare.',
                   'Once saved on the server the phone fetches the plan with “Plan from the server”. The files are for DJI Fly, Google Earth, QGIS and the printable sheet.'],
    r_dove: ['%1, %2', '%1, %2'], r_blocchi: ['%1 blocchi · %2 scatti · %3 batterie', '%1 blocks · %2 shots · %3 batteries'],
    r_terrenoSi: ['%1 blocchi lo seguono', '%1 blocks follow it'], r_terrenoNo: ['quota fissa', 'fixed height'],
    r_decolloSi: ['decollo messo · %1 tratte', 'take-off set · %1 legs'], r_decolloNo: ['manca il decollo', 'no take-off yet'],
    r_salvato: ['salvato', 'saved'], r_daSalvare: ['da salvare', 'not saved'], r_area: ['area disegnata', 'area drawn'],
    r_niente: ['da fare', 'to do'],
    // progettista: dagli obiettivi al volo, col terreno e con l'AI
    progTitolo: ['Progetta il volo', 'Design the flight'], progArea: ['Disegna l’area', 'Draw the area'],
    progSpiega: ['Dì che cosa vuoi ottenere: quota, sovrapposizioni e passate le sceglie il programma, e ti dice perché.',
                 'Say what you want to obtain: altitude, overlaps and passes are chosen for you, with the reasons.'],
    progObiettivo: ['Che cosa vuoi ottenere', 'What you want to obtain'], progValore: ['Risoluzione', 'Resolution'],
    progSegui: ['segui il terreno', 'follow the terrain'],
    targetTitolo: ['Target a terra (GCP)', 'Ground targets (GCP)'],
    decolloLontano: ['Il punto di decollo è a %1 dal volo: è rimasto lì da un altro piano? Per le quote che seguono il terreno non lo uso (parto dal primo waypoint), ma mappe, simulazione e telefono lo vedono ancora.',
      'The take-off point is %1 from the flight: left over from another plan? I do not use it for terrain-following heights (I start from the first waypoint), but maps, simulation and the phone still see it.'],
    togliDecollo: ['Togli quel decollo', 'Remove that take-off'],
    terrenoAlTetto: ['Le quote sono tutte al tetto di 500 m: il riferimento è sbagliato (decollo lontano?). Non volare questo piano.',
      'All heights are at the 500 m ceiling: the reference is wrong (far take-off?). Do not fly this plan.'],
    gcpAMano: ['Dopo il volo: segna i GCP a mano sulle foto →', 'After the flight: mark GCPs by hand on the photos →'],
    targetImporta: ['Importa il file dei target…', 'Import the target file…'],
    targetSpiega: ['Il file del GNSS: nome, coordinate e quota, in gradi o in UTM. Su ogni target nasce un punto speciale: il drone scende a scaletta, fotografando a ogni gradino. Elaborando con Metashape i target codificati si riconoscono da soli e si abbinano a queste coordinate per numero.',
      'The GNSS file: name, coordinates and height, in degrees or UTM. Each target gets a special point: the drone descends in steps, shooting at each one. When processing with Metashape the coded targets are recognised automatically and matched to these coordinates by number.'],
    targetMetri: ['Metri dal suolo', 'Metres above ground'],
    targetTogli: ['Togli i target', 'Remove the targets'],
    targetStato: ['%1 target nel piano (%2) · %3 possono fare da GCP', '%1 targets in the plan (%2) · %3 can serve as GCPs'],
    targetNessuno: ['Nessun target nel piano.', 'No targets in the plan.'],
    targetSenzaBlocchi: ['Prima disegna un blocco: i punti speciali dei target vanno messi in un volo.', 'Draw a block first: the target special points need a flight to live in.'],
    tav_ordine_incerto: ['non so se le colonne sono lat,lon o lon,lat: controlla sulla mappa che i punti cadano sul sito', 'cannot tell whether the columns are lat,lon or lon,lat: check on the map that the points fall on the site'],
    tav_zona_dedotta: ['coordinate in metri: ho preso la zona UTM del sito', 'coordinates in metres: I assumed the UTM zone of the site'],
    tav_senza_quota: ['qualche target non ha la quota: ci si vola sopra, ma non può fare da GCP', 'some targets have no height: they are flown over, but cannot serve as GCPs'],
    tav_senza_codice: ['qualche target non ha un numero nel nome: non si potrà abbinare a un target codificato', 'some targets have no number in their name: they cannot be matched to a coded target'],
    tav_codice_doppio: ['due target hanno lo stesso numero', 'two targets share the same number'],
    tav_lontani_dal_sito: ['i target cadono a più di 5 km dal sito: controlla il sistema di coordinate', 'the targets fall more than 5 km from the site: check the coordinate system'],
    spGradini: ['foto a %1 m scendendo', 'photos at %1 m on the way down'],
    speciali: ['Punti speciali', 'Special points'],
    piuSpeciale: ['＋ Punto speciale', '＋ Special point'],
    s_piuSpeciale: ['Clicca sulla mappa dove il drone deve fare qualcosa di diverso: scendere per una foto di dettaglio (un target, uno scavo), una panoramica, un video. Vicino a un waypoint si aggancia alla rotta; altrove resta libero e si visita alla fine del blocco',
      'Click on the map where the drone must do something different: descend for a detail photo (a target, a trench), a panorama, a video. Near a waypoint it snaps to the route; elsewhere it stays free and is visited at the end of the block'],
    istruzioneSpeciale: ['Clicca sulla mappa il punto speciale: vicino a un waypoint si aggancia alla rotta, altrove resta libero.', 'Click the special point on the map: near a waypoint it snaps to the route, elsewhere it stays free.'],
    sp_foto: ['foto di dettaglio', 'detail photo'], sp_panoramica: ['panoramica (foto da cucire)', 'panorama (photos to stitch)'],
    sp_giro_video: ['panoramica a video', 'video panorama'], sp_video_inizio: ['avvia il video', 'start video'],
    sp_video_fine: ['ferma il video', 'stop video'],
    spAggancio: ['sul waypoint', 'on the waypoint'],
    s_spAggancio: ['Con la spunta il drone lo fa passando dal waypoint più vicino della rotta. Senza, ci va apposta alla fine del blocco, dopo il rilievo',
      'Ticked: the drone does it when passing the nearest route waypoint. Unticked: it goes there on purpose at the end of the block, after the survey'],
    spDiscesa: ['discesa', 'descent'], spNessuna: ['nessuna', 'none'],
    spDecollo: ['a metri sul decollo', 'to metres above take-off'], spSuolo: ['a metri dal suolo', 'to metres above ground'],
    s_spDiscesa: ['Il drone arriva sopra il punto alla quota del volo, scende in verticale, fa quel che deve e risale prima di ripartire. «Dal suolo» usa le quote del terreno; «sul decollo» è la quota che leggi sul telecomando',
      'The drone arrives above the point at flight height, descends vertically, does its job and climbs back before moving on. "Above ground" uses the terrain heights; "above take-off" is the height you read on the controller'],
    spMetri: ['metri', 'metres'], spCamera: ['camera °', 'camera °'], spScatti: ['foto nel giro', 'photos per turn'],
    spSposta: ['Sposta', 'Move'], spTogli: ['Togli', 'Remove'],
    spSulWaypoint: ['sul waypoint %1', 'on waypoint %1'], spLibero: ['libero, a fine blocco', 'free, at the end of the block'],
    spScende: ['scende a %1 m sul decollo', 'descends to %1 m above take-off'],
    spDalSuolo: ['(%1 m dal suolo)', '(%1 m above ground)'],
    spResta: ['resta a %1 m', 'stays at %1 m'],
    av_senza_terreno: ['non conosco il suolo qui: non scende. Serve la rete per misurarlo', 'ground unknown here: no descent. The network is needed to measure it'],
    av_suolo_sconosciuto: ['non conosco il suolo qui: controlla tu che a quella quota non ci sia niente', 'ground unknown here: check yourself that nothing is in the way at that height'],
    av_alzato: ['alzato: a quella quota sarebbe a meno di 5 m dal suolo', 'raised: at that height it would be less than 5 m above ground'],
    av_sotto_il_decollo: ['il punto è più in basso del decollo: non scende sotto i 5 m sul decollo. Decolla da più in basso per avvicinarti', 'the point is lower than take-off: it will not go below 5 m above take-off. Take off from lower ground to get closer'],
    av_gia_bassa: ['il volo è già a quella quota: nessuna discesa', 'the flight is already at that height: no descent'],
    av_nessun_effetto: ['quel waypoint la foto la fa già: scegli una discesa o un’altra inclinazione', 'that waypoint already takes its photo: choose a descent or a different tilt'],
    spVideoNota: ['Durante il video non si fotografa. Col telecomando con schermo (DJI Fly) lo scatto a tempo va riavviato a mano dopo il video.',
      'No photos are taken during video. With the screen controller (DJI Fly) the interval timer must be restarted by hand after the video.'],
    suoloMisurato: ['Ho misurato il terreno per i punti speciali.', 'Terrain measured for the special points.'],
    progDettaglio: ['Dettaglio delle quote', 'Elevation detail'],
    terrenoNelBlocco: ['segue il terreno a %1 m dal suolo (sopra il decollo: %2–%3 m)',
                       'follows the terrain %1 m above ground (above take-off: %2–%3 m)'],
    terrenoSenzaDecollo: ['Le quote sono riferite al primo punto della rotta: metti il punto di decollo (passo 6) per riferirle a dove decollerai. Con l’app Photo3D si correggono comunque da sole al momento del volo; con DJI Fly no.',
                          'Heights are referred to the first point of the route: set the take-off point (step 6) to refer them to where you will take off. With the Photo3D app they are corrected at flight time anyway; with DJI Fly they are not.'],
    terrenoDjiFly: ['⚠ Questo piano segue il terreno: con DJI Fly le quote sono giuste solo decollando dal punto H (entro una decina di metri). Con l’app Photo3D si correggono da sole.',
                    '⚠ This plan follows the terrain: with DJI Fly the heights are right only if you take off from point H (within ten metres or so). With the Photo3D app they correct themselves.'],
    progDem: ['Quote da', 'Elevations from'],
    demLibero: ['quote libere (AWS, ~30 m)', 'open elevations (AWS, ~30 m)'],
    demVolo: ['%1 — il tuo DEM (%2 m)', '%1 — your own DEM (%2 m)'],
    s_progDem: ['Da dove prendere le quote del terreno: le tegole libere coprono il mondo a ~30 m, mentre il DEM di un tuo volo copre il sito alla risoluzione del rilievo. Fuori dal DEM si torna alle tegole, allineate allo scarto misurato dove le due sorgenti si sovrappongono',
                'Where ground elevations come from: the open tiles cover the world at ~30 m, while a DEM from one of your flights covers the site at survey resolution. Outside the DEM the tiles are used again, shifted by the offset measured where the two overlap'],
    demScarto: ['DEM «%1»: fuori dal suo riquadro le quote libere sono state allineate di %2 m',
                'DEM “%1”: outside its box the open elevations were shifted by %2 m'],
    dettaglio_normale: ['normale (%1 m)', 'normal (%1 m)'],
    dettaglio_fine: ['fine (%1 m)', 'fine (%1 m)'],
    dettaglio_finissimo: ['finissimo (%1 m)', 'finest (%1 m)'],
    s_progDettaglio: ['Quanto fitto leggere le quote. Più fitto non fa comparire terreno che il dato non ha (30 m in Siria), ma toglie i gradini fra un waypoint e l’altro; dove il dato è migliore (10 m negli Stati Uniti, 10-25 m in Europa) si guadagna davvero',
                      'How finely to read elevations. Finer does not invent terrain the source lacks (30 m in Syria), but removes the steps between waypoints; where the source is better (10 m in the US, 10-25 m in Europe) it is a real gain'], progFai: ['Progetta il volo', 'Design the flight'],
    progTerreno: ['Quote del terreno', 'Terrain elevations'], progAi: ['con l’AI', 'with AI'],
    progRichiesta: ['Che cosa ti serve, a parole tue', 'What you need, in your own words'],
    progRichiestaPh: ['es. un DEM a 4 cm e un’ortofoto ad alta risoluzione del tell, il terreno è mosso',
                      'e.g. a 4 cm DEM and a high-resolution orthophoto of the mound, the ground is uneven'],
    progChiavePh: ['chiave Anthropic (sk-ant-…)', 'Anthropic key (sk-ant-…)'],
    progRegistra: ['Registra', 'Save'], progDimentica: ['Dimentica la chiave', 'Forget the key'],
    progServeArea: ['Disegna prima l’area: «Disegna l’area», poi clicca sulla mappa gli angoli.',
                    'Draw the area first: “Draw the area”, then click the corners on the map.'],
    progLavoro: ['Progetto il volo…', 'Designing the flight…'], progLavoroAi: ['Chiedo a Claude…', 'Asking Claude…'],
    progConferma: ['Sostituisco i blocchi del piano con quelli progettati?', 'Replace the plan’s blocks with the designed ones?'],
    progFatto: ['Volo progettato: %1 blocchi · %2 scatti · %3 batterie · GSD %4 cm/px', 'Flight designed: %1 blocks · %2 shots · %3 batteries · GSD %4 cm/px'],
    progTerrenoRiga: ['Terreno: da %1 a %2 m sul mare · dislivello %3 m · pendenza %4° · %5 ettari',
                      'Terrain: from %1 to %2 m a.s.l. · %3 m of relief · %4° slope · %5 hectares'],
    progSeguiOk: ['Il volo segue il terreno: quote da %1 a %2 m, decollo a %3 m sul mare',
                  'The flight follows the terrain: heights from %1 to %2 m, take-off at %3 m a.s.l.'],
    progSeguiVia: ['Volo a quota costante', 'Flight at constant height'],
    progChiaveOk: ['Chiave registrata (…%1), tenuta in %2', 'Key saved (…%1), kept in %2'],
    progChiaveAmbiente: ['Chiave presa dall’ambiente (ANTHROPIC_API_KEY, …%1)', 'Key taken from the environment (ANTHROPIC_API_KEY, …%1)'],
    progChiaveNo: ['La chiave Anthropic si registra una volta sola e resta su questo computer.',
                   'The Anthropic key is saved once and stays on this computer.'],
    progChiaveTolta: ['Chiave dimenticata', 'Key forgotten'],
    s_progArea: ['Aggiunge una griglia e ti fa disegnare l’area sulla mappa: è quella su cui si progetta il volo',
                 'Adds a grid and lets you draw the area on the map: the flight is designed on it'],
    s_progObiettivo: ['Il risultato che ti serve: da qui escono quota, sovrapposizioni e passate oblique',
                      'The result you need: altitude, overlaps and oblique passes follow from it'],
    s_progValore: ['Quanto fine deve venire: centimetri per pixel dell’ortofoto, o centimetri di cella del modello',
                   'How fine it must be: centimetres per pixel of the orthophoto, or model cell size in centimetres'],
    s_progSegui: ['Ogni waypoint prende la sua quota, misurata sulle quote libere di AWS: il drone resta alla stessa distanza dal suolo e il dettaglio non cambia in salita',
                  'Each waypoint gets its own height from AWS open elevation tiles: the drone keeps the same distance from the ground, so detail does not change uphill'],
    s_progFai: ['Calcola il volo per l’obiettivo scelto e sostituisce i blocchi del piano', 'Computes the flight for the chosen objective and replaces the plan’s blocks'],
    progQuoteViste: ['Quote sulla mappa: da %1 a %2 m sul mare · isoipse ogni %3 m · un punto ogni %4 m',
                     'Elevations on the map: %1 to %2 m a.s.l. · contours every %3 m · a sample every %4 m'],
    progQuoteVia: ['Quote tolte dalla mappa', 'Elevations removed from the map'],
    progScarico: ['Scarico le quote…', 'Fetching the elevations…'],
    s_progTerreno: ['Scarica le quote dell’area disegnata (tegole libere di AWS, niente chiavi) e dice dislivello e pendenza',
                    'Fetches the elevations of the drawn area (AWS open tiles, no keys) and reports relief and slope'],
    s_progAi: ['Claude legge area, terreno e camera e propone il volo per quel che chiedi a parole; i numeri li rifà comunque il programma',
               'Claude reads area, terrain and camera and proposes the flight for what you ask in words; the numbers are recomputed here anyway'],
    // simulazione
    simula: ['Simulazione del volo', 'Flight simulation'], decollo: ['Decollo sulla mappa', 'Take-off on the map'],
    simAvvia: ['Simula', 'Simulate'], simPausa: ['Pausa', 'Pause'], simFerma: ['Ferma', 'Stop'], simSegui: ['segui il drone', 'follow the drone'],
    s_decollo: ['Un click sulla mappa mette lì il punto di decollo (H): da lì partono e lì tornano le tratte. Se manca, si decolla dal primo punto del piano', 'One click on the map places the take-off point (H): legs start and return there. If missing, take-off is at the first point of the plan'],
    s_simAvvia: ['Fa volare il drone sulla mappa a tempo accelerato, tratta per tratta, con scatti, rientro e cambio batteria', 'Flies the drone on the map in accelerated time, leg by leg, with shots, return and battery swap'],
    s_simVelocita: ['Quanto corre il tempo: a 30× un volo di un’ora dura due minuti', 'How fast time runs: at 30× a one-hour flight lasts two minutes'],
    istruzioneDecollo: ['Clicca sulla mappa il punto di decollo.', 'Click the take-off point on the map.'],
    simNiente: ['Niente da simulare: serve almeno un blocco acceso con una rotta', 'Nothing to simulate: at least one active block with a route is needed'],
    simDecollo: ['decollo', 'take-off'], simVerso: ['verso il primo punto', 'to the first point'], simInVolo: ['in volo, punto %1 di %2', 'flying, point %1 of %2'],
    simRientro: ['rientro', 'return'], simCambio: ['cambio batteria', 'battery swap'],
    simRiga: ['Tratta %1 di %2 (%3) · %4 · %5 · scatti %6 · batteria %7%', 'Leg %1 of %2 (%3) · %4 · %5 · shots %6 · battery %7%'],
    simFine: ['Volo finito: %1 · %2 scatti · %3 batterie · %4 km', 'Flight over: %1 · %2 shots · %3 batteries · %4 km'],
  };
  const t = (k, ...a) => { let s = (T[k] || [k, k])[IT ? 0 : 1]; a.forEach((v, i) => { s = s.replace('%' + (i + 1), v); }); return s; };
  document.querySelectorAll('[data-t]').forEach(el => { el.textContent = t(el.dataset.t); });
  document.querySelectorAll('[data-ph]').forEach(el => { el.placeholder = t(el.dataset.ph); });
  document.documentElement.lang = IT ? 'it' : 'en';
  const suggerimenti = { nome: 's_nome', salva: 's_salva', salvati: 's_salvati', apri: 's_apri', elimina: 's_elimina', camera: 's_camera',
    minuti: 's_minuti', alta: 's_alta', importa: 's_importa', vai: 's_vai', piuGriglia: 's_piuGriglia', piuAnello: 's_piuAnello',
    piuPercorso: 's_piuPercorso', nuovo: 's_nuovo', decollo: 's_decollo', simAvvia: 's_simAvvia', simVelocita: 's_simVelocita', doveSono: 's_doveSono',
    decolliOttimizza: 's_decolliOttimizza', decolliTogliTutti: 's_decolliTogliTutti', simRegistraEtichetta: 's_simRegistra', videoMp4: 's_videoMp4',
    progArea: 's_progArea', progFai: 's_progFai', progTerreno: 's_progTerreno', progAiEtichetta: 's_progAi',
    flyCerca: 's_flyCerca', flyCopia: 's_flyCopia', flyZip: 's_flyZip', flyPercorso: 's_flyPercorso' };
  Object.entries(suggerimenti).forEach(([id, k]) => { const el = document.getElementById(id); if (el) el.title = t(k); });
  document.querySelectorAll('[data-esporta]').forEach(b => { b.title = t('s_' + b.dataset.esporta); });

  // ---------------------------------------------------------------- token e fetch
  const params = new URLSearchParams(location.search);
  if (params.get('token')) {
    sessionStorage.setItem('photo3d.token', params.get('token'));
    history.replaceState(null, '', location.pathname + location.hash);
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
    { maxZoom: 20, attribution: '© Esri, Maxar, Earthstar Geographics', crossOrigin: true });   // crossOrigin: le tegole si possono disegnare sul canvas del video
  const strade = L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', { maxZoom: 19, attribution: '© OpenStreetMap', crossOrigin: true });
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
    if (modoMappa.tipo === 'decollo') { piano.decollo = [e.latlng.lat, e.latlng.lng]; modoMappa = null; istruzione(); ricalcola(); return; }
    if (modoMappa.tipo === 'decolloTratta') {
      piano.decolli = piano.decolli || {};
      piano.decolli[modoMappa.chiave] = [e.latlng.lat, e.latlng.lng];
      modoMappa = null; istruzione(); rendiDecolli(); ricalcola(); return;
    }
    const b = piano.blocchi[modoMappa.i];
    if (!b) { modoMappa = null; return; }
    if (modoMappa.tipo === 'speciale') {
      // vicino a un waypoint del rilievo si aggancia a quello; altrove resta libero
      const r = risultato && risultato.blocchi[modoMappa.i];
      const rotta = (r && (r.puntiRilievo || r.punti)) || [];
      let vicino = null, minima = 12;
      rotta.forEach(p => { const d = mappa.distance(e.latlng, L.latLng(p[0], p[1])); if (d < minima) { minima = d; vicino = p; } });
      const punto = vicino ? [vicino[0], vicino[1]] : [e.latlng.lat, e.latlng.lng];
      b.speciali = b.speciali || [];
      if (modoMappa.k != null && b.speciali[modoMappa.k]) {
        Object.assign(b.speciali[modoMappa.k], { punto, aggancio: !!vicino });
      } else {
        b.speciali.push({ id: 's' + Date.now().toString(36) + Math.floor(Math.random() * 1296).toString(36),
          nome: `${IT ? 'Punto' : 'Point'} ${b.speciali.length + 1}`, tipo: 'foto', punto, aggancio: !!vicino,
          discesa: { modo: 'suolo', metri: 15 } });
      }
      modoMappa = null; istruzione(); rendi(); ricalcola(); return;
    }
    if (modoMappa.tipo === 'area') { b.area = b.area || []; b.area.push([e.latlng.lat, e.latlng.lng]); }
    else if (modoMappa.tipo === 'punti') { b.punti = b.punti || []; b.punti.push([e.latlng.lat, e.latlng.lng]); }
    else if (modoMappa.tipo === 'centro') { b.centro = [e.latlng.lat, e.latlng.lng]; modoMappa = null; istruzione(); rendi(); }
    else if (modoMappa.tipo === 'mira') { b.poi = [e.latlng.lat, e.latlng.lng]; modoMappa = null; istruzione(); rendi(); }
    else if (modoMappa.tipo === 'decollo') { piano.decollo = [e.latlng.lat, e.latlng.lng]; modoMappa = null; istruzione(); }
    ricalcola();
  });

  function istruzione() {
    const p = $('istruzione');
    if (!modoMappa) { p.hidden = true; return; }
    p.hidden = false;
    p.textContent = modoMappa.tipo === 'decolloTratta' ? t('istruzioneDecolloTratta', modoMappa.nome)
      : { area: t('istruzioneArea'), centro: t('istruzioneCentro'), punti: t('istruzionePunti'), mira: t('istruzioneMira'), decollo: t('istruzioneDecollo'), speciale: t('istruzioneSpeciale') }[modoMappa.tipo];
  }

  function disegna() {
    livello.clearLayers();
    vertici.clearLayers();
    if (piano.decollo) {
      const h = L.marker(piano.decollo, { draggable: true, icon: L.divIcon({ className: 'decollo-icona', html: 'H', iconSize: [22, 22], iconAnchor: [11, 11] }) }).addTo(vertici);
      h.bindTooltip(t('simDecollo'));
      h.on('dragend', () => { piano.decollo = [h.getLatLng().lat, h.getLatLng().lng]; ricalcola(); });
    }
    trattePiano().forEach((tr, k) => {
      const d = piano.decolli && piano.decolli[tr.chiave];
      if (!d) return;
      const h = L.marker(d, { draggable: true, icon: L.divIcon({ className: 'decollo-icona tratta', html: 'H' + (k + 1), iconSize: [22, 22], iconAnchor: [11, 11] }) }).addTo(vertici);
      h.bindTooltip(`${t('simDecollo')}: ${tr.nome}`);
      h.on('dragend', () => { piano.decolli[tr.chiave] = [h.getLatLng().lat, h.getLatLng().lng]; rendiDecolli(); ricalcola(); });
    });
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
        // gli scatti: uno per punto, oppure uno ogni «passo» metri lungo la linea; se sono tanti se ne mostra uno ogni tot
        const scatti = b.modo === 'per_punto' ? r.punti : lungoLaRotta(r.punti, r.passo || 20);
        const ogni = Math.max(1, Math.ceil(scatti.length / 250));
        scatti.forEach((p, k) => { if (k % ogni === 0) L.circleMarker(p, { radius: 2.2, color: colore, weight: 1, opacity: alfa, fillColor: '#fff', fillOpacity: alfa }).addTo(livello); });
        L.circleMarker(r.punti[0], { radius: 5, color: colore, opacity: alfa, fillColor: colore, fillOpacity: alfa })
          .bindTooltip(IT ? 'partenza' : 'start', { permanent: false }).addTo(livello);
        L.circleMarker(r.punti[r.punti.length - 1], { radius: 5, color: colore, opacity: alfa, fillColor: '#fff', fillOpacity: alfa })
          .bindTooltip(IT ? 'arrivo' : 'end').addTo(livello);
      }
      (b.speciali || []).forEach((sp, k) => {
        if (!sp.punto) return;
        const esito = r && (r.speciali || []).find(x => x.id === sp.id);
        const male = esito && (esito.avvisi || []).length;
        const m = L.marker(sp.punto, { draggable: i === scelto, opacity: alfa,
          icon: L.divIcon({ className: 'speciale-icona' + (male ? ' male' : '') + (sp.aggancio === false ? ' libero' : ''),
                            html: { foto: '★', panoramica: '◎', giro_video: '⟳', video_inizio: '▶', video_fine: '■' }[sp.tipo] || '★',
                            iconSize: [22, 22], iconAnchor: [11, 11] }) }).addTo(i === scelto ? vertici : livello);
        m.bindTooltip(`${sp.nome || ''} · ${t('sp_' + sp.tipo)}`);
        m.on('dragend', () => {
          const dove = m.getLatLng();
          const rotta = (r && (r.puntiRilievo || r.punti)) || [];
          let vicino = null, minima = 12;
          rotta.forEach(p => { const d = mappa.distance(dove, L.latLng(p[0], p[1])); if (d < minima) { minima = d; vicino = p; } });
          sp.punto = vicino ? [vicino[0], vicino[1]] : [dove.lat, dove.lng];
          sp.aggancio = !!vicino;
          rendi(); ricalcola();
        });
      });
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
  /** Un punto ogni `passo` metri lungo la spezzata: dove la camera scatta col tempo. */
  function lungoLaRotta(punti, passo) {
    const metri = (a, b) => mappa.distance(L.latLng(a[0], a[1]), L.latLng(b[0], b[1]));
    const uscita = [punti[0]];
    let residuo = passo;
    for (let i = 1; i < punti.length; i++) {
      const a = punti[i - 1], b = punti[i], lung = metri(a, b);
      let percorsi = residuo;
      while (percorsi <= lung) {
        const f = percorsi / lung;
        uscita.push([a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f]);
        percorsi += passo;
      }
      residuo = percorsi - lung;
    }
    return uscita;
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
    return `<label title="${t('s_' + nome)}"><span>${etichetta}</span><input type="number" data-i="${i}" data-campo="${nome}" value="${piano.blocchi[i][nome] ?? ''}" ${attributi}></label>`;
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
      if (b.tipo === 'percorso') campi += `<label class="spunta dentro" title="${t('s_chiuso')}"><input type="checkbox" data-i="${i}" data-campo="chiuso" ${b.chiuso ? 'checked' : ''}><span>${t('chiuso')}</span></label>
                                          <label class="spunta dentro" title="${t('s_versoCentro')}"><input type="checkbox" data-i="${i}" data-campo="versoCentro" ${b.versoCentro ? 'checked' : ''} ${b.poi ? 'disabled' : ''}><span>${t('versoCentro')}</span></label>`;
      campi += `<label title="${t('s_modo')}"><span>${t('modo')}</span><select data-i="${i}" data-campo="modo">
                  <option value="intervallo" ${b.modo !== 'per_punto' ? 'selected' : ''}>${t('intervallo')}</option>
                  <option value="per_punto" ${b.modo === 'per_punto' ? 'selected' : ''}>${t('perPunto')}</option></select></label>`;
      let azioni = '';
      if (b.tipo === 'griglia') {
        const attivo = modoMappa && modoMappa.tipo === 'area' && modoMappa.i === i;
        azioni += `<button data-az="area" data-i="${i}" class="${attivo ? 'attivo' : ''}" title="${t('s_area')}">${attivo ? t('fine') : t('disegna')}</button>
                   <button data-az="cancella" data-i="${i}" title="${t('s_cancella')}">${t('cancella')}</button>`;
      }
      if (b.tipo === 'anello') azioni += `<button data-az="centro" data-i="${i}" title="${t('s_centro')}">${t('centro')}</button>`;
      if (b.tipo === 'percorso') {
        const attivo = modoMappa && modoMappa.tipo === 'punti' && modoMappa.i === i;
        azioni += `<button data-az="punti" data-i="${i}" class="${attivo ? 'attivo' : ''}" title="${t('s_punti')}">${attivo ? t('fine') : t('disegnaPunti')}</button>
                   <button data-az="cancellaPunti" data-i="${i}" title="${t('s_cancellaPunti')}">${t('cancellaPunti')}</button>
                   <button data-az="mira" data-i="${i}" title="${t('s_mira')}">${t('mira')}</button>
                   ${b.poi ? `<button data-az="togliMira" data-i="${i}" title="${t('s_togliMira')}">${t('togliMira')}</button>` : ''}`;
      }
      // «segui il terreno» è del singolo blocco: in un piano capita di volerlo sulla griglia che
      // sale sul tell e non sull'anello, che gira a quota fissa attorno al rilievo
      campi += `<label class="spunta dentro" title="${t('s_progSegui')}">
                  <input type="checkbox" data-i="${i}" data-campo="seguiTerreno" ${b.seguiTerreno ? 'checked' : ''}>
                  <span data-terreno="${i}">${b.quote ? t('terrenoNelBlocco', num(b.quota, 0), num(Math.min(...b.quote), 0), num(Math.max(...b.quote), 0)) : t('progSegui')}</span>
                </label>`;
      const attivoSp = modoMappa && modoMappa.tipo === 'speciale' && modoMappa.i === i && modoMappa.k == null;
      const speciali = (b.speciali || []).map((sp, k) => {
        const conDiscesa = !['video_inizio', 'video_fine'].includes(sp.tipo);
        const modoDiscesa = (sp.discesa && sp.discesa.modo) || '';
        const opzione = (v, testo, scelto_) => `<option value="${v}" ${scelto_ ? 'selected' : ''}>${testo}</option>`;
        return `<div class="speciale" data-sp="${k}">
          <div class="riga"><span class="stella">★</span><input type="text" data-i="${i}" data-sp="${k}" data-spc="nome" value="${(sp.nome || '').replace(/"/g, '&quot;')}">
            <select data-i="${i}" data-sp="${k}" data-spc="tipo">${['foto', 'panoramica', 'giro_video', 'video_inizio', 'video_fine'].map(x => opzione(x, t('sp_' + x), sp.tipo === x)).join('')}</select></div>
          ${conDiscesa ? `<div class="riga" title="${t('s_spDiscesa')}"><span>${t('spDiscesa')}</span>
            <select data-i="${i}" data-sp="${k}" data-spc="discesaModo">${opzione('', t('spNessuna'), !modoDiscesa)}${opzione('suolo', t('spSuolo'), modoDiscesa === 'suolo')}${opzione('decollo', t('spDecollo'), modoDiscesa === 'decollo')}</select>
            ${modoDiscesa ? `<input type="number" data-i="${i}" data-sp="${k}" data-spc="discesaMetri" min="5" max="120" step="1" value="${sp.discesa.metri ?? 15}" title="${t('spMetri')}">` : ''}</div>
          <div class="riga"><label><span>${t('spCamera')}</span><input type="number" data-i="${i}" data-sp="${k}" data-spc="inclinazione" min="-90" max="0" step="5" value="${sp.inclinazione ?? ''}" placeholder="${sp.tipo === 'foto' ? (b.inclinazione ?? -90) : sp.tipo === 'panoramica' ? -10 : -15}"></label>
            ${sp.tipo === 'panoramica' ? `<label><span>${t('spScatti')}</span><input type="number" data-i="${i}" data-sp="${k}" data-spc="scatti" min="4" max="16" step="1" value="${sp.scatti ?? 8}"></label>` : ''}
            <label class="spunta dentro" title="${t('s_spAggancio')}"><input type="checkbox" data-i="${i}" data-sp="${k}" data-spc="aggancio" ${sp.aggancio !== false ? 'checked' : ''}><span>${t('spAggancio')}</span></label></div>` : ''}
          <p class="esito" data-esito="${i}-${sp.id}"></p>
          <div class="riga"><button data-az="spostaSpeciale" data-i="${i}" data-k="${k}">${t('spSposta')}</button><button data-az="togliSpeciale" data-i="${i}" data-k="${k}" class="pericolo">${t('spTogli')}</button></div>
        </div>`;
      }).join('');
      const bloccoSpeciali = `<div class="speciali"><div class="riga testa-sp"><b>${t('speciali')}</b>
          <button data-az="piuSpeciale" data-i="${i}" class="${attivoSp ? 'attivo' : ''}" title="${t('s_piuSpeciale')}">${t('piuSpeciale')}</button></div>${speciali}</div>`;
      azioni += `<button data-az="duplica" data-i="${i}" title="${t('s_duplica')}">${t('duplica')}</button><button data-az="togli" data-i="${i}" class="pericolo" title="${t('s_togli')}">${t('togli')}</button>`;
      return `<div class="blocco ${i === scelto ? 'scelto' : ''} ${acceso(b) ? '' : 'spento'}" data-i="${i}" style="--colore:${colore}">
        <div class="testa"><input type="checkbox" class="interruttore" data-i="${i}" data-campo="attivo" ${acceso(b) ? 'checked' : ''} title="${t(acceso(b) ? 'accendi' : 'spento')}"><span class="tipo">${t(b.tipo)}</span><input type="text" data-i="${i}" data-campo="nome" value="${(b.nome || '').replace(/"/g, '&quot;')}"></div>
        <div class="campi">${campi}</div>
        <div class="azioni">${azioni}</div>
        ${bloccoSpeciali}
        <p class="stats" data-stats="${i}" title="${t('s_stats')}"></p>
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
      // la riga «segue il terreno» coi numeri di ADESSO: prima restava quella dell'ultimo ridisegno, e
      // cambiando la quota sembrava che non cambiasse niente
      const riga = document.querySelector(`[data-terreno="${i}"]`);
      const b = piano.blocchi[i];
      if (riga && b) riga.textContent = (b.seguiTerreno && r.seguiTerreno)
        ? t('terrenoNelBlocco', num(b.quota, 0), num(r.quotaMin, 0), num(r.quotaMax, 0)) : t('progSegui');
      (r.speciali || []).forEach(es => {
        const riga = document.querySelector(`[data-esito="${i}-${es.id}"]`);
        if (!riga) return;
        const dove = es.waypoint == null ? t('spLibero') : t('spSulWaypoint', es.waypoint + 1);
        let quota = es.quotaBassa == null ? t('spResta', num(es.quota, 0))
          : `${t('spScende', num(es.quotaBassa, 0))}${es.dalSuolo == null ? '' : ' ' + t('spDalSuolo', num(es.dalSuolo, 0))}`;
        const video = ['giro_video', 'video_inizio', 'video_fine'].includes(es.tipo) ? `<div class="nota">${t('spVideoNota')}</div>` : '';
        if (es.gradini && es.gradini.length) quota += ` · ${t('spGradini', es.gradini.map(g => num(g, 0)).join(', '))}`;
        riga.innerHTML = `${dove} · ${quota}${(es.avvisi || []).map(a => `<div class="avviso">⚠ ${t('av_' + a)}</div>`).join('')}${video}`;
      });
    });
    const lontano = risultato.decolloLontanoM;
    $('avvisoDecollo').hidden = lontano == null;
    if (lontano != null) $('avvisoDecolloTesto').textContent = t('decolloLontano', lontano >= 1000 ? `${num(lontano / 1000, 0)} km` : `${num(lontano, 0)} m`);
    const tot = risultato.totale;
    $('totale').textContent = piano.blocchi.length ? t('totale', tot.scatti, num(tot.minuti, 0), num(tot.batterie), num(tot.km), tot.tratte) : '';
  }

  let attesa = null;
  let suoloProvato = false;        // il terreno per i punti speciali si chiede una volta per modifica
  let rifaccioTerreno = false;     // evita di rincorrersi: rifare le quote ricalcola, e ricalcolare le rifà
  function ricalcola() {
    if (typeof pianoSalvato !== 'undefined') pianoSalvato = false;
    if (sim.attiva) fermaSim();
    localStorage.setItem('photo3d.piano.bozza', JSON.stringify(piano));
    disegna();
    clearTimeout(attesa);
    attesa = setTimeout(async () => {
      try {
        risultato = await json('/api/piano/calcola', piano);
        messaggio('');
        mostraNumeri();
        disegna();
        document.dispatchEvent(new Event('piano-ricalcolato'));
        // Se un blocco che segue il terreno è cambiato (modo di scatto, quota, sovrapposizioni) i
        // suoi punti non sono più quelli su cui erano state calcolate le quote: si rifanno subito,
        // altrimenti il file volerebbe piatto mentre qui c'è scritto «segue il terreno».
        // …o se è cambiato il punto da cui si contano: il decollo messo o spostato dopo il calcolo
        const lontani = (a, b) => a && b && mappa.distance(L.latLng(a[0], a[1]), L.latLng(b[0], b[1])) > 2;
        // …o se il decollo è lontanissimo dal volo e le quote sono ancora contate da lì (o il contrario)
        const riferimentoSbagliato = (risultato.decolloLontanoM != null) !== !!piano.riferimentoQuote;
        const decolloSpostato = riferimentoSbagliato || lontani(piano.decollo, piano.puntoDecollo) ||
          Object.entries(piano.decolli || {}).some(([k, d]) => {
            const noto = (piano.suoloDecolli || {})[k];
            return !noto || lontani(d, noto.punto);
          });
        const vecchi = piano.blocchi.map((b, i) => {
          const r = risultato.blocchi[i];
          if (!b.seguiTerreno || !r) return -1;
          return (!b.quote || b.quote.length !== (r.waypointRilievo ?? r.waypoint) || decolloSpostato) ? i : -1;
        }).filter(i => i >= 0);
        if (vecchi.length && !rifaccioTerreno) {
          rifaccioTerreno = true;
          try { for (const i of vecchi) await progSeguiBlocco(i, true); }
          finally { rifaccioTerreno = false; }
        }
        // un punto speciale che scende vuole sapere dov'è il suolo: lo si misura una volta, da soli
        const senzaSuolo = risultato.blocchi.some(r => (r.speciali || []).some(es =>
          (es.avvisi || []).some(a => a === 'senza_terreno' || a === 'suolo_sconosciuto')));
        if (senzaSuolo && !vecchi.length && !rifaccioTerreno && !suoloProvato) {
          suoloProvato = true;               // una volta per modifica: senza rete non si insiste
          rifaccioTerreno = true;
          try {
            const r = await json('/api/piano/terreno/suolo', { piano, demSessione: piano.demSessione });
            piano = r.piano; risultato = r.conti;
            messaggio(t('suoloMisurato'));
            localStorage.setItem('photo3d.piano.bozza', JSON.stringify(piano));
            mostraNumeri(); disegna();
          } catch (e) { /* senza rete l'avviso resta sotto il punto speciale, che è la cosa giusta */ }
          finally { rifaccioTerreno = false; }
        }
      } catch (e) { messaggio(t('errore', e.message), true); }
    }, 250);
  }

  // eventi dei blocchi: campi e azioni
  $('blocchi').addEventListener('input', e => {
    const spc = e.target.dataset.spc;
    if (spc) {
      const sp = ((piano.blocchi[+e.target.dataset.i] || {}).speciali || [])[+e.target.dataset.sp];
      if (!sp) return;
      const numero = () => { const v = parseFloat(e.target.value); return isNaN(v) ? null : v; };
      if (spc === 'nome') sp.nome = e.target.value;
      else if (spc === 'tipo') { sp.tipo = e.target.value; if (['video_inizio', 'video_fine'].includes(sp.tipo)) { sp.aggancio = true; delete sp.discesa; } }
      else if (spc === 'aggancio') sp.aggancio = e.target.checked;
      else if (spc === 'discesaModo') { if (e.target.value) sp.discesa = { modo: e.target.value, metri: (sp.discesa && sp.discesa.metri) || 15 }; else delete sp.discesa; }
      else if (spc === 'discesaMetri') { const v = numero(); if (v == null) return; sp.discesa = Object.assign(sp.discesa || { modo: 'suolo' }, { metri: v }); }
      else if (spc === 'inclinazione') { const v = numero(); if (v == null) delete sp.inclinazione; else sp.inclinazione = v; }
      else if (spc === 'scatti') { const v = numero(); if (v == null) return; sp.scatti = v; }
      suoloProvato = false;
      if (['tipo', 'discesaModo'].includes(spc)) rendi();       // cambiano i campi da mostrare
      ricalcola();
      return;
    }
    const i = +e.target.dataset.i, campo = e.target.dataset.campo;
    if (isNaN(i) || !campo) return;
    const b = piano.blocchi[i];
    if (campo === 'seguiTerreno') {
      b.seguiTerreno = e.target.checked;
      progSeguiBlocco(i, e.target.checked);
      return;
    }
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
    if (az === 'piuSpeciale') { modoMappa = (modoMappa && modoMappa.tipo === 'speciale' && modoMappa.i === i) ? null : { tipo: 'speciale', i }; suoloProvato = false; }
    if (az === 'spostaSpeciale') { modoMappa = { tipo: 'speciale', i, k: +e.target.dataset.k }; suoloProvato = false; }
    if (az === 'togliSpeciale') { b.speciali.splice(+e.target.dataset.k, 1); if (!b.speciali.length) delete b.speciali; }
    if (az === 'duplica') { piano.blocchi.splice(i + 1, 0, JSON.parse(JSON.stringify(Object.assign({}, b, { nome: b.nome + ' 2' })))); scelto = i + 1; }
    if (az === 'togli') { piano.blocchi.splice(i, 1); scelto = Math.min(scelto, piano.blocchi.length - 1); modoMappa = null; }
    istruzione();
    rendi();
    ricalcola();
  });
  // ---------------------------------------------------------------- i target a terra
  let targetAvvisi = [];
  function mostraTarget() {
    const punti = (piano.target && piano.target.punti) || [];
    $('targetTogli').hidden = !punti.length;
    const buoni = punti.filter(p => p.codice != null && p.quota != null).length;
    $('targetStato').innerHTML = (punti.length ? t('targetStato', punti.length, piano.target.crs, buoni) : t('targetNessuno')) +
      targetAvvisi.map(a => `<div class="avviso">⚠ ${t('tav_' + a)}</div>`).join('');
  }
  $('targetFile').addEventListener('change', async e => {
    const f = e.target.files[0];
    e.target.value = '';
    if (!f) return;
    if (!piano.blocchi.length) { messaggio(t('targetSenzaBlocchi'), true); return; }
    try {
      const c = mappa.getCenter();
      const r = await json('/api/piano/target/importa', { piano, testo: await f.text(), blocco: scelto >= 0 ? scelto : null,
        metri: parseFloat($('targetMetri').value) || 10, vicino: [c.lat, c.lng], demSessione: piano.demSessione });
      piano = r.piano; risultato = r.conti; targetAvvisi = r.target.avvisi || [];
      localStorage.setItem('photo3d.piano.bozza', JSON.stringify(piano));
      messaggio('');
      rendi(); disegna(); mostraTarget();
      if (piano.target.punti.length) mappa.fitBounds(L.latLngBounds(piano.target.punti.map(p => [p.lat, p.lon])).pad(0.6));
      document.dispatchEvent(new Event('piano-ricalcolato'));
    } catch (err) { messaggio(t('errore', err.message), true); }
  });
  $('targetTogli').onclick = async () => {
    try {
      const r = await json('/api/piano/target/togli', { piano });
      piano = r.piano; risultato = r.conti; targetAvvisi = [];
      rendi(); ricalcola(); mostraTarget();
    } catch (err) { messaggio(t('errore', err.message), true); }
  };
  document.addEventListener('piano-ricalcolato', mostraTarget);

  $('togliDecollo').onclick = () => { delete piano.decollo; ricalcola(); };

  $('piuGriglia').onclick = () => nuovoBlocco('griglia');
  $('piuAnello').onclick = () => nuovoBlocco('anello');
  $('piuPercorso').onclick = () => nuovoBlocco('percorso');

  // ---------------------------------------------------------------- simulazione del volo
  // Il drone vola sulla mappa a tempo accelerato: per ogni tratta decollo, andata al primo punto,
  // la rotta alla velocità effettiva (con la sosta alle svolte, come nella stima), rientro,
  // cambio batteria. I numeri sono gli stessi che escono dal server; qui si vedono succedere.
  const livelloSim = L.layerGroup().addTo(mappa);
  const sim = { attiva: false, pausa: false, tempo: 0, tappe: [], tot: 0, scatti: 0, ultimo: 0, animazione: null, km: 0 };
  const VEL_TRASFERIMENTO = 10, VEL_SALITA = 4, SOSTA_SVOLTA = 4, CAMBIO_BATTERIA = 60;
  const metriFra = (a, b) => mappa.distance(L.latLng(a[0], a[1]), L.latLng(b[0], b[1]));
  const iconaDrone = L.divIcon({ className: 'drone-icona', html: '🛸', iconSize: [24, 24], iconAnchor: [12, 12] });

  function costruisciTappe() {
    const tappe = [];
    if (!risultato) return tappe;
    let primo = piano.decollo;
    piano.blocchi.forEach((b, i) => {
      const r = risultato.blocchi[i];
      if (!acceso(b) || !r || !r.punti || r.punti.length < 2) return;
      if (!primo) primo = r.punti[0];
      const tratte = r.tratte && r.tratte.length ? r.tratte : [{ numero: 1, totale: 1, da: 0, a: r.punti.length - 1 }];
      tratte.forEach(tr => {
        const rotta = r.punti.slice(tr.da, tr.a + 1);
        // il decollo della tratta, se ha il suo; altrimenti l'H generale, o il primo punto del piano
        const decollo = (piano.decolli && piano.decolli[`${i}-${tr.numero}`]) || primo;
        const scatti = b.modo === 'per_punto' ? rotta : lungoLaRotta(rotta, r.passo || 20);
        const sosta = b.modo !== 'per_punto' && !r.poi;
        // i tratti, uno dopo l'altro, ciascuno con durata e posizione iniziale e finale
        const tratti = [];
        tratti.push({ tipo: 'decollo', da: decollo, a: decollo, durata: (r.quota || 50) / VEL_SALITA });
        tratti.push({ tipo: 'verso', da: decollo, a: rotta[0], durata: metriFra(decollo, rotta[0]) / VEL_TRASFERIMENTO });
        for (let k = 1; k < rotta.length; k++) {
          tratti.push({ tipo: 'volo', da: rotta[k - 1], a: rotta[k], durata: metriFra(rotta[k - 1], rotta[k]) / Math.max(r.velocitaEffettiva, 0.1), punto: k });
          if (sosta && k < rotta.length - 1) tratti.push({ tipo: 'volo', da: rotta[k], a: rotta[k], durata: SOSTA_SVOLTA, punto: k });
        }
        tratti.push({ tipo: 'rientro', da: rotta[rotta.length - 1], a: decollo, durata: metriFra(rotta[rotta.length - 1], decollo) / VEL_TRASFERIMENTO });
        tratti.push({ tipo: 'rientro', da: decollo, a: decollo, durata: (r.quota || 50) / VEL_SALITA });
        tratti.push({ tipo: 'cambio', da: decollo, a: decollo, durata: CAMBIO_BATTERIA });
        let inizio = 0;
        tratti.forEach(x => { x.inizio = inizio; inizio += x.durata; });
        const voloSec = tratti.filter(x => x.tipo !== 'cambio').reduce((acc, x) => acc + x.durata, 0);
        tappe.push({ blocco: i, nome: b.nome || t(b.tipo), numero: tr.numero, totale: tr.totale, rotta, scatti, tratti, durata: inizio,
                     batteria: Math.round(voloSec / 60 / Math.max(piano.minutiBatteria || 18, 1) * 100), colore: COLORI[i % COLORI.length],
                     km: rotta.reduce((acc, p, k) => acc + (k ? metriFra(rotta[k - 1], p) : 0), 0) / 1000, punti: rotta.length });
      });
    });
    let inizio = 0;
    tappe.forEach(x => { x.inizio = inizio; inizio += x.durata; });
    sim.tot = inizio;
    return tappe;
  }

  const mmss = s => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;

  function fermaSim() {
    if (sim.animazione) cancelAnimationFrame(sim.animazione);
    sim.attiva = false; sim.pausa = false; sim.animazione = null;
    fermaRegistrazione();
    livelloSim.clearLayers();
    $('simBarra').value = 0;
    $('simAvvia').disabled = false;
  }

  function avviaSim() {
    fermaSim();
    sim.tappe = costruisciTappe();
    if (!sim.tappe.length) { $('simStato').textContent = t('simNiente'); return; }
    sim.attiva = true; sim.tempo = 0; sim.scatti = 0; sim.km = 0;
    sim.tappe.forEach(x => { x.scattiFatti = 0; });
    sim.drone = L.marker(sim.tappe[0].tratti[0].da, { icon: iconaDrone, zIndexOffset: 1000 }).addTo(livelloSim);
    sim.posizione = sim.tappe[0].tratti[0].da;
    if ($('simRegistra').checked) avviaRegistrazione();
    sim.ultimo = performance.now();
    $('simAvvia').disabled = true;
    sim.animazione = requestAnimationFrame(passoSim);
  }

  function passoSim(adesso) {
    if (!sim.attiva) return;
    const dt = (adesso - sim.ultimo) / 1000;
    sim.ultimo = adesso;
    if (!sim.pausa) sim.tempo += dt * (parseFloat($('simVelocita').value) || 30);
    if (sim.tempo >= sim.tot) { fineSim(); return; }
    const tappa = sim.tappe.find(x => sim.tempo < x.inizio + x.durata) || sim.tappe[sim.tappe.length - 1];
    const locale = sim.tempo - tappa.inizio;
    const tratto = tappa.tratti.find(x => locale < x.inizio + x.durata) || tappa.tratti[tappa.tratti.length - 1];
    const f = tratto.durata > 0 ? Math.min(1, (locale - tratto.inizio) / tratto.durata) : 1;
    const pos = [tratto.da[0] + (tratto.a[0] - tratto.da[0]) * f, tratto.da[1] + (tratto.a[1] - tratto.da[1]) * f];
    sim.drone.setLatLng(pos);
    if ($('simSegui').checked && !mappa.getBounds().pad(-0.2).contains(pos)) mappa.panTo(pos);
    sim.posizione = pos;
    // gli scatti fatti finora lungo la rotta di questa tappa: quelli entro la distanza percorsa
    if (tratto.tipo === 'volo') {
      let percorsi = 0;
      for (let k = 1; k < tratto.punto; k++) percorsi += metriFra(tappa.rotta[k - 1], tappa.rotta[k]);
      percorsi += metriFra(tratto.da, tratto.a) * f;
      let lungo = 0, n = 0;
      for (let k = 0; k < tappa.scatti.length; k++) {
        if (k) lungo += metriFra(tappa.scatti[k - 1], tappa.scatti[k]);
        if (lungo <= percorsi + 0.01) n = k + 1; else break;
      }
      while (tappa.scattiFatti < n) {
        const p = tappa.scatti[tappa.scattiFatti++];
        sim.scatti++;
        if (sim.scatti % Math.max(1, Math.ceil(sim.tappe.reduce((a, x) => a + x.scatti.length, 0) / 800)) === 0)
          L.circleMarker(p, { radius: 3, color: tappa.colore, fillColor: tappa.colore, fillOpacity: 1, weight: 1 }).addTo(livelloSim);
      }
    }
    const fase = { decollo: t('simDecollo'), verso: t('simVerso'), volo: t('simInVolo', tratto.punto || 1, tappa.punti), rientro: t('simRientro'), cambio: t('simCambio') }[tratto.tipo];
    const indice = sim.tappe.indexOf(tappa) + 1;
    $('simStato').textContent = t('simRiga', indice, sim.tappe.length, `${tappa.nome} ${tappa.numero}/${tappa.totale}`, fase, mmss(sim.tempo), sim.scatti, tappa.batteria);
    $('simBarra').value = sim.tempo / sim.tot;
    if (video.attivo) disegnaFotogramma(tappa);
    sim.animazione = requestAnimationFrame(passoSim);
  }

  function fineSim() {
    const km = sim.tappe.reduce((a, x) => a + x.km, 0);
    const tot = sim.tot - CAMBIO_BATTERIA;     // l'ultimo cambio non c'è
    $('simStato').textContent = t('simFine', mmss(tot), sim.scatti, sim.tappe.length, num(km));
    $('simBarra').value = 1;
    sim.attiva = false; sim.animazione = null;
    $('simAvvia').disabled = false;
    if (video.attivo) { disegnaFotogramma(sim.tappe[sim.tappe.length - 1]); setTimeout(fermaRegistrazione, 1500); }   // l'ultimo quadro resta un attimo
  }

  $('simAvvia').onclick = avviaSim;
  $('simPausa').onclick = () => { if (sim.attiva) { sim.pausa = !sim.pausa; $('simPausa').classList.toggle('attivo', sim.pausa); } };
  $('simFerma').onclick = () => { fermaSim(); $('simStato').textContent = ''; };
  $('decollo').onclick = () => { modoMappa = { tipo: 'decollo' }; istruzione(); };

  // ---------------------------------------------------------------- il video della simulazione
  // La mappa non si registra da sola (le tegole sono immagini nel DOM, le rotte SVG): a ogni
  // quadro si ridisegna tutto su un canvas — tegole con la loro posizione sullo schermo, rotte e
  // scatti dai punti del piano, il drone, la riga di stato — e il canvas si registra con
  // MediaRecorder. MP4 dove il browser lo sa fare (Chrome, Safari), altrimenti WebM, che il
  // server può convertire con ffmpeg.
  const video = { attivo: false, canvas: null, ctx: null, registratore: null, pezzi: [], mime: '', blob: null, url: null, ffmpeg: false };
  function mimeVideo() {
    if (typeof MediaRecorder === 'undefined') return '';
    return ['video/mp4;codecs=avc1.42E01E', 'video/mp4', 'video/webm;codecs=vp9', 'video/webm'].find(m => MediaRecorder.isTypeSupported(m)) || '';
  }
  function avviaRegistrazione() {
    const mime = mimeVideo();
    if (!mime || !HTMLCanvasElement.prototype.captureStream) { messaggio(t('videoNiente'), true); return; }
    if (video.url) { URL.revokeObjectURL(video.url); video.url = null; }
    const size = mappa.getSize();
    const canvas = document.createElement('canvas');
    canvas.width = Math.round(size.x / 2) * 2; canvas.height = Math.round(size.y / 2) * 2;   // lati pari: l'H.264 li vuole così
    video.canvas = canvas; video.ctx = canvas.getContext('2d'); video.pezzi = []; video.mime = mime; video.blob = null;
    let registratore;
    try {
      registratore = new MediaRecorder(canvas.captureStream(30), { mimeType: mime, videoBitsPerSecond: 6_000_000 });
    } catch (e) { messaggio(t('videoNiente'), true); return; }
    registratore.ondataavailable = e => { if (e.data && e.data.size) video.pezzi.push(e.data); };
    registratore.onstop = () => {
      video.blob = new Blob(video.pezzi, { type: mime.split(';')[0] });
      video.url = URL.createObjectURL(video.blob);
      const nome = (piano.nome || 'piano').replace(/[^\w.-]+/g, '-') + '-simulazione.' + (mime.startsWith('video/mp4') ? 'mp4' : 'webm');
      video.nome = nome;
      $('videoStato').textContent = t('videoPronto', nome, num(video.blob.size / 1048576));
      $('videoMp4').hidden = !(video.ffmpeg && !mime.startsWith('video/mp4'));
      $('videoRiga').hidden = false;
    };
    video.registratore = registratore; video.attivo = true;
    $('videoRiga').hidden = true;
    disegnaFotogramma(sim.tappe[0]);
    registratore.start(500);
    $('simStato').textContent = t('videoInCorso');
  }
  function fermaRegistrazione() {
    if (!video.attivo) return;
    video.attivo = false;
    try { video.registratore.stop(); } catch (e) { /* già fermo */ }
  }
  /** Un quadro del video: le tegole come stanno sullo schermo, poi rotte, scatti, decolli, drone, testi. */
  function disegnaFotogramma(tappa) {
    const ctx = video.ctx, W = video.canvas.width, H = video.canvas.height;
    const contenitore = mappa.getContainer(), base = contenitore.getBoundingClientRect();
    ctx.fillStyle = '#dfe6ee'; ctx.fillRect(0, 0, W, H);
    contenitore.querySelectorAll('img.leaflet-tile-loaded').forEach(img => {
      const r = img.getBoundingClientRect();
      try { ctx.drawImage(img, r.left - base.left, r.top - base.top, r.width, r.height); } catch (e) { /* tegola non disegnabile */ }
    });
    const xy = p => mappa.latLngToContainerPoint(L.latLng(p[0], p[1]));
    const linea = (punti, colore, spessore, tratteggio) => {
      if (punti.length < 2) return;
      ctx.beginPath(); ctx.strokeStyle = colore; ctx.lineWidth = spessore; ctx.lineJoin = 'round'; ctx.setLineDash(tratteggio || []);
      punti.forEach((p, k) => { const q = xy(p); k ? ctx.lineTo(q.x, q.y) : ctx.moveTo(q.x, q.y); });
      ctx.stroke(); ctx.setLineDash([]);
    };
    const cerchio = (p, raggio, colore, pieno) => { const q = xy(p); ctx.beginPath(); ctx.arc(q.x, q.y, raggio, 0, Math.PI * 2); ctx.fillStyle = pieno; ctx.fill(); ctx.lineWidth = 1.5; ctx.strokeStyle = colore; ctx.stroke(); };
    piano.blocchi.forEach((b, i) => {
      const r = risultato && risultato.blocchi[i];
      if (!acceso(b) || !r) return;
      const colore = COLORI[i % COLORI.length];
      if (b.tipo === 'griglia' && b.area && b.area.length >= 3) { ctx.globalAlpha = 0.9; linea(b.area.concat([b.area[0]]), colore, 1.5); ctx.globalAlpha = 1; }
      if (r.punti && r.punti.length >= 2) linea(r.punti, colore, tappa && tappa.blocco === i ? 3.5 : 2.5);
      if (r.poi) cerchio(r.poi, 5, '#ff9800', '#ff9800');
    });
    sim.tappe.forEach(x => { for (let k = 0; k < x.scattiFatti; k++) if (k % Math.max(1, Math.ceil(x.scatti.length / 400)) === 0) cerchio(x.scatti[k], 3, x.colore, x.colore); });
    const decolli = [];
    if (piano.decollo) decolli.push(['H', piano.decollo]);
    trattePiano().forEach((tr, k) => { const d = piano.decolli && piano.decolli[tr.chiave]; if (d) decolli.push(['H' + (k + 1), d]); });
    ctx.font = 'bold 12px sans-serif'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
    decolli.forEach(([nome, p]) => { cerchio(p, 11, '#000', '#fff'); ctx.fillStyle = '#000'; const q = xy(p); ctx.fillText(nome, q.x, q.y + 1); });
    if (sim.posizione) { const q = xy(sim.posizione); ctx.font = '26px sans-serif'; ctx.fillText('🛸', q.x, q.y); }
    // i testi: nome del piano in alto, stato in basso, fonte delle tegole nell'angolo
    const fascia = (testo, y, altezza, dimensione) => {
      ctx.fillStyle = 'rgba(0,0,0,0.55)'; ctx.fillRect(0, y, W, altezza);
      ctx.fillStyle = '#fff'; ctx.font = `${dimensione}px sans-serif`; ctx.textAlign = 'left'; ctx.fillText(testo, 12, y + altezza / 2 + 1);
    };
    fascia(`Photo3D · ${piano.nome || t('titolo')}`, 0, 30, 15);
    fascia($('simStato').textContent, H - 34, 34, 14);
    ctx.font = '10px sans-serif'; ctx.textAlign = 'right'; ctx.fillStyle = 'rgba(255,255,255,0.85)';
    ctx.fillText(mappa.hasLayer(strade) ? '© OpenStreetMap' : '© Esri, Maxar, Earthstar Geographics', W - 8, H - 44);
  }
  $('videoScarica').onclick = () => {
    if (!video.url) return;
    const a = Object.assign(document.createElement('a'), { href: video.url, download: video.nome || 'simulazione.webm' });
    document.body.appendChild(a); a.click(); a.remove();
  };
  $('videoMp4').onclick = async () => {
    if (!video.blob) return;
    $('videoStato').textContent = t('videoConverto');
    try {
      const r = await api('/api/piano/video/mp4', { method: 'POST', body: video.blob, headers: { 'Content-Type': video.blob.type || 'video/webm' } });
      const blob = await r.blob();
      const url = URL.createObjectURL(blob);
      const nome = (video.nome || 'simulazione.webm').replace(/\.webm$/, '.mp4');
      const a = Object.assign(document.createElement('a'), { href: url, download: nome });
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 2000);
      $('videoStato').textContent = t('videoPronto', nome, num(blob.size / 1048576));
    } catch (e) { messaggio(t('errore', e.message), true); }
  };
  api('/api/piano/video').then(r => r.json()).then(j => { video.ffmpeg = !!j.ffmpeg; }).catch(() => {});

  /** Le tratte del piano nell'ordine di volo, con la chiave «blocco-numero» che usa anche il server. */
  function trattePiano() {
    const out = [];
    if (!risultato) return out;
    piano.blocchi.forEach((b, i) => {
      const r = risultato.blocchi[i];
      if (!acceso(b) || !r || !r.punti || r.punti.length < 2) return;
      const tratte = r.tratte && r.tratte.length ? r.tratte : [{ numero: 1, totale: 1 }];
      tratte.forEach(tr => out.push({ chiave: `${i}-${tr.numero}`, nome: t('trattaDi', b.nome || t(b.tipo), tr.numero, tr.totale) }));
    });
    return out;
  }
  function rendiDecolli() {
    const tratte = trattePiano();
    $('decolli').innerHTML = tratte.length ? tratte.map((tr, k) => {
      const proprio = piano.decolli && piano.decolli[tr.chiave];
      const stato = proprio ? `<span class="proprio">H${k + 1} · ${t('decolloProprio')}</span>` : (piano.decollo ? t('decolloGenerale') : t('decolloPrimo'));
      return `<div class="riga"><span class="tratta-nome"><b>${k + 1}.</b> ${tr.nome} · ${stato}</span>` +
             `<button data-decollo="${tr.chiave}" data-nome="${tr.nome.replace(/"/g, '&quot;')}">📍 ${t('decolloTratta')}</button>` +
             (proprio ? `<button data-togli="${tr.chiave}">${t('decolloTogli')}</button>` : '') + `</div>`;
    }).join('') : `<p class="messaggio">${t('decolliNiente')}</p>`;
  }
  $('decolli').addEventListener('click', e => {
    const b = e.target.closest('button');
    if (!b) return;
    if (b.dataset.decollo) { modoMappa = { tipo: 'decolloTratta', chiave: b.dataset.decollo, nome: b.dataset.nome }; istruzione(); }
    else if (b.dataset.togli && piano.decolli) { delete piano.decolli[b.dataset.togli]; rendiDecolli(); ricalcola(); }
  });
  document.addEventListener('piano-ricalcolato', rendiDecolli);

  /** Le tratte con la loro rotta, per i conti sui decolli. */
  function tratteConRotta() {
    const out = [];
    if (!risultato) return out;
    piano.blocchi.forEach((b, i) => {
      const r = risultato.blocchi[i];
      if (!acceso(b) || !r || !r.punti || r.punti.length < 2) return;
      const tratte = r.tratte && r.tratte.length ? r.tratte : [{ numero: 1, totale: 1, da: 0, a: r.punti.length - 1 }];
      tratte.forEach(tr => out.push({ chiave: `${i}-${tr.numero}`, rotta: r.punti.slice(tr.da, tr.a + 1) }));
    });
    return out;
  }
  const andataRitorno = (decollo, rotta) => metriFra(decollo, rotta[0]) + metriFra(rotta[rotta.length - 1], decollo);
  /**
   * I decolli ottimizzati: per ogni tratta il punto a metà fra primo e ultimo waypoint, che è
   * dove andata e ritorno sommati sono più corti; le tratte i cui punti stanno entro 150 m
   * condividono il decollo (la media dei loro punti), così ci si sposta di rado. Si assegna un
   * decollo proprio solo dove accorcia davvero rispetto a quello che la tratta ha già.
   */
  $('decolliOttimizza').onclick = () => {
    const tratte = tratteConRotta();
    if (!tratte.length) { messaggio(t('decolliNiente'), true); return; }
    const VICINO = 150;
    const gruppi = [];   // { punto, tratte: [indici] }
    tratte.forEach((tr, k) => {
      const a = tr.rotta[0], b = tr.rotta[tr.rotta.length - 1];
      const ideale = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
      const ultimo = gruppi[gruppi.length - 1];
      if (ultimo && metriFra(ultimo.punto, ideale) <= VICINO) {
        const n = ultimo.tratte.length;
        ultimo.punto = [(ultimo.punto[0] * n + ideale[0]) / (n + 1), (ultimo.punto[1] * n + ideale[1]) / (n + 1)];
        ultimo.tratte.push(k);
      } else gruppi.push({ punto: ideale, tratte: [k] });
    });
    // gli anelli girano attorno al rilievo (il tell): un decollo lì dentro sarebbe in cima o sul
    // versante, con le quote sballate; il punto si spinge fuori dal cerchio, dalla parte in cui stava
    // Le zone da evitare: gli anelli (cerchio attorno al centro) e i percorsi chiusi con un punto di
    // mira (il giro importato attorno al tell): dentro non si decolla, il punto si spinge fuori
    // allontanandosi dal centro, con 40 m di margine.
    const dentroPoligono = (p, poly) => {
      let dentro = false;
      for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
        const a = poly[i], b = poly[j];
        if ((a[1] > p[1]) !== (b[1] > p[1]) && p[0] < (b[0] - a[0]) * (p[1] - a[1]) / (b[1] - a[1]) + a[0]) dentro = !dentro;
      }
      return dentro;
    };
    const zone = [];
    piano.blocchi.forEach(b => {
      if (!acceso(b)) return;
      if (b.tipo === 'anello' && b.centro && b.raggio) zone.push({ centro: b.centro, dentro: p => metriFra(b.centro, p) < b.raggio + 40 });
      else if (b.tipo === 'percorso' && b.poi && b.punti && b.punti.length >= 3) {
        const poly = b.punti;
        zone.push({ centro: b.poi, dentro: p => dentroPoligono(p, poly) || poly.some(q => metriFra(q, p) < 40) });
      }
    });
    gruppi.forEach(g => zone.forEach(z => {
      if (!z.dentro(g.punto)) return;
      // dal centro verso il punto, a passi di 10 m, finché non si è fuori (al più 2 km)
      const d0 = metriFra(z.centro, g.punto);
      const dir = d0 > 1 ? [(g.punto[0] - z.centro[0]) / d0, (g.punto[1] - z.centro[1]) / d0] : [1 / 111320, 0];
      for (let d = d0 + 10; d <= 2000; d += 10) {
        const q = [z.centro[0] + dir[0] * d, z.centro[1] + dir[1] * d];
        if (!z.dentro(q)) { g.punto = q; g.spinto = true; break; }
      }
    }));
    let prima = 0, dopo = 0, assegnati = 0;
    const primo = piano.decollo || tratte[0].rotta[0];
    piano.decolli = piano.decolli || {};
    gruppi.forEach(g => g.tratte.forEach(k => {
      const tr = tratte[k];
      const attuale = piano.decolli[tr.chiave] || primo;
      const vecchio = andataRitorno(attuale, tr.rotta), nuovo = andataRitorno(g.punto, tr.rotta);
      prima += vecchio;
      if (nuovo < vecchio - 1 || g.spinto) { piano.decolli[tr.chiave] = g.punto; dopo += nuovo; assegnati++; } else dopo += vecchio;
    }));
    rendiDecolli(); ricalcola();
    const punti = new Set(tratte.map(tr => (piano.decolli[tr.chiave] || primo).join(','))).size;
    messaggio(assegnati ? t('decolliOttimizzati', punti, tratte.length, num((prima - dopo) / 1000)) : t('decolliGiaOttimi'));
  };
  $('decolliTogliTutti').onclick = () => { piano.decolli = {}; rendiDecolli(); ricalcola(); };

  // ---------------------------------------------------------------- testa: nome, camera, batteria
  $('nome').value = piano.nome || '';
  $('nome').oninput = () => { piano.nome = $('nome').value; ricalcola(); };
  $('minuti').value = piano.minutiBatteria;
  $('minuti').oninput = () => { piano.minutiBatteria = parseFloat($('minuti').value) || 18; ricalcola(); };
  $('alta').checked = !!piano.alta;
  $('alta').onchange = () => { piano.alta = $('alta').checked; ricalcola(); };
  /** La spunta dell'alta risoluzione segue la camera scelta: accesa solo se la camera la ha, con i suoi megapixel. */
  function aggiornaCamera() {
    const c = camere.find(x => x.id === piano.camera);
    $('alta').disabled = !(c && c.altaRisoluzione);
    $('altaNome').textContent = (c && c.megapixelAlta ? c.megapixelAlta : 48) + ' MP';
  }
  $('camera').onchange = () => { piano.camera = $('camera').value; aggiornaCamera(); ricalcola(); };
  // dove sono: la posizione del computer, dal browser. Funziona su 127.0.0.1 e su https; su un
  // indirizzo di rete in chiaro il browser la nega, e lo si dice.
  const livelloPosizione = L.layerGroup().addTo(mappa);
  $('doveSono').onclick = () => {
    livelloPosizione.clearLayers();
    if (!navigator.geolocation || !window.isSecureContext) { messaggio(t('posizioneNo'), true); return; }
    messaggio(t('posizioneCerco'));
    mappa.locate({ setView: true, maxZoom: 17, enableHighAccuracy: true, timeout: 15000 });
  };
  mappa.on('locationfound', e => {
    livelloPosizione.clearLayers();
    L.circle(e.latlng, { radius: e.accuracy / 2, color: '#1e88e5', weight: 1, fillOpacity: 0.1 }).addTo(livelloPosizione);
    L.circleMarker(e.latlng, { radius: 6, color: '#fff', weight: 2, fillColor: '#1e88e5', fillOpacity: 1 }).addTo(livelloPosizione);
    messaggio(t('posizioneTrovata', Math.round(e.accuracy / 2)));
  });
  mappa.on('locationerror', e => { messaggio(t(e.code === 1 ? 'posizioneNegata' : 'posizioneNo'), true); });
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
        if (['xlsx', 'html', 'immagini'].includes(btn.dataset.esporta)) messaggio(t('esportoMappe'));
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

  // ---------------------------------------------------------------- DJI Fly: il KMZ nel telecomando o nel telefono
  let flyCartelle = [];   // [{percorso, missioni: [{cartella, modificato, punti, autore}]}]
  let flyTratte = [];     // [{nome, byte, punti}]
  function flyQuando(m) {
    if (!m.modificato) return '';
    const d = new Date(typeof m.modificato === 'number' ? m.modificato * 1000 : m.modificato);
    return isNaN(d) ? '' : d.toLocaleString(IT ? 'it-IT' : 'en-GB', { dateStyle: 'short', timeStyle: 'short' });
  }
  // le missioni fittizie: quelle lette dal dispositivo più i nomi scritti a mano, uno per riga
  function flyNomiDigitati() {
    const visti = new Set();
    return $('flyNomi').value.split(/[\n,;]+/).map(n => n.trim()).filter(n => n && !visti.has(n) && visti.add(n));
  }
  function flyMissioni() {
    const c = flyCartelle.find(x => x.percorso === $('flyCartella').value);
    const lette = c ? c.missioni : [];
    const note = new Set(lette.map(m => m.cartella));
    return lette.concat(flyNomiDigitati().filter(n => !note.has(n)).map(n => ({ cartella: n, digitata: true })));
  }
  function flyNota(m) {
    // il nome che DJI Fly mostra è l'ora di creazione (le missioni non si rinominano)
    return [m.nomeDji || flyQuando(m), m.punti != null ? t('flyPunti', m.punti) : '', m.autore === 'Photo3D' ? 'Photo3D' : ''].filter(Boolean).join(' · ');
  }
  // l'ora di creazione (il nome in DJI Fly) viene dal file della fittizia; se il file è già un KMZ di
  // Photo3D (sovrascritto senza conservarla), vale quella ricordata nel piano
  function flyCreazione(cartella) {
    const m = flyMissioni().find(x => x.cartella === cartella);
    const ricordata = Object.values(piano.djiFly || {}).find(v => v && v.cartella === cartella) || {};
    if (m && m.creata && m.autore !== 'Photo3D') return { nome: m.nomeDji || '', creata: m.creata };
    if (ricordata.creata || ricordata.nomeDji) return { nome: ricordata.nomeDji || '', creata: ricordata.creata || null };
    return m && m.creata ? { nome: m.nomeDji || '', creata: m.creata } : { nome: '', creata: null };
  }
  function flyNomeDji(cartella) { return flyCreazione(cartella).nome; }
  function flyCreata(cartella) { return flyCreazione(cartella).creata; }
  // il piano ricorda quale missione di DJI Fly è ogni tratta: finisce nella scheda e sulle mappe
  function flyAnnota() {
    const voci = {};
    flyInput().forEach((i, k) => {
      const c = i.value.trim();
      const tr = flyTratte[k];
      if (c && tr && tr.chiave) voci[tr.chiave] = { cartella: c, nomeDji: flyNomeDji(c) || null, creata: flyCreata(c) };
      const nome = i.parentElement.querySelector('.fly-nome-dji');
      if (nome) nome.textContent = c && flyNomeDji(c) ? t('flyNomeDji', flyNomeDji(c)) : '';
    });
    piano.djiFly = voci;
    try { localStorage.setItem('photo3d.piano.bozza', JSON.stringify(piano)); } catch (e) { /* niente spazio */ }
  }
  function flyInput() { return [...document.querySelectorAll('#flyTratte input')]; }
  // la tendina di una tratta propone solo le missioni non ancora assegnate alle altre
  function flyLista(input) {
    const altre = new Set(flyInput().filter(i => i !== input).map(i => i.value.trim()).filter(Boolean));
    $('flyMissioni').innerHTML = flyMissioni().filter(m => !altre.has(m.cartella))
      .map(m => `<option value="${m.cartella}">${flyNota(m)}</option>`).join('');
  }
  function flyDoppioni() {
    const conta = {};
    flyInput().forEach(i => { const v = i.value.trim(); if (v) conta[v] = (conta[v] || 0) + 1; });
    flyInput().forEach(i => i.classList.toggle('doppione', conta[i.value.trim()] > 1));
    return Object.keys(conta).filter(v => conta[v] > 1);
  }
  function flyRendi() {
    const missioni = flyMissioni();
    const scelti = flyInput().map(i => i.value.trim());
    // l'abbinamento ricordato nel piano vale prima di tutto; poi le fittizie ancora vergini, in ordine di creazione,
    // e per ultime quelle che contengono già un KMZ di Photo3D
    const ricordate = flyTratte.map((tr, i) => scelti[i] || ((piano.djiFly || {})[tr.chiave] || {}).cartella || '');
    const usate = new Set(ricordate.filter(Boolean));
    const libere = missioni.filter(m => !usate.has(m.cartella)).sort((a, b) => (a.autore === 'Photo3D') - (b.autore === 'Photo3D')).map(m => m.cartella);
    $('flyTratte').innerHTML = flyTratte.length ? flyTratte.map((tr, i) => {
      const valore = ricordate[i] || libere.shift() || '';   // ogni tratta prende la prima missione libera
      return `<div class="riga"><span class="fly-tratta" title="${tr.nome}">${i + 1}. ${tr.nome} · ${t('flyPunti', tr.punti == null ? '?' : tr.punti)}</span>` +
             `<input type="text" list="flyMissioni" value="${valore}" placeholder="${t('flyContenitore')}" spellcheck="false">` +
             `<span class="fly-nome-dji"></span></div>`;
    }).join('') : `<p class="messaggio">${t('flyNienteTratte')}</p>`;
    flyLista(null);
    flyDoppioni();
    flyAnnota();
  }
  $('flyTratte').addEventListener('focusin', e => { if (e.target.matches('input')) flyLista(e.target); });
  $('flyTratte').addEventListener('input', e => { if (e.target.matches('input')) { flyLista(e.target); flyDoppioni(); flyAnnota(); } });
  $('flyNomi').oninput = async () => {
    try { if (!flyTratte.length) await flyTratteDelPiano(); flyRendi(); } catch (e) { messaggio(t('errore', e.message), true); }
  };
  function flyElencoCartelle(scegli) {
    $('flyCartella').innerHTML = flyCartelle.length
      ? flyCartelle.map(c => `<option value="${c.percorso}" ${c.percorso === scegli ? 'selected' : ''}>${c.solaLettura ? t('flySolaLettura') + ' · ' : ''}${t('flyMissioniN', c.missioni.length)} · ${c.percorso}</option>`).join('')
      : `<option value="">${t('flyNessuna').split('.')[0]}</option>`;
  }
  async function flyTratteDelPiano() {
    flyTratte = await (await api('/api/piano/dji-fly/tratte', { method: 'POST',
      headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(piano) })).json();
  }
  $('flyCerca').onclick = async () => {
    try {
      const r = await (await api('/api/piano/dji-fly/cartelle')).json();
      flyCartelle = r.cartelle;
      flyElencoCartelle(flyCartelle.length ? flyCartelle[0].percorso : '');
      await flyTratteDelPiano();
      flyRendi();
      flyAvvisaSolaLettura();
      messaggio(flyCartelle.length ? t('flyTrovate', flyCartelle.length) : t('flyNessuna'), !flyCartelle.length);
    } catch (e) { messaggio(t('errore', e.message), true); }
  };
  $('flyApri').onclick = async () => {
    const percorso = $('flyPercorso').value.trim();
    if (!percorso) { messaggio(t('flyServeCartella'), true); return; }
    try {
      const r = await (await api('/api/piano/dji-fly/cartelle?' + new URLSearchParams({ percorso }))).json();
      flyCartelle = flyCartelle.filter(c => !r.cartelle.some(n => n.percorso === c.percorso)).concat(r.cartelle);
      flyElencoCartelle(r.cartelle[0].percorso);
      await flyTratteDelPiano();
      flyRendi();
      messaggio(t('flyMissioniN', r.cartelle[0].missioni.length));
    } catch (e) { messaggio(t('errore', e.message), true); }
  };
  function flyAvvisaSolaLettura() {
    const c = flyCartelle.find(x => x.percorso === $('flyCartella').value);
    if (c && c.solaLettura) flyStato(t('flySolaLetturaSpiega'), false);
    else if (!$('flyStato').classList.contains('errore') && $('flyStato').textContent === t('flySolaLetturaSpiega')) flyStato('', false);
  }
  $('flyCartella').onchange = () => { flyInput().forEach(i => { i.value = ''; }); flyRendi(); flyAvvisaSolaLettura(); };
  function flyContenitori() {
    const nomi = flyInput().map(i => i.value.trim());
    if (!nomi.length || nomi.some(n => !n)) { messaggio(t('flyServeNomi'), true); return null; }
    const doppie = flyDoppioni();
    if (doppie.length) { messaggio(t('flyDoppioni', doppie.join(', ')), true); return null; }
    return nomi;
  }
  // lo stato della copia sta nel pannello, sotto i pulsanti: il messaggio in fondo alla pagina non si vede
  function flyStato(testo, errore = false, barra = null) {
    $('flyAvanzamento').hidden = false;
    $('flyStato').textContent = testo || '';
    $('flyStato').classList.toggle('errore', !!errore);
    if (barra) { $('flyBarra').max = barra[1]; $('flyBarra').value = barra[0]; }
  }
  function flyEsito(k, esito, male) {
    const li = document.createElement('li');
    li.textContent = `${male ? '✗' : '✓'} ${k + 1}. ${esito}`;
    li.classList.toggle('male', !!male);
    $('flyEsiti').appendChild(li);
  }
  $('flyCopia').onclick = async () => {
    const bottoni = [$('flyCopia'), $('flyZip'), $('flyCerca'), $('flyApri')];
    try {
      if (!flyTratte.length) { await flyTratteDelPiano(); flyRendi(); }
      const percorso = $('flyCartella').value || $('flyPercorso').value.trim();
      const scelta = flyCartelle.find(c => c.percorso === percorso);
      if (!percorso || (scelta && scelta.solaLettura)) {
        const mac = navigator.platform.startsWith('Mac') || /Macintosh/.test(navigator.userAgent);
        flyStato(mac || (scelta && scelta.solaLettura) ? t('flyMacNiente') : t('flyServeCartella'), true);
        messaggio(t('flyServeCartella'), true); return;
      }
      const contenitori = flyContenitori();
      if (!contenitori) { flyStato(t('flyServeNomi'), true); return; }
      $('flyEsiti').innerHTML = '';
      bottoni.forEach(b => { b.disabled = true; });
      let bene = 0, male = 0;
      for (let k = 0; k < contenitori.length; k++) {   // una tratta per volta: barra e verifica
        flyStato(t('flyCopio', k + 1, contenitori.length, flyTratte[k] ? flyTratte[k].nome : ''), false, [k, contenitori.length]);
        let r;
        try {
          r = await (await api('/api/piano/dji-fly/copia', { method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ piano, percorso, contenitori, solo: k, create: contenitori.map(flyCreata) }) })).json();
        } catch (e) {
          flyEsito(k, `${contenitori[k]}: ${e.message}`, true);
          flyStato(t('flyFermato', k + 1, e.message), true, [k, contenitori.length]);
          return;
        }
        const e = r.copiati[0] || {};
        const ok = e.verificato !== false;
        if (ok) bene++; else male++;
        flyEsito(k, t('flyEsito', e.tratta || flyTratte[k]?.nome || '', e.contenitore, e.byte, e.letti == null ? '?' : e.letti), !ok);
        flyStato('', false, [k + 1, contenitori.length]);
      }
      flyStato(male ? t('flyFineMale', bene, contenitori.length, male) : t('flyFine', bene, contenitori.length), !!male, [contenitori.length, contenitori.length]);
      messaggio(t('flyCopiato', bene, percorso), !!male);
      // si rilegge il dispositivo: le missioni ora portano i punti e la firma Photo3D
      try {
        const r = await (await api('/api/piano/dji-fly/cartelle?' + new URLSearchParams({ percorso }))).json();
        flyCartelle = flyCartelle.filter(c => !r.cartelle.some(n => n.percorso === c.percorso)).concat(r.cartelle);
        flyElencoCartelle(r.cartelle[0].percorso); flyRendi();
      } catch (e) { /* la copia è fatta: la rilettura è solo di conforto */ }
    } catch (e) { flyStato(t('errore', e.message), true); messaggio(t('errore', e.message), true); }
    finally { bottoni.forEach(b => { b.disabled = false; }); }
  };
  $('flyZip').onclick = async () => {
    try {
      if (!flyTratte.length) { await flyTratteDelPiano(); flyRendi(); }
      if (flyInput().some(i => !i.value.trim()) && flyNomiDigitati().length) flyRendi();
      const contenitori = flyContenitori();
      if (!contenitori) return;
      const r = await api('/api/piano/dji-fly/zip', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ piano, contenitori, create: contenitori.map(flyCreata) }) });
      const nome = (r.headers.get('Content-Disposition') || '').match(/filename="([^"]+)"/);
      const url = URL.createObjectURL(await r.blob());
      const a = Object.assign(document.createElement('a'), { href: url, download: nome ? nome[1] : 'dji-fly.zip' });
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 2000);
    } catch (e) { messaggio(t('errore', e.message), true); }
  };
  // le tratte da copiare seguono il piano: appena il pannello è stato usato, si riallineano a ogni ricalcolo
  document.addEventListener('piano-ricalcolato', async () => {
    if (!flyTratte.length && !flyCartelle.length) return;
    try { await flyTratteDelPiano(); flyRendi(); } catch (e) { /* il messaggio lo dà già il ricalcolo */ }
  });

  // ---------------------------------------------------------------- progettista: obiettivo, terreno, AI
  // L'utente dice che cosa vuole ottenere; il server calcola quota, sovrapposizioni e passate, e
  // spiega ogni scelta. Con l'AI accesa Claude sceglie per primo, ma i numeri li rifà il server.
  let obiettivi = [];
  const nomeObiettivo = o => (IT ? o.nome : (o.nomeEn || o.nome));
  const spiegaObiettivo = o => (IT ? o.descrizione : (o.descrizioneEn || o.descrizione));
  const obiettivoScelto = () => obiettivi.find(o => o.id === $('progObiettivo').value) || obiettivi[0];

  function progAggiornaObiettivo() {
    const o = obiettivoScelto();
    if (!o) return;
    $('progUnita').textContent = `${t('progValore')} (${o.unita})`;
    const v = $('progValore');
    v.min = o.minimo; v.max = o.massimo; v.step = o.minimo < 1 ? 0.1 : 0.5;
    if (!(parseFloat(v.value) >= o.minimo && parseFloat(v.value) <= o.massimo)) v.value = o.valore;
    $('progNota').textContent = spiegaObiettivo(o);
  }

  function progArea() {
    // l'area su cui progettare: quella del blocco scelto se è una griglia disegnata, se no la prima che c'è
    const b = piano.blocchi[scelto];
    if (b && b.tipo === 'griglia' && (b.area || []).length >= 3) return b.area;
    const g = piano.blocchi.find(x => x.tipo === 'griglia' && (x.area || []).length >= 3);
    return g ? g.area : null;
  }

  function progMostraMotivi(motivi, ai = false, avvertenze = []) {
    $('progMotivi').innerHTML = (motivi || []).map(m => {
      const classe = avvertenze.includes(m) ? 'avviso' : (ai && m === motivi[0] ? 'ai' : '');
      return `<li class="${classe}">${m.replace(/[<>&]/g, c => ({ '<': '&lt;', '>': '&gt;', '&': '&amp;' }[c]))}</li>`;
    }).join('');
  }

  function progLavora(sì) { $('progetto').classList.toggle('lavora', sì); }

  async function progChiediPiano() {
    const area = progArea();
    if (!area) { messaggio(t('progServeArea'), true); return; }
    const conAi = $('progAi').checked;
    if (piano.blocchi.length && !confirm(t('progConferma'))) return;
    messaggio(t(conAi ? 'progLavoroAi' : 'progLavoro'));
    progLavora(true);
    try {
      const corpo = {
        area, camera: piano.camera, minutiBatteria: piano.minutiBatteria, nome: piano.nome || $('nome').value || '',
        decollo: piano.decollo || null, modo: 'per_punto',
      };
      let r;
      if (conAi) {
        r = await json('/api/piano/ai/consiglia', Object.assign(corpo, { richiesta: $('progRichiesta').value }));
      } else {
        r = await json('/api/piano/progetta', Object.assign(corpo, {
          obiettivo: $('progObiettivo').value, valore: parseFloat($('progValore').value),
          alta: $('alta').checked, seguiTerreno: $('progSegui').checked,
          dettaglioTerreno: piano.dettaglioTerreno,
        }));
      }
      const fatto = r.piano;
      piano = Object.assign({}, piano, {
        alta: fatto.alta, blocchi: fatto.blocchi, obiettivo: fatto.obiettivo,
        seguiTerreno: fatto.seguiTerreno, quotaDecollo: fatto.quotaDecollo,
      });
      if (!piano.seguiTerreno) { delete piano.seguiTerreno; delete piano.quotaDecollo; }
      $('alta').checked = !!fatto.alta;
      $('progSegui').checked = !!fatto.seguiTerreno;
      if (conAi && fatto.obiettivo) {           // l'AI ha scelto: il menu mostra la sua scelta
        $('progObiettivo').value = fatto.obiettivo.id;
        $('progValore').value = fatto.obiettivo.valore;
        progAggiornaObiettivo();
      }
      progMostraMotivi(r.motivi, conAi, (r.ai && r.ai.avvertenze) || []);
      scelto = 0; modoMappa = null; istruzione();
      rendi(); ricalcola(); inquadra();
      const tot = r.conti.totale;
      messaggio(t('progFatto', piano.blocchi.length, tot.scatti, num(tot.batterie), num(r.gsd, 2)));
    } catch (e) { messaggio(t('errore', e.message), true); }
    finally { progLavora(false); }
  }

  // il rilievo e le isoipse sulla mappa: si vede se le quote sono quelle vere prima di fidarsene
  let terreno = null;          // { immagine, curve: [...] } quando è acceso
  const livelloTerreno = L.layerGroup();

  function progTogliTerreno() {
    if (!terreno) return;
    livelloTerreno.clearLayers();
    mappa.removeLayer(livelloTerreno);
    terreno = null;
    $('progLegenda').hidden = true;
    $('progTerreno').classList.remove('attivo');
  }

  function progDisegnaTerreno(d) {
    livelloTerreno.clearLayers();
    L.imageOverlay(d.png, d.bordi, { opacity: 0.6, interactive: false }).addTo(livelloTerreno);
    // le isoipse: una ogni passo, più marcata ogni cinque, con la quota che compare passandoci sopra
    d.curve.forEach((c, k) => {
      const grossa = Math.abs(Math.round(c.quota / d.passo)) % 5 === 0;
      c.linee.forEach(linea => {
        L.polyline(linea, { color: grossa ? '#5d4037' : '#795548', weight: grossa ? 2 : 1, opacity: 0.9 })
          .bindTooltip(`${num(c.quota, 0)} m`, { sticky: true, className: 'isoipsa-etichetta' })
          .addTo(livelloTerreno);
      });
    });
    livelloTerreno.addTo(mappa);
    livelloTerreno.bringToFront?.();
    terreno = d;
    $('progScalaMin').textContent = `${num(d.minima, 0)} m`;
    $('progScalaMax').textContent = `${num(d.massima, 0)} m`;
    $('progScalaIso').textContent = `${num(d.passo, 0)} m`;
    $('progLegenda').hidden = false;
    $('progTerreno').classList.add('attivo');
  }

  async function progQuoteTerreno() {
    if (terreno) { progTogliTerreno(); messaggio(t('progQuoteVia')); return; }
    const area = progArea();
    if (!area) { messaggio(t('progServeArea'), true); return; }
    progLavora(true);
    messaggio(t('progScarico'));
    try {
      const d = await json('/api/piano/terreno', { area, dettaglio: piano.dettaglioTerreno });
      $('progNota').textContent = t('progTerrenoRiga', num(d.minima, 0), num(d.massima, 0), num(d.dislivello, 0),
                                    num(d.pendenzaGradi, 1), num(d.ettari, 1));
      const r = await json('/api/piano/terreno/rilievo', { area, dettaglio: piano.dettaglioTerreno });
      progDisegnaTerreno(r);
      messaggio(t('progQuoteViste', num(r.minima, 0), num(r.massima, 0), num(r.passo, 0), num(r.passoM, 0)));
    } catch (e) { messaggio(t('errore', e.message), true); }
    finally { progLavora(false); }
  }

  /** «Segui il terreno» di un blocco: le quote per punto si calcolano (o si tolgono) solo lì. */
  async function progSeguiBlocco(i, acceso) {
    progLavora(true);
    try {
      const r = await json('/api/piano/terreno/applica', { piano, blocco: i, attivo: acceso, dettaglio: piano.dettaglioTerreno, demSessione: piano.demSessione });
      piano = r.piano;
      if (!acceso) messaggio(t('progSeguiVia'));
      else if (!piano.decollo && !(r.terreno.avvisi || []).length) {
        messaggio(t('terrenoSenzaDecollo'), true);
      } else {
        const base = t('progSeguiOk', num(r.terreno.minima, 0), num(r.terreno.massima, 0),
                       num(r.terreno.quotaDecollo, 0));
        const limite = (r.terreno.avvisi || []).find(a => a.tipo === 'oltre_limite_di_serie');
        if (limite && limite.alTetto) {
          messaggio(t('terrenoAlTetto'), true);
        } else if (limite) {
          // la sicurezza passa davanti a tutto il resto: si dice coi numeri, e in rosso
          messaggio(t(limite.pericolo ? 'terrenoPericolo' : 'terrenoLimite', num(limite.quotaMassima, 0),
                      limite.dalSuoloSeNonAlzi == null ? '?' : num(limite.dalSuoloSeNonAlzi, 0)), true);
        } else {
          messaggio(r.terreno.dem && r.terreno.scartoM != null
            ? `${base} · ${t('demScarto', piano.demSessione, num(r.terreno.scartoM, 1))}` : base);
        }
      }
      rendi(); ricalcola();
    } catch (e) {
      piano.blocchi[i].seguiTerreno = !acceso;
      messaggio(t('errore', e.message), true);
      rendi();
    } finally { progLavora(false); }
  }

  async function progSeguiTerreno(acceso) {
    if (!piano.blocchi.length) return;           // senza blocchi vale solo come scelta per il prossimo piano
    progLavora(true);
    try {
      const r = await json('/api/piano/terreno/applica', { piano, attivo: acceso, dettaglio: piano.dettaglioTerreno, demSessione: piano.demSessione });
      piano = r.piano;
      if (!acceso) { delete piano.seguiTerreno; delete piano.quotaDecollo; }
      messaggio(acceso ? t('progSeguiOk', num(r.terreno.minima, 0), num(r.terreno.massima, 0), num(r.terreno.quotaDecollo, 0))
                       : t('progSeguiVia'));
      rendi(); ricalcola();
    } catch (e) {
      $('progSegui').checked = !acceso;
      messaggio(t('errore', e.message), true);
    } finally { progLavora(false); }
  }

  async function progStatoAi() {
    try {
      const s = await (await api('/api/piano/ai')).json();
      $('progChiaveRiga').hidden = s.pronta;
      $('progDimentica').hidden = !s.pronta || s.origine === 'ambiente';
      $('progChiaveStato').textContent = !s.pronta ? t('progChiaveNo')
        : (s.origine === 'ambiente' ? t('progChiaveAmbiente', s.coda) : t('progChiaveOk', s.coda, s.file));
    } catch (e) { $('progChiaveStato').textContent = t('errore', e.message); }
  }

  $('progDem').onchange = e => {
    piano.demSessione = e.target.value || undefined;
    const daRifare = piano.blocchi.map((b, i) => (b.seguiTerreno ? i : -1)).filter(i => i >= 0);
    ricalcola();
    daRifare.forEach(i => progSeguiBlocco(i, true));
  };
  $('progDettaglio').onchange = e => {
    piano.dettaglioTerreno = e.target.value;
    // le quote già calcolate sono a un'altra maglia: si rifanno i blocchi che seguono il terreno
    const daRifare = piano.blocchi.map((b, i) => (b.seguiTerreno ? i : -1)).filter(i => i >= 0);
    ricalcola();
    daRifare.forEach(i => progSeguiBlocco(i, true));
  };
  $('progObiettivo').onchange = progAggiornaObiettivo;
  $('progArea').onclick = () => { nuovoBlocco('griglia'); };
  $('progFai').onclick = progChiediPiano;
  $('progTerreno').onclick = progQuoteTerreno;
  $('progSegui').onchange = e => progSeguiTerreno(e.target.checked);
  $('progAi').onchange = e => { $('progAiRiquadro').hidden = !e.target.checked; if (e.target.checked) progStatoAi(); };
  $('progRegistra').onclick = async () => {
    try {
      await json('/api/piano/ai/chiave', { chiave: $('progChiave').value });
      $('progChiave').value = '';
      await progStatoAi();
    } catch (e) { $('progChiaveStato').textContent = t('errore', e.message); }
  };
  $('progDimentica').onclick = async () => {
    try { await api('/api/piano/ai/chiave', { method: 'DELETE' }); messaggio(t('progChiaveTolta')); await progStatoAi(); }
    catch (e) { $('progChiaveStato').textContent = t('errore', e.message); }
  };

  // ---------------------------------------------------------------- la procedura a passi
  // Ogni passo dice da solo a che punto è: una spunta quando è fatto, una riga che riassume che
  // cosa c'è dentro, e all'apertura si spalanca il primo che resta da fare.
  let pianoSalvato = false;
  function statoPassi() {
    const conGeometria = piano.blocchi.filter(b => (b.area || []).length >= 3 || b.centro || (b.punti || []).length >= 2);
    const tot = risultato && risultato.totale;
    const c = mappa.getCenter();
    const seguono = piano.blocchi.filter(b => b.seguiTerreno && b.quote).length;
    const cam = camere.find(x => x.id === piano.camera);
    return [
      { id: 'passo1', fatto: mappa.getZoom() >= 12 || conGeometria.length > 0,
        riassunto: mappa.getZoom() >= 12 ? t('r_dove', num(c.lat, 4), num(c.lng, 4)) : t('r_niente') },
      { id: 'passo2', fatto: true, riassunto: cam ? `${cam.nome} · ${piano.minutiBatteria} min` : '' },
      { id: 'progetto', fatto: conGeometria.length > 0, riassunto: conGeometria.length ? t('r_area') : t('r_niente') },
      { id: 'passo4', fatto: !!tot && tot.scatti > 0,
        riassunto: tot && tot.scatti > 0 ? t('r_blocchi', tot.blocchi, tot.scatti, num(tot.batterie)) : t('r_niente') },
      { id: 'passo5', fatto: seguono > 0, facoltativo: true,
        riassunto: seguono ? t('r_terrenoSi', seguono) : t('r_terrenoNo') },
      { id: 'simulazione', fatto: !!piano.decollo,
        riassunto: piano.decollo ? t('r_decolloSi', tot ? tot.tratte : 0) : t('r_decolloNo') },
      { id: 'passo7', fatto: pianoSalvato, riassunto: pianoSalvato ? t('r_salvato') : t('r_daSalvare') },
      { id: 'djifly', fatto: false, facoltativo: true, riassunto: '' },
    ];
  }
  function aggiornaPassi(apriIlPrimo = false) {
    // con DJI Fly nessuno corregge le quote al volo: va detto proprio lì dove si copia
    const segue = piano.blocchi.some(b => b.seguiTerreno && b.quote);
    const spiega = $('flySpiega');
    if (spiega) {
      spiega.textContent = (segue ? t('terrenoDjiFly') + ' ' : '') + t('flySpiega');
      spiega.classList.toggle('errore', segue);
    }
    const passi = statoPassi();
    const primoDaFare = passi.find(p => !p.fatto && !p.facoltativo);
    passi.forEach((p, k) => {
      const el = $(p.id);
      if (!el) return;
      el.classList.toggle('fatto', p.fatto);
      el.classList.toggle('daFare', primoDaFare === p);
      const r = $('riassunto' + (k + 1));
      if (r) r.textContent = p.riassunto;
      if (apriIlPrimo) el.open = primoDaFare ? primoDaFare === p : p.id === 'passo7';
    });
  }
  document.addEventListener('piano-ricalcolato', () => aggiornaPassi());
  mappa.on('moveend', () => aggiornaPassi());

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
    fermaSim(); $('simStato').textContent = '';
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
      if (r.piano) { piano = r.piano; rendi(); }
      pianoSalvato = true; aggiornaPassi();
      const rifatti = (r.terreno && r.terreno.rifatti || []).length;
      const falliti = (r.terreno && r.terreno.falliti || []);
      messaggio(falliti.length ? t('salvatoSenzaTerreno', r.id, falliti[0].motivo)
                : rifatti ? t('salvatoTerreno', r.id, rifatti) : t('salvato', r.id), falliti.length > 0);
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
      $('alta').checked = !!piano.alta; $('camera').value = piano.camera || 'mini4pro'; aggiornaCamera();
      scelto = piano.blocchi.length ? 0 : -1; modoMappa = null; istruzione();
      rendi(); ricalcola(); inquadra();
      setTimeout(() => { pianoSalvato = true; aggiornaPassi(true); }, 600);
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
      // due gruppi: i droni che l'app Android pilota, e quelli che volano il KMZ solo da DJI Fly
      const opzione = c => `<option value="${c.id}" ${c.id === piano.camera ? 'selected' : ''}>${c.nome}</option>`;
      const gruppo = g => camere.filter(c => (c.gruppo || (c.soloFly ? 'fly' : 'sdk')) === g).map(opzione).join('');
      $('camera').innerHTML = `<optgroup label="${t('gruppoSdk')}">${gruppo('sdk')}</optgroup>`
        + `<optgroup label="${t('gruppoFly')}">${gruppo('fly')}</optgroup>`
        + `<optgroup label="${t('gruppoAltro')}">${gruppo('altro')}</optgroup>`;
      aggiornaCamera();
    } catch (e) { messaggio(t('errore', e.message), true); }
    try {
      const dem = await (await api('/api/piano/terreno/dem')).json();
      $('progDem').innerHTML = `<option value="">${t('demLibero')}</option>` + dem.map(d =>
        `<option value="${d.id}" ${d.id === piano.demSessione ? 'selected' : ''}>` +
        `${t('demVolo', d.nome, num(d.magliaM ?? 0, 2))}</option>`).join('');
      const dettagli = await (await api('/api/piano/terreno/dettagli')).json();
      $('progDettaglio').innerHTML = dettagli.map(d =>
        `<option value="${d.id}" ${d.id === (piano.dettaglioTerreno || 'normale') ? 'selected' : ''}>` +
        `${t('dettaglio_' + d.id, num(d.magliaM, 0))}</option>`).join('');
      obiettivi = await (await api('/api/piano/obiettivi')).json();
      $('progObiettivo').innerHTML = obiettivi.map(o => `<option value="${o.id}">${nomeObiettivo(o)}</option>`).join('');
      progAggiornaObiettivo();
      $('progSegui').checked = !!piano.seguiTerreno;
    } catch (e) { messaggio(t('errore', e.message), true); }
    await elencaSalvati();
    scelto = piano.blocchi.length ? 0 : -1;
    rendi();
    ricalcola();
    if (piano.blocchi.length) inquadra();
    setTimeout(() => {
      aggiornaPassi(true);                           // dopo il primo calcolo: si apre il passo da fare
      // …a meno che l'indirizzo non ne chieda uno: /piano#passo4 apre i blocchi (guida, assistenza)
      const chiesto = location.hash && document.getElementById(location.hash.slice(1));
      if (chiesto && chiesto.tagName === 'DETAILS') {
        document.querySelectorAll('details.passo').forEach(d => { d.open = d === chiesto; });
      }
    }, 600);
  })();
})();
