# =============================================================================
# lattinedbirra / app/templating.py
# -----------------------------------------------------------------------------
# Motore di template condiviso da TUTTE le rotte che rendono HTML
# (routers/pages.py e routers/auth.py).
#
# Perché esiste un file separato: i "globali" Jinja registrati qui sotto
# sono visibili in OGNI template. Se ogni rotta creasse il proprio
# Jinja2Templates, quei globali andrebbero registrati più volte — e se una
# rotta se ne dimenticasse, il template darebbe "undefined" invece di un
# errore chiaro.
#
# Percorso risolto dal file, non dal working directory: così funziona sia
# in Docker (WORKDIR /srv) sia eseguendo uvicorn da un'altra cartella.
# =============================================================================

from pathlib import Path

from fastapi.templating import Jinja2Templates

from . import config, palette

templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))


# =============================================================================
# GLOBALI DERIVATI DA app/palette.py (campo "Colore" del form della birra)
# Sono visibili in ogni template senza doverli passare a mano nel contesto
# di ciascuna rotta (altrimenti bisognerebbe ricordarsele in 5-6 posti):
#   palette          -> la lista dei 12 colori EBC (usata da tojson nel form)
#   gradiente_colore -> la stringa CSS linear-gradient(...) per la pista
#   indice_colore    -> funzione: da un valore salvato all'indice del range
#   colore_hex       -> funzione: da un valore salvato all'HEX (pallino)
#   colore_nome      -> funzione: da un valore salvato al nome sfumatura
# =============================================================================
templates.env.globals["palette"] = palette.PALETTE
templates.env.globals["gradiente_colore"] = palette.GRADIENTE
templates.env.globals["indice_colore"] = palette.indice_colore
templates.env.globals["colore_hex"] = palette.hex_da_valore
templates.env.globals["colore_nome"] = palette.nome_da_valore

# =============================================================================
# GLOBALI PER L'AUTENTICAZIONE (navbar: "chi sei" e pulsante di logout)
# auth_attivo cambia solo riavviando l'app (AUTH_MODE sta in .env), quindi
# non serve ricalcolarlo a ogni richiesta: con AUTH_MODE=none la navbar
# resta esattamente come prima, senza nemmeno il link "Accedi".
# =============================================================================
templates.env.globals["auth_attivo"] = config.AUTH_MODE != "none"
