#!/bin/sh
# Sauvegarde la base PostgreSQL du portail dans sauvegardes/netops-AAAAMMJJ-HHMMSS.sql
# Usage (depuis n'importe quel dossier) : scripts/sauvegarde.sh
set -eu

cd "$(dirname "$0")/.."
umask 077   # la sauvegarde contient les hashs des mots de passe : lisible par son proprietaire seulement
mkdir -p sauvegardes

fichier="sauvegardes/netops-$(date +%Y%m%d-%H%M%S).sql"
trap 'rm -f "$fichier.tmp"' EXIT   # pas de fichier incomplet si la sauvegarde echoue

docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" --clean --if-exists "$POSTGRES_DB"' > "$fichier.tmp"
mv "$fichier.tmp" "$fichier"
echo "Sauvegarde créée : $fichier"
