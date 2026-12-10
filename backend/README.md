# Backend

Application Flask du portail : routes, modèles, contrôles réseau, pages HTML, styles, migrations et tests.

Depuis la racine du dépôt, avec l'environnement virtuel activé :

```bash
pip install -r backend/requirements-dev.txt
cd backend
python -m pytest -q
```

`requirements.txt` liste les dépendances de l'application, seules installées dans l'image Docker ; `requirements-dev.txt` y ajoute pytest pour les tests.

L'organisation du code est décrite dans [`documentation/architecture.md`](../documentation/architecture.md).
