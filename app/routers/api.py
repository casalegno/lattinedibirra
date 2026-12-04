# =============================================================================
# lattinedbirra / app/routers/api.py
# -----------------------------------------------------------------------------
# Endpoint JSON chiamati dal JavaScript della pagina (nessun HTML qui).
#
#   GET  /api/cerca?codice=...  -> lookup del codice EAN/QR (scansione)
#   POST /api/codice            -> legge il codice da un'immagine (pyzbar)
#   POST /api/foto              -> upload foto, inoltra all'image-service
#   POST /api/birrifici         -> crea un birrificio (modale del form birra)
#   GET  /health                -> stato di salute (usato dai healthcheck)
#
# PROTEZIONE: con AUTH_MODE=local/keycloak TUTTE queste API (tranne /health,
# vedi sotto) richiedono un token in Authorization: Bearer <token>.
# La dipendenza è auth.api_protetta, messa come `dependencies=` nel
# decoratore della rotta: non serve iniettare nulla nel corpo della
# funzione, serve solo a rifiutare le richieste senza token con 401.
#
# Eccezione voluta: /health e /health/db restano APERTI, perché li chiama
# il healthcheck di Docker (compose.yaml) che non sa mandare header.
#
# Perché separare dalle pagine? Le pagine rendono HTML, queste restituiscono
# JSON: sono consumate dal browser via fetch(), non vengono "viste" a occhio.
# =============================================================================

import io

import httpx
from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from PIL import Image
from pyzbar.pyzbar import decode

from .. import auth, config, repo

router = APIRouter()


# =============================================================================
# LOOKUP CODICE (usato dallo scanner nel browser)
# =============================================================================
@router.get("/api/cerca", dependencies=[Depends(auth.api_protetta)])
async def cerca_codice(codice: str):
    """Cerca una birra dal codice EAN-13 o QR letto dalla webcam.

    Restituisce SEMPRE 200 con un campo "trovato":
      {"trovato": true,  "id": 12, "nome": "...", ...}
      {"trovato": false, "codice": "8012345678901"}

    Usare 200 in entrambi i casi (invece di 404) semplifica il JavaScript:
    non deve distinguere gli errori di rete dal "non trovato".
    """
    codice = (codice or "").strip()
    if not codice:
        return JSONResponse({"trovato": False, "codice": ""})

    birra = repo.birra_per_codice(codice)
    if birra is None:
        # Non esiste: la webapp mostrerà il form con il codice pre-popolato
        return JSONResponse({"trovato": False, "codice": codice})

    # Esiste: restituiamo id e nome per reindirizzare alla scheda
    return JSONResponse(
        {
            "trovato": True,
            "id": birra["id"],
            "nome": birra["nome"],
            "birrificio": birra.get("birrificio"),
            "media_voti": float(birra.get("media_voti") or 0),
        }
    )


# =============================================================================
# LETTURA CODICE DA UN'IMMAGINE (pyzbar / libzbar)
# =============================================================================
def _leggi_codice(dati: bytes) -> str | None:
    """Decodifica il primo codice a barre/QR presente in un'immagine.

    Accetta i byte grezzi del file, li apre con Pillow e li passa a
    pyzbar, che a sua volta usa la libreria nativa libzbar0 (installata
    nel Dockerfile). Riconosce EAN-13/8, UPC, Code128, QR e molti altri.

    Ritorna il TESTO del codice, oppure None se nell'immagine non c'è
    nessun codice leggibile (foto sfocata, nessun codice inquadrato...).

    Le eccezioni NON vengono intercettate qui: le gestisce la rotta,
    così un file corrotto o non-immagine diventa un errore 422 leggibile.
    """
    immagine = Image.open(io.BytesIO(dati))
    immagine.load()          # forza la decodifica: intercetta i file corrotti
    ritrovati = decode(immagine)
    if not ritrovati:
        return None
    # .data sono i byte grezzi letti da zbar; errors="replace" evita errori
    # se un symbology contiene dati non-UTF8 (zbar decodifica molto più
    # di EAN-13 e QR, quindi non possiamo dare per scontato che sia testo).
    return ritrovati[0].data.decode("utf-8", errors="replace")


@router.post("/api/codice", dependencies=[Depends(auth.api_protetta)])
async def leggi_codice_da_immagine(file: UploadFile = File(...)):
    """Legge il codice a barre / QR da un'immagine caricata dall'utente.

    È il percorso «ho già una foto del codice» della modale di scansione.
    Finora la decodifica veniva fatta nel browser da html5-qrcode
    (`scanFileV2`), che però non riusciva a leggere le foto reali — e in
   oltre partiva mentre la webcam dello scanner era ancora avviata.
    Adesso la legge il SERVER con pyzbar, molto più affidabile.

    FLUSSO:  browser -> qui -> pyzbar -> {"codice": "5901234123457"}
             il JS passa poi a onCodiceLetto(), identico alla scansione
             live: stesso lookup su /api/cerca e stessi redirect.

    PERFORMANCE: Pillow e zbar sono sincroni e CPU-bound, quindi girano in
    un thread (run_in_threadpool): l'event loop di FastAPI continua a
    servire le altre richieste invece di restare fermo per centinaia di
    millisecondi su una foto ad alta risoluzione.
    """
    contenuto = await file.read()

    # Stesso controllo dimensione della rotta /api/foto (vedi config)
    if len(contenuto) > config.MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Immagine troppo pesante (max 20MB)")

    try:
        codice = await run_in_threadpool(_leggi_codice, contenuto)
    except Exception as errore:
        # Pillow non ha potuto aprire il file: non è un'immagine valida
        raise HTTPException(
            status_code=422,
            detail=f"File non leggibile come immagine: {errore}",
        )

    if not codice:
        raise HTTPException(
            status_code=422,
            detail="Nessun codice leggibile in questa immagine: "
                   "prova con una foto più nitida del codice.",
        )
    return JSONResponse({"codice": codice})


# =============================================================================
# UPLOAD FOTO (inoltramento all'image-service)
# =============================================================================
@router.post("/api/foto", dependencies=[Depends(auth.api_protetta)])
async def carica_foto(file: UploadFile = File(...)):
    """Riceve la foto scattata/caricata dal browser e la invia al
    microservizio di elaborazione (resize + WebP).

    PERCHÉ passare da un secondo servizio?
    L'image-service fa il lavoro "pesante" (Pillow) in isolamento: se
    implementeremo la rimozione sfondo con un modello AI, non rallenterà
    la webapp e potrà essere scalato/sostituito indipendentemente.

    FLUSSO:  browser -> webapp (questa funzione) -> image-service -> file WebP
             image-service restituisce il nome file -> noi salviamo il path
             nella birra (colonna foto_path) e lo restituiamo al browser.
    """
    contenuto = await file.read()

    # Controllo dimensione massima (difesa banale, vedi config.MAX_UPLOAD_BYTES)
    if len(contenuto) > config.MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Foto troppo pesante (max 20MB)")

    # Inoltra la stessa richiesta multipart all'image-service
    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            risposta = await client.post(
                f"{config.IMAGE_SERVICE_URL}/process",
                files={
                    "file": (
                        file.filename or "foto.jpg",
                        contenuto,
                        file.content_type or "image/jpeg",
                    )
                },
            )
    except httpx.HTTPError as errore:
        # Servizio foto irraggiungibile: errore chiaro, non un 500 generico
        raise HTTPException(
            status_code=502,
            detail=f"Servizio di elaborazione foto non raggiungibile: {errore}",
        )

    if risposta.status_code != 200:
        # L'image-service ha rifiutato la foto (es. immagine corrotta)
        raise HTTPException(
            status_code=422,
            detail=f"Elaborazione fallita: {risposta.text}",
        )

    risultato = risposta.json()
    # Il file è già su disco (volume condiviso): il path web è /foto/<nome>
    return JSONResponse(
        {
            "foto_path": f"/foto/{risultato['filename']}",
            "larghezza": risultato.get("width"),
            "altezza": risultato.get("height"),
            "byte": risultato.get("size_bytes"),
        }
    )


# =============================================================================
# CREAZIONE BIRRIFICIO (dalla modale a schermo intero del form birra)
# =============================================================================
@router.post("/api/birrifici", dependencies=[Depends(auth.api_protetta)])
async def crea_birrificio_api(request: Request):
    """Crea un birrificio e restituisce i suoi dati in JSON.

    Chiamata dal JavaScript della modale "a schermo intero" presente nel
    form di inserimento/modifica birra (pulsante «+» accanto al menu).

    FLUSSO: modale -> questa rotta -> repo.crea_birrificio() ->
            il JS inserisce la nuova voce nel <select> e la seleziona,
            poi chiude la modale. Nessun reload della pagina.

    Se il nome esiste già (a prescindere da maiuscole/minuscole) viene
    restituito il birrificio esistente: repo.crea_birrificio() gestisce
    lui la deduplica, quindi non nascono doppioni nemmeno premendo due
    volte "Salva".
    """
    form = await request.form()
    nome = (form.get("nome") or "").strip()
    if not nome:
        # Errore di validazione restituito come JSON: il JS lo mostra
        # dentro la modale senza chiuderla (a differenza dei form HTML,
        # qui non c'è un reload che possa ri-renderizzare la pagina).
        return JSONResponse(
            status_code=422,
            content={"errore": "Il nome del birrificio è obbligatorio."},
        )

    birrificio = repo.crea_birrificio(
        nome,
        (form.get("citta") or "").strip() or None,
        (form.get("nazione") or "").strip() or None,
    )
    # birrificio = {"id": .., "nome": .., "citta": .., "nazione": ..}
    return JSONResponse(birrificio)


# =============================================================================
# SALUTE (usata dai healthcheck di compose.yaml)
# =============================================================================
@router.get("/health")
async def health():
    """Piccolo endpoint di ping: se risponde 200, la webapp è viva.

    Non tocca il database (lo fa /health/db): serve solo a Docker per
    capire se il processo Python risponde.

    ATTRAVERSO SENZA TOKEN, di proposito: il healthcheck di Docker
    (compose.yaml) non può autenticarsi, e se /health rispondesse 401
    Docker considererebbe il container morto e lo riavvierebbe in loop.
    Non espone dati: dice solo "sì, il processo Python risponde".
    """
    return {"status": "ok"}


@router.get("/health/db")
async def health_db():
    """Stato del DATABASE: esegue una query leggera (SELECT 1).

    Se il Postgres è irraggiungibile restituisce 503: utile per capire
    subito se il problema è nel .env o nell'applicazione.
    """
    try:
        riga = repo.db.query_one("SELECT 1 AS ok")
    except Exception as errore:
        return JSONResponse(
            status_code=503,
            content={"status": "down", "detail": str(errore)},
        )
    return {"status": "ok", "db": riga}
