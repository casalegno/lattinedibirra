# =============================================================================
# lattinedbirra / app/routers/pages.py
# -----------------------------------------------------------------------------
# Rotte HTML: qui nascono le pagine della webapp (server-rendered con Jinja2).
#
# Flusso tipico di ogni rotta GET:
#   1. legge i dati da repo.py (niente query dirette qui)
#   2. renderizza un template passando i dati come contesto
#   3. restituisce l'HTML pronto al browser
#
# Flusso tipico di ogni rotta POST (moduli HTML):
#   1. legge i campi dal form (await request.form())
#   2. valida e normalizza i valori
#   3. salva via repo.py
#   3b. in caso di ERRORE: ri-renderizza il form con il messaggio e i
#       valori già inseriti (niente di perduto per l'utente)
#   4. in caso di SUCCESSO: redirect (PRG pattern: Post/Redirect/Get,
#       evita il doppio invio premendo F5)
# =============================================================================

from datetime import date, datetime
from typing import Any

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from .. import auth, config, palette, repo
from ..templating import templates

router = APIRouter()

# Motore di template CONDIVISO: cartella app/templates + tutti i globali
# Jinja (palette colore, auth_attivo). Sta in app/templating.py così
# anche routers/auth.py usa gli stessi globali senza duplicarli.


# =============================================================================
# FUNZIONI DI SUPPORTO (non sono rotte)
# =============================================================================

def _messaggi(request: Request) -> dict[str, str]:
    """Legge gli eventuali messaggi flash dalla query string.

    Dopo un redirect si passa ?errore=... oppure ?messaggio=... e la
    pagina destinazione li mostra come banner. (Approccio senza sessioni:
    semplice e sufficiente per un'app single-user.)
    """
    return {
        "errore": request.query_params.get("errore", ""),
        "messaggio": request.query_params.get("messaggio", ""),
    }


def _numero(valore: Any) -> float | None:
    """Converte un campo di form in float; stringhe vuote/errate -> None.

    Serve per abv e prezzo: un campo lasciato vuoto diventa NULL nel DB,
    invece di far crashare l'inserimento con un ValueError.
    """
    if valore is None or str(valore).strip() == "":
        return None
    try:
        return float(str(valore).replace(",", "."))  # accetta anche la virgola
    except ValueError:
        return None


def _intero(valore: Any) -> int | None:
    """Converte un campo di form in int; stringhe vuote/errate -> None.

    Serve per gli id che arrivano dai <select>: il valore vuoto ("")
    diventa None (nessuna selezione) invece di far crashare l'inserimento.
    """
    if valore is None or str(valore).strip() == "":
        return None
    try:
        return int(str(valore).strip())
    except ValueError:
        return None


def _data(valore: Any) -> date | None:
    """Converte un campo input[type=date] (YYYY-MM-DD) in oggetto date."""
    if valore is None or str(valore).strip() == "":
        return None
    try:
        return datetime.strptime(str(valore), "%Y-%m-%d").date()
    except ValueError:
        return None


def _testo(valore: Any) -> str | None:
    """Pulisce un campo testuale: vuoto -> None, altrimenti stringa trimmata."""
    if valore is None:
        return None
    testo = str(valore).strip()
    return testo if testo else None


def _raccogli_dati_birra(form: Any) -> tuple[dict[str, Any], str | None]:
    """Dai campi di un form costruisce il dizionario per repo.crea_birra/
    aggiorna_birra, risolvendo i campi di testo (location) e i menu a
    tendina (stile, birrificio) in ID delle tabelle correlate.

    Restituisce (dati, errore_se_c'e'): se manca il nome obbligatorio,
    errore è una stringa da mostrare e dati è parziale.
    """
    nome = _testo(form.get("nome"))
    if not nome:
        return {}, "Il nome della birra è obbligatorio."

    # --- STILE: il menu a tendina invia direttamente l'id scelto ---
    # Il valore vuoto significa "nessuno stile" -> _intero restituisce None.
    # Gli stili nuovi non nascono più da qui: la tavola è popolata dallo
    # script schema (scripts/init_schema.sql) con i 14 stili di riferimento.
    stile_id = _intero(form.get("stile_id"))
    if stile_id is not None and repo.stile_per_id(stile_id) is None:
        # Controllo difensivo (vedi repo.stile_per_id)
        return {}, "Lo stile selezionato non esiste più: scegli un altro stile."

    # --- Datalist "location": stesso meccanismo degli stili ---
    location = _testo(form.get("location"))
    location_id = repo._id_per_nome("locations", location) if location else None

    # --- Birrificio: il <select> invia direttamente l'id scelto ---
    # Il valore vuoto significa "nessun birrificio" -> _intero restituisce None.
    # Il birrificio NUOVO non nasce più da qui: lo crea la modale a schermo
    # intero tramite POST /api/birrifici, poi appare già nel menu.
    birrificio_id = _intero(form.get("birrificio_id"))
    if birrificio_id is not None and repo.birrificio_per_id(birrificio_id) is None:
        # Controllo difensivo (vedi repo.birrificio_per_id)
        return {}, "Il birrificio selezionato non esiste più: scegline un altro."

    # --- Codice a barre/QR: opzionale, ma se presente deve essere univoco ---
    codice = _testo(form.get("codice"))

    dati: dict[str, Any] = {
        "nome": nome,
        "birrificio_id": birrificio_id,
        "stile_id": stile_id,
        "location_id": location_id,
        "codice": codice,
        "abv": _numero(form.get("abv")),
        # Il range invia l'INDICE (0-11): qui diventa il testo leggibile
        # "EBC 25" che finisce nel DB (colonna TEXT). Vedi app/palette.py.
        "colore": palette.valore_salvato(form.get("colore_indice")),
        "formato": _testo(form.get("formato")),
        "descrizione": _testo(form.get("descrizione")),
        "data_acquisto": _data(form.get("data_acquisto")),
        "prezzo_acquisto": _numero(form.get("prezzo_acquisto")),
        "foto_path": _testo(form.get("foto_path")),  # valorizzato dal JS dopo l'upload
    }
    return dati, None


def _codice_libero(codice: str | None, beer_id: int | None = None) -> bool:
    """True se il codice è libero (non usato da un'altra birra).

    Il codice è UNIQUE nel DB: qui faciamo un controllo PREVENTIVO per
    poter mostrare un errore leggibile invece di un 500 da eccezione.
    """
    if not codice:
        return True
    esistente = repo.birra_per_codice(codice)
    if esistente is None:
        return True
    # Il codice è ok se appartiene alla STESSA birra che stiamo modificando
    return beer_id is not None and esistente["id"] == beer_id


# =============================================================================
# PAGINE
# =============================================================================

@router.get("/", response_class=HTMLResponse)
async def pagina_elenco(
    request: Request,
    q: str | None = None,
    stile: str | None = None,
    birrificio: str | None = None,
    location: str | None = None,
    # LETTURA aperta a tutti: questa dipendenza NON blocca la richiesta,
    # serve a base.html per mostrare chi sei e il pulsante di logout.
    utente: dict | None = Depends(auth.utente_corrente),
):
    """Pagina principale: elenco birre con filtri e ricerca.

    I parametri arrivano dalla query string (il form GET della pagina),
    così i filtri sono "condivisibili" via link e tornano indietro con Back.

    NOTA sui tipi: i tre filtri numerici sono dichiarati come TESTO e non
    come int. Con `int` una URL come `/?q=lager&stile=` (parametro vuoto,
    oppure un valore scritto a mano non numerico) farebbe fallire la
    INTERA richiesta con un 422 di validazione di FastAPI. Leggendoli come
    stringa qui si converte con `_intero()`: un valore inutilizzabile
    diventa semplicemente None, cioè "nessun filtro", e la pagina
    risponde comunque 200.
    """
    stile_id = _intero(stile)
    birrificio_id = _intero(birrificio)
    location_id = _intero(location)

    birre = repo.elenco_birre(
        testo=q, stile_id=stile_id,
        birrificio_id=birrificio_id, location_id=location_id,
    )
    opzioni = repo.opzioni_filtro()
    return templates.TemplateResponse(
        request,
        "elenco.html",
        {
            **_messaggi(request),
            "utente": utente,
            "birre": birre,
            "opzioni": opzioni,
            # valori_correnti: i filtri appena usati, per rimetterli nei campi.
            # Devono essere NUMERI: il template li confronta con gli id (s.id).
            "valori_correnti": {"q": q or "", "stile": stile_id,
                                "birrificio": birrificio_id, "location": location_id},
        },
    )


@router.get("/birra/nuova", response_class=HTMLResponse)
async def pagina_nuova(
    request: Request,
    codice: str = "",
    # SCRITTURA: senza login si viene rimandati a /login (con next=) PRIMA
    # di compilare il form. Meglio così che perdere il compilato alla
    # pressione di "Registra birra".
    utente: dict | None = Depends(auth.pagina_protetta),
):
    """Form di inserimento di una NUOVA birra.

    `codice` arriva dalla query string quando la scansione NON ha trovato
    nulla: il codice letto viene pre-popolato nel campo (requisito).
    """
    return templates.TemplateResponse(
        request,
        "form_birra.html",
        {
            **_messaggi(request),
            "utente": utente,
            "opzioni": repo.opzioni_filtro(),
            "birra": None,          # nessuna birra = modalità inserimento
            "valori": {"codice": codice},  # campo pre-popolato dalla scansione
        },
    )


@router.post("/birra/nuova")
async def salva_nuova_birra(
    request: Request,
    # SCRITTURA protetta: senza login la dipendenza alza auth.NonLoggato e
    # l'handler globale di app/main.py manda un redirect verso /login?next=
    utente: dict | None = Depends(auth.pagina_protetta),
):
    """Riceve il form di inserimento e salva la birra nel database."""
    form = await request.form()
    dati, errore = _raccogli_dati_birra(form)
    if errore:
        # Rimostra il form con l'errore e i valori già digitati
        return templates.TemplateResponse(
            request,
            "form_birra.html",
            {
                "errore": errore,
                "utente": utente,
                "opzioni": repo.opzioni_filtro(),
                "birra": None,
                "valori": dict(form),
            },
        )
    if not _codice_libero(dati["codice"]):
        return templates.TemplateResponse(
            request,
            "form_birra.html",
            {
                "errore": f"Il codice '{dati['codice']}' è già usato da un'altra birra.",
                "utente": utente,
                "opzioni": repo.opzioni_filtro(),
                "birra": None,
                "valori": dict(form),
            },
        )

    # Chi crea la birra: è questo valore che in futuro distinguerà il
    # creatore (che può modificare) dagli altri. Con AUTH_MODE=none utente
    # è None e la colonna resta NULL, come prima.
    dati["created_by"] = utente["id"] if utente else None

    nuovo_id = repo.crea_birra(dati)
    # PRG: redirect alla scheda della birra appena creata
    return RedirectResponse(
        url=f"/birra/{nuovo_id}?messaggio=Birra+registrata+con+successo",
        status_code=303,
    )


@router.get("/birra/{beer_id}", response_class=HTMLResponse)
async def pagina_dettaglio(
    request: Request,
    beer_id: int,
    # LETTURA aperta a tutti: senza login si vede la scheda e si recensisce,
    # ma spariscono i pulsanti di modifica (vedi puo_modificare qui sotto).
    utente: dict | None = Depends(auth.utente_corrente),
):
    """Scheda dettaglio: dati birra, foto, media voti ed elenco recensioni."""
    birra = repo.birra_per_id(beer_id)
    if birra is None:
        return RedirectResponse(
            url=f"/?errore=Birra+non+trovata", status_code=303
        )
    recensioni = repo.recensioni_per_birra(beer_id)
    return templates.TemplateResponse(
        request,
        "dettaglio.html",
        {
            **_messaggi(request),
            "utente": utente,
            "birra": birra,
            "recensioni": recensioni,
            # I permessi vengono calcolati QUI e passati al template:
            # il template non decide mai da solo se mostrare i pulsanti.
            "puo_modificare": repo.puo_modificare(utente, beer_id),
        },
    )


@router.get("/birra/{beer_id}/modifica", response_class=HTMLResponse)
async def pagina_modifica(
    request: Request,
    beer_id: int,
    # SCRITTURA protetta: se non si è loggati si va al login, poi si torna
    # qui con next=... Il controllo admin/creatore viene dopo.
    utente: dict | None = Depends(auth.pagina_protetta),
):
    """Form di modifica, pre-popolato con i dati attuali della birra."""
    birra = repo.birra_per_id(beer_id)
    if birra is None:
        return RedirectResponse(url="/?errore=Birra+non+trovata", status_code=303)
    if not repo.puo_modificare(utente, beer_id):
        # Requisito: senza permessi si può solo recensire, non modificare
        return RedirectResponse(
            url=f"/birra/{beer_id}?errore=Permessi+insufficienti+per+modificare",
            status_code=303,
        )
    return templates.TemplateResponse(
        request,
        "form_birra.html",
        {
            **_messaggi(request),
            "utente": utente,
            "opzioni": repo.opzioni_filtro(),
            "birra": birra,   # non None -> modalità modifica
            "valori": birra,  # i campi del form partono dai valori attuali
        },
    )


@router.post("/birra/{beer_id}/modifica")
async def salva_modifica(
    request: Request,
    beer_id: int,
    # SCRITTURA protetta: login obbligatorio, poi controllo admin/creatore
    utente: dict | None = Depends(auth.pagina_protetta),
):
    """Riceve il form di modifica e aggiorna la birra."""
    birra = repo.birra_per_id(beer_id)
    if birra is None:
        return RedirectResponse(url="/?errore=Birra+non+trovata", status_code=303)
    if not repo.puo_modificare(utente, beer_id):
        return RedirectResponse(
            url=f"/birra/{beer_id}?errore=Permessi+insufficienti", status_code=303
        )

    form = await request.form()
    dati, errore = _raccogli_dati_birra(form)
    if errore or not _codice_libero(dati.get("codice"), beer_id):
        messaggio = errore or "Il codice inserito è già usato da un'altra birra."
        return templates.TemplateResponse(
            request,
            "form_birra.html",
            {
                "errore": messaggio,
                "utente": utente,
                "opzioni": repo.opzioni_filtro(),
                "birra": birra,
                "valori": dict(form),
            },
        )

    repo.aggiorna_birra(beer_id, dati)
    return RedirectResponse(
        url=f"/birra/{beer_id}?messaggio=Modifica+salvata",
        status_code=303,
    )


@router.post("/birra/{beer_id}/recensione")
async def salva_recensione(
    request: Request,
    beer_id: int,
    voto: int = Form(...),
    commento: str = Form(""),
    # SCRITTURA protetta: recensire richiede di essere loggati (è l'unica
    # azione che il requisito dava agli "altri utenti", ma devono ESSERE
    # utenti: altrimenti non si saprebbe chi ha votato)
    utente: dict | None = Depends(auth.pagina_protetta),
):
    """Aggiunge voto (stelle 1-5) + commento a una birra.

    È l'unica azione disponibile per chi NON ha permessi di modifica
    (requisito), ma richiede comunque il login: il voto viene salvato con
    l'autore in reviews.user_id.
    """
    birra = repo.birra_per_id(beer_id)
    if birra is None:
        return RedirectResponse(url="/?errore=Birra+non+trovata", status_code=303)
    if not 1 <= voto <= 5:
        return RedirectResponse(
            url=f"/birra/{beer_id}?errore=Voto+non+valido+(1-5)",
            status_code=303,
        )
    # Autore del voto (None solo con AUTH_MODE=none)
    repo.aggiungi_recensione(
        beer_id, voto, commento.strip() or None,
        utente["id"] if utente else None,
    )
    return RedirectResponse(
        url=f"/birra/{beer_id}?messaggio=Recensione+aggiunta",
        status_code=303,
    )
