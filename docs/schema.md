# 🗄️ Schema del database — Lattine di Birra

Tutte le tabelle sono create da `scripts/init_schema.sql`, eseguito
automaticamente all'avvio della webapp. Lo script è **idempotente**
(`CREATE TABLE IF NOT EXISTS`): sicuro su un database già esistente.

---

## Vista d'insieme delle relazioni

```
┌────────────┐       ┌────────────┐       ┌────────────┐
│ breweries  │       │  styles    │       │ locations  │
│ (birrifici)│       │ (stili)    │       │ (luoghi)   │
└─────┬──────┘       └─────┬──────┘       └─────┬──────┘
      │ 1                  │ 1                  │ 1
      │                    │                    │
      │ N                  │ N                  │ N
┌─────┴────────────────────┴────────────────────┴──────┐
│                      beers                            │
│                    (le birre)                         │
└─────┬─────────────────────────────────────────────────┘
      │ 1
      │
      │ N
┌─────┴──────┐
│  reviews    │   voto 1-5 + commento testuale
│ (recensioni)│
└────────────┘
```

- **Una** birra → **una** recensione può averne **molti** (1:N)
- **Una** birra → **uno** stile/birrificio/location (N:1)
- Le chiavi esterne (`REFERENCES`) sono **opzionali** su `beers`
  (una birra può non avere ancora stile/location/birrificio)
- `reviews.beer_id` è `ON DELETE CASCADE`: cancellando la birra,
  le sue recensioni spariscono con lei

---

## `beers` — le birre (solo lattina)

| Colonna | Tipo | Obblig. | Note |
|---|---|---|---|
| `id` | SERIAL PK | ✓ | identificativo automatico |
| `nome` | TEXT | ✓ | nome della birra |
| `birrificio_id` | INTEGER → `breweries.id` | | birrificio produttore (dal `<select>`) |
| `stile_id` | INTEGER → `styles.id` | | stile (dal menu a tendina) |
| `location_id` | INTEGER → `locations.id` | | dove è stata comprata/conservata |
| `codice` | TEXT **UNIQUE** | | EAN-13 o QR: chiave di lookup della scansione |
| `abv` | NUMERIC(5,2) | | gradazione alcolica % (es. 5.20) |
| `colore` | TEXT | | valore della scala EBC scelto col range, es. `EBC 25` (vedi `app/palette.py`); `NULL` = non specificato |
| `formato` | TEXT | | formato lattina (es. "33cl") |
| `descrizione` | TEXT | | note testuali libere |
| `data_acquisto` | DATE | | data di acquisto |
| `prezzo_acquisto` | NUMERIC(10,2) | | prezzo pagato (€) |
| `foto_path` | TEXT | | percorso WebP, es. `/foto/abc123.webp` |
| `created_at` | TIMESTAMPTZ | ✓ | default `now()` |
| `updated_at` | TIMESTAMPTZ | ✓ | aggiornato a ogni modifica |

**Indici:** `birrificio_id`, `stile_id`, `location_id`, e un indice
UNICO parziale su `codice` (solo righe con codice non nullo) che rende
veloce la ricerca della scansione.

**Nota su `codice`:** è UNIQUE perché un codice a barre identifica una
birra: se due lattine condividono lo stesso EAN, sono la stessa birra.
Il controllo viene fatto anche prima dell'INSERT (messaggio d'errore
leggibile invece di un 500).

---

## `breweries` — birrifici

| Colonna | Tipo | Obblig. | Note |
|---|---|---|---|
| `id` | SERIAL PK | ✓ | |
| `nome` | TEXT **UNIQUE** | ✓ | univoco (maiuscole/minuscole ignorate nella ricerca) |
| `citta` | TEXT | | città del birrificio |
| `nazione` | TEXT | | nazione |

Viene creata dalla **modale a schermo intero** aperta col pulsante «+»
accanto al menu del form (città e nazione sono facoltative); se il nome
esiste già — confronto che ignora maiuscole/minuscole — si riutilizza
quello esistente senza duplicare. Il form della birra non manda più testo
libero: il `<select name="birrificio_id">` invia direttamente l'id.

---

## `styles` — stili di birra

| Colonna | Tipo | Obblig. | Note |
|---|---|---|---|
| `id` | SERIAL PK | ✓ | |
| `nome` | TEXT | ✓ | es. "Bitter", "Stout" (si può ripetere con EBC diverso) |
| `srm` | INTEGER | | colore di riferimento in SRM (vedi tavola sotto) |
| `ebc` | INTEGER | | colore di riferimento in EBC: lega lo stile al campo `colore` |

**Vincolo di unicità:** indice su `(nome, ebc)`, non su `nome` da solo:
nella tavola di riferimento "Stout" compare tre volte (EBC 57, 69, 79).

**Dati di partenza** (14 righe, caricate da `scripts/init_schema.sql` con
`ON CONFLICT DO NOTHING`, quindi in modo idempotente):

| SRM | Stile | EBC |
|---|---|---|
| 2 | Pale lager, Berliner Weisse | 4 |
| 3 | Pilsener tedesca | 6 |
| 4 | Pilsner Urquell | 8 |
| 6 | American pale ale, India Pale Ale | 12 |
| 8 | Weissbier, Saison | 16 |
| 10 | Bitter | 20 |
| 13 | Bière de garde | 26 |
| 17 | Lager scura, Märzen | 33 |
| 20 | Brown ale, Bock, Dunkel | 39 |
| 24 | Stout, Bock, Porter | 47 |
| 29 | Stout | 57 |
| 35 | Stout | 69 |
| 40 | Stout | 79 |
| 70 | Imperial stout | 138 |

Alimenta il **menu a tendina** del campo "Stile" nella form, e serve anche
al **collegamento stile ↔ colore**: ogni opzione porta `data-ebc` /
`data-srm`, così scegliere uno stile sposta il range sul colore più vicino
( e muovere il range seleziona lo stile più vicino). Gli stili vecchi,
creati col precedente datalist di testo, restano senza `srm`/`ebc` e non
partecipano al collegamento.

---

## `locations` — luoghi

| Colonna | Tipo | Obblig. | Note |
|---|---|---|---|
| `id` | SERIAL PK | ✓ | |
| `nome` | TEXT **UNIQUE** | ✓ | es. "Cantina", "Pub X" |

Stesso meccanismo di `styles` (datalist → salvataggio automatico).

---

## `reviews` — recensioni

| Colonna | Tipo | Obblig. | Note |
|---|---|---|---|
| `id` | SERIAL PK | ✓ | |
| `beer_id` | INTEGER → `beers.id` **CASCADE** | ✓ | la birra recensita |
| `voto` | INTEGER | ✓ | **1-5**, vincolato da `CHECK (voto BETWEEN 1 AND 5)` |
| `commento` | TEXT | | commento testuale |
| `created_at` | TIMESTAMPTZ | ✓ | default `now()` |

**Il voto è validato due volte:** nel codice Python
(`repo.aggiungi_recensione`) e dal vincolo `CHECK` nel database:
se un passasse comunque un valore fuori intervallo, lo rifiuterebbe Postgres.

**Media voti:** calcolata in ogni query con `AVG(voto)` + `COUNT(r.id)`
(mostrata nell'elenco e nella scheda).

---

## Cosa NON c'è ancora (e dove si aggiunge)

| Manca | Dove aggiungerlo |
|---|---|
| Tabella `users` / ruoli (admin, creatore) | `init_schema.sql` + colonna `created_by` su `beers` + implementazione di `repo.puo_modificare()` |
| Un voto per utente per birra (vincolo) | `UNIQUE (beer_id, user_id)` su `reviews` — possibile solo dopo l'esistenza di `users` |
| Quantità di lattine disponibili | Colonna `quantita INTEGER` su `beers` (scelta progettuale: **non** richiesta) |
| Campi specifici per stile (luppoli, IBU…) | Scelta progettuale: **solo campi comuni**. Se serviranno: colonna JSONB su `beers` |

---

## Comandi utili

```sql
-- Contare le birre
SELECT COUNT(*) FROM beers;

-- Elenco con media voti
SELECT b.nome, br.nome AS birrificio, AVG(r.voto) AS media
FROM beers b
LEFT JOIN breweries br ON br.id = b.birrificio_id
LEFT JOIN reviews r ON r.beer_id = b.id
GROUP BY b.id, br.nome ORDER BY media DESC NULLS LAST;

-- Birra trovata da un codice (stessa query della scansione)
SELECT id, nome FROM beers WHERE codice = '8012345678901';

-- Stili usati con quante birre ha ciascuno
SELECT s.nome, COUNT(b.id) AS birre
FROM styles s LEFT JOIN beers b ON b.stile_id = s.id
GROUP BY s.id ORDER BY birre DESC;
```

Accesso al DB in locale (dentro il container, se installato psql):

```bash
docker compose exec webapp python -c "from app import db; print(db.query('SELECT COUNT(*) AS n FROM beers'))"
```
