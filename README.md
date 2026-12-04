# 🍺 Lattine di Birra

Webapp Docker per registrare birre **in lattina**: foto con webcam,
scansione codice a barre/QR, scheda con dati e recensioni a stelle.

- **Stack**: Python + FastAPI + Jinja2 (HTML server-rendered)
- **Database**: PostgreSQL esistente (parametri nel file `.env`)
- **Foto**: microservizio Python dedicato → WebP ridimensionato

## Avvio rapido

```bash
cd lattinedbirra
cp .env.example .env    # poi compila i parametri del tuo PostgreSQL
docker compose up -d --build
```

Webapp: <http://localhost:6060>

## Documentazione completa

- **[docs/README.md](docs/README.md)** — guida: configurazione, uso,
  come funziona il programma, come riscriverlo/estenderlo, troubleshooting
- **[docs/schema.md](docs/schema.md)** — tabelle, relazioni e vincoli del DB

## Funzionalità

| | |
|---|---|
| 📷 | Scatto foto dalla webcam o upload file → ridimensionamento automatico + WebP leggero |
| 📷📷 | Rimozione sfondo: pipeline modulare pronta (`IMAGE_PROCESSOR=sfondo`, da implementare) |
| 📷 barre | Scansione EAN-13 / QR nel browser → se la birra esiste apre la scheda, altrimenti il form con codice pre-popolato |
| ★★★★★ | Recensioni con voto 1-5 stelle + commento testuale |
| 📝 | Campi comuni: birrificio (con città/nazione), stile, location — datalist che salvano automaticamente i valori nuovi |
| 🔐 | Permessi "admin/creatore modificano, gli altri solo recensiscono": regola già implementata in `puo_modificare()`, in attesa degli account |
