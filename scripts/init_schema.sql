-- =============================================================================
-- lattinedibirra / scripts/init_schema.sql
-- -----------------------------------------------------------------------------
-- Creazione dello schema del database "Lattine di Birra".
--
-- ESECUTIONE: questo file viene eseguito automaticamente all'avvio della
-- webapp (vedi app/db.py -> inizializza_schema()). È IDEMPOTENTE: usa
-- CREATE TABLE IF NOT EXISTS, quindi è sicuro eseguirlo più volte e anche
-- su un database già esistente e popolato.
--
-- NOTA: nessuna tabella utenti/ruoli per ora (decisione presa in fase di
-- progetto). Quando servirà l'autenticazione, basterà aggiungere qui le
-- tabelle users/roles e le colonne created_by senza toccare le altre.
-- =============================================================================

-- ---------------------------------------------------------------------------
-- TABELLA styles (stili di birra)
-- Alimenta il campo "Stile" della form: un MENU A TENDINA (select) che
-- invia l'id di questa tabella.
-- Ogni stile porta con se il suo colore di riferimento sulle due scale
-- SRM ed EBC: e' quello che serve per collegare lo stile al campo
-- "Colore" del form (vedi inizializzaCollegamentoStileColore in app.js).
-- "nome" NON e' piu' UNIQUE: nella tavola di riferimento "Stout" compare
-- tre volte (EBC 57, 69 e 79). L'unicita' e' sulla coppia (nome, ebc),
-- garantita dall'indice qui sotto.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS styles (
    id   SERIAL PRIMARY KEY,                      -- chiave primaria progressiva
    nome TEXT NOT NULL,                           -- nome stile (es. "Bitter")
    srm  INTEGER,                                 -- colore di riferimento in SRM
    ebc  INTEGER                                  -- colore di riferimento in EBC
);

-- Migrazione per i database creati PRIMA di questa versione: le colonne
-- srm/ebc non esistevano, e il UNIQUE su "nome" da solo impedirebbe di
-- salvare i tre "Stout". Tutte operazioni idempotenti (IF EXISTS / IF NOT
-- EXISTS): rieseguirle a ogni avvio non fa nulla.
ALTER TABLE styles ADD COLUMN IF NOT EXISTS srm  INTEGER;
ALTER TABLE styles ADD COLUMN IF NOT EXISTS ebc  INTEGER;
ALTER TABLE styles DROP CONSTRAINT IF EXISTS styles_nome_key;

-- Unicità della coppia (nome, colore): lo stesso nome si puo' ripetere
-- purché con EBC diverso. Le righe vecchie hanno ebc NULL, e in Postgres i
-- NULL non sono considerati uguali da un vincolo di unicità, quindi non
-- impediscono la creazione dell'indice.
CREATE UNIQUE INDEX IF NOT EXISTS uq_styles_nome_ebc ON styles (nome, ebc);

-- ---------------------------------------------------------------------------
-- DATI DI PARTENZA: la tavola di riferimento   SRM | Esempio | EBC
-- 14 stili, dal Lager chiaro (EBC 4) all'Imperial stout (EBC 138).
-- ON CONFLICT DO NOTHING: se uno stile c'è già non viene toccato, quindi
-- lo script resta idempotente e non butta via eventuali righe esistenti
-- (inclusi gli stili vecchi creati col datalist, che restano senza EBC).
-- ---------------------------------------------------------------------------
INSERT INTO styles (nome, srm, ebc) VALUES
    ('Pale lager, Berliner Weisse',        2,   4),
    ('Pilsener tedesca',                   3,   6),
    ('Pilsner Urquell',                    4,   8),
    ('American pale ale, India Pale Ale',  6,  12),
    ('Weissbier, Saison',                  8,  16),
    ('Bitter',                            10,  20),
    ('Bière de garde',                    13,  26),
    ('Lager scura, Märzen',               17,  33),
    ('Brown ale, Bock, Dunkel',           20,  39),
    ('Stout, Bock, Porter',               24,  47),
    ('Stout',                             29,  57),
    ('Stout',                             35,  69),
    ('Stout',                             40,  79),
    ('Imperial stout',                    70, 138)
ON CONFLICT (nome, ebc) DO NOTHING;

-- ---------------------------------------------------------------------------
-- TABELLA breweries (birrifici / marche)
-- Ogni birra ha un riferimento (birrificio_id) a questo tavolo.
-- Contiene: nome, città e nazione del birrificio.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS breweries (
    id      SERIAL PRIMARY KEY,
    nome    TEXT NOT NULL UNIQUE,                 -- nome birrificio, univoco
    citta   TEXT,                                 -- città (opzionale)
    nazione TEXT                                  -- nazione (opzionale)
);

-- ---------------------------------------------------------------------------
-- TABELLA locations (luoghi di acquisto/conservazione)
-- Alimenta il campo "location" della form: datalist, come per gli stili.
-- Esempi: "Cantina", "Pub X", "Supermercato Y".
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS locations (
    id   SERIAL PRIMARY KEY,
    nome TEXT NOT NULL UNIQUE
);

-- ---------------------------------------------------------------------------
-- TABELLA users (account dell'applicazione)
-- Usata SOLO con AUTH_MODE=local (vedi .env): con AUTH_MODE=keycloak gli
-- utenti e le password stanno nel Keycloak e questa tabella resta vuota.
-- La password NON è mai in chiaro: contiene lo hash scrypt prodotto da
-- app/auth.py (formato "scrypt$n$r$p$salt$hash").
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS users (
    id            SERIAL PRIMARY KEY,
    username      TEXT NOT NULL UNIQUE,          -- nome usato per il login
    password_hash TEXT NOT NULL,                 -- scrypt, mai la password
    ruolo         TEXT NOT NULL DEFAULT 'utente',-- 'admin' oppure 'utente'
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT users_ruolo_valido CHECK (ruolo IN ('admin', 'utente'))
);

-- ---------------------------------------------------------------------------
-- TABELLA sessions (token di accesso, usata con AUTH_MODE=local)
-- Si conserva solo l' HASH del token, mai il token stesso: se il database
-- venisse copiato, i token rubati non funzionerebbero comunque.
-- expires_at rende la sessione temporanea: alla scadenza il login va
-- ripetuto (durata in AUTH_SESSION_HOURS, vedi .env).
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS sessions (
    id         SERIAL PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash TEXT NOT NULL UNIQUE,             -- sha256 del token
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at TIMESTAMPTZ NOT NULL
);

-- ---------------------------------------------------------------------------
-- TABELLA beers (LE BIRRE — solo lattina, come da requisito)
-- Relazioni:
--   birrificio_id -> breweries.id   (quale birrificio l'ha prodotta)
--   stile_id      -> styles.id      (quale stile è)
--   location_id   -> locations.id   (dove è stata comprata/conservata)
-- Tutte le FK sono ON DELETE RESTRICT di default: se una birra referenzia
-- uno stile, quello stile non può essere cancellato (protezione dati).
-- Le FK sono opzionali (NULL ammesso) per non bloccare inserimenti parziali.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS beers (
    id              SERIAL PRIMARY KEY,
    nome            TEXT NOT NULL,                -- nome della birra (obbligatorio)
    birrificio_id   INTEGER REFERENCES breweries(id),
    stile_id        INTEGER REFERENCES styles(id),
    location_id     INTEGER REFERENCES locations(id),

    -- Codice a barre EAN/13 o contenuto QR letto dalla scansione.
    -- UNIQUE: è la CHIAVE di lookup per capire se una birra esiste già
    -- (requisito: "collegare il codice alla birra presente nel DB").
    -- Può essere NULL: una birra senza codice registrabile comunque.
    codice          TEXT UNIQUE,

    -- Caratteristiche (campi comuni, nessun attributo specifico per stile)
    abv             NUMERIC(5,2),                 -- gradazione alcolica in % (es. 5.20)
    colore          TEXT,                         -- colore descrittivo o valore EBC
    formato         TEXT,                         -- formato lattina (es. "33cl")
    descrizione     TEXT,                         -- note testuali libere

    -- Dati di acquisto
    data_acquisto   DATE,                         -- quando è stata comprata
    prezzo_acquisto NUMERIC(10,2),                -- quanto è costata (€)

    -- Foto elaborata: percorso relativo servito dalla webapp, es. "/foto/abc.webp"
    -- Il file fisico sta nel volume condiviso data/foto/ (vedi compose.yaml).
    foto_path       TEXT,

    -- Chi ha inserito la birra: serve a puo_modificare() (admin, oppure il
    -- creatore della singola birra). NULL per le righe create PRIMA
    -- dell'autenticazione: le puo' modificare solo un admin.
    created_by      INTEGER REFERENCES users(id),

    -- Timestamp di audit: quando è stata creata/ultima modifica
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------------
-- TABELLA reviews (recensioni: voto a stelle + commento testuale)
-- UNA birra può avere MOLTE recensioni; ogni recensione appartiene a 1 birra.
-- ON DELETE CASCADE: se una birra viene cancellata, le sue recensioni
-- spariscono con lei (niente recensioni orfane).
-- voto: stelle intere 1-5, vincolato anche da un CHECK nel DB.
-- user_id: chi ha scritto la recensione. NULL per le recensioni scritte
-- PRIMA dell'autenticazione (restano comunque visibili).
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS reviews (
    id         SERIAL PRIMARY KEY,
    beer_id    INTEGER NOT NULL REFERENCES beers(id) ON DELETE CASCADE,
    voto       INTEGER NOT NULL CHECK (voto BETWEEN 1 AND 5),
    commento   TEXT,
    -- Chi ha scritto la recensione (NULL = scritta prima del login)
    user_id    INTEGER REFERENCES users(id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------------
-- MIGRAZIONE per i database creati PRIMA dell'introduzione del login.
-- Su un database nuovo le colonne esistono gia' (vedi CREATE TABLE sopra),
-- quindi IF NOT EXISTS rende queste righe un semplice no-op.
-- L'ordine conta: users deve esistere prima delle REFERENCES.
-- ---------------------------------------------------------------------------
ALTER TABLE beers   ADD COLUMN IF NOT EXISTS created_by INTEGER REFERENCES users(id);
ALTER TABLE reviews ADD COLUMN IF NOT EXISTS user_id     INTEGER REFERENCES users(id);

-- ---------------------------------------------------------------------------
-- INDICI (velocizzano le ricerche più comuni)
-- ---------------------------------------------------------------------------
CREATE INDEX IF NOT EXISTS idx_beers_birrificio ON beers(birrificio_id);
CREATE INDEX IF NOT EXISTS idx_beers_stile       ON beers(stile_id);
CREATE INDEX IF NOT EXISTS idx_beers_location    ON beers(location_id);
CREATE INDEX IF NOT EXISTS idx_reviews_beer      ON reviews(beer_id);
-- Partial index: indice UNICO solo sulle righe che hanno un codice.
-- Rende veloce il lookup per scansione (SELECT ... WHERE codice = ?).
CREATE UNIQUE INDEX IF NOT EXISTS idx_beers_codice
    ON beers(codice) WHERE codice IS NOT NULL;
-- Indici sui controlli di permesso (chi ha creato / chi ha recensito)
CREATE INDEX IF NOT EXISTS idx_beers_created_by ON beers(created_by);
CREATE INDEX IF NOT EXISTS idx_reviews_user      ON reviews(user_id);
-- Scadenza sessioni: usata per cercare e purgare quelle vecchie
CREATE INDEX IF NOT EXISTS idx_sessions_expires  ON sessions(expires_at);
