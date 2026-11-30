"""Scan d'une boîte mail en LECTURE SEULE.

Garanties :
- la boîte est ouverte avec EXAMINE (lecture seule) et on vérifie que le serveur le confirme ;
- on ne lit que les en-têtes (expéditeur, destinataire, objet, date, désinscription),
  avec BODY.PEEK : les mails ne passent jamais en « lu » ;
- aucune commande d'écriture (STORE, COPY, MOVE, EXPUNGE, APPEND) n'existe dans ce fichier.
"""
import imaplib
import re
import sys
import tomllib
from email.header import decode_header, make_header
from email.parser import BytesHeaderParser
from email.utils import getaddresses, parseaddr, parsedate_to_datetime
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))
sys.path.insert(0, str(RACINE / "outils"))
from db import appliquer_protection, journaliser, maintenant  # noqa: E402
from secrets_mac import lire_secret  # noqa: E402
from detective.tri import (ORDRE_RISQUE, RISQUE, categoriser,  # noqa: E402
                           domaine_principal, est_personnel)

ENTETES = "BODY.PEEK[HEADER.FIELDS (FROM TO CC DELIVERED-TO SUBJECT DATE LIST-UNSUBSCRIBE LIST-ID)]"
TECHNIQUE = re.compile(r"no-?reply|do-?not-?reply|notification|mailer|bounce|undisclosed", re.IGNORECASE)
INTERDIT = re.compile(r"\b(STORE|COPY|MOVE|EXPUNGE|APPEND|DELETE)\b", re.IGNORECASE)


def _texte(valeur) -> str:
    if not valeur:
        return ""
    try:
        return str(make_header(decode_header(str(valeur))))
    except Exception:
        return str(valeur)


def _dossier_tous_les_mails(imap) -> str:
    """Gmail : trouve « Tous les messages » quel que soit la langue (attribut \\All)."""
    statut, lignes = imap.list()
    for l in lignes or []:
        texte = l.decode(errors="replace")
        if "\\All" in texte:
            m = re.search(r'"([^"]+)"\s*$', texte) or re.search(r"(\S+)\s*$", texte)
            if m:
                return m.group(1)
    return "INBOX"


def scanner(con, mission_id: int, limite: int = 100) -> dict:
    mission = con.execute(
        "SELECT m.id, m.boite, i.type, i.valeur FROM missions m JOIN identites i ON i.id = m.identite_id "
        "WHERE m.id = ?", (mission_id,)).fetchone()
    if not mission:
        raise SystemExit(f"Mission {mission_id} introuvable.")
    if mission["type"] != "email" or not mission["boite"]:
        raise SystemExit("Cette mission n'a pas de boîte mail à scanner.")

    adresse = mission["valeur"].lower()
    config = tomllib.loads((RACINE / "config.toml").read_text())
    serveur = config["imap"][mission["boite"]]
    mot_de_passe = lire_secret(f"imap:{adresse}").replace(" ", "")

    stats = {"lus": 0, "deja_vus": 0, "personnels": 0, "envoyes_par_moi": 0, "services": set(), "decouvertes": 0}
    with imaplib.IMAP4_SSL(serveur, 993, timeout=60) as imap:
        imap.login(adresse, mot_de_passe)
        dossier = _dossier_tous_les_mails(imap) if mission["boite"] == "gmail" else "INBOX"
        statut, _ = imap.select(f'"{dossier}"', readonly=True)
        if statut != "OK" or "READ-ONLY" not in imap.untagged_responses:
            raise SystemExit("Le serveur n'a pas confirmé la lecture seule. Arrêt, rien n'a été lu.")
        uidvalidity = (imap.response("UIDVALIDITY")[1] or [b"?"])[0]
        uidvalidity = uidvalidity.decode() if isinstance(uidvalidity, bytes) else str(uidvalidity)

        statut, data = imap.uid("SEARCH", None, "ALL")
        uids = [int(u) for u in (data[0] or b"").split()]
        deja = {r[0] for r in con.execute(
            "SELECT uid FROM mails_vus WHERE boite_adresse=? AND dossier=? AND uidvalidity=?",
            (adresse, dossier, uidvalidity))}
        a_lire = [u for u in reversed(uids) if u not in deja][:limite]   # les plus récents d'abord
        stats["deja_vus"] = min(len(deja), len(uids))
        stats["total_boite"] = len(uids)
        stats["dossier"] = dossier

        parseur = BytesHeaderParser()
        for i in range(0, len(a_lire), 50):
            lot = ",".join(str(u) for u in a_lire[i:i + 50])
            commande = f"({ENTETES})"
            assert not INTERDIT.search(commande)
            statut, reponse = imap.uid("FETCH", lot, commande)
            for element in reponse:
                if not isinstance(element, tuple):
                    continue
                m_uid = re.search(rb"UID (\d+)", element[0])
                if not m_uid:
                    continue
                uid = int(m_uid.group(1))
                h = parseur.parsebytes(element[1])
                nom_exp, adr_exp = parseaddr(_texte(h.get("From")))
                adr_exp = adr_exp.lower()
                sujet = _texte(h.get("Subject"))[:300]
                try:
                    date = parsedate_to_datetime(h.get("Date")).date().isoformat()
                except Exception:
                    date = None
                stats["lus"] += 1

                if adr_exp == adresse:
                    domaine, categorie = None, "envoyé_par_moi"
                    stats["envoyes_par_moi"] += 1
                else:
                    domaine = domaine_principal(adr_exp) if "@" in adr_exp else None
                    if not domaine or est_personnel(domaine):
                        categorie = "personnel"
                        stats["personnels"] += 1
                    else:
                        a_desinscr = bool(h.get("List-Unsubscribe") or h.get("List-Id"))
                        categorie = categoriser(sujet, a_desinscr)
                        _ajouter_service(con, mission_id, domaine, categorie, date)
                        stats["services"].add(domaine)

                    # Découvertes : mail reçu sur une AUTRE adresse (alias, ancienne adresse redirigée).
                    destinataires = getaddresses([_texte(h.get(k)) for k in ("To", "Cc", "Delivered-To") if h.get(k)])
                    for _, dest in destinataires:
                        dest = dest.lower()
                        if (dest and dest != adresse and "@" in dest and categorie != "personnel"
                                and not TECHNIQUE.search(dest)
                                and domaine_principal(dest) != domaine):   # adresse du service lui-même
                            cur = con.execute(
                                "INSERT OR IGNORE INTO decouvertes(mission_id, type, valeur, contexte) VALUES (?,?,?,?)",
                                (mission_id, "email", dest, f"reçu de {domaine} le {date}"))
                            stats["decouvertes"] += cur.rowcount

                con.execute(
                    "INSERT OR IGNORE INTO mails_vus VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (adresse, dossier, uidvalidity, uid, mission_id, domaine, categorie,
                     adr_exp, sujet, date, maintenant()))
            con.commit()

    appliquer_protection(con)
    journaliser(con, "scan", f"{stats['lus']} mails lus dans {stats['dossier']}", mission_id)
    con.commit()
    stats["services"] = len(stats["services"])
    return stats


def _ajouter_service(con, mission_id, domaine, categorie, date):
    ligne = con.execute(
        "SELECT id, signaux, risque, premier_vu, dernier_vu FROM services "
        "WHERE mission_id=? AND domaine=? AND source='boite_mail'", (mission_id, domaine)).fetchone()
    risque = RISQUE.get(categorie, "faible")
    if not ligne:
        con.execute(
            "INSERT INTO services(mission_id, domaine, source, signaux, nb_mails, premier_vu, dernier_vu, risque) "
            "VALUES (?,?,?,?,1,?,?,?)", (mission_id, domaine, "boite_mail", categorie, date, date, risque))
        return
    signaux = set(filter(None, ligne["signaux"].split(","))) | {categorie}
    if ORDRE_RISQUE[ligne["risque"]] > ORDRE_RISQUE[risque]:
        risque = ligne["risque"]
    dates = [d for d in (ligne["premier_vu"], ligne["dernier_vu"], date) if d]
    con.execute(
        "UPDATE services SET signaux=?, nb_mails=nb_mails+1, risque=?, premier_vu=?, dernier_vu=? WHERE id=?",
        (",".join(sorted(signaux)), risque, min(dates) if dates else None, max(dates) if dates else None, ligne["id"]))
