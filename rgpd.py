"""Point d'entrée du projet RGPD.

  .venv/bin/python rgpd.py mission email adresse@gmail.com --boite gmail
  .venv/bin/python rgpd.py scan 1 --limite 100
  .venv/bin/python rgpd.py inventaire 1
  .venv/bin/python rgpd.py decouvertes
"""
import argparse
import csv
import os

from db import RACINE, connexion, journaliser, maintenant

TYPES = ("email", "pseudo", "telephone", "adresse")
BOITES = ("gmail", "outlook", "icloud", "proton_export")


def cmd_mission(con, a):
    valeur = a.valeur.strip().lower() if a.type == "email" else a.valeur.strip()
    con.execute("INSERT OR IGNORE INTO identites(type, valeur, cree_le) VALUES (?,?,?)",
                (a.type, valeur, maintenant()))
    ident = con.execute("SELECT id FROM identites WHERE type=? AND valeur=?", (a.type, valeur)).fetchone()["id"]
    existante = con.execute("SELECT id FROM missions WHERE identite_id=? AND statut='en cours'", (ident,)).fetchone()
    if existante:
        print(f"Mission déjà en cours pour cette identité : n°{existante['id']}")
        return
    cur = con.execute("INSERT INTO missions(identite_id, boite, cree_le) VALUES (?,?,?)",
                      (ident, a.boite, maintenant()))
    journaliser(con, "mission créée", f"{a.type}", cur.lastrowid)
    con.commit()
    print(f"Mission n°{cur.lastrowid} créée ({a.type}).")


def cmd_scan(con, a):
    from detective.scan_mail import scanner
    s = scanner(con, a.mission, a.limite)
    print(f"Dossier lu : {s['dossier']} ({s['total_boite']} mails au total)")
    print(f"Mails analysés cette fois : {s['lus']}  (déjà vus avant : {s['deja_vus']})")
    print(f"  - envoyés par toi : {s['envoyes_par_moi']}")
    print(f"  - de personnes (messageries perso) : {s['personnels']}")
    print(f"Services repérés : {s['services']}   Nouvelles identités découvertes : {s['decouvertes']}")


def cmd_inventaire(con, a):
    lignes = con.execute(
        "SELECT domaine, signaux, nb_mails, premier_vu, dernier_vu, risque, etat, source FROM services "
        "WHERE mission_id=? ORDER BY CASE risque WHEN 'élevé' THEN 0 WHEN 'moyen' THEN 1 ELSE 2 END, nb_mails DESC",
        (a.mission,)).fetchall()
    dossier = RACINE / "rapports"
    dossier.mkdir(exist_ok=True)
    chemin = dossier / f"mission_{a.mission}_inventaire.csv"
    with open(chemin, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["service", "signaux", "nb_mails", "premier_vu", "dernier_vu", "risque", "état", "source"])
        for l in lignes:
            w.writerow(list(l))
    os.chmod(chemin, 0o600)
    for l in lignes:
        print(f"{l['risque']:6} | {l['domaine']:32} | {l['signaux']:40} | {l['nb_mails']:3} mails | {l['premier_vu']} → {l['dernier_vu']}")
    print(f"\n{len(lignes)} services. Fichier : {chemin}")


def cmd_decouvertes(con, a):
    for l in con.execute("SELECT id, type, valeur, contexte, statut FROM decouvertes ORDER BY id"):
        print(f"n°{l['id']} [{l['statut']}] {l['type']} : {l['valeur']}  ({l['contexte']})")


def cmd_preparer(con, a):
    from envoyeur.file import preparer
    print(f"{preparer(con, a.mission)} demandes ajoutées à la file.")


def cmd_test_envoi(con, a):
    from envoyeur.file import SCHEMA, envoyer_un
    con.executescript(SCHEMA)
    d = con.execute("SELECT * FROM demandes WHERE id=?", (a.demande,)).fetchone()
    mid = envoyer_un(con, d, destinataire_force=d["expediteur"])
    print(f"Test envoyé à {d['expediteur']} (Message-ID {mid})")


def cmd_tick(con, a):
    from envoyeur.file import tick
    from datetime import datetime
    r = tick(con, force_fenetre=a.forcer)
    with open(RACINE / "data" / "tick.log", "a") as f:
        f.write(f"{datetime.now().isoformat(timespec='seconds')} {r}\n")
    print(r)


def cmd_file(con, a):
    from envoyeur.file import SCHEMA
    con.executescript(SCHEMA)
    for l in con.execute("SELECT statut, type, COUNT(*) n FROM demandes GROUP BY 1,2"):
        print(f"{l['statut']:10} {l['type']:8} {l['n']}")


def cmd_suivi(con, a):
    from suivi.reponses import echeances, relever
    s = relever(con)
    e = echeances(con)
    print(f"Nouvelles réponses : {s['nouvelles']} {s['par_categorie']} | relances programmées : {e['relances']} "
          f"| délais dépassés : {e['delais_depasses']}")


def cmd_rapport(con, a):
    """Résumé du jour : fichier détaillé + texte court (imprimé) pour le chat."""
    from datetime import datetime
    from envoyeur.file import SCHEMA
    from suivi.reponses import SCHEMA as SCHEMA_REP, SENSIBLES
    con.executescript(SCHEMA); con.executescript(SCHEMA_REP)
    jour = datetime.now().date().isoformat()
    envois = con.execute("SELECT ref, type, destinataire, domaines FROM demandes WHERE statut='envoyé' "
                         "AND substr(envoye_le,1,10)=?", (jour,)).fetchall()
    file_ = con.execute("SELECT COUNT(*) FROM demandes WHERE statut='en file'").fetchone()[0]
    total = con.execute("SELECT COUNT(*) FROM demandes WHERE statut='envoyé' AND type='demande'").fetchone()[0]
    erreurs = con.execute("SELECT ref, destinataire, erreur FROM demandes WHERE statut='erreur'").fetchall()
    suivi = con.execute("SELECT suivi, COUNT(*) n FROM demandes WHERE type='demande' AND statut='envoyé' "
                        "GROUP BY 1").fetchall()
    alertes = con.execute(
        "SELECT r.rowid, d.ref, d.domaines, r.categorie, r.expediteur, r.sujet, r.extrait FROM reponses r "
        "JOIN demandes d ON d.id=r.demande_id WHERE r.alerte_envoyee=0 AND r.categorie IN (%s)"
        % ",".join("?" * len(SENSIBLES)), tuple(SENSIBLES)).fetchall()
    delais = con.execute("SELECT ref, domaines, destinataire, envoye_le FROM demandes WHERE suivi='délai dépassé'").fetchall()

    l = [f"# Résumé RGPD du {jour}", "",
         f"- Envoyés aujourd'hui : {len(envois)}", f"- Demandes envoyées au total : {total}",
         f"- Encore en file : {file_}", "", "## État des dossiers"]
    l += [f"- {s['suivi']} : {s['n']}" for s in suivi]
    if envois:
        l += ["", "## Envois du jour"] + [f"- {e['ref']} ({e['type']}) → {e['destinataire']} [{e['domaines']}]" for e in envois]
    if alertes:
        l += ["", "## ⚠️ À traiter"]
        for x in alertes:
            l += [f"- **{x['categorie']}** — {x['ref']} [{x['domaines']}] de {x['expediteur']} : « {x['sujet']} »",
                  f"  > {(x['extrait'] or '')[:600]}"]
    if delais:
        l += ["", "## ⏰ Délai d'un mois dépassé (plainte possible : Garante / CNIL)"]
        l += [f"- {d['ref']} [{d['domaines']}] → {d['destinataire']}, envoyé le {d['envoye_le'][:10]}" for d in delais]
    if erreurs:
        l += ["", "## Erreurs d'envoi"] + [f"- {e['ref']} → {e['destinataire']} : {e['erreur']}" for e in erreurs]
    chemin = RACINE / "rapports" / f"resume_{jour}.md"
    chemin.write_text("\n".join(l) + "\n", encoding="utf-8")
    os.chmod(chemin, 0o600)
    for x in alertes:
        con.execute("UPDATE reponses SET alerte_envoyee=1 WHERE rowid=?", (x["rowid"],))
    con.commit()
    print("\n".join(l))
    print(f"\nFICHIER: {chemin}")


def main():
    p = argparse.ArgumentParser(description="Projet RGPD")
    sp = p.add_subparsers(dest="cmd", required=True)
    m = sp.add_parser("mission"); m.add_argument("type", choices=TYPES); m.add_argument("valeur")
    m.add_argument("--boite", choices=BOITES)
    s = sp.add_parser("scan"); s.add_argument("mission", type=int); s.add_argument("--limite", type=int, default=100)
    i = sp.add_parser("inventaire"); i.add_argument("mission", type=int)
    sp.add_parser("decouvertes")
    pr = sp.add_parser("preparer"); pr.add_argument("mission", type=int)
    te = sp.add_parser("test-envoi"); te.add_argument("demande", type=int)
    tk = sp.add_parser("tick"); tk.add_argument("--forcer", action="store_true")
    sp.add_parser("file")
    sp.add_parser("suivi")
    sp.add_parser("rapport")
    a = p.parse_args()
    con = connexion()
    {"mission": cmd_mission, "scan": cmd_scan, "inventaire": cmd_inventaire, "decouvertes": cmd_decouvertes,
     "preparer": cmd_preparer, "test-envoi": cmd_test_envoi, "tick": cmd_tick, "file": cmd_file, "suivi": cmd_suivi, "rapport": cmd_rapport}[a.cmd](con, a)


if __name__ == "__main__":
    main()
