"""Modèles FIXES des demandes RGPD. Aucune IA ici : le texte ne change jamais d'un envoi à l'autre.

Seules variables : la référence, l'adresse e-mail concernée, le prénom de signature,
et (pour une relance) la date de la première demande. Aucun autre champ n'existe,
donc aucune autre donnée personnelle ne peut partir.
"""
import tomllib
from pathlib import Path
from string import Template

RACINE = Path(__file__).resolve().parent.parent


def _langues_config() -> dict:
    """Domaines à forcer en français / italien, dans config.toml ([langues] fr = [...], it = [...])."""
    try:
        return tomllib.loads((RACINE / "config.toml").read_text()).get("langues", {})
    except FileNotFoundError:
        return {}


def langue_pour(domaines: list[str]) -> str:
    """Langue du mail : domaines listés dans la config, sinon selon l'extension (.it, .fr), sinon anglais."""
    cfg = _langues_config()
    fr, it = set(cfg.get("fr", [])), set(cfg.get("it", []))
    if any(d in it or d.endswith(".it") for d in domaines):
        return "it"
    if any(d in fr or d.endswith(".fr") for d in domaines):
        return "fr"
    return "en"


DEMANDE = {
    "en": (
        "Request for erasure of personal data (GDPR Art. 17) – ref $ref",
        """Hello,

I am writing to exercise my right to erasure under Article 17 of the General Data Protection Regulation (EU) 2016/679.

Please erase all personal data you hold about me, including any account associated with this email address: $email
(services concerned: $services)

I also object, under Article 21(2) GDPR, to any processing of my data for direct marketing purposes, and I ask you to:
- inform any recipients to whom my data has been disclosed of this erasure (Article 19 GDPR);
- confirm to me in writing once the erasure has been completed.

Under Article 12(3) GDPR, you must reply without undue delay and at the latest within one month of receiving this request.

This request is sent from the email address linked to the account, which is sufficient to identify me. No additional identity document should be necessary (Articles 5(1)(c) and 12(6) GDPR).

Please quote the reference $ref in your reply.

Kind regards,
$signature
"""),
    "fr": (
        "Demande d'effacement de données personnelles (RGPD art. 17) – réf. $ref",
        """Bonjour,

Je vous écris pour exercer mon droit à l'effacement prévu par l'article 17 du Règlement général sur la protection des données (UE) 2016/679.

Merci d'effacer l'ensemble des données personnelles que vous détenez à mon sujet, y compris tout compte associé à cette adresse e-mail : $email
(services concernés : $services)

Je m'oppose également, au titre de l'article 21(2) du RGPD, à tout traitement de mes données à des fins de prospection, et je vous demande :
- d'informer de cet effacement les destinataires à qui mes données ont été communiquées (article 19 du RGPD) ;
- de me confirmer par écrit lorsque l'effacement aura été effectué.

Conformément à l'article 12(3) du RGPD, vous devez répondre dans les meilleurs délais et au plus tard dans un délai d'un mois à compter de la réception de cette demande.

Cette demande est envoyée depuis l'adresse e-mail liée au compte, ce qui suffit à m'identifier. Aucun document d'identité supplémentaire ne devrait être nécessaire (articles 5(1)(c) et 12(6) du RGPD).

Merci de rappeler la référence $ref dans votre réponse.

Cordialement,
$signature
"""),
    "it": (
        "Richiesta di cancellazione dei dati personali (GDPR art. 17) – rif. $ref",
        """Buongiorno,

con la presente esercito il mio diritto alla cancellazione ai sensi dell'articolo 17 del Regolamento generale sulla protezione dei dati (UE) 2016/679.

Vi chiedo di cancellare tutti i dati personali che mi riguardano, compreso ogni account associato a questo indirizzo e-mail: $email
(servizi interessati: $services)

Mi oppongo inoltre, ai sensi dell'articolo 21(2) del GDPR, a qualsiasi trattamento dei miei dati per finalità di marketing diretto, e vi chiedo di:
- informare della cancellazione i destinatari a cui i miei dati sono stati comunicati (articolo 19 del GDPR);
- confermarmi per iscritto l'avvenuta cancellazione.

Ai sensi dell'articolo 12(3) del GDPR, siete tenuti a rispondere senza ingiustificato ritardo e al più tardi entro un mese dal ricevimento della presente richiesta.

La richiesta è inviata dall'indirizzo e-mail collegato all'account, il che è sufficiente a identificarmi. Non dovrebbe essere necessario alcun documento d'identità aggiuntivo (articoli 5(1)(c) e 12(6) del GDPR).

Vi prego di indicare il riferimento $ref nella risposta.

Cordiali saluti,
$signature
"""),
}

RELANCE = {
    "en": (
        "Reminder: GDPR erasure request – ref $ref",
        """Hello,

On $date_demande I sent you a request for erasure of my personal data under Article 17 GDPR (reference $ref), concerning the account linked to: $email

I have not yet received confirmation that it has been handled. As a reminder, Article 12(3) GDPR requires a reply within one month of receipt.

Please confirm the erasure, quoting the reference $ref. Without a reply, I reserve the right to lodge a complaint with the competent data protection authority.

Kind regards,
$signature
"""),
    "fr": (
        "Relance : demande d'effacement RGPD – réf. $ref",
        """Bonjour,

Le $date_demande, je vous ai adressé une demande d'effacement de mes données personnelles au titre de l'article 17 du RGPD (référence $ref), concernant le compte lié à : $email

Je n'ai pas encore reçu de confirmation de son traitement. Pour rappel, l'article 12(3) du RGPD impose une réponse dans un délai d'un mois à compter de la réception.

Merci de me confirmer l'effacement en rappelant la référence $ref. À défaut de réponse, je me réserve le droit de saisir l'autorité de protection des données compétente.

Cordialement,
$signature
"""),
    "it": (
        "Sollecito: richiesta di cancellazione GDPR – rif. $ref",
        """Buongiorno,

in data $date_demande vi ho inviato una richiesta di cancellazione dei miei dati personali ai sensi dell'articolo 17 del GDPR (riferimento $ref), relativa all'account collegato a: $email

Non ho ancora ricevuto conferma della sua esecuzione. Ricordo che l'articolo 12(3) del GDPR impone una risposta entro un mese dal ricevimento.

Vi prego di confermare la cancellazione indicando il riferimento $ref. In mancanza di risposta, mi riservo di presentare reclamo all'autorità di controllo competente.

Cordiali saluti,
$signature
"""),
}


def rediger(type_: str, langue: str, **champs) -> tuple[str, str]:
    modele = (DEMANDE if type_ == "demande" else RELANCE)[langue]
    autorises = {"ref", "email", "services", "signature", "date_demande"}
    assert set(champs) <= autorises, "champ non autorisé dans un modèle"
    return Template(modele[0]).substitute(champs), Template(modele[1]).substitute(champs)
