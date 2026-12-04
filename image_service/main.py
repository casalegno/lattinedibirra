# =============================================================================
# lattinedbirra / image_service/main.py
# -----------------------------------------------------------------------------
# PUNTO DI INGRESSO del microservizio foto (FastAPI, porta 8001).
#
# Un solo endpoint operativo:
#   POST /process  -> riceve un'immagine, la elabora con il processor
#                     scelto (resize + WebP) e la SALVA su disco nel
#                     volume condiviso PHOTO_DIR. Restituisce il nome file.
#
#   GET  /health   -> usato dai healthcheck di compose.yaml
#
# Perché un servizio separato dalla webapp?
#   - isolamento del lavoro "pesante" (Pillow / futura AI per lo sfondo)
#   - si può sostituire/evolvere senza toccare la webapp
#   - la webapp gli parla via HTTP interno (http://image-service:8001)
# =============================================================================

import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import JSONResponse

from . import config
from .processors import ottieni_processor
from .processors.base import ImmagineNonValida

# Il processor viene scelto UNA VOLTA all'avvio (IMAGE_PROCESSOR nel .env).
# Se il nome è sbagliato, l'app non parte: errore esplicito subito.
processor = ottieni_processor()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Ciclo di vita: all'avvio prepara la cartella delle foto e logga
    quale processor è attivo; allo spegnimento non serve fare nulla."""
    config.PHOTO_DIR.mkdir(parents=True, exist_ok=True)
    print(f"[image-service] processor attivo: {processor.nome} "
          f"(max {config.MAX_DIM}px, qualità {config.QUALITY})")
    yield


app = FastAPI(
    title="Lattine di Birra — image service",
    description="Elabora le foto delle lattine: ridimensiona e converte in WebP.",
    version="1.0.0",
    lifespan=lifespan,
)


@app.get("/health")
async def health():
    """Ping di salute: se risponde 200, il servizio è vivo."""
    return {"status": "ok", "processor": processor.nome}


@app.post("/process")
async def process(file: UploadFile = File(...)):
    """Elabora l'immagine ricevuta e restituisce il nome del file salvato.

    FLUSSO INTERNO:
      1. legge i bytes caricati dal browser (via webapp)
      2. controlla la dimensione (max 20 MB)
      3. li passa al processor (resize + WebP)
      4. salva il risultato in PHOTO_DIR con nome UUID (nessuna collisione)
      5. restituisce JSON: {"filename": ..., "width": ..., ...}

    La webapp costruisce poi il path web "/foto/<filename>" e lo salva
    nella colonna beers.foto_path.
    """
    dati = await file.read()

    # --- Controllo dimensione ---
    if len(dati) > config.MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="File troppo pesante (max 20MB)")
    if len(dati) == 0:
        raise HTTPException(status_code=400, detail="File vuoto")

    # --- Elaborazione (il cuore: vedi processors/resize.py) ---
    try:
        contenuto, meta = processor.process(dati)
    except ImmagineNonValida as errore:
        # File corrotto o non un'immagine: 422 = "contenuto non valido"
        raise HTTPException(status_code=422, detail=str(errore))

    # --- Salvataggio con nome casuale ---
    # uuid4: nome univoco, evita che due foto sovrascrivano l'una l'altra
    # e che gli indovinelli "foto1.jpg" generino collisioni.
    nome_file = f"{uuid.uuid4().hex}.{processor.extension}"
    percorso: Path = config.PHOTO_DIR / nome_file
    percorso.write_bytes(contenuto)

    return JSONResponse(
        {
            "filename": nome_file,
            "width": meta["width"],
            "height": meta["height"],
            "size_bytes": meta["size_bytes"],
            "processor": meta["processor"],
        }
    )
