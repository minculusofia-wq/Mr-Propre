"""File d'attente et envoi. CODE CLASSIQUE, AUCUNE IA.

Règles fixes :
- un envoi au maximum par passage ; entre deux envois, 20 à 90 minutes au hasard ;
- quota du jour tiré au hasard entre 10 et 20 (même valeur toute la journée) ;
- lundi-vendredi, 9 h-18 h heure italienne ;
- jamais vers un service protégé ; jamais de pièce jointe ;
- fichier data/PAUSE présent => rien ne part.
"""
import fcntl
import random
import smtplib
import sys
import tomllib
from datetime import date, datetime, timedelta
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from pathlib import Path
from zoneinfo import ZoneInfo

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))
sys.path.insert(0, str(RACINE / "outils"))
from db import est_protege, journaliser  # noqa: E402
from secrets_mac import lire_secret  # noqa: E402
from envoyeur.modeles import langue_pour, rediger  # noqa: E402

ROME = ZoneInfo("Europe/Rome")
JOURS = {"lun": 0, "mar": 1, "mer": 2, "jeu": 3, "ven": 4, "sam": 5, "dim": 6}


def _signature() -> str:
    """Nom de signature des demandes, lu dans config.toml ([moi] signature)."""
    return tomllib.loads((RACINE / "config.toml").read_text())["moi"]["signature"]


SIGNATURE = _signature()

SCHEMA = """
CREATE TABLE IF NOT EXISTS demandes (
  id INTEGER PRIMARY KEY,
  mission_id INTEGER NOT NULL,
  type TEXT NOT NULL DEFAULT 'demande',      -- demande, relance
  parent_id INTEGER,                         -- pour une relance : la demande d'origine
  expediteur TEXT NOT NULL,
  destinataire TEXT NOT NULL,
  domaines TEXT NOT NULL,                    -- services couverts, séparés par des virgules
  langue TEXT NOT NULL,
  ref TEXT,
  sujet TEXT,
  corps TEXT,
  message_id TEXT,
  statut TEXT NOT NULL DEFAULT 'en file',    -- en file, envoyé, erreur, annulé
  priorite INTEGER NOT NULL DEFAULT 1,
  cree_le TEXT NOT NULL,
  envoye_le TEXT,
  erreur TEXT,
  suivi TEXT NOT NULL DEFAULT 'en attente',  -- en attente, accusé de réception, accepté, refusé, identité demandée, délai dépassé, ...
  suivi_le TEXT
);
CREATE TABLE IF NOT EXISTS reglages_etat (cle TEXT PRIMARY KEY, valeur TEXT);
"""


def config():
    return tomllib.loads((RACINE / "config.toml").read_text())


def preparer(con, mission_id: int) -> int:
    """Crée une demande par adresse de contact (plusieurs services d'une même société = un seul mail)."""
    con.executescript(SCHEMA)
    m = con.execute("SELECT i.valeur FROM missions m JOIN identites i ON i.id=m.identite_id WHERE m.id=?",
                    (mission_id,)).fetchone()
    expediteur = m[0]
    groupes: dict[str, list] = {}
    for s in con.execute("SELECT domaine, contact, risque FROM services WHERE mission_id=? AND etat='à supprimer' "
                         "AND canal='email' AND contact IS NOT NULL", (mission_id,)):
        if est_protege(s["domaine"]):
            continue
        groupes.setdefault(s["contact"].strip().lower(), []).append(s)
    n = 0
    for contact, services in groupes.items():
        deja = con.execute("SELECT 1 FROM demandes WHERE mission_id=? AND destinataire=? AND type='demande' "
                           "AND statut!='annulé'", (mission_id, contact)).fetchone()
        if deja:
            continue
        domaines = sorted(s["domaine"] for s in services)
        prio = 0 if any(s["risque"] == "élevé" for s in services) else 1
        cur = con.execute(
            "INSERT INTO demandes(mission_id, expediteur, destinataire, domaines, langue, priorite, cree_le) "
            "VALUES (?,?,?,?,?,?,?)",
            (mission_id, expediteur, contact, ",".join(domaines), langue_pour(domaines), prio,
             datetime.now(ROME).isoformat(timespec="seconds")))
        ref = f"RGPD-{cur.lastrowid:04d}"
        sujet, corps = rediger("demande", langue_pour(domaines), ref=ref, email=expediteur,
                               services=", ".join(domaines), signature=SIGNATURE)
        con.execute("UPDATE demandes SET ref=?, sujet=?, corps=? WHERE id=?", (ref, sujet, corps, cur.lastrowid))
        n += 1
    journaliser(con, "file préparée", f"{n} demandes ajoutées", mission_id)
    con.commit()
    return n


def envoyer_un(con, d, destinataire_force: str | None = None) -> str:
    """Envoie UNE demande. destinataire_force sert uniquement au test vers soi-même."""
    for dom in d["domaines"].split(","):
        if est_protege(dom):
            con.execute("UPDATE demandes SET statut='annulé', erreur='service protégé' WHERE id=?", (d["id"],))
            con.commit()
            raise SystemExit(f"Bloqué : {dom} est protégé.")
    msg = EmailMessage()
    msg["From"] = f"{SIGNATURE} <{d['expediteur']}>"
    msg["To"] = destinataire_force or d["destinataire"]
    msg["Subject"] = d["sujet"] if not destinataire_force else "[TEST] " + d["sujet"]
    msg["Date"] = formatdate(localtime=True)
    message_id = make_msgid(domain=d["expediteur"].split("@")[1])
    msg["Message-ID"] = message_id
    if d["type"] == "relance" and d["parent_id"]:
        parent = con.execute("SELECT message_id FROM demandes WHERE id=?", (d["parent_id"],)).fetchone()
        if parent and parent["message_id"]:
            msg["In-Reply-To"] = parent["message_id"]
            msg["References"] = parent["message_id"]
    msg.set_content(d["corps"])
    assert not msg.is_multipart(), "jamais de pièce jointe"

    mdp = lire_secret(f"imap:{d['expediteur']}").replace(" ", "")
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=60) as s:
        s.login(d["expediteur"], mdp)
        s.send_message(msg)
    if not destinataire_force:
        con.execute("UPDATE demandes SET statut='envoyé', envoye_le=?, message_id=? WHERE id=?",
                    (datetime.now(ROME).isoformat(timespec="seconds"), message_id, d["id"]))
        con.execute("UPDATE services SET etat='envoyé' WHERE mission_id=? AND domaine IN (%s)"
                    % ",".join("?" * len(d["domaines"].split(","))), (d["mission_id"], *d["domaines"].split(",")))
        journaliser(con, "envoi", f"{d['ref']} -> {d['destinataire']}", d["mission_id"])
        con.commit()
    return message_id


def _etat(con, cle, defaut=None):
    r = con.execute("SELECT valeur FROM reglages_etat WHERE cle=?", (cle,)).fetchone()
    return r[0] if r else defaut


def _set_etat(con, cle, valeur):
    con.execute("INSERT OR REPLACE INTO reglages_etat VALUES (?,?)", (cle, valeur))


def quota_du_jour(jour: date, cfg) -> int:
    return random.Random(f"rgpd-{jour.isoformat()}").randint(cfg["envoi"]["min_par_jour"], cfg["envoi"]["max_par_jour"])


def tick(con, force_fenetre=False) -> str:
    """Appelé toutes les 10 minutes par launchd. Envoie au plus UN mail."""
    con.executescript(SCHEMA)
    verrou = open(RACINE / "data" / ".verrou", "w")
    try:
        fcntl.flock(verrou, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return "déjà en cours"
    if (RACINE / "data" / "PAUSE").exists():
        return "pause"
    cfg = config()["envoi"]
    maintenant = datetime.now(ROME)
    jours_ok = {JOURS[j] for j in cfg["jours"]}
    if not force_fenetre and (maintenant.weekday() not in jours_ok
                              or not (cfg["heure_debut"] <= maintenant.hour < cfg["heure_fin"])):
        return "hors horaires"
    prochain = _etat(con, "prochain_envoi")
    if prochain and maintenant < datetime.fromisoformat(prochain):
        return f"attente jusqu'à {prochain[11:16]}"
    debut_jour = maintenant.replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
    envoyes = con.execute("SELECT COUNT(*) FROM demandes WHERE statut='envoyé' AND envoye_le>=?",
                          (debut_jour,)).fetchone()[0]
    quota = quota_du_jour(maintenant.date(), config())
    if envoyes >= quota:
        return f"quota du jour atteint ({envoyes}/{quota})"
    d = con.execute("SELECT * FROM demandes WHERE statut='en file' ORDER BY type='demande', priorite, id LIMIT 1").fetchone()
    if not d:
        return "file vide"
    try:
        envoyer_un(con, d)
    except smtplib.SMTPException as e:
        con.execute("UPDATE demandes SET statut='erreur', erreur=? WHERE id=?", (str(e)[:300], d["id"]))
        journaliser(con, "erreur envoi", f"{d['ref']}: {e}", d["mission_id"])
        con.commit()
        return f"erreur {d['ref']}"
    attente = random.uniform(cfg["delai_min_minutes"], cfg["delai_max_minutes"])
    _set_etat(con, "prochain_envoi", (maintenant + timedelta(minutes=attente)).isoformat(timespec="seconds"))
    con.commit()
    return f"envoyé {d['ref']} -> {d['destinataire']} ({envoyes + 1}/{quota}), prochain dans {attente:.0f} min"
