# Scripts

Scripts d'exploitation, à lancer sur la machine qui fait tourner Docker Compose (depuis n'importe quel dossier).

| Script | Rôle |
|---|---|
| `sauvegarde.sh` | Enregistre la base dans `sauvegardes/netops-AAAAMMJJ-HHMMSS.sql`, lisible par son propriétaire seulement |
| `restauration.sh <fichier>` | Remplace la base par une sauvegarde, après confirmation, puis met le schéma à jour |

```bash
scripts/sauvegarde.sh
scripts/restauration.sh sauvegardes/netops-20261210-143000.sql
```

Le dossier `sauvegardes/` est ignoré par Git. Les autres commandes d'administration sont fournies par Flask (`create-admin`, `demo-data`, `run-checks`, `purge-checks`, `scheduler`, `db upgrade`) et décrites dans [`documentation/installation.md`](../documentation/installation.md).
