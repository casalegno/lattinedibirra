# =============================================================================
# lattinedbirra / app/routers/auth.py
# -----------------------------------------------------------------------------
# Rotte di ACCESSO: login, logout e "chi sono".
#
#   GET  /login           -> pagina di accesso (form HTML, funziona anche
#                            senza JavaScript)
#   POST /login           -> verifica le credenziali, imposta il cookie e
#                            rimanda a ?next= (o a /)
#   POST /logout          -> chiude la sessione e cancella il cookie
#   POST /api/auth/login  -> la stessa cosa, ma in JSON: restituisce il token
#   POST /api/auth/logout -> idem
#   GET  /api/auth/me     -> {username, ruolo} del token ricevuto
#
# Perché separate da routers/pages.py: qui non si rende nessun contenuto di
# dominio (birre, recensioni) ma si gestiscono sessioni e credenziali.
#
# Le PAGINE protette non sono queste: sono le rotte di scrittura di
# pages.py e api.py, che si proteggono con le dipendenze di app/auth.py
# (pagina_protetta / api_protetta).
# =============================================================================

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from .. import auth, config, repo
from ..templating import templates

router = APIRouter()


def _pagina_login(request: Request, errore: str, prossimo: str,
                  stato: int = 200, nessun_account: bool = False):
    """Rende la pagina di accesso con l'eventuale messaggio di errore.

    `nessun_account=True` mostra un aiuto pratico: con AUTH_MODE=local, se
    nel database non c'è ancora nessun account, l'utente non saprebbe cosa
    scrivere — qui gli si dice come crearne uno (vedi scripts/crea_utente.py).
    """
    return templates.TemplateResponse(
        request,
        "login.html",
        {
            "errore": errore,
            "prossimo": prossimo,
            "utente": None,          # siamo sicuri: altrimenti si è già rediretti
            "nessun_account": nessun_account,
        },
        status_code=stato,
    )


def _serve_aiuto_account() -> bool:
    """True se ha senso mostrare l'aiuto "nessun account, creane uno"."""
    if config.AUTH_MODE != "local":
        return False
    try:
        return repo.conta_utenti() == 0
    except Exception:
        return False   # database non raggiungibile: l'aiuto non è prioritario


# =============================================================================
# PAGINA DI ACCESSO (HTML: funziona anche senza JavaScript)
# =============================================================================
@router.get("/login", response_class=HTMLResponse)
async def pagina_login(request: Request, next: str = Query("/", alias="next")):
    """Mostra il form di login (o rimanda subito se si è già loggati).

    `next` è la pagina da cui l'utente è stato mandato qui: dopo il login si
    torna lì. Viene validato (vedi auth.valida_prossimo) per evitare che un
    link del tipo ?next=//sito-estraneo faccia uscire l'utente dal sito.
    """
    prossimo = auth.valida_prossimo(next)

    # Modalità senza login: niente form inutile, solo una spiegazione
    if config.AUTH_MODE == "none":
        return templates.TemplateResponse(
            request, "login.html",
            {"errore": "", "prossimo": prossimo, "utente": None,
             "nessun_account": False, "disattivato": True},
        )

    # Già loggato: il form non servirebbe
    if await auth.utente_corrente(request):
        return RedirectResponse(prossimo, status_code=303)

    return _pagina_login(request, "", prossimo, nessun_account=_serve_aiuto_account())


@router.post("/login")
async def autenticazione(request: Request):
    """Verifica le credenziali del form e apre la sessione.

    In caso di errore si RIMOSTRA IL FORM con il messaggio (niente
    redirect): così l'utente corregge senza perdere nulla e la URL resta
    /login. Lo status è 401, semanticmente corretto per credenziali
    rifiutate (senza header WWW-Authenticate il browser mostra l'HTML).
    """
    form = await request.form()
    username = str(form.get("username") or "")
    password = str(form.get("password") or "")
    prossimo = auth.valida_prossimo(str(form.get("next") or "/"))

    try:
        esito = await auth.login(username, password)
    except auth.AuthNonDisponibile as errore:
        # Keycloak fuori raggiungibile / config incompleta: NON è un errore
        # di credenziali, e dirlo con un 403/401 indurrebbe l'utente a
        # sbagliare la password. 503 = "riprova più tardi, non è colpa tua".
        return _pagina_login(request, str(errore), prossimo,
                             stato=503, nessun_account=False)

    if esito is None:
        # Stesso identico messaggio per "utente inesistente" e "password
        # sbagliata": altrimenti il messaggio d'errore diventa un modo per
        # scoprire quali nomi utente esistono (enumerazione utenti).
        return _pagina_login(
            request, "Nome utente o password non corretti.", prossimo,
            stato=401, nessun_account=_serve_aiuto_account(),
        )

    token, _utente = esito
    risposta = RedirectResponse(prossimo, status_code=303)
    auth.imposta_cookie(risposta, token)
    return risposta


@router.post("/logout")
async def uscita(request: Request):
    """Chiude la sessione corrente e torna alla home."""
    auth.logout(auth.token_dalla_richiesta(request))
    risposta = RedirectResponse("/", status_code=303)
    auth.cancella_cookie(risposta)
    return risposta


# =============================================================================
# API DI ACCESSO (per i client programmatici: restituiscono il token)
# =============================================================================
@router.post("/api/auth/login")
async def login_api(request: Request):
    """Accede e restituisce il token da usare nelle altre API.

    Corpo: JSON ({"username": "...", "password": "..."}) oppure
           form-urlencoded (`curl -d "username=..&password=.."`)
    Risposta:    {"token": "...", "username": "...", "ruolo": "admin|utente"}
    Errore:      401 {"detail": "Nome utente o password non corretti."}

    Il token viene messo ANCHE nel cookie: così la stessa risposta serve
    sia a un client che usa l'header Authorization sia al browser.
    """
    # Modalità senza login: dirlo chiaramente invece di far credere all'utente
    # di aver sbagliato la password (che qui non viene nemmeno controllata).
    if config.AUTH_MODE == "none":
        return JSONResponse(
            status_code=401,
            content={"detail": "Autenticazione disattivata (AUTH_MODE=none)."},
        )

    # FORMATO DEL CORPO: accanto al JSON (documentato) si accetta anche il
    # form-urlencoded, che è quello che manda `curl -d "...=..."` per
    # default e qualsiasi client semplice. Senza questa ramificazione un
    # curl "alla mano" riceverebbe 401 con credenziali perfettamente
    # corrette, perché le vedrebbe vuote.
    try:
        if "application/json" in request.headers.get("content-type", ""):
            corpo = dict(await request.json())
        else:
            corpo = dict(await request.form())
    except Exception:
        corpo = {}   # corpo malformato: si leggono stringhe vuote sotto

    try:
        esito = await auth.login(
            str(corpo.get("username") or ""),
            str(corpo.get("password") or ""),
        )
    except auth.AuthNonDisponibile as errore:
        # Backend fuori servizio: 503, non 401 (non dipende dalle credenziali)
        return JSONResponse(status_code=503, content={"detail": str(errore)})

    if esito is None:
        return JSONResponse(
            status_code=401,
            content={"detail": "Nome utente o password non corretti."},
        )

    token, utente = esito
    risposta = JSONResponse(
        {"token": token, "username": utente["username"], "ruolo": utente["ruolo"]},
    )
    auth.imposta_cookie(risposta, token)
    return risposta


@router.post("/api/auth/logout")
async def logout_api(request: Request):
    """Chiude la sessione e cancella il cookie."""
    auth.logout(auth.token_dalla_richiesta(request))
    risposta = JSONResponse({"status": "ok"})
    auth.cancella_cookie(risposta)
    return risposta


@router.get("/api/auth/me")
async def me(utente: dict | None = Depends(auth.api_protetta)):
    """Chi si è presentato con il token ricevuto.

    Il modo più comodo per un client capire se il proprio token è ancora
    buono: 401 = scaduto o revocato, 200 = identità nel corpo.
    """
    if utente is None:
        # AUTH_MODE=none: nessuna identità da dichiarare
        return JSONResponse({"autenticazione": "disattivata"})
    return JSONResponse({"username": utente["username"], "ruolo": utente["ruolo"]})
