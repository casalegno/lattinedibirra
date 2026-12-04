# =============================================================================
# lattinedibirra / app/db.py
# -----------------------------------------------------------------------------
# Stratello di accesso al database PostgreSQL.
#
# Cosa fa qui:
#   1. costruisce la stringa di connessione dai parametri in config.py
#   2. fornisce funzioni comode per eseguire query (query/query_one/esegui)
#   3. esegue lo script SQL di creazione tabelle all'avvio (inizializza_schema)
#
# Libreria usata: psycopg v3 (driver ufficiale PostgreSQL).
# Gestione connessioni: SIMPLE per ora (una connessione per operazione).
# Va bene per un utente singolo; se in futuro servono tanti utenti
# contemporanei, qui si introduca un pool (psycopg_pool).
# =============================================================================

from contextlib import contextmanager
from pathlib import Path
from typing import Any

import psycopg
from psycopg.rows import dict_row

from . import config

# psycopg3 accetta i parametri di connessione come dizionario.
# I nomi sono quelli standard del protocollo di Postgres (host, port, dbname...).
_PARAMETRI = {
    "host": config.PGHOST,
    "port": config.PGPORT,
    "dbname": config.PGDATABASE,
    "user": config.PGUSER,
    "password": config.PGPASSWORD,
    # "connect_timeout": evita attese infinite se il DB non risponde
    "connect_timeout": 5,
}


@contextmanager
def connessione():
    """Apre una connessione a Postgres e la chiude sempre alla fine.

    È un "context manager": il codice che la usa scrive

        with db.connessione() as conn:
            ...

    Alla chiusura del blocco:
      - se non ci sono state eccezioni -> commit (le modifiche sono salvate)
      - se c'è un'eccezione           -> rollback (niente scritture parziali)
      - in entrambi i casi            -> la connessione viene chiusa

    `row_factory=dict_row` fa in modo che ogni riga restituita sia un
    DIZIONARIO con le chiavi = nomi delle colonne (es. {"nome": "IPA"}):
    così il resto del codice legge righe["nome"] invece di righe[0].
    """
    conn = psycopg.connect(**_PARAMETRI, row_factory=dict_row)
    try:
        yield conn          # il codice chiamante lavora qui dentro
        conn.commit()       # conferma le modifiche solo se tutto è andato bene
    except Exception:
        conn.rollback()     # annulla tutto in caso di errore
        raise
    finally:
        conn.close()        # sempre chiusa, anche in caso di errore


def query(sql: str, parametri: tuple | list | None = None) -> list[dict[str, Any]]:
    """Esegue una SELECT e restituisce una LISTA di righe (dizionari).

    Esempio:
        righe = db.query("SELECT * FROM styles ORDER BY nome")
        for r in righe: print(r["nome"])
    """
    with connessione() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, parametri)
            return cur.fetchall()


def query_one(sql: str, parametri: tuple | list | None = None) -> dict[str, Any] | None:
    """Come query() ma per righe singole: restituisce 1 riga o None.

    Usato per lookup tipo "trova la birra con questo codice".
    """
    with connessione() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, parametri)
            return cur.fetchone()


def esegui(sql: str, parametri: tuple | list | None = None) -> int:
    """Esegue un INSERT/UPDATE/DELETE e fa commit.

    Restituisce il numero di righe modificate (utile per capire se un
    UPDATE ha trovato qualcosa o no).
    """
    with connessione() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, parametri)
            # il commit avviene alla chiusura del blocco `with connessione()`
            return cur.rowcount


# =============================================================================
# Creazione automatica delle tabelle all'avvio
# =============================================================================

def inizializza_schema() -> None:
    """Esegue scripts/init_schema.sql all'avvio della webapp.

    Lo script usa CREATE TABLE IF NOT EXISTS: se le tabelle esistono già
    (database pre-esistente, riavvio dell'app) non succede nulla.
    Le righe vuote o di commento (--) vengono ignorate.

    Se il Postgres NON è raggiungibile, viene stampato un errore chiaro
    con il parametro che ha fallito: utile per debuggare il .env.
    """
    percorso: Path = config.SCHEMA_FILE
    if not percorso.exists():
        print(f"[db] ATTENZIONE: script schema non trovato: {percorso}")
        return

    testo = percorso.read_text(encoding="utf-8")

    # Pulizia: si eliminano le righe di commento (-- ...) e quelle vuote,
    # poi si separa ogni istruzione SQL dal punto e virgola finale.
    # (approccio semplice: il nostro SQL non contiene ';' dentro stringhe)
    istruzioni: list[str] = []
    for riga in testo.splitlines():
        riga = riga.split("--", 1)[0].strip()   # taglia il commento
        if riga:
            istruzioni.append(riga)

    # Ricostruisce le istruzioni complete separando su ";" a fine riga
    script = " ".join(istruzioni)
    comandi = [c.strip() for c in script.split(";") if c.strip()]

    try:
        with connessione() as conn:
            with conn.cursor() as cur:
                for comando in comandi:
                    cur.execute(comando)
        print(f"[db] Schema verificato/creato: {len(comandi)} istruzioni eseguite.")
    except psycopg.OperationalError as errore:
        # Errore di RETE/credenziali: il database non è raggiungibile.
        # Messaggio esplicito per facilitare la configurazione del .env.
        print("=" * 70)
        print("[db] ERRORE: impossibile collegarsi al PostgreSQL.")
        print(f"[db]   host={config.PGHOST} port={config.PGPORT} "
              f"dbname={config.PGDATABASE} user={config.PGUSER}")
        print(f"[db]   dettaglio: {errore}")
        print("[db] Controlla i parametri PG* nel file .env del progetto.")
        print("=" * 70)
        raise
