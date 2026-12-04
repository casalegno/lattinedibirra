# =============================================================================
# lattinedbirra / Dockerfile
# -----------------------------------------------------------------------------
# UN'UNICA immagine per entrambi i servizi (webapp e image-service):
# cambia solo il comando di avvio definito in compose.yaml.
# Vantaggi: build una tantum, immagine più semplice da gestire.
#
# NOTA: nel Dockerfile i commenti valgono SOLO su righe dedicate (che
# iniziano con #). Non scrivere "#" a fine riga di un comando: verrebbe
# interpretato come un argomento (es. nome di file da copiare).
# =============================================================================

# Base ufficiale Python in versione "slim" (immagine ridotta, ~50MB)
FROM python:3.12-slim

# PYTHONUNBUFFERED  -> i print/log di Python appaiono subito nei log di Docker
# PYTHONDONTWRITEBYTECODE -> non crea __pycache__ dentro il container
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

# Cartella di lavoro dentro il container
WORKDIR /srv

# --- Dipendenze di sistema -----------------------------------------------
# libzbar0: libreria NATIVA che pyzbar usa per decodificare i codici a barre
# e i QR dentro un'immagine (POST /api/codice, la foto del codice caricata
# nella modale di scansione). pyzbar è solo un wrapper Python: senza questa
# libreria darebbe "Failed to load zbar shared library".
# Va installata PRIMA di requirements.txt così il suo livello di cache non
# viene invalidato ogni volta che cambia solo un file delle dipendenze pip.
RUN apt-get update \
 && apt-get install -y --no-install-recommends libzbar0 \
 && rm -rf /var/lib/apt/lists/*

# Copia e installa le dipendenze PRIMA del codice sorgente:
# così il livello di cache del build non invalida ogni volta che cambia un file
# del codice (ricostruisce solo se cambia requirements.txt)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# --- Copia del codice applicativo ---
# webapp FastAPI + template + static
COPY app/ ./app/
# microservizio foto
COPY image_service/ ./image_service/
# init_schema.sql (creazione tabelle)
COPY scripts/ ./scripts/
# documentazione
COPY docs/ ./docs/

# Cartella destinazione del volume condiviso delle foto.
# In produzione viene sovrascritta dal bind mount definito in compose.yaml;
# esiste qui dentro l'immagine solo per sicurezza (build/run senza mount).
RUN mkdir -p /data/foto

# Porta della webapp (quella interna al container)
EXPOSE 8000

# Comando di default: se nessun comando specificato in compose.yaml,
# parte la webapp. (compose.yaml lo sovrascrive per entrambi i servizi)
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
