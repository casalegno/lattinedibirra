# =============================================================================
# lattinedbirra / image_service/processors/__init__.py
# -----------------------------------------------------------------------------
# FABBRICA dei processor di immagini.
#
# IL PATTERN: ogni tipo di elaborazione è una classe che implementa
# BaseProcessor (vedi base.py). Questo modulo decide QUALE istanziare
# in base alla variabile d'ambiente IMAGE_PROCESSOR.
#
# PERCHÉ serve (requisito: "rimuovere lo sfondo... lo analizziamo
# successivamente"): quando sapremo quale strategia usare per lo sfondo
# (soglia colore, modello AI tipo rembg, ritaglio manuale...), basterà
# aggiungere qui un nuovo import + un nuovo `elif` e impostare
# IMAGE_PROCESSOR=sfondo nel .env. NESSUNA modifica alla rotta /process,
# alla webapp o ai template.
# =============================================================================

from .base import BaseProcessor, ImmagineNonValida
from .resize import ProcessorResizeWebP


def ottieni_processor() -> BaseProcessor:
    """Restituisce l'istanza del processor scelto da IMAGE_PROCESSOR.

    Solleva ValueError se il nome non è riconosciuto: errore FATALE
    all'avvio, meglio bloccarsi subito che elaborare foto nel modo sbagliato.
    """
    import os  # import locale: evita dipendenze inutili a livello modulo

    nome = os.getenv("IMAGE_PROCESSOR", "resize").lower()

    if nome == "resize":
        # Ridimensiona e converte in WebP (attivo)
        return ProcessorResizeWebP()

    if nome == "sfondo":
        # PLACEHOLDER per il requisito "rimozione sfondo".
        # Da implementare: creare image_service/processors/sfondo.py con
        # una classe che eredita BaseProcessor e sostituire questa riga.
        raise NotImplementedError(
            "Processor 'sfondo' non ancora implementato: usa IMAGE_PROCESSOR=resize. "
            "Per implementarlo: vedi image_service/processors/base.py."
        )

    raise ValueError(
        f"IMAGE_PROCESSOR sconosciuto: '{nome}'. Valori ammessi: resize, sfondo"
    )
