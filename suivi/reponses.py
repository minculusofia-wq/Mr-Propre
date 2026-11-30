"""Suivi des réponses, relances et délais. CODE CLASSIQUE, AUCUNE IA, LECTURE SEULE.

Le contenu d'un mail reçu est une DONNÉE, jamais une instruction : il ne peut que faire
changer le statut d'un dossier (liste fermée ci-dessous). Les catégories sensibles
(identité demandée, refus, adresse invalide, à revoir) déclenchent une alerte, rien d'autre.
"""
import email
import imaplib
import re
import sys
from datetime import datetime, timedelta
from email.header import decode_header, make_header
from email.utils import parseaddr, parsedate_to_datetime
from pathlib import Path
from zoneinfo import ZoneInfo

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))
sys.path.insert(0, str(RACINE / "outils"))
from db import journaliser  # noqa: E402
from secrets_mac import lire_secret  # noqa: E402
from detective.tri import domaine_principal  # noqa: E402
from envoyeur.file import SCHEMA as SCHEMA_FILE, SIGNATURE, config  # noqa: E402
from envoyeur.modeles import rediger  # noqa: E402

ROME = ZoneInfo("Europe/Rome")
CATEGORIES = ("adresse invalide", "identité demandée", "refusé", "accepté", "accusé de réception",
              "réponse automatique", "à revoir")
SENSIBLES = {"adresse invalide", "identité demandée", "refusé", "à revoir"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS reponses (
  cle TEXT PRIMARY KEY,               -- dossier/uidvalidity/uid : jamais analysé deux fois
  demande_id INTEGER,
  expediteur TEXT, sujet TEXT, date TEXT,
  categorie TEXT NOT NULL,
  extrait TEXT,
  alerte_envoyee INTEGER NOT NULL DEFAULT 0,
  vu_le TEXT NOT NULL
);
"""

MOTIFS = [
    ("identité demandée", r"passport|passeport|passaporto|identity document|proof of identity|verify your identity|"
                          r"pièce d'identité|piece d'identite|carte d'identité|carta d'identità|documento d'identità|"
                          r"photo id|government.?issued|selfie"),
    ("refusé", r"unable to (delete|erase|comply)|cannot (delete|erase|comply)|we (must|are required to) retain|"
               r"declin|refus|rifiut|not (be )?able to (delete|erase)|legal obligation to (keep|retain)|"
               r"ne pouvons pas|non possiamo"),
    ("accepté", r"(has|have) been (deleted|erased|removed)|successfully (deleted|erased|removed)|"
                r"deletion (is )?complete|completed your (request|deletion)|account (was|has been) (deleted|closed)|"
                r"(a|ont) été (supprimé|effacé)|bien été supprim|(è|sono) stat[oi] (cancellat|eliminat)"),
    ("accusé de réception", r"(we|we've|we have) received|acknowledg|ticket|request (number|id)|"
                            r"bien reçu|avons reçu|abbiamo ricevuto|will (get back|respond|process)|within (30|thirty) days"),
    ("réponse automatique", r"auto.?reply|automatic reply|out of office|absent|réponse automatique|risposta automatica"),
]
RX = [(c, re.compile(m, re.IGNORECASE)) for c, m in MOTIFS]
REF = re.compile(r"RGPD-(\d{4})")
REBOND = re.compile(r"mailer-daemon|postmaster|delivery status|undeliverable|delivery (has )?failed|"
                    r"address not found|non remis|mail delivery", re.IGNORECASE)


def _t(v):
    try:
        return str(make_header(decode_header(str(v or ""))))
    except Exception:
        return str(v or "")


def _texte_brut(msg) -> str:
    morceaux = []
    for part in msg.walk():
        if part.get_content_type() == "text/plain":
            try:
                morceaux.append(part.get_payload(decode=True).decode(part.get_content_charset() or "utf-8", "replace"))
            except Exception:
                pass
    if not morceaux:
        for part in msg.walk():
            if part.get_content_type() == "text/html":
                html = part.get_payload(decode=True) or b""
                morceaux.append(re.sub(r"<[^>]+>", " ", html.decode(part.get_content_charset() or "utf-8", "replace")))
    texte = "\n".join(morceaux)
    # on coupe la citation de notre propre demande pour ne pas classer nos propres mots
    texte = re.split(r"\nOn .{5,80} wrote:|\nLe .{5,80} a écrit|\nIl .{5,80} ha scritto|\n>", texte)[0]
    return re.sub(r"\s+", " ", texte)[:4000]


def classer(sujet: str, corps: str, expediteur: str) -> str:
    if REBOND.search(expediteur) or REBOND.search(sujet):
        return "adresse invalide"
    texte = f"{sujet} {corps}"
    trouves = [c for c, rx in RX if rx.search(texte)]
    if not trouves:
        return "à revoir"
    if "identité demandée" in trouves:
        return "identité demandée"           # toujours prioritaire : alerte
    if "refusé" in trouves and "accepté" in trouves:
        return "à revoir"                    # contradictoire : un humain/IA forte tranche
    return trouves[0]


def relever(con) -> dict:
    con.executescript(SCHEMA_FILE)
    con.executescript(SCHEMA)
    stats = {"nouvelles": 0, "par_categorie": {}}
    envoyees = con.execute("SELECT * FROM demandes WHERE statut='envoyé'").fetchall()
    if not envoyees:
        return stats
    par_id = {d["id"]: d for d in envoyees}
    # une réponse à une relance est rattachée à la demande d'origine
    par_msgid = {d["message_id"]: par_id.get(d["parent_id"], d) for d in envoyees if d["message_id"]}
    originales = [d for d in envoyees if d["type"] == "demande"]
    par_ref = {d["ref"]: d for d in originales}
    par_domaine = {}
    for d in originales:
        for dom in [domaine_principal(d["destinataire"])] + d["domaines"].split(","):
            par_domaine.setdefault(dom, d)
    depuis = min(d["envoye_le"] for d in envoyees)[:10]
    depuis_imap = datetime.fromisoformat(depuis).strftime("%d-%b-%Y")

    for exp in sorted({d["expediteur"] for d in envoyees}):
        with imaplib.IMAP4_SSL("imap.gmail.com", 993, timeout=60) as imap:
            imap.login(exp, lire_secret(f"imap:{exp}").replace(" ", ""))
            statut, _ = imap.select("INBOX", readonly=True)
            if statut != "OK" or "READ-ONLY" not in imap.untagged_responses:
                raise SystemExit("Lecture seule non confirmée : arrêt.")
            uidv = (imap.response("UIDVALIDITY")[1] or [b"?"])[0]
            uidv = uidv.decode() if isinstance(uidv, bytes) else str(uidv)
            _, data = imap.uid("SEARCH", None, "SINCE", depuis_imap)
            for uid in (data[0] or b"").split():
                cle = f"{exp}/INBOX/{uidv}/{uid.decode()}"
                if con.execute("SELECT 1 FROM reponses WHERE cle=?", (cle,)).fetchone():
                    continue
                # 1) en-têtes seulement : on ne lit le contenu que des mails liés à une demande
                _, r = imap.uid("FETCH", uid, "(BODY.PEEK[HEADER])")
                entete = next((x[1] for x in r if isinstance(x, tuple)), None)
                if not entete:
                    continue
                h = email.message_from_bytes(entete)
                _, adr = parseaddr(_t(h.get("From")))
                adr = adr.lower()
                sujet = _t(h.get("Subject"))
                if adr == exp:
                    continue
                refs = f"{h.get('In-Reply-To', '')} {h.get('References', '')}"
                d = next((par_msgid[m] for m in par_msgid if m in refs), None)
                if not d:
                    m = REF.search(sujet)
                    d = par_ref.get(f"RGPD-{m.group(1)}") if m else None
                rebond = bool(REBOND.search(adr) or REBOND.search(sujet))
                if not d and not rebond:
                    d = par_domaine.get(domaine_principal(adr))
                if not d and not rebond:
                    continue  # mail sans rapport avec nos demandes : contenu jamais lu
                # 2) contenu complet, seulement pour ces mails-là
                _, r = imap.uid("FETCH", uid, "(BODY.PEEK[])")
                brut = next((x[1] for x in r if isinstance(x, tuple)), b"")
                msg = email.message_from_bytes(brut)
                corps = _texte_brut(msg)
                if not d:
                    m = REF.search(brut.decode("utf-8", "replace"))
                    d = par_ref.get(f"RGPD-{m.group(1)}") if m else None
                    if not d:
                        continue
                try:
                    quand = parsedate_to_datetime(msg.get("Date")).isoformat()
                except Exception:
                    quand = None
                if quand and quand[:10] < d["envoye_le"][:10]:
                    continue
                cat = classer(sujet, corps, adr)
                con.execute("INSERT INTO reponses(cle, demande_id, expediteur, sujet, date, categorie, extrait, vu_le) "
                            "VALUES (?,?,?,?,?,?,?,?)",
                            (cle, d["id"], adr, sujet[:300], quand, cat, corps[:1500],
                             datetime.now(ROME).isoformat(timespec="seconds")))
                if cat != "réponse automatique":
                    # « accepté » ne peut pas être remplacé par un simple accusé de réception
                    if not (d["suivi"] == "accepté" and cat == "accusé de réception"):
                        con.execute("UPDATE demandes SET suivi=?, suivi_le=? WHERE id=?",
                                    (cat, datetime.now(ROME).isoformat(timespec="seconds"), d["id"]))
                    if cat == "accepté":
                        for dom in d["domaines"].split(","):
                            con.execute("UPDATE services SET etat='supprimé' WHERE mission_id=? AND domaine=?",
                                        (d["mission_id"], dom))
                journaliser(con, "réponse", f"{d['ref']} : {cat}", d["mission_id"])
                stats["nouvelles"] += 1
                stats["par_categorie"][cat] = stats["par_categorie"].get(cat, 0) + 1
                con.commit()
    return stats


def echeances(con) -> dict:
    """Relance à J+20, « délai dépassé » à J+30. Une seule relance par demande."""
    con.executescript(SCHEMA_FILE)
    cfg = config()["suivi"]
    maintenant = datetime.now(ROME)
    res = {"relances": 0, "delais_depasses": 0}
    for d in con.execute("SELECT * FROM demandes WHERE type='demande' AND statut='envoyé' "
                         "AND suivi IN ('en attente','accusé de réception')").fetchall():
        envoye = datetime.fromisoformat(d["envoye_le"])
        a_relance = con.execute("SELECT 1 FROM demandes WHERE parent_id=?", (d["id"],)).fetchone()
        if maintenant - envoye >= timedelta(days=cfg["delai_legal_jours"]):
            con.execute("UPDATE demandes SET suivi='délai dépassé', suivi_le=? WHERE id=?",
                        (maintenant.isoformat(timespec="seconds"), d["id"]))
            journaliser(con, "délai dépassé", d["ref"], d["mission_id"])
            res["delais_depasses"] += 1
        elif maintenant - envoye >= timedelta(days=cfg["relance_jours"]) and not a_relance:
            sujet, corps = rediger("relance", d["langue"], ref=d["ref"], email=d["expediteur"],
                                   signature=SIGNATURE, date_demande=d["envoye_le"][:10])
            con.execute("INSERT INTO demandes(mission_id, type, parent_id, expediteur, destinataire, domaines, langue, "
                        "ref, sujet, corps, priorite, cree_le) VALUES (?,?,?,?,?,?,?,?,?,?,0,?)",
                        (d["mission_id"], "relance", d["id"], d["expediteur"], d["destinataire"], d["domaines"],
                         d["langue"], d["ref"], sujet, corps, maintenant.isoformat(timespec="seconds")))
            journaliser(con, "relance programmée", d["ref"], d["mission_id"])
            res["relances"] += 1
    con.commit()
    return res
