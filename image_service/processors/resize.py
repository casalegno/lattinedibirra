# =============================================================================
# lattinedbirra / image_service/processors/resize.py
# -----------------------------------------------------------------------------
# PROCESSOR ATTIVO: ridimensionamento + conversione in WebP.
#
# Cosa fa, in ordine:
#   1. apre l'immagine con Pillow (da bytes, senza passare da file temporanei)
#   2. applica l'orientamento EXIF (foto scritte in verticale dal telefono:
#      senza questo passaggio verrebbero salvate ruotate)
#   3. ridimensiona mantenendo le proporzioni, in modo che il lato lungo
#      non superi MAX_DIM px (default 800) -> foto "leggera lato web"
#   4. converte in RGB (o RGBA se ha canale alfa) e comprime in WebP
#      con la qualità scelta (default 80) -> file piccoli (~20-60 KB)
#
# NOTA sul colore di sfondo: se l'immagine ha trasparenza (RGBA) viene
# PRESERVATA nel WebP: così, quando esisterà la rimozione sfondo, il
# file prodotto avrà lo sfondo trasparente senza modificare questo codice.
# =============================================================================

import io

from PIL import Image, ImageOps

from .. import config
from .base import BaseProcessor, ImmagineNonValida


class ProcessorResizeWebP(BaseProcessor):
    """Ridimensiona l'immagine al massimo MAX_DIM px e la salva in WebP."""

    extension = "webp"
    nome = "resize + webp"

    def process(self, dati: bytes) -> tuple[bytes, dict]:
        """Implementazione del contratto BaseProcessor.process()."""
        try:
            # L'immagine viene "aperta" direttamente dai bytes in memoria.
            # Image.open è pigro: legge solo l'header finché non servono
            # i pixel (load avviene automaticamente dopo).
            immagine = Image.open(io.BytesIO(dati))
            immagine.load()  # forza la decodifica: intercetta subito i file corrotti
        except Exception as errore:
            # Qualsiasi errore di Pillow = file non valido come immagine
            raise ImmagineNonValida(f"File non leggibile come immagine: {errore}")

        # Orientamento EXIF: ruota/ribalta secondo i metadati della foto
        immagine = ImageOps.exif_transpose(immagine)

        # --- Ridimensionamento ---
        larghezza, altezza = immagine.size
        lato_massimo = max(larghezza, altezza)
        if lato_massimo > config.MAX_DIM:
            # Fattore di scala per non superare MAX_DIM sul lato lungo.
            # round() -> dimensioni intere (Pillow accetta solo interi).
            fattore = config.MAX_DIM / lato_massimo
            nuove_dim = (
                max(1, round(larghezza * fattore)),
                max(1, round(altezza * fattore)),
            )
            # LANCZOS = algoritmo di qualità alta per la riduzione
            immagine = immagine.resize(nuove_dim, Image.LANCZOS)

        # --- Normalizzazione del canale colore ---
        if immagine.mode in ("RGBA", "LA", "P"):
            # Converti in RGBA (preserva l'eventuale trasparenza)
            if immagine.mode == "P":
                immagine = immagine.convert("RGBA")  # palette -> RGBA
            else:
                immagine = immagine.convert("RGBA")
            usa_alpha = True
        elif immagine.mode != "RGB":
            immagine = immagine.convert("RGB")
            usa_alpha = False
        else:
            usa_alpha = False

        # --- Compressione WebP ---
        buffer = io.BytesIO()
        immagine.save(
            buffer,
            format="WEBP",
            quality=config.QUALITY,     # qualità 1-100 (da .env)
            method=4,                   # 0=faster/6=smaller: 4 = buon compromiso
        )
        contenuto = buffer.getvalue()

        # Metadata restituiti al chiamante (finiscono nella risposta JSON)
        meta = {
            "width": immagine.width,
            "height": immagine.height,
            "size_bytes": len(contenuto),
            "ha_alpha": usa_alpha,
            "processor": self.nome,
        }
        return contenuto, meta
