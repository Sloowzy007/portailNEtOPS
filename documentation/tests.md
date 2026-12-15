# Tests

## Stratégie

| Type | Objectif | Exemple |
|---|---|---|
| **Unitaires** | Vérifier une fonction isolée | `check_tcp` sur un port ouvert / fermé |
| **Intégration** | Vérifier que plusieurs parties fonctionnent ensemble (route, base, templates) | création d'un équipement par le formulaire, puis affichage |
| **Qualification** | Vérifier que le produit respecte le cahier des charges | tableau des [critères d'acceptation](cahier-des-charges.md#criteres-dacceptation) |

## Lancer les tests

Depuis la racine du dépôt :

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r backend/requirements-dev.txt
cd backend
python -m pytest -q
```

Avec la couverture de code :

```bash
pip install pytest-cov
python -m pytest --cov=app --cov-report=term
```

## Organisation

| Fichier | Contenu |
|---|---|
| `tests/test_models.py` | contraintes de la base, mots de passe hachés |
| `tests/test_auth.py` | connexion, déconnexion, rôles, redirection sécurisée, journal d'audit |
| `tests/test_checks.py` | contrôles ICMP, DNS, TCP et enregistrement de l'historique |
| `tests/test_devices.py` | CRUD équipements et sites, recherche, filtres, pagination, droits |
| `tests/test_vlans.py` | VLAN, association aux équipements, VLAN d'administration unique |
| `tests/test_dashboard.py` | calcul des indicateurs du tableau de bord |
| `tests/test_alerts.py` | contrôles automatiques, alertes, état par type de contrôle |
| `tests/test_users.py` | gestion des comptes, désactivation, mots de passe |
| `tests/test_audit_page.py` | consultation et filtres du journal d'audit |
| `tests/test_csv.py` | export et import CSV des équipements |
| `tests/test_errors.py` | pages d'erreur, caractères interdits, noms invalides, modification des sites |
| `tests/test_timezone.py` | affichage des heures dans le fuseau configuré |
| `tests/test_front.py` | séparation du HTML, du CSS et du JavaScript |
| `tests/test_robustesse.py` | ordre des résultats, purge de l'historique, fenêtre des alertes, droits administrateur, commande `create-admin` |
| `tests/test_exploitation.py` | refus de la `SECRET_KEY` d'exemple, `/health`, délai du contrôle DNS, requêtes simultanées, image Docker sans pytest et sans `root` |
| `tests/test_demo.py` | commande `demo-data` : base vide seulement, aucun compte créé, équipements conformes aux règles du portail, adresses fictives dans leur VLAN d'administration |

Les tests utilisent une base SQLite en mémoire : ils sont rapides et n'ont pas besoin de PostgreSQL. Les types spécifiques à PostgreSQL (`INET`, `CIDR`, `JSONB`) ont un repli en texte pour SQLite.

## Résultats

Au 15 décembre 2026 : **268 tests automatiques**, tous réussis.

La suite complète a également été exécutée contre un PostgreSQL 16 réel pour vérifier les types et contraintes propres à PostgreSQL.

Ces tests sont lancés à la main : le projet n'a pas encore de pipeline d'intégration continue.

## Tests manuels

Le contrôle ICMP dépend de la commande `ping` du système et d'un réseau réel : il doit être vérifié manuellement dans le conteneur Docker (voir [Installation](installation.md)).
