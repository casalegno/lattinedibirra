/* =============================================================================
   lattinedbirra / app/static/js/app.js
   -----------------------------------------------------------------------------
   Tutto il comportamento "attivo" delle pagine, in un unico file:

     1. FOTO
        - DESKTOP: apertura webcam -> scatto -> invio a /api/foto -> anteprima
        - MOBILE:  il pulsante marrone «Scatta!» apre la fotocamera di
          sistema (#foto-camera, capture="environment")
        - "Carica foto": un semplice input[type=file], la scelta della
          sorgente la fa il SISTEMA OPERATIVO (nessuna modale nostra)

     4. CAMPO COLORE
        - range a 12 tacche della scala EBC: mentre si trascina,
          aggiorna pallino ed etichetta dell'anteprima
        - i colori arrivano da app/palette.py via data-colori (JSON)

     6. FILTRI ELENCO
        - nessun pulsante "Filtra": i filtri si applicano da soli
        - scarica i soli nuovi risultati e li inserisce in .risultati
          (niente ricaricamento completo, la URL resta allineata)

     5. COLLEGAMENTO STILE <-> COLORE
        - sincronizza il menu "Stile" e il range "Colore" nelle due
          direzioni usando lo stesso criterio "valore EBC più vicino"
        - un flag (sincronizzaStileColore) spezza il ciclo dei due eventi
        - in tutti i casi: invio a /api/foto -> anteprima + foto_path

     2. SCANSIONE CODICE (EAN-13 + QR)
        - apre la modale con la webcam usando la libreria html5-qrcode
          (scaricata localmente in /static/vendor: nessuna CDN esterna)
        - appena un codice viene letto, fa una richiesta GET /api/cerca
        - se la birra ESISTE  -> redirect sulla scheda
        - se NON esiste      -> redirect sul form con ?codice= (pre-popolato)
        - la FOTO di un codice già scattata non viene decodificata qui:
          va a POST /api/codice (pyzbar, lato server) e da lì si rientra
          nello stesso onCodiceLetto() della scansione live

     3. MODALE "NUOVO BIRRIFICIO" (solo nella pagina del form birra)
        - il pulsante «+» accanto al menu apre la modale a schermo intero
        - il form dentro la modale viene inviato via fetch a POST /api/birrifici
        - a salvataggio riuscito la nuova voce entra nel <select> ed è
          selezionata: nessun reload della pagina

   AUTENTICAZIONE: ogni fetch manda l'header Authorization costruito dal
   cookie del token (intestazioneAuth). Se il server risponde 401,
   se401() porta al login con next= per tornare dove si era.

   Nessuna dipendenza esterna oltre a html5-qrcode: vanilla JS, leggibile.
   ============================================================================= */

/* ---------------------------------------------------------------------------
   Utility generiche
   --------------------------------------------------------------------------- */

/** Mostra un messaggio transitorio all'utente dentro l'elemento specificato.
 *  Serve per dare feedback subito (es. "invio foto in corso…") senza
 *  ricaricare la pagina. */
function mostraStato(idElemento, testo) {
  const el = document.getElementById(idElemento);
  if (el) el.textContent = testo;
}

/** Intestazione "Authorization: Bearer <token>" costruita dal cookie.
 *
 *  Il token arriva nel cookie quando si fa il login (impostato da app/
 *  routers/auth.py con httponly=False apposta: il JS deve poterlo leggere
 *  per metterlo nelle chiamate fetch). Se il cookie non c'è (non loggato,
 *  oppure AUTH_MODE=none) si restituisce un oggetto vuoto: la richiesta
 *  parte lo stesso e tocca al server decidere se basta.
 *
 *  ATTENZIONE: il nome del cookie ("token") deve restare uguale a quello
 *  in app/auth.py (COOKIE_TOKEN), altrimenti il JS non lo trova più. */
function intestazioneAuth() {
  const corrispondenza = document.cookie.match(/(?:^|;\s*)token=([^;]+)/);
  if (!corrispondenza) return {};
  return { Authorization: "Bearer " + decodeURIComponent(corrispondenza[1]) };
}

/** Se la risposta è 401 il token non vale (mancante, scaduto o revocato):
 *  si va alla pagina di login ricordando dove tornare dopo.
 *
 *  Ritorna true se ha interrotto il flusso, così il chiamante può uscire
 *  subito senza provare a leggere un JSON di errore.
 *
 *  FUNZIONA ANCHE CON AUTH_MODE=none: in quella modalità il server non
 *  risponde MAI 401, quindi questo controllo non scatta mai. */
function se401(risposta) {
  if (risposta.status !== 401) return false;
  const prossimo = window.location.pathname + window.location.search;
  window.location.href = "/login?next=" + encodeURIComponent(prossimo);
  return true;
}


/* ===========================================================================
   1. FOTO — webcam + upload + modale scelte (mobile)
   =========================================================================== */

/** Stream attivo della webcam (serve per fermarla quando si chiude). */
let streamWebcam = null;

/** True se siamo nella vista "mobile".
 *
 *  Usa LO STESSO breakpoint del CSS (640px): in questo modo ciò che il JS
 *  considera "mobile" coincide con ciò che il CSS nasconde/mostra, e non
 *  serve duplicare la soglia in due posti diversi.
 *
 *  matchMedia è l'API standard del browser per interrogare una media query;
 *  .matches risponde "questa larghezza soddisfa la condizione?". */
const suMobile = () => window.matchMedia("(max-width: 640px)").matches;

/** Elementi DOM del form foto (presenti solo nella pagina form_birra). */
const videoWebcam = () => document.getElementById("video-webcam");
const btnWebcam   = () => document.getElementById("btn-webcam");
const btnScatta   = () => document.getElementById("btn-scatta");
const btnFerma    = () => document.getElementById("btn-ferma-webcam");

/** Apre la webcam e mostra i pulsanti di scatto.
 *  getUserMedia chiede il permesso al browser; se negato mostra un errore. */
async function avviaWebcam() {
  const video = videoWebcam();
  if (!video) return;
  try {
    // "environment" = fotocamera posteriore su cellulare, webcam dietro su PC
    streamWebcam = await navigator.mediaDevices.getUserMedia({
      video: { facingMode: "environment" },
      audio: false,
    });
    video.srcObject = streamWebcam;
    video.hidden = false;
    btnWebcam().hidden = true;
    btnScatta().hidden = false;
    btnFerma().hidden = false;
    mostraStato("stato-foto", "Inquadra la lattina e premi «Scatta!».");
  } catch (errore) {
    // Permessi negati o webcam assente
    mostraStato(
      "stato-foto",
      "Impossibile aprire la webcam (" + errore.message +
      "). Verifica il permesso del browser oppure usa «Carica da file»."
    );
  }
}

/** Chiude la webcam e ripristina i pulsanti iniziali. */
function fermaWebcam() {
  if (streamWebcam) {
    streamWebcam.getTracks().forEach((t) => t.stop()); // rilascia la camera
    streamWebcam = null;
  }
  const video = videoWebcam();
  if (video) { video.srcObject = null; video.hidden = true; }
  if (btnWebcam())  btnWebcam().hidden = false;
  if (btnScatta())  btnScatta().hidden = true;
  if (btnFerma())   btnFerma().hidden = true;
}

/** Cattura un fotogramma dal video, lo converte in JPEG e lo invia. */
async function scattaDalVideo() {
  const video = videoWebcam();
  if (!video || !video.videoWidth) {
    mostraStato("stato-foto", "Webcam non pronta: riprova tra un istante.");
    return;
  }
  // Canvas 2D: disegno il fotogramma corrente e lo "estraggo" come immagine
  const canvas = document.createElement("canvas");
  canvas.width = video.videoWidth;
  canvas.height = video.videoHeight;
  canvas.getContext("2d").drawImage(video, 0, 0);

  // toBlob -> Blob JPEG (compressed), qualità 0.92
  canvas.toBlob((blob) => {
    if (blob) inviaFoto(blob);
  }, "image/jpeg", 0.92);
}

/** Invia un Blob immagine a /api/foto (server -> image-service -> WebP).
 *  Al successo: scrive foto_path nel form e mostra l'anteprima. */
async function inviaFoto(blob) {
  mostraStato("stato-foto", "Invio e elaborazione foto in corso…");

  const formData = new FormData();
  // Il nome file è richiesto dall'upload multipart; l'estensione è indicativa
  // (il server converterà comunque in WebP)
  formData.append("file", blob, "scatto.jpg");

  try {
    const risposta = await fetch("/api/foto", {
      method: "POST", body: formData, headers: intestazioneAuth(),
    });
    if (se401(risposta)) return;   // non loggato: si va al login
    const dati = await risposta.json();

    if (!risposta.ok) {
      // Il server risponde con {"detail": "..."} in caso di errore
      mostraStato("stato-foto", "Errore: " + (dati.detail || "upload fallito"));
      return;
    }

    // 1) salvo il percorso nel campo nascosto: verrà inviato con il form
    const campoNascosto = document.getElementById("foto_path");
    if (campoNascosto) campoNascosto.value = dati.foto_path;

    // 2) mostro l'anteprima (+ "?" con timestamp per aggirare la cache)
    const anteprima = document.getElementById("img-anteprima");
    const vuoto = document.getElementById("anteprima-vuota");
    if (anteprima) {
      anteprima.src = dati.foto_path + "?t=" + Date.now();
      anteprima.hidden = false;
    }
    if (vuoto) vuoto.hidden = true;

    mostraStato(
      "stato-foto",
      `Foto salvata (${dati.larghezza}×${dati.altezza} px, ` +
      `${Math.round(dati.byte / 1024)} KB). Ora puoi salvare la birra.`
    );
    fermaWebcam(); // scatto completato: chiudo la webcam
  } catch (errore) {
    mostraStato("stato-foto", "Errore di rete durante l'invio: " + errore.message);
  }
}

/* ---------------------------------------------------------------------------
   1b. UPLOAD FILE — un solo handler per tutti gli input[type=file]
   --------------------------------------------------------------------------- */

/** UNICO gestore dell'evento "change" di TUTTI gli input foto della pagina:
 *  la label "Carica foto" (#file-foto) e l'input nascosto della fotocamera
 *  (#foto-camera, usato dal pulsante marrone «Scatta!» su mobile).
 *
 *  La finestra di scelta la mostra il SISTEMA OPERATIVO (nessuna modale
 *  nostra): qui ci resta solo il compito di verificare che il file sia
 *  davvero un'immagine, poi si invia. */
function fileScelto(evento) {
  const file = evento.target.files[0];
  // Svuota l'input: così riselezionando lo STESSO file l'evento "change"
  // scatta di nuovo (altrimenti il browser lo considererebbe "invariato")
  evento.target.value = "";
  if (!file) return;

  if (!file.type.startsWith("image/")) {
    // Errore mostrato nella pagina (#stato-foto è sempre visibile)
    mostraStato("stato-foto", "Il file scelto non è un'immagine: scegli una foto.");
    return;
  }
  inviaFoto(file);
}


/** Collegamento degli eventi del form foto (se presente nella pagina). */
function inizializzaSezioneFoto() {
  const btnW = btnWebcam();
  if (!btnW) return; // pagina senza form foto: niente da fare

  // --- DESKTOP: webcam nel browser -------------------------------------
  btnW.addEventListener("click", avviaWebcam);
  btnFerma().addEventListener("click", fermaWebcam);

  // --- Pulsante marrone «Scatta!»: due comportamenti --------------------
  //  desktop -> cattura il fotogramma del video della webcam
  //  mobile  -> apre la FOTOCAMERA DI SISTEMA (scatto direttamente lì)
  btnScatta().addEventListener("click", () => {
    if (suMobile()) {
      const camera = document.getElementById("foto-camera");
      if (camera) camera.click();
      return;
    }
    scattaDalVideo();
  });

  // --- "Carica foto": il pulsante apre l'input[type=file] nascosto ------
  // Il pulsante e l'input sono due FRATELLI nel markup (non annidati: un
  // <button> non può contenere un <input>). Qui li colleghiamo: un click
  // sul bottone diventa un click sull'input, che apre il selettore del
  // sistema operativo (file manager / galleria / fotocamera).
  const btnCarica = document.getElementById("btn-carica");
  const inputFoto = document.getElementById("file-foto");
  if (btnCarica && inputFoto) {
    btnCarica.addEventListener("click", () => inputFoto.click());
  }

  // --- Sorgenti foto: UN solo handler per tutti gli input ---------------
  // 1) pulsante "Carica foto"     -> #file-foto   (sceglie il sistema operativo)
  // 2) pulsante marrone «Scatta!» -> #foto-camera (fotocamera di sistema)
  document.querySelectorAll(
    'input[type="file"][id$="-foto"], input[type="file"][id^="foto-"]'
  ).forEach((input) => input.addEventListener("change", fileScelto));
}


/* ===========================================================================
   2. SCANSIONE CODICE (EAN-13 + QR) con html5-qrcode
   =========================================================================== */

/** Istanza corrente dello scanner (null quando chiuso). */
let scanner = null;

/** Apre la modale di scansione e avvia la webcam dello scanner. */
async function apriScansione() {
  const modale = document.getElementById("modale-scansione");
  if (!modale) return;
  modale.hidden = false;
  mostraStato("stato-scansione", "Avvio fotocamera…");

  try {
    // Html5Qrcode è la classe globale della libreria in /static/vendor/
    scanner = new Html5Qrcode("reader");

    await scanner.start(
      { facingMode: "environment" },   // fotocamera da usare
      {
        fps: 10,                        // quanti fotogrammi al secondo analizzare
        qrbox: { width: 260, height: 260 }  // riquadro di mira in centro
      },
      (codiceLetto) => onCodiceLetto(codiceLetto),  // successo
      () => {} // errori di scansione frequenti: silenziati (normale)
    );
    mostraStato("stato-scansione", "Inquadra il codice…");
  } catch (errore) {
    mostraStato(
      "stato-scansione",
      "Fotocamera non disponibile: " + errore.message +
      ". Prova a caricare una foto del codice con il pulsante qui sotto."
    );
  }
}

/** Chiude la modale e ferma la webcam dello scanner. */
async function chiudiScansione() {
  const modale = document.getElementById("modale-scansione");
  if (modale) modale.hidden = true;
  if (scanner) {
    try {
      // stop() rilascia la webcam: obbligatorio, altrimenti la camera
      // resta occupata e non si riapre per la foto
      await scanner.stop();
    } catch (_) { /* già ferma */ }
    scanner.clear();
    scanner = null;
  }
}

/** Callback chiamato dalla libreria quando un codice è stato DECODIFICATO.
 *
 *  FLUSSO (requisito: capire se la birra esiste già nel DB):
 *    1. si ferma subito lo scanner (evita letture multiple dello stesso codice)
 *    2. GET /api/cerca?codice=...  -> il server interroga Postgres
 *    3a. trovato     -> /birra/{id}          (scheda esistente)
 *    3b. non trovato -> /birra/nuova?codice= (form con codice pre-popolato)
 */
async function onCodiceLetto(codiceLetto) {
  await chiudiScansione();
  try {
    const risposta = await fetch(
      "/api/cerca?codice=" + encodeURIComponent(codiceLetto),
      { headers: intestazioneAuth() }
    );
    if (se401(risposta)) return;
    const dati = await risposta.json();

    if (dati.trovato) {
      window.location.href = "/birra/" + dati.id;
    } else {
      window.location.href = "/birra/nuova?codice=" + encodeURIComponent(codiceLetto);
    }
  } catch (errore) {
    alert("Errore durante la ricerca del codice: " + errore.message);
  }
}

/** Scansione da FILE: legge un'immagine già scattata del codice.
 *
 *  La decodifica la fa il SERVER (POST /api/codice -> pyzbar/libzbar), non
 *  la libreria JS: html5-qrcode.scanFileV2() non riusciva a leggere le
 *  foto reali e inoltre partiva mentre la webcam dello scanner era ancora
 *  avviata. Con pyzbar il risultato è molto più affidabile.
 *
 *  A valle il flusso è IDENTICO a quello della scansione live: non appena
 *  il codice è noto si passa a onCodiceLetto(), che fa il lookup su
 *  /api/cerca e fa i soliti redirect (scheda esistente o form con il
 *  codice pre-popolato). */
async function scansionaFile(evento) {
  const file = evento.target.files[0];
  if (!file) return;
  // Svuota l'input: così riselezionando lo STESSO file l'evento "change"
  // scatta di nuovo (altrimenti il browser lo considererebbe "invariato")
  evento.target.value = "";

  mostraStato("stato-scansione", "Lettura del codice dalla foto…");

  const form = new FormData();
  form.append("file", file);

  try {
    const risposta = await fetch("/api/codice", {
      method: "POST", body: form, headers: intestazioneAuth(),
    });
    if (se401(risposta)) return;
    const dati = await risposta.json();

    if (!risposta.ok) {
      // Errore previsto (nessun codice / file non-immagine): resta dentro
      // la modale così si può subito provare con un'altra foto.
      mostraStato(
        "stato-scansione",
        dati.detail || "Nessun codice leggibile in questa immagine."
      );
      return;
    }

    await onCodiceLetto(dati.codice);  // stesso identico flusso della webcam
  } catch (errore) {
    mostraStato(
      "stato-scansione",
      "Errore di rete durante la lettura del codice: " + errore.message
    );
  }
}

/** Collegamento degli eventi della modale scansione. */
function inizializzaScansione() {
  const btnApri = document.getElementById("btn-apri-scansione");
  if (!btnApri) return; // pagina senza navbar: niente da fare

  btnApri.addEventListener("click", apriScansione);
  document.getElementById("btn-chiudi-scansione")
          .addEventListener("click", chiudiScansione);
  document.getElementById("file-scansione")
          .addEventListener("change", scansionaFile);

  // Chiudi cliccando fuori dal riquadro (sullo sfondo scuro)
  document.getElementById("modale-scansione")
          .addEventListener("click", (evento) => {
            if (evento.target.id === "modale-scansione") chiudiScansione();
          });
}


/* ===========================================================================
   3. MODALE "NUOVO BIRRIFICIO" (dal form della birra, pulsante «+»)
   =========================================================================== */

/** Elementi della modale: letti ad ogni uso perché la pagina può essere
 *  stata renderizzata di nuovo (es. dopo un errore di validazione). */
function elementiModaleBirrificio() {
  return {
    modale: document.getElementById("modale-birrificio"),
    form: document.getElementById("form-nuovo-birrificio"),
    stato: document.getElementById("stato-birrificio"),
    select: document.getElementById("birrificio_id"),
  };
}

/** Apre la modale a schermo intero e mette a fuoco il campo nome. */
function apriModaleBirrificio() {
  const { modale, stato } = elementiModaleBirrificio();
  if (!modale) return;                 // pagina senza il form: niente da fare
  modale.hidden = false;
  if (stato) stato.textContent = "";   // azzera i messaggi della volta prima
  const nome = document.getElementById("bf-nome");
  if (nome) nome.focus();
}

/** Chiude la modale e svuota il form (così la riaperta riparte pulita). */
function chiudiModaleBirrificio() {
  const { modale, form, stato } = elementiModaleBirrificio();
  if (modale) modale.hidden = true;
  if (form) form.reset();
  if (stato) stato.textContent = "";
}

/** Inserisce (se mancante) la nuova voce nel <select> e la seleziona.
 *
 *  Usata con la risposta di POST /api/birrifici, che restituisce
 *  {"id": .., "nome": .., "citta": .., "nazione": ..}.
 *  Se l'id c'è già (es. birrificio esistente restituito dalla deduplica)
 *  non viene aggiunta una copia: si seleziona semplicemente quella giusta. */
function selezionaBirrificio(birrificio) {
  const { select } = elementiModaleBirrificio();
  if (!select) return;

  const valore = String(birrificio.id);
  let opzione = select.querySelector('option[value="' + valore + '"]');

  if (!opzione) {
    opzione = document.createElement("option");
    opzione.value = valore;
    // Stessa etichetta del template: "Nome (Città)"
    opzione.textContent = birrificio.nome +
      (birrificio.citta ? " (" + birrificio.citta + ")" : "");
    select.appendChild(opzione);
  }
  select.value = valore;               // seleziona la voce appena aggiunta
}

/** Invia il form della modale a POST /api/birrifici (senza reload).
 *
 *  FLUSSO:
 *    1. fetch con method POST -> il server crea il birrificio
 *    2. risposta.ok  -> chiude la modale, aggiunge e seleziona la voce
 *    3. risposta !ok -> mostra l'errore DENTRO la modale (resta aperta)
 */
async function salvaNuovoBirrificio(evento) {
  evento.preventDefault();             // blocca l'invio tradizionale del form

  const { form, stato } = elementiModaleBirrificio();
  if (!form) return;

  if (stato) stato.textContent = "Salvataggio in corso…";

  try {
    // FormData raccoglie i campi del form; il server li legge con request.form()
    const risposta = await fetch("/api/birrifici", {
      method: "POST",
      body: new FormData(form),
      headers: intestazioneAuth(),
    });
    if (se401(risposta)) return;   // la modale resta aperta: al login e si torna

    if (!risposta.ok) {
      // Il server risponde {"errore": "..."} (es. nome mancante)
      const esito = await risposta.json().catch(() => ({}));
      if (stato) {
        stato.textContent = esito.errore ||
          "Salvataggio non riuscito (codice " + risposta.status + ").";
      }
      return;
    }

    const birrificio = await risposta.json();
    chiudiModaleBirrificio();         // prima chiude...
    selezionaBirrificio(birrificio);  // ...poi usa gli elementi aggiornati
  } catch (errore) {
    // Rete assente o server irraggiungibile
    if (stato) stato.textContent = "Errore di rete: " + errore.message;
  }
}

/** Collegamento degli eventi della modale nuovo birrificio. */
function inizializzaModaleBirrificio() {
  const btnApri = document.getElementById("btn-apri-birrificio");
  if (!btnApri) return;               // pagina senza il form: niente da fare

  btnApri.addEventListener("click", apriModaleBirrificio);

  document.getElementById("btn-chiudi-birrificio")
          .addEventListener("click", chiudiModaleBirrificio);
  document.getElementById("btn-annulla-birrificio")
          .addEventListener("click", chiudiModaleBirrificio);

  document.getElementById("form-nuovo-birrificio")
          .addEventListener("submit", salvaNuovoBirrificio);

  // Chiudi premendo Esc (scorciatoia comune sulle modali)
  document.addEventListener("keydown", (evento) => {
    if (evento.key !== "Escape") return;
    const { modale } = elementiModaleBirrificio();
    if (modale && !modale.hidden) chiudiModaleBirrificio();
  });
}


/* ===========================================================================
   4. CAMPO COLORE — range a 12 tacche della scala EBC
   =========================================================================== */

/** Collega l'anteprima (pallino + etichetta) al cursore del campo colore.
 *
 *  I 12 colori arrivano dal server nel data-colori del <input type="range">
 *  (JSON generato da app/palette.py nel template): qui non c'è nessun
 *  colore scritto a mano, quindi resta un'unica fonte di verità.
 *
 *  Il server ha già renderizzato l'anteprima nella posizione giusta:
 *  questa funzione serve solo ad AGGIORNARLA mentre si trascina. */
function inizializzaSelettoreColore() {
  const range = document.getElementById("colore_indice");
  if (!range) return; // pagina senza il campo colore: niente da fare

  let colori = [];
  try {
    colori = JSON.parse(range.dataset.colori || "[]");
  } catch (_) {
    return; // JSON malformato: l'anteprima resta quella renderizzata dal server
  }

  const campioncino = document.getElementById("campioncino-colore");
  const etichetta = document.getElementById("etichetta-colore");

  /** Legge la posizione corrente del cursore e riscrive l'anteprima. */
  function aggiornaAnteprima() {
    const voce = colori[Number(range.value)];
    if (!voce) return; // posizione fuori dalla tavolozza: non toccare nulla
    if (campioncino) campioncino.style.background = voce.hex;
    if (etichetta) etichetta.textContent = "EBC " + voce.ebc + " — " + voce.nome;
  }

  // "input" scatta mentre si trascina (a differenza di "change", che scatta
  // solo al rilascio): così l'anteprima è fluida
  range.addEventListener("input", aggiornaAnteprima);
}


/* ===========================================================================
   5. COLLEGAMENTO STILE <-> COLORE
   =========================================================================== */

/** True mentre il JS sta aggiornando UNO dei due campi in risposta
 *  all'altro: serve a spezzare il ciclo (stile -> colore -> stile -> ...). */
let sincronizzaStileColore = false;

/** Collega il menu "Stile" e il range "Colore" nelle DUE direzioni.
 *
 *  DATI: ogni opzione dello stile ha data-ebc (ed eventualmente data-srm),
 *  mentre il range ha i suoi 12 colori in data-colori (JSON generato da
 *  app/palette.py). Entrambe le direzioni usano la stessa regola:
 *  "prendi il valore più vicino", con i due EBC confrontati a valore
 *  assoluto.
 *
 *  NB: scegliere uno stile il cui EBC non coincide con nessuna tacca del
 *  range (es. Imperial stout, EBC 138) sposta il cursore sulla tacca più
 *  vicina disponibile (EBC 79): il range ha 12 posizioni fisse, non può
 *  rappresentare tutti i 14 valori EBC degli stili.
 *
 *  SENZA JS i due campi restano indipendenti: entrambi vengono comunque
 *  inviati al server e salvati, semplicemente senza la sincronizzazione.
 */
function inizializzaCollegamentoStileColore() {
  const select = document.getElementById("stile_id");
  const range = document.getElementById("colore_indice");
  if (!select || !range) return; // pagina senza quei campi

  // Colori EBC delle 12 tacche: arrivano dal server, non sono scritti qui
  let colori = [];
  try {
    colori = JSON.parse(range.dataset.colori || "[]");
  } catch (_) {
    return; // JSON invalido: i campi restano indipendenti
  }
  if (!colori.length) return;

  // Solo le opzioni che hanno un EBC proprio: gli stili "vecchi" (creati col
  // datalist di testo, senza EBC) non partecipano al collegamento.
  const opzioni = Array.from(select.options).filter((o) => o.dataset.ebc);
  const link = document.getElementById("link-stile");

  /** Indice della tacca del range più vicina a un dato EBC. */
  function indiceDaEbc(ebc) {
    let migliorIndice = 0;
    let migliorDistanza = Infinity;
    colori.forEach((c, i) => {
      const d = Math.abs(c.ebc - ebc);
      if (d < migliorDistanza) { migliorDistanza = d; migliorIndice = i; }
    });
    return migliorIndice;
  }

  /** Opzione (stile) più vicina alla tacca del range indicata. */
  function opzioneDaIndice(indice) {
    const tacca = colori[indice];
    if (!tacca || !opzioni.length) return null;
    let migliore = null;
    let migliorDistanza = Infinity;
    opzioni.forEach((o) => {
      const d = Math.abs(Number(o.dataset.ebc) - tacca.ebc);
      if (d < migliorDistanza) { migliorDistanza = d; migliore = o; }
    });
    return migliore;
  }

  /** Riscrive il testo del link sotto la previsione del colore. */
  function mostraLink() {
    if (!link) return;
    const o = select.selectedOptions[0];
    if (!o || !o.dataset.ebc) { link.textContent = ""; return; }
    const srm = o.dataset.srm ? " · SRM " + o.dataset.srm : "";
    link.textContent = "↔ Stile collegato: " + o.textContent.trim() + srm;
  }

  // --- DIREZIONE 1: scelgo lo stile -> il colore sale sulla tacca giusta ---
  select.addEventListener("change", () => {
    const o = select.selectedOptions[0];
    if (o && o.dataset.ebc) {
      sincronizzaStileColore = true;   // blocca il ritorno range -> stile
      range.value = String(indiceDaEbc(Number(o.dataset.ebc)));
      // "input" (non "change") fa aggiornare anche la previsione del colore
      range.dispatchEvent(new Event("input"));
      sincronizzaStileColore = false;
    }
    mostraLink();
  });

  // --- DIREZIONE 2: muovo il colore -> lo stile segue ---
  range.addEventListener("input", () => {
    if (sincronizzaStileColore) return; // cambiamento partito dal select
    const o = opzioneDaIndice(Number(range.value));
    // Assegnare .value NON scatena l'evento "change": nessun ciclo
    if (o) select.value = o.value;
    mostraLink();
  });

  // Allineamento iniziale (il server ha già renderizzato i due valori:
  // qui si aggiorna solo il testo del link)
  mostraLink();
}


/* ===========================================================================
   6. FILTRI ELENCO — si applicano DA SOLI, senza pulsante "Filtra"
   =========================================================================== */

/** Rende attivi i filtri della pagina elenco.
 *
 *  COME FUNZIONA: non esiste più un pulsante "Filtra". Appena cambia un
 *  menu a tendina (o l'utente smette di scrivere nella ricerca) la pagina
 *  scarica dal server SOLO i nuovi risultati e li mette al posto dei
 *  vecchi, senza ricaricare l'intera pagina. Vantaggi: niente scatto di
 *  pagina, il cursore resta nel campo di testo, e la URL resta sempre
 *  allineata ai filtri attivi (si copia, si archivia nei preferiti).
 *
 *  SENZA JS questa pagina perde i filtri: non c'è più un pulsante di invio.
 *  È una scelta coerente col resto dell'app (foto e scansione richiedono
 *  già il JS). Se il fetch fallisce, comunque si ricade su una normale
 *  navigazione, che è il comportamento di base dell'applicazione.
 */
function inizializzaFiltri() {
  const form = document.querySelector("form.filtri");
  const contenitore = document.querySelector(".risultati");
  if (!form) return; // pagina senza i filtri (solo l'elenco li ha)

  /** URL dei filtri con i SOLO campi compilati, es. /?q=lager&stile=3.
   *  I campi vuoti vengono saltati: niente /?q=&stile=&birrificio=&...
   *  così le URL restano leggibili, copiabili e archiviabili. */
  function urlFiltri() {
    const params = new URLSearchParams();
    for (const campo of form.querySelectorAll("[name]")) {
      const valore = String(campo.value || "").trim();
      if (valore) params.set(campo.name, valore);
    }
    const query = params.toString();
    return query ? "/?" + query : "/";
  }

  /** Svuota tutti i campi.
   *  ATTENZIONE: form.reset() NON va bene: riporterebbe i valori con cui la
   *  pagina è stata renderizzata, cioè i filtri ATTUALI, e non azzerebbe nulla. */
  function pulisciFiltri() {
    for (const campo of form.querySelectorAll("[name]")) campo.value = "";
  }

  /** Contatore delle richieste in volo: serve a SCARTARE le risposte che
   *  arrivano per ULTIME. Se mentre aspetto "stile=3" scelgo "stile=5", la
   *  risposta vecchia non deve sovrascrivere quella nuova (altrimenti i
   *  risultati mostrati non corrisponderebbero più alla URL). */
  let richiesta = 0;

  /** Scarica i risultati per i filtri correnti e sostituisce .risultati. */
  async function aggiornaRisultati() {
    const mia = ++richiesta;
    const url = urlFiltri();

    if (!contenitore) { // struttura inattesa: si fa una navigazione intera
      window.location.href = url;
      return;
    }

    try {
      const risposta = await fetch(url, { headers: intestazioneAuth() });
      // 401 = non loggato: non è un errore di rete, si va al login senza
      // provare a leggere la risposta come se fosse HTML valido
      if (se401(risposta)) return;
      if (!risposta.ok) throw new Error("HTTP " + risposta.status);

      const documento = new DOMParser().parseFromString(
        await risposta.text(), "text/html"
      );
      const nuovi = documento.querySelector(".risultati");
      if (!nuovi) throw new Error("struttura inattesa");

      if (mia !== richiesta) return;  // ne è partita un'altra: scarto questa

      // La URL cambia SOLO qui: riflette i filtri dei risultati mostrati.
      // replaceState (e non pushState) evita di riempire lo storico di
      // una voce per ogni lettera digitata.
      window.history.replaceState({}, "", url);

      // Si sostituisce solo l'interno di .risultati: navbar, titolo e
      // banner restano dov'erano e il cursore non si sposta dal campo
      contenitore.innerHTML = nuovi.innerHTML;
    } catch (errore) {
      if (mia !== richiesta) return;
      // Rete assente o risposta anomala: navigazione intera, che è comunque
      // il comportamento di base dell'app (la pagina la renderizza il server)
      window.location.href = url;
    }
  }

  // --- TRIGGER 1: menu a tendina -> si applica subito al cambio ---
  for (const tendina of form.querySelectorAll("select")) {
    tendina.addEventListener("change", aggiornaRisultati);
  }

  // --- TRIGGER 2: campo di testo -> si applica quando smette di scrivere ---
  let attesa = null; // timer del debounce
  const testo = form.querySelector('input[name="q"]');
  if (testo) {
    testo.addEventListener("input", () => {
      // debounce: senza questa pausa manderemmo una richiesta PER OGNI
      // lettera digitata (e rifaremo il DB ad ogni tasto)
      clearTimeout(attesa);
      attesa = setTimeout(aggiornaRisultati, 350);
    });
    // Invio: parte subito, senza aspettare la pausa di 350ms
    testo.addEventListener("keydown", (evento) => {
      if (evento.key !== "Enter") return;
      evento.preventDefault();
      clearTimeout(attesa);
      aggiornaRisultati();
    });
  }

  // --- TRIGGER 3: «Azzera filtri» -> pulisce tutto e ricarica l'elenco ---
  const btnAzzera = document.getElementById("btn-azzera");
  if (btnAzzera) {
    btnAzzera.addEventListener("click", () => {
      clearTimeout(attesa);
      pulisciFiltri();
      aggiornaRisultati();   // con i campi vuoti torna semplicemente "/"
    });
  }
}


/* ---------------------------------------------------------------------------
   Inizializzazione: tutto parte quando il DOM è pronto.
   --------------------------------------------------------------------------- */
document.addEventListener("DOMContentLoaded", () => {
  inizializzaSezioneFoto();
  inizializzaScansione();
  inizializzaModaleBirrificio();
  inizializzaSelettoreColore();
  inizializzaCollegamentoStileColore();
  inizializzaFiltri();
});
