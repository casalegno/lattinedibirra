# =============================================================================
# lattinedbirra / app/auth.py
# -----------------------------------------------------------------------------
# AUTENTICAZIONE: chi è l'utente corrente, come si crea/verifica un token,
# e le "dipendenze" FastAPI che le rotte usano per proteggersi.
#
# IL BACKEND È SCELTO DA .env (AUTH_MODE), non dal codice:
#
#   none      -> nessun login: l'app è aperta come all'inizio del progetto
#   local     -> tabella "users" di QUESTO progetto; password con hash
#                scrypt, token conservati nella tabella "sessions"
#   keycloak  -> utenti e password stanno in un Keycloak esterno; qui
#                passa solo il token, che viene verificato lì
#
# Le rotte NON sanno quale backend è attivo: chiamano le funzioni di QUESTO
# file. Se un giorno cambia il backend, si modifica solo qui.
#
# NESSUNA DIPENDENZA NUOVA: hash delle password con hashlib.scrypt (stdlib),
# token casuali con secrets (stdlib), chiamate a Keycloak con httpx (già
# presente per l'image-service).
#
# --- Dove viaggia il token ---
#   API (fetch del browser)  -> header "Authorization: Bearer <token>"
#   Form HTML (senza JS)     -> cookie "token": il browser lo allega da solo
#   La stessa informazione, due trasporti: la rotta prova prima l'header
#   e poi il cookie, quindi entrambe le strade portano allo stesso utente.
#
#   Il cookie è leggibile dal JS (httponly=False) perché al JS serve per
#   costruire l'header Authorization delle chiamate fetch. Mettere
#   AUTH_COOKIE_SECURE=true quando l'app sta dietro HTTPS.
# =============================================================================

import base64
import hashlib
import hmac
import secrets
import time
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
from fastapi import HTTPException, Request

from . import config, repo

# Nome del cookie che porta il token (letto anche dal JS, vedi app.js)
COOKIE_TOKEN = "token"

# --- Parametri di scrypt ----------------------------------------------------
# scrypt è un KDF "memory-hard": rende costoso il brute-force delle password
# anche con hardware dedicato. Si trova nella stdlib di Python, quindi non
# serve installare bcrypt/argon2.
#   N = 16384 (2^14) -> ~16 MB di memoria per ogni verifica
#   r = 8, p = 1     -> parametri raccomandati dalla documentazione
#   salt = 16 byte   -> casuale per ogni password, impedisce i rainbow table
_SCRYPT_N = 16384
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_SALT = 16

# Quanti secondi si ricorda un token già verificato verso Keycloak.
# Serve solo a non fare una richiesta HTTP a Keycloak per OGNI chiamata
# API: 60 secondi è un buon compromesso tra carico e tempi di revoca.
_KEYCLOAK_CACHE_SECONDI = 60


# =============================================================================
# ERRORI GESTITI DALLE ROTTE
# =============================================================================
class NonLoggato(Exception):
    """Pagina protetta richiesta senza login.

    Non è un HTTPException perché una PAGINA non deve mostrare un JSON di
    errore: la rotta principale (app/main.py) la intercetta e manda un
    redirect verso /login, che è l'esperienza giusta per un utente.
    """

    def __init__(self, prossimo: str = "/"):
        self.prossimo = prossimo  # dove tornare dopo il login


class AuthNonDisponibile(Exception):
    """Il backend (Keycloak) non è raggiungibile: NON è un errore di login.

    Serve a distinguere "password sbagliata" da "il servizio è giù":
    mostrarle allo stesso modo indurrebbe l'utente a sbagliare la password.
    """


# =============================================================================
# PASSWORD (solo AUTH_MODE=local)
# =============================================================================
def hash_password(password: str) -> str:
    """Trasforma la password in uno hash NON reversibile.

    Formato salvato nel database (colonna users.password_hash):

        scrypt$16384$8$1$<salt in base64>$<hash in base64>

    cioè: schema usato + i tre parametri + il sale + il risultato. Tenere i
    parametri dentro la stringa permette di verificarla anche se in futuro
    cambiano (basta rileggere quelli vecchi e ricalcolare con gli stessi).
    """
    salt = secrets.token_bytes(_SCRYPT_SALT)
    calcolato = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt, n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P, dklen=32,
    )
    return "$".join((
        "scrypt", str(_SCRYPT_N), str(_SCRYPT_R), str(_SCRYPT_P),
        base64.b64encode(salt).decode(),
        base64.b64encode(calcolato).decode(),
    ))


def verifica_password(password: str, memorizzato: str | None) -> bool:
    """Confronta una password in chiaro con lo hash salvato.

    Il confronto usa hmac.compare_digest (a tempo costante): senza, una
    misura del tempo di risposta potrebbe dire quanti byte sono giusti.
    Qualsiasi formato non riconosciuto ritorna False invece di fare
    esplodere l'app con un'eccezione.
    """
    if not memorizzato:
        return False
    try:
        schema, n, r, p, sale_b64, atteso_b64 = memorizzato.split("$")
        if schema != "scrypt":
            return False
        sale = base64.b64decode(sale_b64)
        atteso = base64.b64decode(atteso_b64)
        calcolato = hashlib.scrypt(
            password.encode("utf-8"),
            salt=sale, n=int(n), r=int(r), p=int(p), dklen=len(atteso),
        )
        return hmac.compare_digest(calcolato, atteso)
    except Exception:
        # Stringa corrotta o parametri invalidi: password non verificabile
        return False


# =============================================================================
# TOKEN (solo AUTH_MODE=local)
# =============================================================================
def _token_casuale() -> str:
    """Token di sessione: 256 bit di casualità (token_urlsafe -> 43 char).

    Non è un JWT e non porta dentro nessun dato: è solo una chiave che
    viene cercata nella tabella sessions. Vantaggio: si può REVOCARE in
    qualsiasi momento (logout = DELETE della riga).
    """
    return secrets.token_urlsafe(32)


def _hash_token(token: str) -> str:
    """Sha256 del token: è questa stringa che finisce nel database.

    Per token casuali di 256 bit basta sha256 (non è brute-forceabile),
    e serve a non conservare il token in chiaro.
    """
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _b64(s: bytes) -> str:
    return base64.b64encode(s).decode()


# =============================================================================
# BACKEND LOCALE (AUTH_MODE=local)
# =============================================================================
async def _login_locale(username: str, password: str) -> tuple[str, dict] | None:
    """Verifica le credenziali nella tabella users e apre una sessione."""
    utente = repo.utente_per_username(username)
    if not utente or not verifica_password(password, utente.get("password_hash")):
        return None  # utente inesistente OPPURE password sbagliata: stesso esito

    # Di passaggio, si liberano le sessioni già scadute
    repo.elimina_sessioni_scadute()

    token = _token_casuale()
    scadenza = datetime.now(timezone.utc) + timedelta(hours=config.AUTH_SESSION_HOURS)
    repo.crea_sessione(utente["id"], _hash_token(token), scadenza)
    return token, {"id": utente["id"], "username": utente["username"],
                   "ruolo": utente["ruolo"]}


async def _utente_locale(token: str) -> dict | None:
    """Riconosce un token locale: la query esclude le sessioni scadute."""
    return repo.sessione_per_token(_hash_token(token))


# =============================================================================
# BACKEND KEYCLOAK (AUTH_MODE=keycloak)
# =============================================================================
def _url_keycloak(percorso: str) -> str:
    """Costruisce l'URL di Keycloak, con un errore chiaro se manca la conf."""
    if not config.KEYCLOAK_URL or not config.KEYCLOAK_REALM:
        raise AuthNonDisponibile(
            "AUTH_MODE=keycloak ma mancano KEYCLOAK_URL / KEYCLOAK_REALM nel .env"
        )
    return (f"{config.KEYCLOAK_URL}/realms/{config.KEYCLOAK_REALM}"
            f"/protocol/openid-connect/{percorso}")


def _ruoli_keycloak(dati: dict) -> set:
    """Estrae i ruoli da una risposta userinfo di Keycloak.

    Keycloak li mette in due posti diversi a seconda della configurazione:
    - realm_access.roles      -> ruoli del realm
    - resource_access[client].roles -> ruoli del singolo client
    Si guardano entrambi: così funziona in entrambi i casi.
    """
    ruoli = set(dati.get("realm_access", {}).get("roles", []) or [])
    for risorse in (dati.get("resource_access") or {}).values():
        ruoli.update(risorse.get("roles", []) or [])
    return ruoli


async def _login_keycloak(username: str, password: str) -> tuple[str, dict] | None:
    """Chiede un access_token a Keycloak (grant "password").

    NOTA: richiede un client con i "Direct Access Grants" abilitati in
    Keycloak, altrimenti Keycloak risponde 400 e il login fallisce.
    """
    url = _url_keycloak("token")
    dati_form = {
        "grant_type": "password",
        "client_id": config.KEYCLOAK_CLIENT_ID,
        "username": username,
        "password": password,
    }
    # Client "confidential": le credenziali del client viaggiano in Basic
    # auth; per un "public" client basta il client_id nel corpo.
    credenziali_client = None
    if config.KEYCLOAK_CLIENT_SECRET:
        credenziali_client = (config.KEYCLOAK_CLIENT_ID, config.KEYCLOAK_CLIENT_SECRET)

    try:
        async with httpx.AsyncClient(timeout=15) as client:
            risposta = await client.post(url, data=dati_form, auth=credenziali_client)
    except httpx.HTTPError as errore:
        raise AuthNonDisponibile(f"Keycloak non raggiungibile: {errore}") from errore

    if risposta.status_code != 200:
        return None  # credenziali errate (Keycloak risponde 401/400)
    corpo = risposta.json()
    token = corpo.get("access_token")
    if not token:
        return None
    utente = await _utente_keycloak(token)
    return (token, utente) if utente else None


# Cache (token -> (utente, scadenza)): evita una chiamata a Keycloak per
# ogni richiesta API. Non è un problema di sicurezza se resta pochissimo:
# il token lo valida comunque Keycloak, qui si salva solo l'esito.
_cache_keycloak: dict[str, tuple[dict, float]] = {}


async def _utente_keycloak(token: str) -> dict | None:
    """Verifica il token chiedendolo a Keycloak (endpoint userinfo).

    PERCHÉ userinfo e non la verifica del JWT con le chiavi (JWKS)?
    Perché JWKS richiede la verifica delle firme RSA, cioè una libreria di
    crittografia aggiuntiva (cryptography/pyjwt). Con userinfo basta httpx,
    già presente: Keycloak si fa carico di dire se il token è valido.
    Contropartita: una richiesta HTTP per ogni token (ridotto dalla cache).
    """
    chiave = hashlib.sha256(token.encode("utf-8")).hexdigest()
    ora = time.monotonic()
    memorizzato = _cache_keycloak.get(chiave)
    if memorizzato and memorizzato[1] > ora:
        return memorizzato[0]

    try:
        async with httpx.AsyncClient(timeout=10) as client:
            risposta = await client.get(
                _url_keycloak("userinfo"),
                headers={"Authorization": f"Bearer {token}"},
            )
    except httpx.HTTPError as errore:
        # Keycloak giù: nessuno è autenticato (non è colpa dell'utente,
        # quindi non ha senso un messaggio "sessione scaduta")
        print(f"[auth] Keycloak non raggiungibile durante la verifica: {errore}")
        return None

    if risposta.status_code != 200:
        return None  # token scaduto, revocato o malformato

    dati = risposta.json()
    utente = {
        "id": str(dati.get("sub", "")),          # il "sub" di JWT è una stringa
        "username": dati.get("preferred_username") or dati.get("sub") or "sconosciuto",
        "ruolo": ("admin" if config.KEYCLOAK_ADMIN_ROLE in _ruoli_keycloak(dati)
                  else "utente"),
    }
    _cache_keycloak[chiave] = (utente, ora + _KEYCLOAK_CACHE_SECONDI)
    return utente


# =============================================================================
# API USATE DALLE ROTTE (indipendenti dal backend)
# =============================================================================
async def login(username: str, password: str) -> tuple[str, dict] | None:
    """Autentica e crea un token: ritorna (token, utente) oppure None.

    Le rotte trasformano None nel classico "credenziali errate" (che NON
    distingue tra utente inesistente e password sbagliata, apposta).
    """
    username = (username or "").strip()
    if not username or not password:
        return None
    if config.AUTH_MODE == "local":
        return await _login_locale(username, password)
    if config.AUTH_MODE == "keycloak":
        return await _login_keycloak(username, password)
    return None  # AUTH_MODE=none: il login non serve, ma non si fa male


async def utente_da_token(token: str) -> dict | None:
    """Verifica un token con il backend attivo e restituisce l'utente.

    MAI un'eccezione a galla: se il backend è malfunzionante (Keycloak
    irraggiungibile, config mancante) l'utente risulta "non autenticato"
    invece di ricevere un 500. Il motivo resta nei log, perché non è un
    problema che l'utente possa risolvere digitando meglio la password.
    """
    if not token:
        return None
    try:
        if config.AUTH_MODE == "local":
            return await _utente_locale(token)
        if config.AUTH_MODE == "keycloak":
            return await _utente_keycloak(token)
    except AuthNonDisponibile as errore:
        print(f"[auth] {errore}")
    return None


def logout(token: str | None) -> None:
    """Chiude una sessione locale (il token Keycloak non si può revocare
    da qui: resta valido fino a scadenza, ma il browser non lo manda più
    dopo che il cookie è stato cancellato)."""
    if token and config.AUTH_MODE == "local":
        repo.elimina_sessione(_hash_token(token))


def token_dalla_richiesta(request: Request) -> str | None:
    """Estrae il token dalla richiesta: prima l'header, poi il cookie.

    L'header ha la priorità perché è quello che le API usano davvero;
    il cookie serve ai form HTML che non possono aggiungere header.
    """
    testo = request.headers.get("authorization", "")
    if testo.lower().startswith("bearer "):
        valore = testo[7:].strip()
        if valore:
            return valore
    return request.cookies.get(COOKIE_TOKEN)


def valida_prossimo(valore: str | None) -> str:
    """Rende sicuro un URL di "ritorno" dopo il login.

    ATTENZIONE agli open redirect: senza controllo, un link del tipo
    /login?next=//sito-estraneo manderebbe l'utente fuori dal sito (un "//"
    iniziale significa lo stesso che https://sito-estraneo).

    Si accettano solo percorsi INTERNI, cioè quelli che iniziano per un
    singolo "/". Ritorna sempre una destinazione valida.
    """
    valore = (valore or "").strip()
    if valore.startswith("/") and not valore.startswith("//"):
        return valore
    return "/"


def _prossimo_dopo_login(request: Request) -> str:
    """Stessa validazione, applicata all'URL della richiesta corrente:
    dopo il login si torna esattamente dove si era."""
    percorso = request.url.path
    if request.url.query:
        percorso += "?" + request.url.query
    return valida_prossimo(percorso)


def imposta_cookie(risposta, token: str) -> None:
    """Aggiunge il cookie del token a una risposta (login riuscito)."""
    risposta.set_cookie(
        COOKIE_TOKEN,
        token,
        max_age=config.AUTH_SESSION_HOURS * 3600,
        path="/",
        samesite="lax",     # il cookie non parte da siti estranei (CSRF)
        httponly=False,     # il JS deve leggerlo per l'header Authorization
        secure=config.AUTH_COOKIE_SECURE,
    )


def cancella_cookie(risposta) -> None:
    """Rimuove il cookie del token (logout)."""
    risposta.delete_cookie(COOKIE_TOKEN, path="/")


# =============================================================================
# DIPENDENZE FASTAPI (sono queste che proteggono le rotte)
# =============================================================================
async def utente_corrente(request: Request) -> dict | None:
    """Chi è l'utente loggato, o None. NON blocca mai la richiesta.

    Serve alle rotte di LETTURA e ai template (per mostrare "chi sei" e il
    pulsante di logout nella navbar). Con AUTH_MODE=none ritorna sempre None.
    """
    if config.AUTH_MODE == "none":
        return None
    return await utente_da_token(token_dalla_richiesta(request))


async def pagina_protetta(request: Request) -> dict | None:
    """Per le rotte HTML che SCRIVONO (form di inserimento/modifica).

    - AUTH_MODE=none  -> ritorna None e lascia passare (come prima)
    - loggato         -> ritorna l'utente
    - non loggato     -> solleva NonLoggato: app/main.py fa il redirect
                         verso /login?next=<pagina corrente>

    Ritorna None SOLO in modalità none: le rotte che devono sapere chi è
    l'autore (created_by, user_id) devono controllare loro se utente è None.
    """
    if config.AUTH_MODE == "none":
        return None
    utente = await utente_da_token(token_dalla_richiesta(request))
    if utente is None:
        raise NonLoggato(_prossimo_dopo_login(request))
    return utente


async def api_protetta(request: Request) -> dict | None:
    """Per le API che SCRIVONO (upload foto, nuovo birrificio, ...).

    Stesse regole di pagina_protetta, ma la risposta d'errore deve essere
    JSON: un 401 con `detail`, non un redirect verso una pagina HTML.
    (È la traduzione di "le API rispondono sempre a un token".)
    """
    if config.AUTH_MODE == "none":
        return None
    utente = await utente_da_token(token_dalla_richiesta(request))
    if utente is None:
        raise HTTPException(
            status_code=401,
            detail="Token mancante o non valido: fai login su POST /api/auth/login "
                   "e manda l'header Authorization: Bearer <token>",
        )
    return utente
