"""Lecture des secrets depuis le Trousseau macOS (jamais en clair dans le code ni sur disque).

Les secrets sont rangés sous le service "rgpd", avec un nom de compte du type
"imap:adresse@gmail.com" ou "anthropic". Ils sont ajoutés par toi-même avec
outils/ajouter_secret.sh, qui te demande le mot de passe sans l'afficher.
"""
import subprocess

SERVICE = "rgpd"


def lire_secret(compte: str) -> str:
    r = subprocess.run(
        ["security", "find-generic-password", "-s", SERVICE, "-a", compte, "-w"],
        capture_output=True, text=True,
    )
    if r.returncode != 0:
        raise SystemExit(
            f"Secret introuvable pour « {compte} ». Ajoute-le avec : outils/ajouter_secret.sh {compte}"
        )
    return r.stdout.rstrip("\n")
