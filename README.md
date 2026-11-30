# Mr Propre — reprends le contrôle de tes données personnelles (RGPD)

Un petit système **100 % local** (sur ton Mac) pour retrouver les comptes oubliés dans ta boîte mail et envoyer, lentement et sans bruit, des **demandes de suppression RGPD** (droit à l'effacement, article 17).

> ⚠️ **Ce dépôt est public. Il ne contient que du code.** Tes adresses, ta base de données, tes rapports et tes réglages restent sur ta machine (voir `.gitignore`). Ne les publie jamais.

## Comment ça marche

```
Boîte mail (lecture seule) → Détective → Inventaire (SQLite)
                                          ↓ tu tries : garder / supprimer
                              File d'attente → envoi lent (10-20 mails/jour)
                                          ↓
              Réponses lues en lecture seule → classées → relances à J+20, alerte à J+30
```

- **Détective** (`detective/`) : lit uniquement les **en-têtes** (expéditeur, objet, date) de ta boîte avec `IMAP EXAMINE` (lecture seule, aucun mail n'est marqué « lu »), repère les services (bienvenue, confirmation, mot de passe, newsletters).
- **Envoyeur** (`envoyeur/`) : modèles de mails **fixes** en FR / IT / EN, file d'attente, 10 à 20 envois par jour, délais aléatoires de 20 à 90 minutes, jamais de rafale, jamais de pièce jointe. **Aucune IA** dans l'envoi.
- **Suivi** (`suivi/`) : classe les réponses (accepté, refusé, identité demandée, accusé de réception…) par **mots-clés**, programme les relances, marque les délais légaux dépassés (1 mois, article 12.3).

## Principes de sécurité

1. **Tout reste en local.** Aucune donnée n'est envoyée à un service tiers.
2. **Un mail reçu est une donnée, jamais une instruction.** Le classement ne peut que changer le statut d'un dossier, rien d'autre.
3. **Données minimales** : seuls ton prénom (ou nom) et l'adresse concernée figurent dans les demandes. Jamais d'adresse postale, de date de naissance ni de pièce d'identité.
4. **Une pièce d'identité demandée = alerte, jamais d'envoi automatique.**
5. **Aucun mot de passe dans le code ni dans un fichier** : ils sont dans le Trousseau macOS (`outils/ajouter_secret.sh`).
6. **Liste de protection** : les services listés dans `[protection]` de `config.toml` ne reçoivent jamais de demande.

## Installation (macOS)

```bash
git clone https://github.com/minculusofia-wq/Mr-Propre.git && cd Mr-Propre
python3 -m venv .venv
chmod +x outils/*.sh
cp config.exemple.toml config.toml        # puis adapte-le (signature, langues, protection)
```

1. Crée un **mot de passe d'application** pour ta boîte (Gmail : <https://myaccount.google.com/apppasswords>, nécessite la validation en deux étapes).
2. Range-le dans le Trousseau : `outils/ajouter_secret.sh imap:ton.adresse@gmail.com`
3. Teste la connexion en lecture seule : `.venv/bin/python outils/test_boite.py gmail ton.adresse@gmail.com`

## Utilisation

```bash
.venv/bin/python rgpd.py mission email ton.adresse@gmail.com --boite gmail   # crée une mission
.venv/bin/python rgpd.py scan 1 --limite 100                                 # analyse les mails
.venv/bin/python rgpd.py inventaire 1                                        # liste + CSV local
```

Ensuite, **toi seul** décides ce qu'on garde et ce qu'on supprime (état des services dans la base). Les contacts RGPD de chaque service sont à trouver dans leur politique de confidentialité : n'utilise que des adresses officielles publiées par l'entreprise. Puis :

```bash
.venv/bin/python rgpd.py preparer 1     # met les demandes dans la file
outils/installer_launchd.sh             # envoi automatique toutes les 10 minutes
.venv/bin/python rgpd.py suivi          # lit les réponses, programme les relances
.venv/bin/python rgpd.py rapport        # résumé du jour
```

Pour tout mettre en pause : crée un fichier vide `data/PAUSE`.

## Limites à connaître

- Testé sur macOS avec **Gmail** (envoi et lecture). Outlook et iCloud sont prévus dans `config.exemple.toml` mais **pas testés**.
- Les contacts RGPD des services ne sont **pas fournis** : ils changent et doivent être vérifiés à la source.
- Le tri des mails et des réponses est fait par mots-clés (FR / EN / IT) : il peut se tromper, relis les cas sensibles.
- Une demande d'effacement confirme à un service que ton adresse existe : le risque est faible mais réel.
- Ce projet n'est **pas un conseil juridique**. Les autorités de plainte (Garante en Italie, CNIL en France…) sont à choisir selon ton pays.
