# Portail NetOps

Portail web de gestion et de supervision d'une infrastructure réseau multi-sites, réalisé dans le cadre du module R504 (Cycle de vie d'un projet informatique), IUT de Kourou.

## Fonctionnalités

- **Inventaire** des switches, routeurs, firewalls et serveurs, avec recherche et filtres.
- **Sites et VLAN**, avec association des VLAN aux équipements et VLAN d'administration.
- **Contrôles** ping, DNS et port TCP, avec historique et état par type de contrôle.
- **Supervision automatique** : ping régulier de tous les équipements et alertes de panne.
- **Tableau de bord** : disponibilité, alertes en cours et contrôles à surveiller.
- **Import et export CSV** des équipements.
- **Comptes** administrateur et utilisateur, gérés depuis le portail.
- **Journal d'audit** consultable par les administrateurs.

## Technologies

Python 3.12, Flask, SQLAlchemy, Alembic, PostgreSQL 16, gunicorn, Docker Compose, pytest et MkDocs.

## Installation

Prérequis : Git, Docker et Docker Compose.

```bash
git clone https://github.com/Sloowzy007/portailNEtOPS.git
cd portailNEtOPS
cp .env.example .env
```

Dans `.env`, remplacer toutes les valeurs `CHANGE_ME`. Le mot de passe de la base apparaît dans `POSTGRES_PASSWORD` et dans `DATABASE_URL`. Pour générer une valeur aléatoire : `openssl rand -hex 32`. Le portail refuse de démarrer avec la `SECRET_KEY` d'exemple ou une clé de moins de 32 caractères.

```bash
docker compose up -d --build
docker compose exec web flask db upgrade
docker compose exec web flask create-admin
```

Le portail est ensuite disponible sur <http://localhost:8000>.

La base démarre vide. Pour découvrir le portail avec des exemples (3 sites, 9 VLAN, 12 équipements) :

```bash
docker compose exec web flask demo-data
```

La commande ne crée aucun compte et refuse une base qui contient déjà des sites. Les équipements d'exemple ont des adresses fictives et apparaissent hors ligne, sauf deux qui répondent vraiment : le serveur lui-même (`localhost`) et le résolveur DNS public `one.one.one.one` (1.1.1.1).

## Mise à jour

```bash
git pull
docker compose up -d --build
docker compose exec web flask db upgrade
```

## Configuration

| Variable | Rôle | Valeur par défaut |
|---|---|---|
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` | Compte et base PostgreSQL | à définir |
| `DATABASE_URL` | Connexion de l'application à la base | à définir |
| `SECRET_KEY` | Clé de signature des sessions (32 caractères minimum) | à définir |
| `APP_TIMEZONE` | Fuseau d'affichage des heures | `America/Cayenne` |
| `CHECK_INTERVAL_SECONDS` | Secondes entre deux passes de ping | `300` |
| `ALERT_AFTER_FAILURES` | Échecs consécutifs avant une alerte | `2` |
| `CHECK_RETENTION_DAYS` | Jours de conservation de l'historique des contrôles (`0` : illimitée) | `90` |
| `SESSION_COOKIE_SECURE` | `1` : cookie de session envoyé seulement en HTTPS (à activer derrière un reverse proxy HTTPS) | `0` |

## Développement

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r backend/requirements-dev.txt
cd backend
python -m pytest -q
```

Les tests utilisent une base SQLite en mémoire et n'ont pas besoin de Docker. `requirements-dev.txt` ajoute pytest aux dépendances de l'application ; l'image Docker n'installe que `requirements.txt`.

## Documentation

La documentation complète se trouve dans [`documentation/`](documentation/). Pour la consulter dans le navigateur :

```bash
pip install -r requirements-docs.txt
mkdocs serve
```

## Organisation du dépôt

| Dossier | Contenu |
|---|---|
| `backend/app/` | Application Flask : routes, modèles, contrôles, pages et styles |
| `backend/migrations/` | Migrations de la base de données |
| `backend/tests/` | Tests automatiques |
| `documentation/` | Documentation technique et guide utilisateur |
| `scripts/` | Sauvegarde et restauration de la base |
| `docker-compose.yml` | Services `web`, `scheduler` et `db` |
