# 🍺 Lattine di Birra — Guida al programma

Webapp per registrare birre **in lattina**: foto della lattina (scattate con
la webcam o caricate), scansione del codice a barre/QR, scheda con dati
anagrafici e recensioni a stelle con commento.

Gira con **Docker** e si collega a un **PostgreSQL già esistente**
(i parametri stanno nel file `.env`).

---

## 1. Indice

1. [Architettura](#2-architettura)
2. [Prerequisiti](#3-prerequisiti)
3. [Configurazione (file .env)](#4-configurazione-file-env)
4. [Avvio](#5-avvio)
5. [Uso quotidiano](#6-uso-quotidiano)
6. [Come funziona il programma (per riscriverlo)](#7-come-funziona-il-programma)
7. [Struttura dei file](#8-struttura-dei-file)
8. [Schema del database](#9-schema-del-database)
9. [Dipendenze esterne](#10-dipendenze-esterne)
10. [Come estendere / personalizzare](#11-come-estendere--personalizzare)
11. [Risoluzione problemi](#12-risoluzione-problemi)
12. [Interventi sul database: nota operativa](#13-interventi-sul-database-nota-operativa)

---

## 2. Architettura

```
  Browser (pagina HTML + JavaScript)
     │  webcam, scanner codici, form
     ▼
┌──────────────────────────────┐
│  webapp  (FastAPI + Jinja2)  │  ← genera le pagine HTML
│  porta 6060                  │
└──────┬───────────┬───────────┘
       │           │
       │ HTTP      │ SQL
       ▼           ▼
┌──────────────┐  ┌──────────────────────┐
│ image-service│  │ PostgreSQL ESISTENTE │
│ porta 6061   │  │ (parametri in .env)  │
│ resize+WebP  │  └──────────────────────┘
└──────┬───────┘
       │ scrive/legge
       ▼
  volume data/foto/  (immagini WebP)
       ▲
       │ legge
  webapp (le serve a /foto/...)
```

**Due servizi Docker, un'unica immagine:**

| Servizio | Cosa fa | Porta |
|---|---|---|
| `webapp` | Pagine HTML, API JSON, connessione al database | 6060 |
| `image-service` | Ridimensiona la foto e la salva in WebP | 6061 (interna: 8001) |

**Flusso di una foto:** browser → webapp (`POST /api/foto`) → image-service
(`POST /process`) → file WebP nel volume `data/foto/` → la webapp lo serve
a `/foto/<nome>.webp` e il percorso viene salvato nella colonna `beers.foto_path`.

**Flusso di una scansione** — due percorsi che convergegono sullo stesso
identico punto finale:

| | Dove si decodifica | Come |
|---|---|---|
| **Webcam (live)** | nel browser | `html5-qrcode` analizza i fotogrammi |
| **Foto già scattata** | nel **server** | `POST /api/codice` → `pyzbar` (libzbar) |

Entrambi arrivano poi a `GET /api/cerca?codice=...` → lookup su
`beers.codice` (colonna UNIQUE) → se esiste si apre la scheda, altrimenti
il form con il codice già compilato.

> **Perché la foto va al server?** `html5-qrcode.scanFileV2()` non
> riusciva a leggere le foto reali (e partiva mentre la webcam era ancora
> avviata). `pyzbar`/`libzbar` decodificano molto meglio: vedi la nota in
> `app/routers/api.py` e la dipendenza nella tabella delle dipendenze.

---

## 3. Prerequisiti

- **Docker** con plugin docker compose (v2)
- Un **PostgreSQL raggiungibile** dalla macchina dove gira Docker
- Un browser moderno con accesso alla webcam (per foto e scansione)

---

## 4. Configurazione (file `.env`)

Il file `.env` è l'unico posto dove inserire i **parametri del database**.
Se non esiste, copia il modello:

```bash
cd lattinedbirra
cp .env.example .env
```

Poi apri `.env` e compila:

| Variabile | Significato | Esempio |
|---|---|---|
| `PGHOST` | Host del Postgres | `host.docker.internal` (sulla stessa macchina) oppure IP/nome server |
| `PGPORT` | Porta | `5432` |
| `PGDATABASE` | Nome del database | `birre` |
| `PGUSER` | Utente | `postgres` |
| `PGPASSWORD` | Password | la tua |
| `WEBAPP_PORT` | Porta della webapp | `6060` |
| `IMAGE_SERVICE_PORT` | Porta del servizio foto | `6061` |
| `PHOTO_MAX_DIM` | Lato lungo massimo foto (px) | `800` |
| `PHOTO_QUALITY` | Qualità WebP (1-100) | `80` |
| `IMAGE_PROCESSOR` | Processor immagini | `resize` |
| `SINGLE_USER_MODE` | Modalità senza login | `true` |

**Dove si trova il Postgres?**

- Postgres in un **altro container** sulla stessa macchina:
  `PGHOST=<nome-del-container>` (deve essere sulla stessa rete Docker)
- Postgres installato **sulla macchina host**: `PGHOST=host.docker.internal`
  (già configurato nel compose tramite `extra_hosts`)
- Postgres su **un altro server**: `PGHOST=192.168.x.x` (IP o DNS)

> ⚠️ Il file `.env` contiene password: **non condividerlo** (è già in
> `.gitignore` se userai git).

### 🔍 Quale database sta usando l'app (verificalo PRIMA di ogni intervento)

`.env` è l'unico posto dove sono definiti i parametri: è il container che
li legge all'avvio, e la risposta che dà in pagina dipende **solo** da lì.
Per sapere dove sta davvero scrivendo:

```bash
# valori letti da .env (quello che il container userà al prossimo avvio)
docker compose exec webapp python -c "from app import config; print(config.PGHOST, config.PGDATABASE, config.PGUSER)"

# oppure, più affidabile: il database come lo vede una connessione reale
docker compose exec webapp python -c "from app import db; print(db.query_one('SELECT current_database() AS db, inet_server_addr() AS ip'))"
```

> ⚠️ **Nota nata da un errore reale (vedi [§13](#13-interventi-sul-database-nota-operativa)).**
> I valori di `.env` possono cambiare nel tempo: il progetto è nato
> puntando al Postgres del **container locale** (`PGHOST=postgres`,
> `PGDATABASE=birre`) ed è stato poi spostato su un **PostgreSQL esterno
> condiviso con altro software** (i valori esatti sono solo in `.env`).
> Conseguenze pratiche:
>
> - **ogni modifica di schema e ogni dato di test finisce lì**, non nel
>   container locale: `beers`, `breweries`, `styles`, `locations` e
>   `reviews` sono tabelle nostre appoggiate dentro quel database
>   condiviso;
> - il vecchio database `birre` (container `postgres` locale) è ormai
>   **inutilizzato**: contiene ancora una copia del vecchio schema, ma
>   l'app non lo apre più. Per questo una query fatta con
>   `docker exec postgres ... -d birre` mostra dati **diversi** da quelli
>   che l'app mostra in pagina: stai guardando un altro database;
> - **dopo aver modificato `.env` serve `docker compose up -d`**: il
>   container carica quei valori solo all'avvio, una modifica col container
>   fermo non si applica da sola.

---

## 5. Avvio

```bash
cd lattinedbirra
docker compose up -d --build
```

- Webapp: <http://localhost:6060> (o la `WEBAPP_PORT` scelta)
- API docs (Swagger): <http://localhost:6060/docs>
- Servizio foto: <http://localhost:6061/health>

**Verificare che tutto funzioni:**

```bash
docker compose ps                    # entrambi i servizi "Up"?
curl http://localhost:6060/health    # {"status":"ok"}
curl http://localhost:6060/health/db # {"status":"ok", ...}  → il DB risponde
docker compose logs -f               # log in tempo reale
```

All'avvio la webapp esegue `scripts/init_schema.sql`: crea le tabelle
**se non esistono** (è idempotente, non tocca dati già presenti).

**Spegnimento:**

```bash
docker compose down          # ferma i servizi (i dati foto restano)
docker compose down -v       # idem + rimuove i volumi (le foto vanno perse)
```

---

## 6. Uso quotidiano

### Registrare una birra

1. Premi **«+ Nuova birra»** (o scansiona un codice inesistente: il form
   si apre con il codice già compilato)
2. Compila il **nome** (obbligatorio) e gli altri campi voluti
3. Lo **stile** si sceglie da un **menu a tendina**: contiene i 14 stili
   di riferimento (dal Lager chiaro all'Imperial stout) con il loro colore
   EBC. **È collegato al campo Colore**: scegliendo lo stile il range del
   colore sale sulla tacca più vicina, e viceversa muovendo il range il
   menu si sposta sullo stile compatibile. La **location** resta a testo
   libero con suggerimenti (datalist): scegli un valore esistente oppure
   scrivine uno nuovo, al salvataggio viene salvato nel database
4. Il **birrificio** si sceglie invece da un **menu a tendina**: contiene i
   birrifici già registrati (nome e città). Accanto al menu c'è un pulsante
   **«+»** che apre una finestra **a schermo intero** dove inserire nome,
   città e nazione di un birrificio nuovo — appena salvato compare nel menu
   ed è già selezionato, senza che la pagina si ricarichi
5. **Foto** — i pulsanti cambiano in base alla larghezza del browser
   (soglia 640px, la stessa della navbar):

   | | **Desktop** (largo) | **Mobile** (stretto) |
   |---|---|---|
   | Webcam nel browser | «📷 Scatta con la webcam» → «Scatta!» | **nascosto** |
   | Caricare | «📁 Carica foto» (`<button>`) | «📁 Carica foto» (`<button>`) |
   | Fotocamera del dispositivo | — | pulsante marrone **«Scatta!»**, sempre visibile |

   «📁 Carica foto» è un **`<button>`** che fa click su un
   `<input type=file>` nascosto: **non apre nessuna finestra nostra**, la
   scelta tra file manager, galleria e fotocamera la fa direttamente il
   **sistema operativo** (in HTML non esiste un modo per forzare una
   sorgente specifica: ci pensano gli attributi `accept` e `capture`, vedi
   `form_birra.html`).

   > **Perché un `<button>` e non una `<label>` che avvolge l'input?**
   > Dentro il form la label erediterebbe `form label { margin-bottom: .8rem }`
   > che `.btn` NON sovrascrive: dentro la riga `.pulsanti-foto` (flex con
   > `align-items: center`) quel margine inferiore faceva da zoccolo e
   > spostava il pulsante di circa 6px verso l'alto rispetto ai bottoni
   > veri. Il collegamento bottone → input è in `app/static/js/app.js`.

   In tutti i casi la foto viene ridimensionata e salvata in WebP
   automaticamente; vedi l'anteprima prima di salvare.

6. **Colore**: trascina il **range a 12 tacche** dalla birra chiara
   (sinistra) alla nera (destra). Sotto il cursore vedi il pallino con
   il valore scelto, es. **EBC 25 — Medium Amber**. I 12 colori sono
   campionati dalla tavola di riferimento (vedi `app/palette.py`); nel
   database viene salvato il testo `EBC 25`, non la posizione del cursore.
7. Premi **«Registra birra»**

### Scansionare un codice

1. Premi **«📷 Scansiona codice»** nella barra in alto
2. Inquadra l'EAN-13 o il QR sulla lattina
3. Esito automatico:
   - **birra già presente** → apre la scheda esistente
   - **birra assente** → apre il form con il codice pre-popolato
4. Se non hai la webcam (o la foto è più comoda), nella stessa finestra
   c'è **«📁 Carica foto del codice»**: l'immagine parte per il server,
   che la legge con **pyzbar** e poi fa lo stesso identico percorso della
   scansione live (scheda esistente oppure form con il codice compilato)

### Recensire

Nella scheda della birra: scegli le **stelle (1-5)**, scrivi il
commento e premi «Pubblica recensione». La media voti appare nella
scheda e nell'elenco.

### Modificare una birra

Nella scheda, pulsante **«✎ Modifica»**. (In futuro, con gli account,
questo pulsante sarà visibile solo all'amminitore o a chi ha creato la birra:
gli altri potranno solo recensire — la regola è già implementata nella
funzione `puo_modificare()` di `app/repo.py`.)

### Filtrare l'elenco

Nella pagina iniziale: testo libero (nome birra o birrificio) più menu per
stile, birrificio e location.

**I filtri si applicano da soli**, non c'è più un pulsante «Filtra»:

| Cosa cambi | Quando parte il filtro |
|---|---|
| uno dei menu a tendina | subito, al momento della scelta |
| il campo di testo | dopo una breve pausa di 350 ms (debounce), oppure premendo Invio |
| «↺ Azzera filtri» | azzera tutto e ricarica l'elenco completo |

Il risultato non ricarica l'intera pagina: `inizializzaFiltri()` scarica dal
server **solo i nuovi risultati** e li inserisce dentro `div.risultati`
(`fetch` + `history.replaceState`), quindi niente scatto di pagina e il
cursore resta nel campo di testo. Se il fetch fallisce, si ricade su una
normale navigazione.

I filtri sono parte della URL (`/?q=lager&stile=6`), quindi soggetti a
preferiti, storico e condivisione; i campi vuoti vengono omessi per tenere
le URL pulite. **Anche URL scritte a mano con parametri vuoti o non
numerici** (`/?stile=`, `/?stile=abc`) vengono tollerate: la rotta le legge
come testo e le ignora (un `int` farebbe rispondere 422).

> **Nota:** senza JavaScript la pagina elenco perde i filtri (non esiste più
> un pulsante di invio). Come foto e scansione, anche i filtri richiedono il
> JS: è una scelta coerente con il resto dell'applicazione.

---

## 7. Come funziona il programma

> Sezione pensata per **riscrivere o modificare** il codice.

### 7.1 Ciclo di vita dell'applicazione

All'avvio (`lifespan` in `app/main.py`):

1. si crea la cartella delle foto se manca
2. si esegue `scripts/init_schema.sql` (CREATE TABLE IF NOT EXISTS)
3. l'app inizia a servire richieste

Se il database non risponde, l'avvio **fallisce con un messaggio chiaro**
che indica quali parametri PG* controllare (vedi `db.inizializza_schema`).

### 7.2 Le tre "livelli" della webapp

```
routers/  →  cosa risponde a ogni URL (HTML o JSON)
   ↓ chiama
repo.py   →  tutte le query al database (SELECT/INSERT/UPDATE)
   ↓ usa
db.py     →  connessione e utility PostgreSQL
```

- **`app/routers/pages.py`** — pagine HTML. Legge il form, valida,
  chiama `repo`, renderizza il template o fa redirect (pattern PRG).
- **`app/routers/api.py`** — endpoint JSON per il JavaScript
  (`/api/cerca` per lo scanner, `/api/codice` per leggere un codice da
   un'immagine con pyzbar, `/api/foto` per l'upload,
   `/api/birrifici` per la modale nuovo birrificio).
- **`app/repo.py`** — unico punto con le query SQL. Se cambia lo schema,
  si modifica solo qui. Contiene anche `puo_modificare()`, il punto dove
  in futuro inserire i permessi utente/admin.
- **`app/db.py`** — connessioni psycopg3 (commit automatico, rollback su
  errore) + esecuzione dello script SQL.
- **`app/config.py`** — TUTTE le variabili d'ambiente, lette una volta sola.
  Nessun valore magico nel codice.

### 7.3 Template (Jinja2)

`app/templates/`:

| Template | Pagina |
|---|---|
| `base.html` | scheletro: navbar, banner, modale scansione |
| `elenco.html` | lista birre + filtri |
| `form_birra.html` | inserimento **e** modifica (stesso form) |
| `dettaglio.html` | scheda birra + recensioni |
| `_macro_stelle.html` | macro `stelle(n)` che disegna ★★★★☆ |

Le pagine figlie usano `{% extends "base.html" %}` e riempiono
`{% block content %}`.

### 7.4 JavaScript (`app/static/js/app.js`)

Tre funzioni indipendenti, attivate al caricamento del DOM:

1. **Foto** — due percorsi decisi da `suMobile()` (matchMedia, stessa
   soglia 640px del CSS):
   - *desktop*: `avviaWebcam()` → `scattaDalVideo()` (canvas) → `inviaFoto()`
   - *mobile*: il pulsante marrone «Scatta!» fa click su `#foto-camera`
     (fotocamera di sistema, `capture="environment"`)
   - «📁 Carica foto» è un `<button>` (`#btn-carica`) che fa click su un
     `<input type=file>` nascosto (`#file-foto`): la scelta della sorgente
     spetta al sistema operativo
   - tutti i percorsi passano da `fileScelto()` (controlla che sia davvero
     un'immagine) → `inviaFoto()` → `POST /api/foto` → anteprima + campo
     nascosto `foto_path`
2. **Scanner** — `apriScansione()` → `Html5Qrcode.start()` →
   `onCodiceLetto()` → `GET /api/cerca` → redirect a scheda o form
3. **Modale nuovo birrificio** — `inizializzaModaleBirrificio()` →
   `salvaNuovoBirrificio()` → `POST /api/birrifici` → `selezionaBirrificio()`
4. **Campo colore** — `inizializzaSelettoreColore()` legge i 12 colori dal
   `data-colori` del `<input type=range>` (JSON generato da `palette.py`) e
   aggiorna pallino ed etichetta sull'evento `input` mentre si trascina.
   Il server ha già renderizzato l'anteprima giusta: senza JS il campo
   funziona comunque, manca solo l'aggiornamento fluido.
5. **Collegamento stile ↔ colore** — `inizializzaCollegamentoStileColore()`
   sincronizza il menu "Stile" e il range "Colore" nelle **due direzioni**
   con lo stesso criterio: prendi il valore EBC più vicino. Un flag
   (`sincronizzaStileColore`) spezza il ciclo dei due eventi. Sotto la
   previsione del colore appare `#link-stile` con lo stile collegato.
6. **Filtri dell'elenco** — `inizializzaFiltri()`: nessun pulsante
   "Filtra", i filtri partono da soli (menu → subito, testo → dopo 350ms o
   con Invio). Scarica dal server i soli nuovi risultati e li inserisce in
   `.risultati` con `fetch` + `history.replaceState`: niente
   ricaricamento della pagina e il cursore resta nel campo di testo. Un
   contatore scarta le risposte arrivate per ultime; se il fetch fallisce
   si ricade su una navigazione normale.

Il form invia `foto_path` insieme agli altri campi: la webapp salva il
percorso nel database.

### 7.5 Elaborazione foto (`image_service/`)

```
image_service/main.py        → rotta POST /process (salva su disco)
image_service/processors/
        __init__.py          → "fabbrica": sceglie il processor da IMAGE_PROCESSOR
        base.py              → BaseProcessor: il contratto da rispettare
        resize.py            → ProcessorResizeWebP: resize + WebP (attivo)
```

Il processor restituisce `(bytes, {width, height, size_bytes})`.
La rotta salva con nome `uuid.webp` in `PHOTO_DIR` e risponde con il nome file.

---

## 8. Struttura dei file

```
lattinedbirra/
├── compose.yaml              # due servizi, volume foto, porte, healthcheck
├── Dockerfile                # immagine unica python:3.12-slim
├── requirements.txt          # dipendenze Python (ogni voce commentata)
├── .env                      # ← PARAMETRI DA COMPILARE (DB, porte, foto)
├── .env.example              # modello da copiare
├── docs/
│   ├── README.md             # questa guida
│   └── schema.md             # tabelle e relazioni
├── scripts/
│   └── init_schema.sql       # CREATE TABLE IF NOT EXISTS (eseguito all'avvio)
├── app/                      # ── WEBAPP ──
│   ├── main.py               # ingresso FastAPI: lifespan, static, rotte
│   ├── config.py             # variabili d'ambiente
│   ├── db.py                 # connessioni psycopg + init schema
│   ├── palette.py            # tavolozza dei 12 colori EBC
│   ├── repo.py               # tutte le query SQL + permessi
│   ├── routers/
│   │   ├── pages.py          # pagine HTML
│   │   └── api.py            # JSON: /api/cerca, /api/codice, /api/foto, /api/birrifici, /health
│   ├── templates/            # Jinja2 (base, elenco, form, dettaglio, macro)
│   └── static/
│       ├── css/style.css     # stile completo commentato
│       ├── js/app.js         # webcam, upload, scanner
│       └── vendor/html5-qrcode.min.js   # libreria esterna scaricata
├── image_service/            # ── MICROSERVIZIO FOTO ──
│   ├── main.py               # rotta POST /process + /health
│   ├── config.py             # variabili d'ambiente (indipendente)
│   └── processors/           # base.py, resize.py, fabbrica __init__.py
└── data/foto/                # volume: WebP salvate (in locale)
```

---

## 9. Schema del database

Vedi **[docs/schema.md](schema.md)** per tabelle, colonne e relazioni.
In sintesi: `beers` (le birre) collega `breweries`, `styles`, `locations`;
`reviews` (voto + commento) è collegata a `beers`.
Lo script `scripts/init_schema.sql` le crea all'avvio.

---

## 10. Dipendenze esterne

> Nota richiesta in fase di progetto: tutto ciò che **non è commentabile**
> (codice di terze parti) è elencato qui con il suo scopo.

| Dipendenza | Dove | Scopo | Perché non l'ho scritta io |
|---|---|---|---|
| `html5-qrcode` v2.3.8 | `app/static/vendor/html5-qrcode.min.js` | Decodifica EAN-13 e QR **nel browser** dalla webcam | Libreria open source complessa (decodificatori barcode/QR); è scaricata localmente, **nessuna CDN**: l'app funziona anche offline. Aggiornamento: `curl -L -o app/static/vendor/html5-qrcode.min.js https://cdn.jsdelivr.net/npm/html5-qrcode@2.3.8/html5-qrcode.min.js` |
| **pyzbar** + `libzbar0` | `requirements.txt` + `Dockerfile` | Decodifica EAN-13/QR da un'immagine, in **Python** (`POST /api/codice`) | Wrapper di zbar, motore maturo e open source. Richiede la libreria **nativa** `libzbar0` (apt), senza non parte. **Non serve `opencv-python`**: pyzbar lavora su un'immagine Pillow, che già c'è |
| **FastAPI** | `requirements.txt` | Framework web, rotte, form, upload | Standard del settore, documentato su fastapi.tiangolo.com |
| **Uvicorn** | `requirements.txt` | Server ASGI che esegue FastAPI | Idem |
| **Jinja2** | `requirements.txt` | Template HTML | Idem |
| **psycopg v3** | `requirements.txt` | Driver PostgreSQL ufficiale | Idem; API in `app/db.py` commentata riga per riga |
| **httpx** | `requirements.txt` | Chiamate HTTP webapp → image-service | Idem |
| **Pillow** | `requirements.txt` | Decodifica/ridimensionamento/compressione immagini | Idem; tutta la logica di uso è in `processors/resize.py` commentata |
| **python-dotenv** | `requirements.txt` | Lettura file `.env` fuori Docker | Idem |

**API esterne: nessuna.** Il progetto non chiama servizi internet:
database, foto e scansione sono tutti locali.

---

## 11. Come estendere / personalizzare

### Aggiungere un campo alla birra

1. **SQL**: aggiungi la colonna in `scripts/init_schema.sql` dentro
   `CREATE TABLE IF NOT EXISTS beers` — ⚠️ su un database già esistente
   il `CREATE TABLE IF NOT EXISTS` NON aggiunge colonne nuove: esegui a mano
   `ALTER TABLE beers ADD COLUMN ...` (o rimuovi e ricrea la tabella se vuoi)
2. **repo.py**: aggiungi la colonna in `crea_birra()` e `aggiorna_birra()`
3. **pages.py**: aggiungi il campo in `_raccogli_dati_birra()`
4. **form_birra.html**: aggiungi l'input
5. **dettaglio.html**: aggiungi la riga nella tabella dettagli

### Implementare la rimozione dello sfondo (requisito in sospeso)

Il meccanismo è già pronto (pipeline modulare):

1. crea `image_service/processors/sfondo.py` con una classe che eredita
   `BaseProcessor` e implementa `process()` (es. con `rembg`/U2-Net per AI,
   o una soglia di colore per sfondo uniforme)
2. registra la classe in `image_service/processors/__init__.py`
3. imposta `IMAGE_PROCESSOR=sfondo` nel `.env`

Nessuna modifica alla rotta, alla webapp o ai template.
Dettagli anche nel commento in cima a `processors/base.py`.

### Aggiungere gli account / i permessi

1. crea la tabella `users` in `init_schema.sql` (+ eventuale colonna
   `created_by` su `beers`)
2. implementa il controllo in `repo.puo_modificare()` (c'è già il `TODO`)
3. aggiungi il login (FastAPI + session cookie)

Le pagine già chiamano `puo_modificare()`: i pulsanti di modifica spariscono
da soli quando restituirà `False`.

### Cambiare dimensione/qualità delle foto

Modifica `PHOTO_MAX_DIM` e `PHOTO_QUALITY` nel `.env` e riavvia:
`docker compose up -d`.

---

## 12. Risoluzione problemi

| Problema | Causa probabile | Soluzione |
|---|---|---|
| `impossibile collegarsi al PostgreSQL` al boot | Parametri `.env` errati o DB non raggiungibile | Controlla `PGHOST/PGPORT/PGDATABASE/PGUSER/PGPASSWORD`; da fuori Docker: `curl http://localhost:6060/health/db` |
| `host.docker.internal` non risolve | Docker troppo vecchio | Aggiorna Docker, oppure usa l'IP della macchina host |
| La webcam non si apre | Permesso negato o pagina non in HTTPS/localhost | Consenti la webcam nelle impostazioni del browser; su rete locale serve HTTPS |
| `Servizio di elaborazione foto non raggiungibile` | image-service fermo | `docker compose ps`, `docker compose logs image-service` |
| Foto rifiutata (`422 File non leggibile`) | File corrotto o non un'immagine | Prova con un'altra foto/JPEG |
| Su mobile non vedo «Scatta con la webcam» | **Comportamento voluto**: sotto i 640px quel pulsante è nascosto | Usa «📁 Carica foto» oppure il pulsante marrone «Scatta!» |
| «Carica foto» non propone galleria/fotocamera | Dipende dal sistema operativo, non dall'app (vedi nota in `form_birra.html`) | È il comportamento normale di iOS/Android |
| Scansione non legge il codice | Foto sfocata o riflessi | Illumina bene la lattina, avvicinati, oppure carica una foto nitida del codice |
| «Carica foto del codice» → `422 Nessun codice leggibile` | pyzbar non trova il codice (sfocata, tagliata, troppo piccola) | Usa una foto nitida e dritta, con il codice intero e spazio bianco attorno |
| `Failed to load zbar shared library` nei log | Manca `libzbar0` (immagine non ricostruita) | `docker compose build && docker compose up -d` |
| Codice "già usato da un'altra birra" | Due lattine con stesso codice | Modifica l'altra birra oppure lascia il codice vuoto |
| Porta 6060 occupata | Altro servizio la usa | Cambia `WEBAPP_PORT` nel `.env` |
| I dati in pagina non corrispondono a quelli che trovi con `psql` | Stai interrogando un **database diverso** da quello di `.env` (es. il vecchio `birre` locale) | Verifica il bersaglio con il comando di §4 "Quale database sta usando l'app" |
| Nel database reale ci sono righe di test (`ZZ...`) | Un test ha scritto nel database di `.env` mentre la pulizia era puntata altrove | Ripulisci **tramite l'app** (così usa il DB giusto): `docker compose exec webapp python -c "from app import db; print(db.esegui(\"DELETE FROM beers WHERE nome LIKE 'ZZ%'\"))"` — mai un `DELETE` indiscriminato |
| `/` risponde `422` (pagina elenco) | Un parametro vuoto o non numerico arrivava dichiarato come `int` | I filtri sono letti come testo e convertiti con `_intero()` in `pagina_elenco()`: se ricapita, controlla quella funzione |

**Log utili:**

```bash
docker compose logs -f webapp
docker compose logs -f image-service
```

---

## 13. Interventi sul database: nota operativa

Sezione scritta **dopo un errore realmente capitato** in questo progetto,
per non ripeterlo.

### Cosa è successo

Per verificare le modifiche venivano eseguite query e pulizie con
`docker exec postgres psql ... -d birre`, cioè sul Postgres del **container
locale**. Nel frattempo `.env` era stato puntato su un PostgreSQL esterno
condiviso (vedi §4). Risultato:

- le **pulizie toccavano il database sbagliato**: i dati di test si
  accumulavano nel database reale (alla fine 10 birre e 4 birrifici di
  test), mentre i conteggi "verificati" si riferivano a un database che
  l'app non usava più;
- per lo stesso motivo alcuni conteggi tornavano "impossibili" (es. 3
  attesi, 4 trovati): in realtà si guardava una fotografia di un altro
  database, dove nel frattempo erano finite sia le righe di test sia dati
  reali dell'utente;
- **i dati dell'utente non sono mai stati cancellati**, perché anche le
  `DELETE` colpivano il database sbagliato. Alla verifica finale prima/dopo
  erano identici (birra, birrificio, recensione e location intatti).

Le righe di test sono state poi rimosse **per nome esatto**, una ad una.

### Regole da seguire

1. **Prima di ogni intervento manuale, identifica il bersaglio** con il
   comando di §4. Non dare mai per scontato che sia il container locale.
2. **Le query dei test passano dall'app** (`from app import db`), così
   usano sempre il database indicato da `.env`, qualunque esso sia:

   ```bash
   docker compose exec webapp python -c "from app import db; print(db.query('SELECT count(*) AS n FROM beers'))"
   ```

3. **Mai `DELETE FROM beers` / `DELETE FROM breweries` senza `WHERE`** in
   un test. Si usano nomi marcatore e si cancella solo quelli:

   ```sql
   DELETE FROM reviews WHERE beer_id IN (SELECT id FROM beers WHERE nome LIKE 'ZZTEST%');
   DELETE FROM beers    WHERE nome LIKE 'ZZTEST%';
   DELETE FROM breweries WHERE nome LIKE 'ZZTEST%';
   ```

4. **Snapshot prima/dopo**: quando un test scrive nel database reale, si
   registrano i nomi delle righe preesistenti e si confrontano al termine
   (numeri di riga esclusi: gli id possono essere riassegnati).
5. **La verifica dello schema va fatta sul database che l'app usa**, non su
   quello vecchio: le migrazioni (`ALTER TABLE`, seed degli stili) vengono
   eseguite dall'app all'avvio **sul database di `.env`**.

### Stato del database locale abbandonato

Il container `postgres` locale e il database `birre` non vengono più usati
dall'applicazione. Non sono stati toccati (potrebbero appartenere ad altri
progetti sulla stessa macchina): contengono una copia ormai stale dello
schema e non vanno considerati la fonte di verità per nessun dato.

---

## License

Progetto personale. Le dipendenze di terze parti restano soggette alle
rispettive licenze (html5-qrcode: MIT).
