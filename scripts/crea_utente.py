#!/usr/bin/env python3
# =============================================================================
# lattinedbirra / scripts/crea_utente.py
# -----------------------------------------------------------------------------
# Crea (o modifica) un account della tabella `users`, usata quando
# AUTH_MODE=local nel file .env.
#
# USO: lanciarlo DAL CONTAINER, così legge lo stesso .env e lo stesso
# database dell'applicazione (fuori da Docker dovresti rifare la .env):
#
#   # elenco degli account
#   docker compose exec -it webapp python scripts/crea_utente.py --elenco
#
#   # crea un utente (la password viene chiesta a schermo, non compare
#   # nei log della shell)
#   docker compose exec -it webapp python scripts/crea_utente.py mario
#
#   # crea un amministratore
#   docker compose exec -it webapp python scripts/crea_utente.py mario --ruolo admin
#
#   # cambia la password di un account esistente
#   docker compose exec -it webapp python scripts/crea_utente.py mario --cambia-password
#
# NOTA su -it: senza il terminale interattivo getpass() non può nascondere
# la password mentre la si scrive.
# =============================================================================

import argparse
import getpass
import sys
from pathlib import Path

# Mantiene la cartella di progetto nel path: quando si lancia
# "python scripts/crea_utente.py", Python mette in sys.path la cartella
# DELLO SCRIPT (scripts/) e non la radice del progetto, quindi
# "from app import ..." fallirebbe senza queste due righe.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import auth, config, repo  # noqa: E402  (import dopo aver sistemato il path)


def _chiedi_password(doppia: bool = True) -> str:
    """Chiede la password a schermo, senza mostrarla.

    Con `doppia` la chiede due volte per evitare refusi (serve solo per le
    password NUOVE: in fase di cambio è più fastidioso che utile).
    """
    password = getpass.getpass("Password: ")
    if not password:
        raise SystemExit("Password vuota: annullato.")
    if doppia and getpass.getpass("Ripeti la password: ") != password:
        raise SystemExit("Le due password non coincidono: annullato.")
    return password


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Crea o modifica un account (tabella users, AUTH_MODE=local)."
    )
    parser.add_argument("username", nargs="?", help="nome utente da creare/cambiare")
    parser.add_argument("--ruolo", choices=("admin", "utente"), default=None,
                        help="ruolo del nuovo utente (default: utente)")
    parser.add_argument("--password", default=None,
                        help="password da usare (se omessa viene chiesta a schermo)")
    parser.add_argument("--cambia-password", action="store_true",
                        help="cambia la password di un account ESISTENTE")
    parser.add_argument("--elenco", action="store_true",
                        help="elenca gli account e esci")
    args = parser.parse_args()

    # --- Stato della configurazione: detto subito, così non si cerca in vano ---
    print(f"AUTH_MODE = {config.AUTH_MODE}   database = {config.PGDATABASE}")

    if config.AUTH_MODE == "keycloak":
        # Con Keycloak la verifica delle password avviene FUORI: creare un
        # account qui NON abiliterebbe nessun login, sarebbe solo un inganno.
        print("\nERRORE: con AUTH_MODE=keycloak gli account vivono in Keycloak.")
        print("Crea l'utente dall'interfaccia di amministrazione di Keycloak")
        print(f"(realm {config.KEYCLOAK_REALM}), poi assegnagli il ruolo "
              f"'{config.KEYCLOAK_ADMIN_ROLE}' per farlo admin qui.")
        return 2

    if config.AUTH_MODE == "none":
        print("\nNOTA: AUTH_MODE=none, quindi nessuno verrà mai chiesto di"
              " fare login.")
        print("Il account viene creato comunque e sarà usato appena imposti"
              " AUTH_MODE=local e riavvii l'app.")

    # --- Elenco ---
    if args.elenco:
        utenti = repo.elenco_utenti()
        if not utenti:
            print("\nNessun account. Creane uno con:")
            print(f"  docker compose exec -it webapp python "
                  f"{Path(__file__).name} <username>")
            return 0
        print(f"\n{len(utenti)} account:")
        for u in utenti:
            print(f"  - {u['username']:<24} ruolo={u['ruolo']:<6} "
                  f"id={u['id']} creato={u['creato_il']}")
        return 0

    if not args.username:
        parser.error("manca lo username (oppure usa --elenco)")

    # --- Account già presente? ---
    esistente = repo.utente_per_username(args.username)
    if esistente and not args.cambia_password:
        print(f"\nERRORE: lo username '{args.username}' esiste già "
              f"(id={esistente['id']}, ruolo={esistente['ruolo']}).")
        print("Per cambiarne la password: --cambia-password")
        return 1

    if esistente:
        # Cambio password e/o ruolo su account esistente
        password = args.password or _chiedi_password(doppia=False)
        repo.aggiorna_utente(
            esistente["id"],
            password_hash=auth.hash_password(password),
            ruolo=args.ruolo,          # None = non toccare il ruolo
        )
        print(f"\nAggiornato: {args.username}"
              + (f" (nuovo ruolo: {args.ruolo})" if args.ruolo else ""))
        return 0

    # --- Account nuovo ---
    password = args.password or _chiedi_password()
    ruolo = args.ruolo or "utente"
    try:
        user_id = repo.crea_utente(args.username, auth.hash_password(password), ruolo)
    except ValueError as errore:
        print(f"\nERRORE: {errore}")
        return 1

    print(f"\nCreato account '{args.username}' (id={user_id}, ruolo={ruolo}).")
    if config.AUTH_MODE == "none":
        print("Ricorda: per usarlo devi impostare AUTH_MODE=local nel .env"
              " e fare docker compose up -d")
    else:
        print(f"Ora puoi accedere su {config.PGDATABASE} con username "
              f"'{args.username}'.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
