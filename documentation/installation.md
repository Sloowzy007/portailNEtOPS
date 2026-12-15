# Installation et déploiement

## Prérequis

- Une machine Linux (ou Windows/macOS avec Docker Desktop) avec **Docker** et **Docker Compose**.
- **Git**.
- Les ports **8000** (application) libre.

Vérification :

```bash
docker --version
docker compose version
```

## Installation sur une machine vierge

```bash
git clone https://github.com/Sloowzy007/portailNEtOPS.git
cd portailNEtOPS
cp .env.example .env
```

Éditer `.env` et **remplacer toutes les valeurs `CHANGE_ME`** : mot de passe de la base (aux deux endroits où il apparaît : `POSTGRES_PASSWORD` et `DATABASE_URL`) et `SECRET_KEY`. Pour générer des valeurs aléatoires :

```bash
openssl rand -hex 32
```

Le portail refuse de démarrer si `SECRET_KEY` contient encore `CHANGE_ME` ou fait moins de 32 caractères.

Les heures sont stockées en UTC et affichées dans le fuseau défini par `APP_TIMEZONE` (par défaut `America/Cayenne`, soit UTC-3). `CHECK_INTERVAL_SECONDS` règle l'intervalle des pings automatiques (300 secondes par défaut) et `ALERT_AFTER_FAILURES` le nombre d'échecs consécutifs avant une alerte (2 par défaut). `CHECK_RETENTION_DAYS` fixe la durée de conservation de l'historique des contrôles (90 jours par défaut, `0` pour tout garder) : le dernier résultat de chaque contrôle est toujours conservé. `SESSION_COOKIE_SECURE=1` limite le cookie de session à HTTPS : ne l'activer qu'une fois le portail servi en HTTPS (voir plus bas), sinon la connexion ne fonctionne plus.

Puis :

```bash
docker compose up -d --build
docker compose exec web flask db upgrade
docker compose exec web flask create-admin
```

La commande `flask db upgrade` crée les tables de la base. L'application est disponible sur `http://localhost:8000`. Se connecter avec le compte administrateur créé.

### Données de démonstration (facultatif)

La base démarre vide. Pour découvrir le portail avec des exemples :

```bash
docker compose exec web flask demo-data
```

La commande ajoute 3 sites (Paris, Lyon, Marseille), 3 VLAN par site et 12 équipements, puis lance un premier ping. Elle ne crée aucun compte et refuse une base qui contient déjà des sites, pour ne jamais se mélanger à de vraies données.

- **10 équipements fictifs** : leurs adresses sont dans les plages réservées à la documentation (RFC 5737). Ils apparaissent hors ligne. Le premier ping compte comme leur premier échec : avec les réglages par défaut, leurs alertes s'ouvrent au passage suivant du planificateur (5 minutes au plus).
- **2 équipements qui répondent vraiment** au ping et au contrôle DNS : `localhost` (le serveur du portail) et `one.one.one.one` (1.1.1.1, résolveur DNS public de Cloudflare, si le serveur a accès à Internet).

Pour repartir d'une base vide : `docker compose down -v`, puis reprendre l'installation à `docker compose up -d --build`.

!!! warning "Le fichier .env ne doit jamais être commité"
    Il contient les secrets de l'installation. Il est exclu par `.gitignore`.

## Commandes utiles

| Action | Commande |
|---|---|
| Voir l'état des conteneurs | `docker compose ps` |
| Suivre les logs de l'application | `docker compose logs -f web` |
| Arrêter | `docker compose down` |
| Arrêter **et supprimer la base** | `docker compose down -v` |
| Mettre à jour après un `git pull` | `docker compose up -d --build`, puis `docker compose exec web flask db upgrade` |
| Créer un administrateur | `docker compose exec web flask create-admin` |
| Remplir une base vide avec des exemples | `docker compose exec web flask demo-data` |
| Lancer tout de suite les pings | `docker compose exec web flask run-checks` |
| Purger tout de suite l'ancien historique | `docker compose exec web flask purge-checks` |
| Suivre les contrôles automatiques | `docker compose logs -f scheduler` |
| Sauvegarder la base | `scripts/sauvegarde.sh` |
| Vérifier que le portail et la base répondent | `curl http://localhost:8000/health` |

## Fonctionnement des conteneurs

- **db** : image `postgres:16`, données dans le volume `pgdata`, vérification de santé avant le démarrage de `web`.
- **web** : image construite depuis `backend/Dockerfile` (Python 3.12, gunicorn avec workers à threads). Le paquet `iputils-ping` est installé pour le contrôle ICMP, et la capacité réseau `NET_RAW` est accordée au conteneur pour qu'il puisse lancer un ping. L'application tourne avec un compte sans droits (`netops`), pas en `root`. Docker vérifie toutes les 30 secondes l'adresse `/health`, qui répond 503 si la base est injoignable.
- L'image ne contient que l'application : les tests et pytest en sont exclus (`.dockerignore`, `requirements.txt`).
- Les trois services redémarrent automatiquement après une panne ou un redémarrage de la machine.
- **scheduler** : même image que `web`, lance `flask scheduler` pour pinger tous les équipements à intervalle régulier, ouvrir les alertes et purger l'ancien historique une fois par jour.
- Les migrations ne sont pas appliquées au démarrage : lancer `flask db upgrade` après l'installation et après chaque mise à jour.

## Utilisation pour le développement (sans Docker)

Créer l'environnement virtuel à la racine du dépôt, pour qu'il ne soit pas copié dans l'image Docker construite depuis `backend/` :

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r backend/requirements-dev.txt
cd backend
python -m pytest -q
```

Les tests utilisent une base SQLite en mémoire et n'ont pas besoin de PostgreSQL. `requirements-dev.txt` ajoute pytest aux dépendances de l'application (`requirements.txt`).

## Problèmes fréquents

| Symptôme | Cause probable | Solution |
|---|---|---|
| `externally-managed-environment` au `pip install` | Debian refuse l'installation hors environnement virtuel | Créer et activer un venv (voir ci-dessus) |
| Le ping échoue dans le conteneur | Capacité `NET_RAW` ou commande `ping` absente | Vérifier `cap_add: NET_RAW` dans `docker-compose.yml` et reconstruire l'image |
| `Can't locate revision ...` | Le fichier de migration n'est plus présent alors que la base le connaît | Le dossier `migrations/` doit être versionné dans le dépôt ; recréer la base avec `docker compose down -v` en dev |
| Erreur 500 sur toutes les pages après une mise à jour | Migrations non appliquées | `docker compose exec web flask db upgrade` |
| Le journal de `scheduler` indique que le ping ne fonctionne pas | Commande `ping` ou capacité `NET_RAW` manquante : la passe est annulée et aucun équipement n'est marqué en panne | Vérifier `cap_add: NET_RAW` et reconstruire l'image |
| La première page met longtemps à s'afficher | Anciennes versions : workers gunicorn bloqués par des connexions inactives | Corrigé : workers à threads dans le `Dockerfile` |
| `web` et `scheduler` redémarrent en boucle ; leurs journaux indiquent « SECRET_KEY d'exemple » ou « SECRET_KEY trop courte » | La clé de `.env` n'a pas été changée ou fait moins de 32 caractères | Mettre le résultat de `openssl rand -hex 32` dans `SECRET_KEY`, puis `docker compose up -d` |
| La connexion échoue sans message après l'activation de `SESSION_COOKIE_SECURE` | Le navigateur n'envoie pas le cookie en HTTP | Laisser `SESSION_COOKIE_SECURE=0` tant que le portail n'est pas en HTTPS |
| Les mots de passe `.env` ne correspondent pas | `POSTGRES_PASSWORD` et `DATABASE_URL` différents | Mettre la même valeur aux deux endroits, puis `docker compose down -v` et relancer |

## Sauvegarde et restauration

### Sauvegarder

```bash
scripts/sauvegarde.sh
```

Le script enregistre la base dans `sauvegardes/netops-AAAAMMJJ-HHMMSS.sql`. Commande équivalente, sans le script :

```bash
mkdir -p sauvegardes
docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" --clean --if-exists "$POSTGRES_DB"' > "sauvegardes/netops-$(date +%Y%m%d-%H%M).sql"
```

Le dossier `sauvegardes/` est ignoré par Git. Une sauvegarde contient les données et les hashs des mots de passe : la conserver dans un endroit protégé, si possible hors du serveur.

### Restaurer

La restauration remplace le contenu actuel de la base. Le script demande confirmation, arrête `web` et `scheduler`, restaure, les relance puis met le schéma à jour :

```bash
scripts/restauration.sh sauvegardes/netops-AAAAMMJJ-HHMMSS.sql
```

Commandes équivalentes, sans le script :

```bash
docker compose stop web scheduler
docker compose exec -T db sh -c 'psql -q -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1' < sauvegardes/netops-AAAAMMJJ-HHMM.sql
docker compose start web scheduler
docker compose exec web flask db upgrade
```

La dernière commande met le schéma à jour si la sauvegarde provient d'une version plus ancienne.

## HTTPS

Le schéma du sujet prévoit un accès en HTTPS. L'application écoute en HTTP sur le port 8000 : en exploitation, on la place derrière un reverse proxy (Caddy ou Nginx) qui gère le certificat, puis on met `SESSION_COOKIE_SECURE=1` dans `.env`. Voir [Bilan et perspectives](bilan.md).
