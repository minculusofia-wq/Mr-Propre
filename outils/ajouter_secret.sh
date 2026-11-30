#!/bin/zsh
# Range un secret dans le Trousseau macOS. Le mot de passe est tapé à l'écran sans s'afficher.
# Exemple : outils/ajouter_secret.sh imap:ton.adresse@gmail.com
if [ -z "$1" ]; then
  echo "Usage : outils/ajouter_secret.sh <nom>   (ex. imap:ton.adresse@gmail.com ou anthropic)"
  exit 1
fi
echo "Colle ou tape le secret pour « $1 » puis Entrée (rien ne s'affiche, c'est normal) :"
read -s SECRET
security add-generic-password -U -s rgpd -a "$1" -w "$SECRET" && echo "OK, rangé dans le Trousseau."
unset SECRET
