"""Base locale du projet (un seul fichier SQLite dans data/, lisible seulement par toi)."""
import os
import sqlite3
from datetime import datetime
from pathlib import Path

RACINE = Path(__file__).resolve().parent
CHEMIN = RACINE / "data" / "rgpd.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS identites (
  id INTEGER PRIMARY KEY,
  type TEXT NOT NULL,              -- email, pseudo, telephone, adresse
  valeur TEXT NOT NULL,
  note TEXT,
  cree_le TEXT NOT NULL,
  UNIQUE(type, valeur)
);
CREATE TABLE IF NOT EXISTS missions (
  id INTEGER PRIMARY KEY,
  identite_id INTEGER NOT NULL REFERENCES identites(id),
  boite TEXT,                      -- gmail, outlook, icloud, proton_export ou vide
  statut TEXT NOT NULL DEFAULT 'en cours',
  cree_le TEXT NOT NULL
);
-- Mails déjà analysés : on ne relit jamais deux fois le même (cache).
CREATE TABLE IF NOT EXISTS mails_vus (
  boite_adresse TEXT NOT NULL,
  dossier TEXT NOT NULL,
  uidvalidity TEXT NOT NULL,
  uid INTEGER NOT NULL,
  mission_id INTEGER NOT NULL,
  domaine TEXT,
  categorie TEXT,
  expediteur TEXT,
  sujet TEXT,
  date TEXT,
  vu_le TEXT NOT NULL,
  PRIMARY KEY (boite_adresse, dossier, uidvalidity, uid)
);
-- L'inventaire : un service par ligne et par mission.
CREATE TABLE IF NOT EXISTS services (
  id INTEGER PRIMARY KEY,
  mission_id INTEGER NOT NULL REFERENCES missions(id),
  domaine TEXT NOT NULL,
  source TEXT NOT NULL,            -- boite_mail, fuite, web, broker
  signaux TEXT NOT NULL DEFAULT '',
  nb_mails INTEGER NOT NULL DEFAULT 0,
  premier_vu TEXT,
  dernier_vu TEXT,
  risque TEXT NOT NULL DEFAULT 'faible',
  etat TEXT NOT NULL DEFAULT 'à vérifier',   -- à vérifier, à supprimer, ignoré, envoyé, supprimé
  contact TEXT,                    -- adresse e-mail RGPD officielle du service
  formulaire TEXT,                 -- ou formulaire web officiel
  source_contact TEXT,             -- page où le contact a été trouvé
  note_contact TEXT,
  canal TEXT,                      -- email, formulaire, aucun
  UNIQUE(mission_id, domaine, source)
);
-- Identités découvertes en chemin : proposées, jamais lancées automatiquement.
CREATE TABLE IF NOT EXISTS decouvertes (
  id INTEGER PRIMARY KEY,
  mission_id INTEGER NOT NULL,
  type TEXT NOT NULL,
  valeur TEXT NOT NULL,
  contexte TEXT,
  statut TEXT NOT NULL DEFAULT 'proposée',  -- proposée, acceptée, refusée
  UNIQUE(type, valeur)
);
CREATE TABLE IF NOT EXISTS journal (
  id INTEGER PRIMARY KEY,
  quand TEXT NOT NULL,
  mission_id INTEGER,
  action TEXT NOT NULL,
  detail TEXT
);
-- Pour l'étape IA : résultats déjà calculés, jamais redemandés.
CREATE TABLE IF NOT EXISTS cache_ia (
  cle TEXT PRIMARY KEY,
  modele TEXT NOT NULL,
  resultat TEXT NOT NULL,
  quand TEXT NOT NULL
);
"""


def maintenant() -> str:
    return datetime.now().isoformat(timespec="seconds")


def connexion() -> sqlite3.Connection:
    CHEMIN.parent.mkdir(exist_ok=True)
    neuf = not CHEMIN.exists()
    con = sqlite3.connect(CHEMIN)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    if neuf:
        os.chmod(CHEMIN, 0o600)
    return con


def domaines_proteges() -> list[str]:
    import tomllib
    return tomllib.loads((RACINE / "config.toml").read_text()).get("protection", {}).get("domaines", [])


def est_protege(domaine: str) -> bool:
    d = (domaine or "").lower()
    return any(d == p or d.endswith("." + p) for p in domaines_proteges())


def appliquer_protection(con) -> int:
    """Passe à « protégé » tous les services de la liste ; renvoie le nombre de lignes concernées."""
    n = 0
    for p in domaines_proteges():
        n += con.execute("UPDATE services SET etat='protégé' WHERE domaine=? OR domaine LIKE ?",
                         (p, "%." + p)).rowcount
    con.commit()
    return n


def journaliser(con, action, detail="", mission_id=None):
    con.execute("INSERT INTO journal(quand, mission_id, action, detail) VALUES (?,?,?,?)",
                (maintenant(), mission_id, action, detail))
