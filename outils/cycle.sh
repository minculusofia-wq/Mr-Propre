#!/bin/zsh
# Lancé toutes les 10 minutes par launchd. Chaque commande a ses propres garde-fous.
cd "$(dirname "$0")/.." || exit 1
.venv/bin/python rgpd.py tick >/dev/null 2>>data/erreurs.log
# Suivi des réponses : une fois par heure (minutes 0-9).
if [ "$(date +%M)" -lt 10 ] && [ -f suivi/reponses.py ]; then
  .venv/bin/python rgpd.py suivi >/dev/null 2>>data/erreurs.log
fi
