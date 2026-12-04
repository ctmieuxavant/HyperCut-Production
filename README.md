# HyperCut Production

Voir aussi [l'architecture inspirée d'Interplay](docs/ARCHITECTURE_INTERPLAY.md) pour les choix de synchronisation, de droits et de déploiement multiutilisateur.

Projet distinct du plugin **HyperCut Suite** existant. Deux composants sont prévus :

- **Admin HyperCut** : application locale de gestion des catalogues, disques, index et utilisateurs. Le prototype web est dans `admin/`.
- **HyperCut Production** : futur panneau Premiere de recherche et de montage. Une page web de prévisualisation de la connexion et des accès est disponible à `/production`. Le panneau UXP Premiere reste à construire dans `panel/`.

## Lancer Admin HyperCut sur macOS

Python 3.10+ est requis. Dans Terminal :

```sh
cd /chemin/vers/hypercut-production
python3 admin/server.py
```

Admin s'ouvre dans le navigateur à `http://127.0.0.1:8765`. L'aperçu du panneau est à `http://127.0.0.1:8765/production`. Le serveur n'écoute que sur cet ordinateur. Arrêt avec `Ctrl+C` dans Terminal. Aucune dépendance Python externe.

La base SQLite est créée dans `~/Library/Application Support/HyperCut Production/admin.sqlite3`. Pour déplacer la base ou exécuter des essais :

```sh
HYPERCUT_DATA_DIR=/chemin/vers/donnees python3 admin/server.py
```

## Premier parcours

1. Cliquer sur **Créer une base de données**, donner un nom et choisir un dossier déjà existant, par exemple `/Volumes/POSTVIDEO2/Emission`. Le bouton **Choisir un dossier…** utilise la fenêtre de sélection du poste qui exécute Admin.
2. Admin crée `<dossier choisi>/HyperCut/catalogue.sqlite3`, enregistre ce dossier comme premier emplacement et lance le scan. Le fichier SQLite contient le catalogue et l'index ; le dossier `HyperCut` est exclu du scan pour éviter d'indexer la base elle-même. La base globale d'Admin conserve la liste des catalogues, comptes et droits.
3. Le menu latéral permet d'ouvrir une base directement, de créer ou gérer les bases, et de voir **Santé des bases**. Cette vue indique quels dossiers et fichiers de catalogue sont accessibles, la date du dernier scan et les erreurs. Les liens restent navigables avec Précédent/Suivant du navigateur.
4. Dans **Gérer les bases de données**, parcourir l'arborescence et les projets `.prproj`, ajouter d'autres dossiers, et utiliser **Rescanner** après des changements. Les `.prproj` placés dans les dossiers `Auto-Save` ou `Recovery Projects` sont rangés à part dans « Sauvegardes automatiques », même si leur nom est identique à celui du projet principal. Un scan ne modifie pas les médias et conserve l'index précédent s'il échoue.
5. Sur un autre poste, utiliser **Ouvrir une base déjà créée** en choisissant le dossier qui contient `HyperCut/catalogue.sqlite3`.
6. Dans **Utilisateurs**, créer un compte avec mot de passe de 10 caractères minimum, choisir son rôle et lui attribuer un dossier. Un chemin vide représente la racine de l'emplacement. Les comptes créés par l'écran d'inscription du panneau restent désactivés jusqu'à leur activation dans Admin.
7. Dans l'aperçu **HyperCut Production**, se connecter et vérifier que seuls les dossiers attribués apparaissent.

**État des droits :** l'aperçu du panneau requiert un compte et un mot de passe (haché dans la base globale) et filtre les dossiers selon les accès déclarés. Admin lui-même n'a pas encore d'authentification ; cette application locale ne modifie pas les permissions du système de fichiers et ne doit pas être exposée sur le réseau. Avant un déploiement partagé, il faudra sécuriser Admin et aligner ces droits sur les permissions du serveur.

**État de l'index :** les séquences internes des `.prproj` ne sont pas encore analysées ; la liste « Emplacements des projets » repère les fichiers projet. Le parcours « rechercher une séquence → Moniteur source » est l'étape suivante et doit être validé dans Premiere sur des projets réels.

## Vérification

```sh
python3 -m unittest discover -s admin -p 'test_*.py' -v
```
