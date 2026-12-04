# =============================================================================
# lattinedbirra / app/palette.py
# -----------------------------------------------------------------------------
# Tavolozza dei colori della birra: le 12 soglie della scala EBC
# (European Brewery Convention) usate dal campo "Colore" del form.
#
# Il campo è un RANGE a 12 tacche che va dalla birra chiara (sinistra)
# alla nera (destra), con questi valori EBC:
#   4, 6, 8, 12, 18, 25, 30, 35, 39, 47, 59, 79
#
# I codici HEX NON sono inventati: sono stati CAMPIONATI dall'immagine di
# riferimento indicata dall'utente
#   https://codicicolori.com/images/BLOG1/colori-scale-birra-ebc-srm.jpg
# Per ogni bicchiere si è presa la MEDIANA dei pixel nella zona centrale
# del liquido, così la riga riflettente bianca del bicchiere non falsa il
# risultato (verifica incrociata con il colore più frequente: scarto < 60
# su 765 per tutti e 12 i campioni).
#
# PERCHÉ un file separato? Perché la tavolozza serve in PIÙ posti e deve
# restare un'unica fonte di verità:
#   - app/routers/pages.py         -> la espone ai template (globali Jinja)
#   - app/templates/form_birra.html -> gradiente della pista + anteprima
#   - app/templates/dettaglio.html  -> pallino colore nella scheda
#   - app/static/js/app.js         -> aggiorna l'anteprima mentre si trascina
#
# Nessuna dipendenza esterna: solo la libreria standard `re`.
# =============================================================================

import re
from typing import Any

# Ogni voce: valore EBC, colore HEX (campionato) e nome della sfumatura.
# L'ordine è quello della scala: dal chiaro allo scuro.
PALETTE: list[dict[str, Any]] = [
    {"ebc": 4,  "hex": "#fee788", "nome": "Pale Straw"},
    {"ebc": 6,  "hex": "#fec62d", "nome": "Straw"},
    {"ebc": 8,  "hex": "#f2ab27", "nome": "Pale Gold"},
    {"ebc": 12, "hex": "#e19336", "nome": "Deep Gold"},
    {"ebc": 18, "hex": "#d27836", "nome": "Pale Amber"},
    {"ebc": 25, "hex": "#bc5b31", "nome": "Medium Amber"},
    {"ebc": 30, "hex": "#a14223", "nome": "Deep Amber"},
    {"ebc": 35, "hex": "#812714", "nome": "Amber Brown"},
    {"ebc": 39, "hex": "#6c0f09", "nome": "Brown"},
    {"ebc": 47, "hex": "#550506", "nome": "Ruby Brown"},
    {"ebc": 59, "hex": "#410405", "nome": "Deep Brown"},
    {"ebc": 79, "hex": "#2e0102", "nome": "Black"},
]

# Indice predefinito del range quando non c'è ancora nessun colore
# (form di inserimento nuovo, oppure valore salvato non interpretabile).
# 0 = la tacca più chiara: si vede subito che è "da scegliere".
INDICE_PREDEFINITO = 0

# Gradiente CSS con i 12 colori, per la pista del range (classe
# .range-colore in style.css). Ogni tacca occupa una posizione uniforme:
# la i-esima sta al i * 100 / (n - 1) % della larghezza, così il cursore
# passa da un colore all'altro senza salti.
GRADIENTE = "linear-gradient(to right, " + ", ".join(
    f"{voce['hex']} {i * 100 / (len(PALETTE) - 1):.1f}%"
    for i, voce in enumerate(PALETTE)
) + ")"


# =============================================================================
# CONVERSIONI
# =============================================================================

def _estrai_ebc(testo: Any) -> int | None:
    """Estrae il primo numero da un testo, es. "EBC 25" -> 25.

    Serve anche per i vecchi valori liberi (es. "Ambra / EBC 20"):
    si recupera il numero e si trova la tacca più vicina.
    Restituisce None se non c'è nessun numero (o se il testo è vuoto).
    """
    if not testo:
        return None
    corrispondenza = re.search(r"\d+", str(testo))
    return int(corrispondenza.group()) if corrispondenza else None


def _indice_piu_vicino(ebc: int) -> int:
    """Posizione (0-11) della tacca EBC più vicina a `ebc`."""
    return min(
        range(len(PALETTE)),
        key=lambda i: abs(PALETTE[i]["ebc"] - ebc),
    )


def indice_da_testo(testo: Any) -> int:
    """Dal testo salvato nel DB alla posizione del cursore.

    - "EBC 25"        -> 25 -> tacca esatta
    - "EBC 20"        -> 20 -> tacca più vicina (18, posizione 4)
    - "Ambra"         -> nessun numero -> posizione predefinita
    - None / ""       -> posizione predefinita

    Usato per riaprire il form in MODIFICA mostrando il cursore dove sta
    davvero il colore attuale della birra.
    """
    ebc = _estrai_ebc(testo)
    if ebc is None:
        return INDICE_PREDEFINITO
    return _indice_piu_vicino(ebc)


def indice_colore(valori: Any) -> int:
    """Posizione del cursore da mostrare nel form, partendo dai "valori".

    Ci sono due sorgenti possibili, in quest'ordine di priorità:
      1. `colore_indice` -> l'indice (0-11) appena inviato dall'utente:
         capita quando il form viene RI-RENDERIZZATO dopo un errore di
         validazione (valori = dict(form), il campo è una stringa)
      2. `colore`        -> il testo salvato nel DB, es. "EBC 25"
         (valori = la birra, in modalità modifica)

    Restituisce SEMPRE un indice valido (0-11), così il template può
    fare `palette[indice]` senza rischi.
    """
    if not hasattr(valori, "get"):
        return INDICE_PREDEFINITO

    grezzo = valori.get("colore_indice")
    if grezzo is not None and str(grezzo).strip() != "":
        try:
            i = int(str(grezzo).strip())
            if 0 <= i < len(PALETTE):
                return i
        except ValueError:
            pass  # valore sporco: si ricade sul testo salvato

    return indice_da_testo(valori.get("colore"))


def valore_salvato(indice: Any) -> str | None:
    """Posizione del cursore (0-11) -> testo da salvare nel DB: "EBC 25".

    Il campo `colore` nel database è TEXT e contiene questo valore leggibile
    (non l'indice, che sarebbe incomprensibile rileggendo la tabella).
    Indice assente o fuori intervallo -> None, cioè nessun colore.
    """
    try:
        i = int(indice)
    except (TypeError, ValueError):
        return None
    if not 0 <= i < len(PALETTE):
        return None
    return f"EBC {PALETTE[i]['ebc']}"


def hex_da_valore(testo: Any) -> str:
    """Colore HEX da un valore testuale ("EBC 25" -> "#bc5b31").

    Usato dal template del dettaglio per disegnare il pallino accanto al
    testo. Restituisce una stringa vuota se dal testo non si ricava nessun
    numero EBC (es. un vecchio valore libero come "Ambra"): il template
    allora mostra solo il testo, senza pallino.
    """
    ebc = _estrai_ebc(testo)
    if ebc is None:
        return ""
    # ATTENZIONE: nessun `and` condizionale qui: per la tacca 0
    # _indice_piu_vicino restituisce 0, che in Python è "falso" e
    # farebbe ritornare 0 invece dell'HEX.
    return PALETTE[_indice_piu_vicino(ebc)]["hex"]


def nome_da_valore(testo: Any) -> str:
    """Nome della sfumatura da un valore testuale ("EBC 25" -> "Medium Amber").

    Stesso comportamento di hex_da_valore: stringa vuota se non c'è un EBC.
    """
    ebc = _estrai_ebc(testo)
    if ebc is None:
        return ""
    return PALETTE[_indice_piu_vicino(ebc)]["nome"]
