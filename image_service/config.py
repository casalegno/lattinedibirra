# =============================================================================
# lattinedbirra / image_service/config.py
# -----------------------------------------------------------------------------
# Configurazione del microservizio foto.
#
# PERCHÉ un file separato da app/config.py?
# L'image-service deve poter partire DA SOLO (è un servizio indipendente:
# vedi compose.yaml). Così non dipende dal package "app" e se un giorno si
# splitterà in un repo separato, si copia questa cartella e basta.
# I valori degli ambienti sono gli stessi del .env condiviso.
# =============================================================================

import os
from pathlib import Path

from dotenv import load_dotenv

# Cartella del progetto (livello sopra image_service/)
BASE_DIR = Path(__file__).resolve().parent.parent

# Carica il .env se non già caricato (in Docker arriva da env_file: di compose)
load_dotenv(BASE_DIR / ".env")


def _intero(nome: str, predefinito: int) -> int:
    """Conversione sicura a intero con valore predefinito in caso di errore."""
    try:
        return int(os.getenv(nome, str(predefinito)))
    except ValueError:
        return predefinito


# Cartella dove scrivere le WebP elaborate.
# In Docker: /data/foto (volume condiviso con la webapp).
PHOTO_DIR = Path(os.getenv("PHOTO_DIR", str(BASE_DIR / "data" / "foto")))

# Lato lungo massimo dell'immagine in uscita (px). 800px: perfetto per
# una scheda birra sul web, pesa poche decine di KB.
MAX_DIM = _intero("PHOTO_MAX_DIM", 800)

# Qualità di compressione WebP (1-100). 80 = buon compromiso.
QUALITY = _intero("PHOTO_QUALITY", 80)

# Quale "processor" usare (vedi processors/__init__.py):
#   resize -> solo ridimensionamento + WebP (attivo)
#   sfondo -> placeholder per la rimozione di sfondo (da implementare)
PROCESSOR = os.getenv("IMAGE_PROCESSOR", "resize")

# Limite dimensione file in ingresso (20 MB)
MAX_UPLOAD_BYTES = 20 * 1024 * 1024
