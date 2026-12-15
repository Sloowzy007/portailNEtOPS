# Bilan et perspectives

## Ce qui a été réalisé

- Application web complète : équipements, sites, VLAN, contrôles ICMP/DNS/TCP avec historique, tableau de bord, authentification à deux profils, journal d'audit consultable.
- Contrôles automatiques planifiés, alertes de panne et état par type de contrôle.
- Gestion des comptes par l'administrateur et import/export CSV des équipements.
- Base PostgreSQL avec contraintes d'intégrité et migrations versionnées.
- Déploiement par Docker Compose : application sans droits `root`, vérification de santé, redémarrage automatique.
- Scripts de sauvegarde et de restauration de la base, et données de démonstration pour découvrir le portail.
- Suite de 268 tests automatiques, vérifiée sur SQLite et sur PostgreSQL.
- Documentation technique et guide utilisateur.

## Limites connues

- Pas encore de **pipeline d'intégration continue** : les tests sont lancés à la main.
- Les alertes sont visibles **dans le portail** : aucune notification n'est envoyée par e-mail.
- Seul le **ping** est automatique ; les contrôles DNS et TCP restent lancés depuis la fiche.
- Pas d'**HTTPS** natif (reverse proxy à ajouter, puis `SESSION_COOKIE_SECURE=1`), pas de **limitation des tentatives de connexion**, pas de **CSP**.
- Les contrôles partent du serveur : ils dépendent de ce que ce serveur peut atteindre sur le réseau.

## Perspectives

1. **Intégration continue** : tests, analyse du code et construction de l'image à chaque modification.
2. **Notifications des alertes** par e-mail ou messagerie.
3. **HTTPS** via Caddy ou Nginx, puis activation du cookie de session `Secure` (option déjà prévue).
4. **Limitation des tentatives de connexion**.
5. **Contrôles DNS et TCP planifiés**.
6. **Supervision SNMP** et récupération automatique des informations (modèle, version d'OS).
7. **Sauvegardes automatiques** de la base.
