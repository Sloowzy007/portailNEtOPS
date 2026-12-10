# Sécurité

## Ce qui est en place

| Risque | Mesure | Où |
|---|---|---|
| Vol de mots de passe | Stockage sous forme de **hash** (Werkzeug), jamais en clair ; jamais écrits dans le journal d'audit | `models.py` (`set_password`) |
| Accès non autorisé | Authentification, **deux rôles**, décorateur `@admin_required` sur toutes les routes de modification, erreur 403 pour un simple utilisateur | `auth.py`, `routes/` |
| Requêtes forgées (CSRF) | Jeton CSRF obligatoire sur tous les formulaires (Flask-WTF) | `extensions.py`, templates |
| Injection SQL | Requêtes **paramétrées** via SQLAlchemy (aucun SQL construit à la main) | `routes/`, `stats.py` |
| XSS | **Échappement automatique** de Jinja2 dans les templates | `templates/` |
| Injection de commande | L'adresse passée au ping est **validée** (`ipaddress`) avant tout appel système ; pas de shell | `checks.py` |
| Redirection ouverte | Le paramètre `next` n'accepte que des chemins internes | `auth.py` |
| Énumération de comptes | Message d'erreur **identique** si le compte n'existe pas ou si le mot de passe est faux | `auth.py` |
| Données incohérentes | Contraintes `CHECK`, `UNIQUE`, clés étrangères dans la base | `models.py` |
| Secrets dans Git | Secrets lus dans `.env` (ignoré par Git) ; `.env.example` ne contient que des valeurs fictives | `.gitignore` |
| Traçabilité | **Journal d'audit** des créations, modifications, suppressions et connexions | `audit.py`, table `audit_logs` |
| Vol de cookie | Cookie de session `HttpOnly` et `SameSite=Lax` ; attribut `Secure` avec `SESSION_COOKIE_SECURE=1` une fois en HTTPS | `config.py` |
| Clé secrète devinable | Le portail refuse de démarrer avec la `SECRET_KEY` d'exemple ou une clé de moins de 32 caractères | `config.py`, `__init__.py` |
| Compte compromis | Changer un mot de passe ferme les sessions ouvertes ; un compte désactivé perd l'accès immédiatement ; 12 caractères minimum | `models.py`, `routes/users.py`, `validators.py` |
| Perte du dernier administrateur | Un administrateur ne peut ni se désactiver ni changer son propre rôle ; avant de retirer les droits d'un autre, les comptes administrateurs sont verrouillés et l'auteur est revérifié | `routes/users.py` |
| Premier compte trop faible | `flask create-admin` applique les mêmes règles que la page Utilisateurs (identifiant, e-mail, 12 caractères minimum) | `cli.py` |
| Formules dans un CSV | Les cellules exportées qui commencent par `=`, `+`, `-` ou `@` sont neutralisées pour les tableurs | `csv_devices.py` |
| Caractères interdits | Une requête contenant un caractère NUL est refusée avec une erreur 400 | `errors.py` |
| Fuite d'informations | Les pages d'erreur n'affichent aucun détail technique | `errors.py` |
| Conteneur compromis | L'application tourne avec un compte sans droits (`netops`) ; l'image ne contient ni les tests ni pytest | `Dockerfile`, `.dockerignore` |

<figure markdown>
  ![Stockage sous forme de hash](images/set_password.png){ width="700" }
  <figcaption>Figure 1 : stockage sous forme de hash</figcaption>
</figure>

<figure markdown>
  ![Reserve une route aux administrateurs](images/reserve-admin.png){ width="700" }
  <figcaption>Figure 2 : route réservée aux administrateurs</figcaption>
</figure>



## Limites connues

- **Pas d'HTTPS** dans l'application : à ajouter via un reverse proxy, puis mettre `SESSION_COOKIE_SECURE=1` dans `.env` pour que le cookie de session ait l'attribut `Secure`.
- **Pas de limitation des tentatives de connexion** (protection contre la force brute).
- **Pas d'en-tête Content-Security-Policy**.
- Les contrôles réseau partent **du serveur** : ils ne doivent pas être exposés à des utilisateurs non fiables (ils sont réservés aux administrateurs).

## Bonnes pratiques de l'équipe

- Aucun secret, `.env` ou sauvegarde de base dans Git.
- Les évolutions passent par des branches et des pull requests.
- La relecture par un autre membre et la protection de la branche `main` restent à mettre en place.
- Quand un pipeline sera ajouté, ses variables sensibles devront être stockées dans les paramètres de la plateforme.
