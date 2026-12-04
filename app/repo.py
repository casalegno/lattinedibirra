# =============================================================================
# lattinedbirra / app/repo.py
# -----------------------------------------------------------------------------
# "Repository": tutte le QUERY al database sono raccolte QUI, in un solo posto.
#
# Perché: se domani cambia lo schema SQL, si modificano solo queste funzioni;
# le rotte (routers/) restano intatte. È il confine netto tra
# "logica pagine" e "dati su Postgres".
#
# Convenzione: ogni funzione restituisce dict (o list di dict) pronti per
# essere passati ai template Jinja2.
# =============================================================================

from typing import Any

from . import config, db


# =============================================================================
# PERMESSI (requisito: admin/creatore modificano, gli altri solo recensiscono)
# =============================================================================
def puo_modificare(utente: dict[str, Any] | None, beer_id: int | None = None) -> bool:
    """Decide se l'utente corrente può MODIFICARE/cancellare una birra.

    REGOLA DI DOMINIO (dal progetto):
      - admin, oppure chi ha creato la birra  -> può modificare
      - tutti gli altri                       -> solo voto + commento
      - birra ancora INESISTENTE              -> chiunque sia loggato può
        inserirla ("inserimento completo" era il requisito iniziale)

    ARGOMENTI:
      utente   -> dict con id/username/ruolo, oppure None se non loggato
      beer_id  -> la birra che si vuole modificare; None = si sta per
                  CREARNE una nuova

    `utente` arriva dalle rotte (dipendenza FastAPI di app/auth.py), così
    questa funzione NON fa query per l'utente: conosce solo il database
    delle birre. Con AUTH_MODE=none nessuno viene mai loggato e la
    funzione ritorna sempre True (comportamento originale del progetto).
    """
    # Nessun login: nessun controllo (modalità storica, vedi .env)
    if config.AUTH_MODE == "none":
        return True

    # Non loggato -> solo lettura, nessuna scrittura
    if not utente:
        return False

    # Admin: può fare tutto
    if utente.get("ruolo") == "admin":
        return True

    # Birra nuova: basta essere loggati (requisito: "birra inesistente ->
    # inserimento completo")
    if beer_id is None:
        return True

    # Birra esistente: solo il creatore (colonna beers.created_by).
    # created_by NULL = creata prima del login -> solo gli admin
    riga = db.query_one("SELECT created_by FROM beers WHERE id = %s", (beer_id,))
    if not riga:
        return False   # birra inesistente: niente da modificare
    return riga["created_by"] is not None and riga["created_by"] == utente.get("id")


# =============================================================================
# LETTURE (SELECT)
# =============================================================================

def elenco_birre(
    testo: str | None = None,
    stile_id: int | None = None,
    birrificio_id: int | None = None,
    location_id: int | None = None,
) -> list[dict[str, Any]]:
    """Restituisce l'elenco delle birre con i filtri richiesti.

    Ogni birra arriva ARRICHITA con nome birrificio/stile/location e con la
    MEDIA dei voti + numero di recensioni (servono nella lista per mostrare
    subito le stelle). Le JOIN sono LEFT JOIN: una birra senza stile o senza
    recensioni viene comunque restituita (con valori NULL / media 0).

    I filtri sono OPZIONALI: se passati, aggiungono una clausola WHERE.
    Il testo libero cerca sia nel nome della birra sia in quello del birrificio.
    """
    sql = """
        SELECT b.id, b.nome, b.codice, b.abv, b.colore, b.formato,
               b.descrizione, b.data_acquisto, b.prezzo_acquisto, b.foto_path,
               b.created_at,
               br.nome  AS birrificio, br.citta, br.nazione,
               s.nome   AS stile,
               l.nome   AS location,
               COALESCE(AVG(r.voto), 0)  AS media_voti,   -- media (0 se nessun voto)
               COUNT(r.id)               AS n_recensioni  -- quante recensioni
        FROM beers b
        LEFT JOIN breweries br ON br.id = b.birrificio_id
        LEFT JOIN styles    s  ON s.id  = b.stile_id
        LEFT JOIN locations l  ON l.id  = b.location_id
        LEFT JOIN reviews   r  ON r.beer_id = b.id
    """
    condizioni: list[str] = []   # pezzetti di WHERE costruiti "al volo"
    parametri: list[Any] = []

    # Filtro testo libero (nome birra o birrificio, non sensibile alle maiuscole)
    if testo:
        condizioni.append("(b.nome ILIKE %s OR br.nome ILIKE %s)")
        parametro = f"%{testo}%"
        parametri.extend([parametro, parametro])

    if stile_id:
        condizioni.append("b.stile_id = %s")
        parametri.append(stile_id)

    if birrificio_id:
        condizioni.append("b.birrificio_id = %s")
        parametri.append(birrificio_id)

    if location_id:
        condizioni.append("b.location_id = %s")
        parametri.append(location_id)

    if condizioni:
        sql += " WHERE " + " AND ".join(condizioni)

    # GROUP BY: indispensabile perché usiamo funzioni di aggregato (AVG, COUNT).
    # Si raggruppa per tutte le colonne non aggregate richieste.
    sql += """
        GROUP BY b.id, br.nome, br.citta, br.nazione, s.nome, l.nome
        ORDER BY b.nome ASC
    """
    return db.query(sql, parametri)


def birra_per_id(beer_id: int) -> dict[str, Any] | None:
    """Restituisce una singola birra (con i nomi delle tabelle correlate).

    Restituisce None se l'id non esiste: la rotta deciderà se mostrare 404.
    """
    return db.query_one(
        """
        SELECT b.*,
               br.nome AS birrificio, br.citta, br.nazione,
               s.nome  AS stile,
               s.srm   AS stile_srm, s.ebc AS stile_ebc,
               l.nome  AS location,
               COALESCE(AVG(r.voto), 0) AS media_voti,
               COUNT(r.id)              AS n_recensioni
        FROM beers b
        LEFT JOIN breweries br ON br.id = b.birrificio_id
        LEFT JOIN styles    s  ON s.id  = b.stile_id
        LEFT JOIN locations l  ON l.id  = b.location_id
        LEFT JOIN reviews   r  ON r.beer_id = b.id
        WHERE b.id = %s
        GROUP BY b.id, br.nome, br.citta, br.nazione,
                 s.nome, s.srm, s.ebc, l.nome
        """,
        (beer_id,),
    )


def birra_per_codice(codice: str) -> dict[str, Any] | None:
    """LOOKUP della scansione: trova la birra dal codice EAN/QR letto.

    È la funzione chiave del requisito "capire se quella birra è già
    presente nel database": il browser legge il codice e chiama l'API
    /api/cerca, che arriva fin qui.
    """
    return db.query_one(
        """
        SELECT b.id, b.nome, b.codice, b.foto_path,
               br.nome AS birrificio,
               s.nome  AS stile,
               COALESCE(AVG(r.voto), 0) AS media_voti,
               COUNT(r.id)              AS n_recensioni
        FROM beers b
        LEFT JOIN breweries br ON br.id = b.birrificio_id
        LEFT JOIN styles    s  ON s.id  = b.stile_id
        LEFT JOIN reviews   r  ON r.beer_id = b.id
        WHERE b.codice = %s
        GROUP BY b.id, br.nome, s.nome
        """,
        (codice,),
    )


def recensioni_per_birra(beer_id: int) -> list[dict[str, Any]]:
    """Tutte le recensioni di una birra, dalla più recente alla più vecchia.

    Aggiunge anche `username` di chi le ha scritte (LEFT JOIN: le recensioni
    scritte PRIMA dell'autenticazione hanno user_id NULL e username mancante,
    il template le mostra senza nome).
    """
    return db.query(
        """
        SELECT r.id, r.voto, r.commento, r.created_at, u.username
        FROM reviews r
        LEFT JOIN users u ON u.id = r.user_id
        WHERE r.beer_id = %s
        ORDER BY r.created_at DESC
        """,
        (beer_id,),
    )


def opzioni_filtro() -> dict[str, list[dict[str, Any]]]:
    """Liste per i menu a tendina di filtri e form (datalist).

    Restituisce {"styles": [...], "breweries": [...], "locations": [...]}
    con le colonne di ogni riga: usate sia dai filtri della pagina elenco
    sia dal form di inserimento (select di stile e birrificio).

    Gli stili sono ordinati per EBC crescente, così il menu segue lo stesso
    ordine della tavola di riferimento e del range "Colore" (dal chiaro allo
    scuro). Gli stili senza EBC (righe vecchie, create col vecchio datalist)
    finiscono in coda: in Postgres l'ordinamento predefinito di ASC mette i
    NULL in fondo.
    """
    return {
        "styles": db.query(
            "SELECT id, nome, srm, ebc FROM styles ORDER BY ebc, nome"
        ),
        "breweries": db.query(
            "SELECT id, nome, citta, nazione FROM breweries ORDER BY nome"
        ),
        "locations": db.query("SELECT id, nome FROM locations ORDER BY nome"),
    }


def birrificio_esistente(nome: str) -> dict[str, Any] | None:
    """Cerca un birrificio per nome (case-insensitive). Usato dal form:
    se l'utente scrive un birrificio già noto, non viene duplicato."""
    return db.query_one(
        "SELECT id, nome, citta, nazione FROM breweries WHERE lower(nome) = lower(%s)",
        (nome,),
    )


# =============================================================================
# SCRITTURE (INSERT / UPDATE)
# =============================================================================

def _id_per_nome(tabella: str, nome: str) -> int:
    """Restituisce l'id di una riga in styles/breweries/locations cercando
    per nome; se non esiste, la CREA e restituisce il nuovo id.

    È il meccanismo dei datalist "testo libero": l'utente sceglie un valore
    esistente oppure ne scrive uno nuovo, e questo metodo decide.

    SICUREZZA: `tabella` NON arriva dall'utente ma da una lista bianca
    (whitelist) qui sotto: nessuna possibilità di SQL injection via tabella.
    I valori invece passano SEMPRE come parametri %s (gestiti da psycopg).
    """
    if tabella not in {"styles", "breweries", "locations"}:
        raise ValueError(f"Tabella non permessa: {tabella}")

    # Cerca per nome non sensibile alle maiuscole
    riga = db.query_one(
        f"SELECT id FROM {tabella} WHERE lower(nome) = lower(%s)",
        (nome,),
    )
    if riga:
        return riga["id"]

    # Non esiste: crea la nuova riga
    nuova = db.query_one(
        f"INSERT INTO {tabella} (nome) VALUES (%s) RETURNING id",
        (nome,),
    )
    # RETURNING id fa restituire a Postgres l'id appena generato
    return nuova["id"]


def stile_per_id(stile_id: int) -> dict[str, Any] | None:
    """Cerca uno stile dal SUO ID (None se non esiste).

    Usato dal form della birra per validare la voce scelta nel menu a
    tendina prima di salvarla: uno stile cancellato mentre il form era
    aperto farebbe saltare l'INSERT con il vincolo di foreign key, quindi
    viene rifiutato qui con un errore leggibile dall'utente.
    """
    return db.query_one(
        "SELECT id, nome, srm, ebc FROM styles WHERE id = %s",
        (stile_id,),
    )


def birrificio_per_id(birrificio_id: int) -> dict[str, Any] | None:
    """Cerca un birrificio dal SUO ID.

    Usato dal form della birra per validare la voce scelta nel menu tendina
    prima di salvare: un id inesistente (es. birrificio cancellato mentre il
    form era aperto) verrebbe rifiutato qui con un errore leggibile, invece
    di far saltare l'INSERT con un vincolo di foreign key.
    """
    return db.query_one(
        "SELECT id, nome, citta, nazione FROM breweries WHERE id = %s",
        (birrificio_id,),
    )


def crea_birrificio(nome: str, citta: str | None, nazione: str | None) -> dict[str, Any]:
    """Crea un birrificio (o trova quello già esistente) e restituisce la
    riga COMPLETA: {"id": ..., "nome": ..., "citta": ..., "nazione": ...}.

    - Se il birrificio esiste già: restituisce la riga esistente (eventuali
      città e nazione fornite NON sovrascrivono quelle esistenti).
    - Se è nuovo: lo crea con i dati forniti (città/nazione opzionali).

    Restituisce la riga e non solo l'id perché il JavaScript della modale
    "nuovo birrificio" ha bisogno di nome e città per etichettare la voce
    che aggiunge al menu tendina.
    """
    esistente = birrificio_esistente(nome)
    if esistente:
        return esistente
    return db.query_one(
        """
        INSERT INTO breweries (nome, citta, nazione)
        VALUES (%s, %s, %s)
        RETURNING id, nome, citta, nazione
        """,
        (nome, citta, nazione),
    )


def crea_birra(dati: dict[str, Any]) -> int:
    """Inserisce una nuova birra e restituisce il suo id.

    `dati` è un dizionario con le colonne già "risolte":
    i riferimenti alle tabelle correlate devono essere già ID numerici
    (il chiamante ha già chiamato crea_birrificio / _id_per_nome).

    Ritorna l'id grazie a RETURNING id.
    """
    riga = db.query_one(
        """
        INSERT INTO beers (nome, birrificio_id, stile_id, location_id, codice,
                           abv, colore, formato, descrizione,
                           data_acquisto, prezzo_acquisto, foto_path, created_by)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        RETURNING id
        """,
        (
            dati["nome"],
            dati.get("birrificio_id"),
            dati.get("stile_id"),
            dati.get("location_id"),
            dati.get("codice"),
            dati.get("abv"),
            dati.get("colore"),
            dati.get("formato"),
            dati.get("descrizione"),
            dati.get("data_acquisto"),
            dati.get("prezzo_acquisto"),
            dati.get("foto_path"),
            dati.get("created_by"),
        ),
    )
    return riga["id"]


def aggiorna_birra(beer_id: int, dati: dict[str, Any]) -> None:
    """Aggiorna TUTTI i campi modificabili di una birra esistente.

    Nota: `updated_at` viene aggiornato automaticamente qui (in futuro si
    potrebbe usare un TRIGGER SQL, ma tenerlo esplicito è più leggibile).
    """
    db.esegui(
        """
        UPDATE beers
        SET nome            = %s,
            birrificio_id   = %s,
            stile_id        = %s,
            location_id     = %s,
            codice          = %s,
            abv             = %s,
            colore          = %s,
            formato         = %s,
            descrizione     = %s,
            data_acquisto   = %s,
            prezzo_acquisto = %s,
            foto_path       = %s,
            updated_at      = now()
        WHERE id = %s
        """,
        (
            dati["nome"],
            dati.get("birrificio_id"),
            dati.get("stile_id"),
            dati.get("location_id"),
            dati.get("codice"),
            dati.get("abv"),
            dati.get("colore"),
            dati.get("formato"),
            dati.get("descrizione"),
            dati.get("data_acquisto"),
            dati.get("prezzo_acquisto"),
            dati.get("foto_path"),
            beer_id,
        ),
    )


def aggiungi_recensione(beer_id: int, voto: int, commento: str | None,
                        user_id: int | None = None) -> None:
    """Aggiunge voto (1-5 stelle) + commento a una birra.

    Il vincolo voto 1-5 esiste DUE volte: qui (validazione) e nel DB
    (CHECK in init_schema.sql): difesa in profondità, se un bug tentasse
    di passare 9, lo rifiuterebbe comunque Postgres.

    `user_id` è l'autore (NULL se l'app girava in modalità senza login):
    serve a mostrare chi ha recensito e, in futuro, a limitare le
    recensioni allo stesso utente.
    """
    if not 1 <= voto <= 5:
        raise ValueError("Il voto deve essere un intero tra 1 e 5")
    db.esegui(
        "INSERT INTO reviews (beer_id, voto, commento, user_id) VALUES (%s, %s, %s, %s)",
        (beer_id, voto, commento, user_id),
    )


# =============================================================================
# UTENTI E SESSIONI (usate da app/auth.py, vedi AUTH_MODE in .env)
# =============================================================================
def utente_per_username(username: str) -> dict[str, Any] | None:
    """Cerca un account dal nome di login, oppure None."""
    return db.query_one(
        "SELECT id, username, password_hash, ruolo FROM users WHERE username = %s",
        (username,),
    )


def conta_utenti() -> int:
    """Quanti account esistono: serve al messaggio "nessun account, creane uno"."""
    return db.query_one("SELECT count(*) AS n FROM users")["n"]


def crea_utente(username: str, password_hash: str, ruolo: str = "utente") -> int:
    """Crea un account e ne restituisce l'id.

    Il controllo di duplicato è esplicito (e non solo il UNIQUE del DB)
    per poter dare un errore leggibile: la CLI lo mostra a schermo.
    """
    if ruolo not in ("admin", "utente"):
        raise ValueError("Ruolo non valido: usa 'admin' oppure 'utente'")
    if utente_per_username(username):
        raise ValueError(f"Lo username '{username}' esiste già")
    riga = db.query_one(
        "INSERT INTO users (username, password_hash, ruolo) VALUES (%s, %s, %s) RETURNING id",
        (username, password_hash, ruolo),
    )
    return riga["id"]


def crea_sessione(user_id: int, token_hash: str, expires_at: Any) -> None:
    """Registra una sessione: si salva solo l'hash del token, mai il token."""
    db.esegui(
        "INSERT INTO sessions (user_id, token_hash, expires_at) VALUES (%s, %s, %s)",
        (user_id, token_hash, expires_at),
    )


def sessione_per_token(token_hash: str) -> dict[str, Any] | None:
    """Riconosce un token: restituisce l'utente se la sessione esiste ed
    è ancora valida, altrimenti None.

    La scadenza viene controllata DENTRO la query (expires_at > now()):
    così una sessione scaduta non viene mai restituita, senza bisogno di
    codice extra.
    """
    return db.query_one(
        """
        SELECT u.id, u.username, u.ruolo
        FROM sessions s
        JOIN users u ON u.id = s.user_id
        WHERE s.token_hash = %s AND s.expires_at > now()
        """,
        (token_hash,),
    )


def elimina_sessione(token_hash: str) -> None:
    """Chiude una sessione (logout): nessun effetto se il token non c'è."""
    db.esegui("DELETE FROM sessions WHERE token_hash = %s", (token_hash,))


def elimina_sessioni_scadute() -> int:
    """Elimina le sessioni scadute e ne restituisce il numero.

    Chiamata al login: la tabella non cresce all'infinito man mano che le
    sessioni scadono. Ritorna quante righe sono state rimosse.
    """
    return db.esegui("DELETE FROM sessions WHERE expires_at <= now()")

def elenco_utenti() -> list[dict[str, Any]]:
    """Tutti gli account (id, nome, ruolo, data di creazione), per la CLI."""
    return db.query(
        """
        SELECT id, username, ruolo, created_at::date AS creato_il
        FROM users
        ORDER BY username
        """
    )


def aggiorna_utente(user_id: int, password_hash: str | None = None,
                    ruolo: str | None = None) -> None:
    """Cambia password e/o ruolo di un account esistente.

    I campi con None NON vengono toccati: così si può cambiare solo il
    ruolo senza rispecificare la password, e viceversa.

    SICUREZZA: le etichette delle colonne che finiscono nella query sono
    costruite SOLO da letterali fissi qui sotto (nessun input utente),
    quindi non c'è modo di iniettare SQL attraverso di esse.
    """
    if ruolo is not None and ruolo not in ("admin", "utente"):
        raise ValueError("Ruolo non valido: usa 'admin' oppure 'utente'")

    campi: list[str] = []
    parametri: list[Any] = []
    if password_hash is not None:
        campi.append("password_hash = %s")
        parametri.append(password_hash)
    if ruolo is not None:
        campi.append("ruolo = %s")
        parametri.append(ruolo)
    if not campi:
        raise ValueError("Niente da aggiornare: indica --password e/o --ruolo")

    parametri.append(user_id)
    db.esegui(f"UPDATE users SET {', '.join(campi)} WHERE id = %s", parametri)

