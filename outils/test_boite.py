"""Teste la connexion à une boîte mail en LECTURE SEULE.

Usage : .venv/bin/python outils/test_boite.py gmail ton.adresse@gmail.com

Ce test se connecte, ouvre la boîte de réception en mode lecture seule (EXAMINE :
le serveur interdit toute modification), compte les messages, puis se déconnecte.
Il n'affiche AUCUN contenu de mail.
"""
import imaplib
import sys
import tomllib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from secrets_mac import lire_secret  # noqa: E402

RACINE = Path(__file__).resolve().parent.parent


def main():
    if len(sys.argv) != 3:
        raise SystemExit("Usage : test_boite.py <gmail|outlook|icloud> <adresse>")
    fournisseur, adresse = sys.argv[1].lower(), sys.argv[2]
    config = tomllib.loads((RACINE / "config.toml").read_text())
    serveur = config["imap"].get(fournisseur)
    if not serveur:
        raise SystemExit(f"Fournisseur inconnu : {fournisseur}")

    # Les mots de passe d'application (Google, Apple) s'affichent avec des espaces : on les retire.
    mot_de_passe = lire_secret(f"imap:{adresse}").replace(" ", "")
    with imaplib.IMAP4_SSL(serveur, 993, timeout=30) as imap:
        try:
            imap.login(adresse, mot_de_passe)
        except imaplib.IMAP4.error as e:
            raise SystemExit(f"Connexion refusée par le serveur : {e}. "
                             "Vérifie le mot de passe d'application (bon compte, pas révoqué).")
        statut, data = imap.select("INBOX", readonly=True)  # EXAMINE = lecture seule
        if statut != "OK":
            raise SystemExit("Impossible d'ouvrir la boîte de réception.")
        nb = int(data[0])
        # Vérification : le serveur doit confirmer le mode lecture seule ([READ-ONLY]).
        lecture_seule = "READ-ONLY" in imap.untagged_responses
        print(f"Connexion OK : {adresse}")
        print(f"Messages dans la boîte de réception : {nb}")
        if not lecture_seule:
            raise SystemExit("ATTENTION : le serveur n'a pas confirmé la lecture seule. Arrêt.")
        print("Mode lecture seule : confirmé par le serveur")


if __name__ == "__main__":
    main()
