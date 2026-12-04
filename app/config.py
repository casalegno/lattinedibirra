# =============================================================================
# lattinedibirra / app/config.py
# -----------------------------------------------------------------------------
# Configurazione dell'applicazione: legge TUTTE le variabili d'ambiente
# (che arrivano dal file .env caricato da docker compose, oppure dal .env
# locale quando si esegue in sviluppo con python-dotenv).
#
# REGOLA DI PROGETTO: nessun valore "magico" sparso nel codice.
# Ogni parametro che potrebbe cambiare tra ambienti sta QUI, una volta sola.
# =============================================================================

import os
from pathlib import Path

from dotenv import load_dotenv

# --- Cartelle di base del progetto -----------------------------------------
# BASE_DIR = cartella che contiene app/, image_service/, scripts/, .env
# Risolta in modo assoluto e "risolto i ..": funziona anche se il working
# directory di chi avvia l'app è un'altra.
BASE_DIR = Path(__file__).resolve().parent.parent

# Carica il file .env nella variabili d'ambiente del processo.
# Se la variabile esiste GIA' nell'ambiente (es. impostata da compose.yaml
# con env_file:), ha priorità: load_dotenv non la sovrascrive.
load_dotenv(BASE_DIR / ".env")


def _intero(nome: str, predefinito: int) -> int:
    """Legge una variabile d'ambiente come intero, con fallback sicuro.

    Se il valore manca o non è valido (es. scritto male nel .env),
    viene usato il predefinito invece di far crashare l'applicazione.
    """
    try:
        return int(os.getenv(nome, str(predefinito)))
    except ValueError:
        return predefinito


def _decimale(nome: str, predefinito: float) -> float:
    """Come _intero() ma per numeri decimali (es. qualità WebP)."""
    try:
        return float(os.getenv(nome, str(predefinito)))
    except ValueError:
        return predefinito


# === PostgreSQL (DATABASE ESISTENTE) =======================================
# Connessione al database: i 5 parametri classici di Postgres.
# Non c'è un container Postgres nel compose: ci si collega a quello esistente.
PGHOST = os.getenv("PGHOST", "localhost")
PGPORT = _intero("PGPORT", 5432)
PGDATABASE = os.getenv("PGDATABASE", "birre")
PGUSER = os.getenv("PGUSER", "postgres")
PGPASSWORD = os.getenv("PGPASSWORD", "")

# === Cartella foto =========================================================
# Dove vengono salvate le WebP elaborate.
# In Docker: /data/foto (forzato da compose.yaml, volume condiviso).
# In locale: ./data/foto della cartella di progetto.
PHOTO_DIR = Path(os.getenv("PHOTO_DIR", str(BASE_DIR / "data" / "foto")))

# === Comunicazione con image-service =======================================
# URL del microservizio foto. In Docker = http://<nome-servizio>:<porta>.
IMAGE_SERVICE_URL = os.getenv("IMAGE_SERVICE_URL", "http://localhost:6061").rstrip("/")

# === Parametri di elaborazione immagine ====================================
PHOTO_MAX_DIM = _intero("PHOTO_MAX_DIM", 800)      # lato lungo massimo in px
PHOTO_QUALITY = _intero("PHOTO_QUALITY", 80)       # qualità WebP 1-100
IMAGE_PROCESSOR = os.getenv("IMAGE_PROCESSOR", "resize")  # quale processor usare

# === Permessi ==============================================================
# true  = modalità single-user (stato storico del progetto).
# Vedi funzione puo_modificare() in app/repo.py.
# DEPRECATO: da ora si usa AUTH_MODE qui sotto; se AUTH_MODE non è scritto
# nel .env si deduce da questa variabile, così i .env vecchi funzionano
# senza modifiche (true -> nessun login, false -> login locale).
SINGLE_USER_MODE = os.getenv("SINGLE_USER_MODE", "true").strip().lower() in (
    "1",
    "true",
    "yes",
    "si",
)

# === Autenticazione ========================================================
# AUTH_MODE sceglie il BACKEND con cui si verifica l'identità. Si cambia da
# .env e basta, senza toccare il codice (le rotte chiamano sempre le
# funzioni di app/auth.py, che è l'unico punto che conosce il backend):
#
#   none      -> nessun login: l'app è aperta, tutti possono modificare
#                (comportamento originale del progetto)
#   local     -> tabella "users" di QUESTO progetto, password con hash
#                scrypt, token salvati in "sessions" (tutto nostro)
#   keycloak  -> utenti e password stanno in un Keycloak esterno; qui
#                passa solo il token, che viene verificato lì
#
# Valori ammessi: none | local | keycloak. Se mancante o non valido si
# ricade su SINGLE_USER_MODE (vedi sopra).
AUTH_MODE = os.getenv("AUTH_MODE", "").strip().lower()
if AUTH_MODE not in ("none", "local", "keycloak"):
    AUTH_MODE = "none" if SINGLE_USER_MODE else "local"

# Durata della sessione/locale del token, in ore (default una settimana).
AUTH_SESSION_HOURS = _intero("AUTH_SESSION_HOURS", 24 * 7)

# Il token sta in un cookie LEGGIBILE dal JS (gli serve per mettere
# l'header Authorization nelle chiamate fetch alle API). Mettere "true"
# quando l'app è esposta in HTTPS, così il cookie non viaggia in chiaro.
AUTH_COOKIE_SECURE = os.getenv("AUTH_COOKIE_SECURE", "false").strip().lower() in (
    "1", "true", "yes", "si",
)

# --- Keycloak (servono solo se AUTH_MODE=keycloak) -------------------------
# URL base dell'istanza, SENZA slash finale, es. http://keycloak:8080
KEYCLOAK_URL = os.getenv("KEYCLOAK_URL", "").rstrip("/")
# Realm che ospita gli utenti dell'applicazione
KEYCLOAK_REALM = os.getenv("KEYCLOAK_REALM", "")
# Client (applicazione) registrato in Keycloak: per il login con password
# deve avere abilitati i "Direct Access Grants"
KEYCLOAK_CLIENT_ID = os.getenv("KEYCLOAK_CLIENT_ID", "")
# Opzionale: serve solo se il client è "confidential"
KEYCLOAK_CLIENT_SECRET = os.getenv("KEYCLOAK_CLIENT_SECRET", "")
# Ruolo di Keycloak che corrisponde al nostro "admin" (tutti gli altri
# diventano "utente")
KEYCLOAK_ADMIN_ROLE = os.getenv("KEYCLOAK_ADMIN_ROLE", "admin")

# === Script di creazione schema ============================================
# SQL eseguito all'avvio per creare le tabelle se mancano (idempotente).
SCHEMA_FILE = BASE_DIR / "scripts" / "init_schema.sql"

# === Dimensione massima upload foto ========================================
# Difesa banale contro upload enormi: 20 MB (le foto raw dei telefoni
# stanno sotto; file più grossi vengono rifiutati dall'image-service).
MAX_UPLOAD_BYTES = 20 * 1024 * 1024
