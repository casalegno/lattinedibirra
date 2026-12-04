# =============================================================================
# lattinedbirra / app/main.py
# -----------------------------------------------------------------------------
# PUNTO DI INGRESSO della webapp FastAPI.
#
# Cosa fa:
#   1. definisce il ciclo di vita (lifespan): all'AVVIO crea le tabelle
#      nel DB se mancano e prepara la cartella delle foto
#   2. monta le rotte HTML (pages) e le API JSON (api)
#   3. espone /static (CSS/JS) e /foto (immagini WebP salvate)
#
# Per avviarlo in locale (senza Docker):
#     uvicorn app.main:app --reload --port 6060
# =============================================================================

import mimetypes
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI, Request
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

from . import auth, config, db
from .routers import api, auth as auth_router, pages

# Registra il MIME type del WebP: senza questa riga, i file .webp
# verrebbero serviti come application/octet-stream e il browser
# potrebbe scaricarli invece di mostrarli come immagine.
# (La mappa built-in di Python non conosce .webp in tutte le versioni.)
mimetypes.add_type("image/webp", ".webp")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Ciclo di vita dell'applicazione FastAPI.

    - PRIMA di servire la prima richiesta (blocco "yield" precedente):
      si esegue lo script SQL per creare le tabelle e si prepara la
      cartella delle foto. Se il DB non risponde, l'avvio fallisce con
      un messaggio chiaro (vedi db.inizializza_schema).
    - DOPO lo yield: chiamata alla "spegnimento" dell'app (pulizie).
      Attualmente non serve nulla qui.
    """
    # Cartella dove vivono le WebP elaborate (in Docker è il volume montato)
    config.PHOTO_DIR.mkdir(parents=True, exist_ok=True)

    # CREATE TABLE IF NOT EXISTS -> sicuro su database già esistente
    db.inizializza_schema()

    # Autenticazione attiva: si vede subito nei log cosa protegge l'app,
    # senza dover aprire il .env.
    print(f"[auth] AUTH_MODE={config.AUTH_MODE}")
    if config.AUTH_MODE == "local":
        try:
            n = db.query_one("SELECT count(*) AS n FROM users")["n"]
            suffisso = "  (NESSUNO: creane uno con scripts/crea_utente.py)" if n == 0 else ""
            print(f"[auth] account nella tabella users: {n}{suffisso}")
        except Exception as errore:
            print(f"[auth] impossibile contare gli utenti: {errore}")
    elif config.AUTH_MODE == "keycloak":
        print(f"[auth] keycloak realm={config.KEYCLOAK_REALM} "
              f"client={config.KEYCLOAK_CLIENT_ID} url={config.KEYCLOAK_URL}")

    yield  # --- da qui in poi l'app risponde alle richieste ---


app = FastAPI(
    title="Lattine di Birra",
    description="Webapp per registrare birre in lattina, foto e recensioni.",
    version="1.0.0",
    lifespan=lifespan,
)

# --- Rotte (gruppi di endpoint) --------------------------------------------
# pages = pagine HTML server-rendered (elenco, dettaglio, form)
# api   = endpoint JSON usati dal JavaScript (cerca codice, upload foto)
app.include_router(pages.router)
app.include_router(api.router)
app.include_router(auth_router.router)   # /login, /logout, /api/auth/*

# --- Pagine protette senza login --------------------------------------------
# Le rotte di scrittura alzano auth.NonLoggato quando manca il login.
# Per una PAGINA l'errore giusto non è un JSON 401 ma un redirect verso il
# form di accesso, che ricorda dove tornare dopo (next=...): è l'unico
# handler globale che serve all'autenticazione.
@app.exception_handler(auth.NonLoggato)
async def gestisci_non_loggato(request: Request, errore: auth.NonLoggato):
    return RedirectResponse(
        "/login?next=" + quote(errore.prossimo, safe="/"),
        status_code=303,
    )


# --- File statici -----------------------------------------------------------
# /static/... -> CSS, JS e libreria scanner dentro app/static
app.mount(
    "/static",
    StaticFiles(directory=str(Path(__file__).parent / "static")),
    name="static",
)

# /foto/... -> le WebP elaborate, salvate nella cartella PHOTO_DIR.
# È così che la webapp "legge" i file prodotti dall'image-service
# (entrambi i container montano lo stesso volume: vedi compose.yaml).
app.mount(
    "/foto",
    StaticFiles(directory=str(config.PHOTO_DIR)),
    name="foto",
)
