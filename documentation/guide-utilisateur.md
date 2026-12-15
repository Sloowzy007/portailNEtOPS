# Guide utilisateur

## Se connecter

1. Ouvrir l'adresse du portail (par exemple `http://localhost:8000`).
2. Saisir son identifiant et son mot de passe.

<figure markdown>
  ![Page de connexion du portail](images/connexion.png){ width="500" }
  <figcaption>Figure 1 : la page de connexion</figcaption>
</figure>

3. Le **tableau de bord** s'affiche. Pour quitter, cliquer sur **Déconnexion** en haut à droite.

## Lire le tableau de bord

Le tableau de bord montre : le nombre d'équipements, ceux **en ligne**, **hors ligne** ou au **ping non testé**, la **disponibilité** en pourcentage, les **alertes en cours**, la liste **À surveiller** (pings en échec, puis échecs DNS et TCP des dernières 24 heures) un résumé **par contrôle** (ICMP, DNS, TCP), la répartition par type et par site, et les derniers contrôles.

<figure markdown>
  ![Tableau de bord du portail](images/tableau-de-bord.png){ width="700" }
  <figcaption>Figure 2 : le tableau de bord </figcaption>
</figure>

Un équipement est **en ligne** ou **hors ligne** selon son **dernier ping**. Les contrôles DNS et TCP sont affichés séparément : un port fermé ne met pas l'équipement hors ligne. Leurs résultats de plus de 24 heures ne comptent plus dans l'état actuel, mais restent visibles dans l'historique de la fiche. Le résumé **par contrôle** compte des équipements : un équipement est en échec TCP si l'un de ses ports l'est.

Les pings sont lancés automatiquement. Une **alerte** s'ouvre après deux échecs consécutifs et se ferme dès que l'équipement répond de nouveau. Le nombre d'alertes en cours apparaît à côté de **Tableau de bord** dans le menu. Les heures sont affichées à l'heure de la Guyane.

## Rechercher un équipement

1. Menu **Équipements**.
2. Saisir un texte (nom, adresse IP, modèle…) et/ou choisir un type, un site, un constructeur, un VLAN.
3. Cliquer sur **Filtrer** ; **Réinitialiser** efface les critères.

<figure markdown>
  ![Liste des équipements filtrée par site](images/liste-equipements.png){ width="700" }
  <figcaption>Figure 3 : la liste des équipements, filtrée par site</figcaption>
</figure>

## Consulter la fiche d'un équipement

Cliquer sur le nom de l'équipement : informations, VLAN associés, état de chaque contrôle et historique.

<figure markdown>
  ![Fiche d'un équipement](images/fiche-equipement.png){ width="700" }
  <figcaption>Figure 4 : la fiche d'un équipement</figcaption>
</figure>

## Exporter les équipements

Dans **Équipements**, **Exporter en CSV** télécharge la liste affichée, avec les filtres en cours. Le fichier s'ouvre dans Excel.

## Changer son mot de passe

Cliquer sur son identifiant en haut à droite, puis saisir le mot de passe actuel et le nouveau (12 caractères minimum).

## Actions réservées à l'administrateur

| Action | Où |
|---|---|
| Ajouter un équipement | **Équipements > Ajouter un équipement** (un site doit exister) |
| Modifier ou supprimer un équipement | Fiche de l'équipement |
| Lancer un contrôle | Fiche de l'équipement : choisir `icmp`, `dns` ou `tcp` (avec un port), puis **Lancer le contrôle** |
| Importer des équipements | **Équipements > Importer un CSV** : si une ligne est invalide, rien n'est importé |
| Gérer les sites | Menu **Sites** : ajouter, modifier, supprimer |
| Gérer les comptes | Menu **Utilisateurs** : créer, modifier, désactiver, réinitialiser un mot de passe |
| Consulter le journal d'audit | Menu **Journal**, avec filtres par action et par élément |
| Gérer les VLAN | Menu **VLAN**, puis associer un VLAN à un équipement depuis sa fiche |
| Définir le VLAN d'administration | Fiche de l'équipement, bouton **Définir comme administration** |

Un utilisateur simple voit les mêmes pages mais **sans** les boutons de modification, ni les menus **Utilisateurs** et **Journal**.

<figure markdown>
  ![Gestion des comptes](images/utilisateurs.png){ width="700" }
  <figcaption>Figure 5 : la gestion des comptes</figcaption>
</figure>

<figure markdown>
  ![Journal d'audit](images/journal.png){ width="700" }
  <figcaption>Figure 6 : le journal d'audit</figcaption>
</figure>

## Messages d'erreur courants

| Message | Signification |
|---|---|
| « Adresse IP invalide » | Saisir une adresse IPv4 ou IPv6 valide |
| « Nom invalide » | Utiliser des lettres sans accent, des chiffres, des tirets, des tirets bas et des points, par exemple `SW_01` ou `sw-paris-01` |
| « Un équipement avec cette adresse IP existe déjà sur ce site » | Une IP est unique par site |
| « Impossible de supprimer un site qui contient des équipements » | Supprimer ou déplacer d'abord les équipements |
| Erreur 403 | Action réservée à l'administrateur |

Exemple : 

<figure markdown>
  ![Exemple d'adresse IP invalide](images/ip-inv.png){ width="700" }
  <figcaption>Figure 7 : message affiché pour une adresse IP invalide</figcaption>
</figure>
