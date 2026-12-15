#!/bin/sh
# Restaure une sauvegarde faite par scripts/sauvegarde.sh.
# ATTENTION : remplace tout le contenu actuel de la base.
# Usage : scripts/restauration.sh sauvegardes/netops-AAAAMMJJ-HHMMSS.sql
set -eu

if [ "$#" -ne 1 ] || [ ! -f "$1" ]; then
    echo "Usage : scripts/restauration.sh sauvegardes/netops-AAAAMMJJ-HHMMSS.sql" >&2
    exit 1
fi
fichier="$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"
cd "$(dirname "$0")/.."

printf 'La base actuelle va être remplacée par %s.\nTapez oui pour continuer : ' "$fichier"
read -r reponse
if [ "$reponse" != "oui" ]; then
    echo "Restauration annulée."
    exit 1
fi

docker compose stop web scheduler
if ! docker compose exec -T db sh -c 'psql -q -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1' < "$fichier"; then
    echo "Échec de la restauration : web et scheduler restent arrêtés. Corrigez puis relancez." >&2
    exit 1
fi
docker compose start web scheduler
docker compose exec web flask db upgrade   # met le schema a jour si la sauvegarde est plus ancienne
echo "Restauration terminée."
