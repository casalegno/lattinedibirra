# =============================================================================
# lattinedbirra / image_service/processors/base.py
# -----------------------------------------------------------------------------
# DEFINIZIONE del contratto (interfaccia) che ogni processor deve rispettare.
#
# È qui che vive il requisito "la rimozione sfondo è modulare":
# il resto del codice (rotta /process) NON SA cosa fa il processor,
# sa solo che riceve dei bytes e restituisce dei bytes elaborati.
#
# --- COME AGGIUNGERE IL PROCESSOR DI RIMOZIONE SFONDO (in futuro) ---
#   1. creare sfondo.py in questa cartella
#   2. definire:  class ProcessorSfondo(BaseProcessor): ...
#      implementando process() e dichiarando `extension = "webp"` (o "png"
#      se si vuole conservare la trasparenza)
#   3. registrarlo in processors/__init__.py (nuovo import + nuovo elif)
#   4. impostare IMAGE_PROCESSOR=sfondo nel .env
# Fine. La rotta, la webapp e i template restano invariati.
# =============================================================================

from abc import ABC, abstractmethod


class ImmagineNonValida(Exception):
    """Eccezione sollevata quando il file ricevuto non è un'immagine
    leggibile (corrotto, formato non supportato, ecc.).
    La rotta la traduce in un errore HTTP 422 leggibile."""


class BaseProcessor(ABC):
    """Classe astratta: contratto comune a TUTTI i processor.

    Attributi di classe:
      extension  -> estensione del file prodotto ("webp", "png", ...)
      nome       -> nome leggibile, usato nei log

    Metodi:
      process(bytes) -> (bytes_elaborati, metadata)
    """

    extension: str = "bin"
    nome: str = "processor generico"

    @abstractmethod
    def process(self, dati: bytes) -> tuple[bytes, dict]:
        """Elabora l'immagine e restituisce (contenuto, informazioni).

        Argomenti:
          dati -> contenuto binario del file originale (jpeg/png/webp...)

        Restituisce:
          una tupla (bytes_elaborati, dict) dove il dict contiene
          almeno le chiavi "width" e "altezza" della foto in uscita.

        Deve sollevare ImmagineNonValida se i bytes non sono un'immagine
        valida: il chiamante (rotta /process) la gestisce mostrando 422.
        """
        raise NotImplementedError  # le sottoclassi la implementano
