# Architecture

## Vue d'ensemble

<figure markdown>
  ![Architecture du Portail NetOps](images/architecture.png){ width="900" }
  <figcaption>Figure 1 : architecture du portail</figcaption>
</figure>

L'application tourne dans trois conteneurs Docker (`web`, `scheduler` et `db`) décrits dans `docker-compose.yml`. Les données de la base sont conservées dans un volume Docker.

## Trajet d'une requête

Exemple : un administrateur clique sur « Lancer le contrôle » sur la fiche d'un équipement.

1. Le **navigateur** envoie un formulaire (`POST /devices/<id>/check`) avec un jeton CSRF.
2. **Flask** vérifie le jeton, identifie l'utilisateur (Flask-Login) et son rôle (`@admin_required`).
3. La **route** (`routes/devices.py`, fonction `check`) valide les champs puis appelle `run_check`.
4. `checks.py` exécute le **ping, la résolution DNS ou la connexion TCP**.
5. Le résultat est enregistré dans la table `checks` (**modèle** `Check`, **base** PostgreSQL).
6. La route redirige vers la fiche ; le **template** `devices/detail.html` affiche l'historique.

## Organisation du code

```text
backend/
├── app/
│   ├── __init__.py        create_app() : crée l'application et branche les composants
│   ├── config.py          lecture des variables d'environnement
│   ├── extensions.py      base de données, migrations, login, CSRF
│   ├── models.py          les tables (SQLAlchemy)
│   ├── auth.py            connexion, déconnexion, décorateur @admin_required
│   ├── checks.py          contrôles ICMP, DNS, TCP et enregistrement du résultat
│   ├── alerts.py          ouverture et fermeture des alertes
│   ├── stats.py           chiffres du tableau de bord
│   ├── audit.py           écriture dans le journal d'audit et calcul des changements avant / après
│   ├── cli.py             commandes create-admin, demo-data, run-checks, purge-checks et scheduler
│   ├── demo.py            données de démonstration pour une base vide
│   ├── csv_devices.py     format CSV des équipements
│   ├── validators.py      règles de format (nom, identifiant, e-mail, mot de passe)
│   ├── filters.py         affichage des dates dans le fuseau configuré
│   ├── errors.py          pages d'erreur et rejet des caractères interdits
│   ├── routes/            une route (page) par fonctionnalité : devices, sites, vlans, users, audit_log, main (avec /health)
│   ├── templates/         pages HTML (Jinja2)
│   └── static/            css/style.css, js/app.js
├── tests/                 tests automatiques (pytest)
├── migrations/            évolutions du schéma (Alembic)
├── Dockerfile             image de production, lancée avec un compte sans droits
├── .dockerignore          exclut les tests et les fichiers locaux de l'image
├── requirements.txt       dépendances de l'application
└── requirements-dev.txt   dépendances de développement (pytest)
```

À la racine du dépôt, `scripts/` contient la sauvegarde et la restauration de la base.

Principe : le **HTML**, le **CSS** et le **JavaScript** sont dans des fichiers séparés. Les pages ne contiennent ni style ni script en ligne.

## Choix de conception

- **État d'un équipement** : en ligne ou hors ligne selon son dernier ping. Sans ping, l'état est « inconnu ». Les contrôles DNS et TCP sont suivis séparément, par type et par port ; leurs résultats de plus de 24 heures ne comptent plus dans l'état actuel mais restent dans l'historique.
- **Contrôles** : un administrateur peut les lancer depuis la fiche ; le conteneur `scheduler` ping tous les équipements à intervalle régulier (5 minutes par défaut). Chaque contrôle a un délai maximum (3 secondes pour DNS et TCP, 5 pour le ping) : la page de l'administrateur n'attend jamais plus longtemps.
- **Alertes** : une alerte s'ouvre après deux pings en échec consécutifs, pour éviter les fausses alertes, et se ferme au premier ping réussi. Seuls les échecs rapprochés comptent (environ trois intervalles de contrôle). Sa date de début est celle du premier de ces échecs. Avant chaque passe, le serveur se ping lui-même : si cela échoue, rien n'est enregistré.
- **À surveiller** : les pings en échec passent en premier, suivis des échecs DNS et TCP de moins de 24 heures, avec une ligne par équipement et par catégorie.
- **Dates** : stockées en UTC et affichées dans le fuseau `APP_TIMEZONE`.
- **Doublons** : un nom ou une adresse IP est unique *par site* (deux sites peuvent réutiliser la même adresse privée).
- **Ordre des résultats** : un ping automatique est enregistré à l'heure où il a été lancé. S'il est devenu obsolète pendant la passe (ping plus récent ou adresse IP modifiée), il est ignoré.
- **Historique** : conservé 90 jours par défaut, sauf le dernier résultat de chaque contrôle, toujours gardé ; la purge est lancée une fois par jour par `scheduler`.
- **Administrateurs** : avant de retirer les droits d'un administrateur, les comptes administrateurs sont verrouillés et l'auteur est revérifié, pour qu'il en reste toujours un.
- **Suppressions** : supprimer un équipement supprime son historique ; un site qui contient des équipements ne peut pas être supprimé.
- **Requêtes simultanées** : si deux actions font le même changement en même temps (même site créé deux fois, deux VLAN d'administration choisis ensemble), la base refuse le second et l'utilisateur voit un message, pas une erreur 500.
