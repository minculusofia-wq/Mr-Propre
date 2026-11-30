"""Tri des mails SANS IA : mots-clés dans l'objet + en-têtes techniques.

On ne regarde que l'expéditeur, l'objet et la présence d'un lien de désinscription.
"""
import re

# Ordre = priorité (la première catégorie qui correspond gagne).
CATEGORIES = [
    ("commande", r"commande|order|ordine|facture|invoice|fattura|receipt|reçu|ricevuta|livraison|shipping|spedizion|expédi|paiement|payment|pagamento"),
    ("mot_de_passe", r"mot de passe|password|passwort|contraseña|réinitialis|reimposta|reset"),
    ("compte", r"bienvenue|welcome|benvenut|willkommen|inscription|registra|sign.?up|votre compte|your account|il tuo account|account (created|creato)|compte (créé|cree)|nouveau compte|new account"),
    ("confirmation", r"confirm|vérifi|verifi|conferma|activ|attiva|valid"),
    ("securite", r"connexion|sign.?in|log.?in|accesso|nouvel appareil|new device|nuovo dispositivo|sécurité|security|sicurezza|code"),
]
_REGEX = [(nom, re.compile(motif, re.IGNORECASE)) for nom, motif in CATEGORIES]

# Messageries personnelles : ce sont des gens, pas des services.
PERSONNELS = re.compile(
    r"^(gmail|googlemail|outlook|hotmail|live|msn|icloud|me|mac|proton|protonmail|pm|yahoo|libero|"
    r"orange|wanadoo|free|laposte|sfr|neuf|gmx|aol|tiscali|alice|virgilio|tim|fastwebnet)\.",
    re.IGNORECASE,
)

SUFFIXES_DOUBLES = {"co.uk", "org.uk", "ac.uk", "com.au", "co.jp", "com.br", "co.nz", "co.za", "com.tr", "com.mx", "co.in"}

RISQUE = {"commande": "élevé", "mot_de_passe": "moyen", "compte": "moyen",
          "confirmation": "moyen", "securite": "moyen", "newsletter": "faible", "autre": "faible"}
ORDRE_RISQUE = {"faible": 0, "moyen": 1, "élevé": 2}


def domaine_principal(adresse: str) -> str:
    """mail.news.exemple.fr -> exemple.fr"""
    hote = adresse.rsplit("@", 1)[-1].strip(" >").lower()
    morceaux = hote.split(".")
    if len(morceaux) >= 3 and ".".join(morceaux[-2:]) in SUFFIXES_DOUBLES:
        return ".".join(morceaux[-3:])
    return ".".join(morceaux[-2:])


def est_personnel(domaine: str) -> bool:
    return bool(PERSONNELS.match(domaine))


def categoriser(sujet: str, a_desinscription: bool) -> str:
    for nom, rx in _REGEX:
        if rx.search(sujet or ""):
            return nom
    return "newsletter" if a_desinscription else "autre"
