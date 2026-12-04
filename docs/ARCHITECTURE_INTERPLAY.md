# HyperCut Production — principes tirés d'Interplay

Références : [Avid Interplay Framework User's Guide](https://resources.avid.com/SupportFiles/attach/InterplayFramework_UG.pdf) et [Interplay Engine and Archive Engine Administration Guide v3.0](https://resources.avid.com/SupportFiles/attach/InterplayAdminGuide_V3_0.pdf). Ces documents décrivent une architecture Avid historique ; ce dossier retient les principes utiles pour Premiere et ne copie pas ses formats, services ou interfaces.

## But éditorial

Dans Premiere, le monteur recherche une émission, un tournage, un rush ou une séquence de dérushage depuis le panneau HyperCut Production. Il charge une séquence autorisée dans le Moniteur source, y définit ses points In/Out et monte dans son projet. Admin HyperCut prépare les bases, l'index, les chemins et les droits nécessaires à ce parcours.

## Correspondances

| Principe Interplay | Décision HyperCut | État actuel |
| --- | --- | --- |
| Engine : métadonnées et flux de travail distincts des sources médias | Service HyperCut propriétaire de l'index, des comptes et des opérations ; les rushs et projets restent aux emplacements existants | Prototype local : serveur Python, registre Admin et catalogue SQLite par base |
| Workgroup et Lookup Service : les clients trouvent les services d'une production | Chaque base a un identifiant stable et une adresse de service ; le panneau découvre les bases auxquelles l'utilisateur a droit | Les bases sont déclarées manuellement ; découverte réseau à concevoir |
| Media Indexer : relie identité du média, emplacement et disponibilité | Indexer fichiers et projets avec identifiant stable, chemin logique, emplacements observés, statut en ligne/hors ligne et date du dernier scan | Chemins relatifs, type, taille et date seulement ; pas encore d'identité robuste ni de statut |
| Base de métadonnées séparée des médias | Index distinct des rushs ; aucun déplacement automatique des originaux | Déjà adopté |
| Users, groups et droits au niveau des dossiers, hérités par leurs descendants | Groupes de travail, rôle global et permissions par base/dossier ; règle déterministe de priorité ; refus par défaut | Utilisateurs et droits directs par dossier, sans groupes |
| Health Monitor, journaux et sauvegardes | Vue Santé dans Admin : service, disques, index, projets manquants, scans, erreurs, sauvegardes | Vue initiale : disponibilité des bases et disques, dates et erreurs de scans ; journaux et sauvegardes à créer |

## Autorité des données

1. **Média et projet** : fichiers originaux sur les disques existants. HyperCut ne les modifie pas lors d'un scan.
2. **Catalogue** : métadonnées déduites des fichiers et, plus tard, des API Premiere. Un rescan peut les reconstruire. Les annotations humaines demandent une sauvegarde séparée.
3. **Comptes et droits** : gérés par le service Admin ; le panneau ne décide jamais seul de l'accès.
4. **Chemin physique** : résolu par poste à partir d'une identité de volume et d'un chemin relatif. Les chemins `/Volumes/...` et lettres Windows ne sont pas des identifiants pérennes.

## Emplacement `HyperCut/`

La v0.2 crée `HyperCut/catalogue.sqlite3` dans chaque racine choisie, conformément au parcours de création demandé. Cela convient à un essai sur un seul poste avec un seul service qui ouvre le fichier. **Ne pas faire ouvrir le même SQLite directement par plusieurs postes sur un partage SMB/NFS.** Pour le déploiement en équipe, un seul service hébergé près du stockage sera propriétaire de la base vivante et répondra aux clients par API. Le dossier `HyperCut/` pourra contenir un manifeste de découverte (identifiant, version de schéma, adresse du service) et une exportation ou sauvegarde ; la base active devra être déplacée vers le stockage local du service ou vers un moteur client-serveur selon la charge. L'import actuel du catalogue sur un autre poste ne transfère pas les comptes et droits du registre Admin : ce n'est pas encore une synchronisation multiutilisateur.

## Règles à préciser avant le panneau Premiere

- **Scan** : initial, incrémental, puis rescan complet sur demande ; publier une nouvelle génération d'index seulement après réussite et afficher les erreurs et emplacements indisponibles.
- **Identité** : ne pas confondre nom de fichier, chemin et actif. Détecter déplacement, doublon, nouveau montage du même volume et projet modifié. Conserver un lien explicite entre fichier `.prproj`, séquence et médias utilisés.
- **Permissions** : refus par défaut ; accès en lecture aux projets sources ; écriture contrôlée pour les projets de montage ; droits hérités d'un dossier parent avec exceptions explicites. Les droits HyperCut doivent rester compatibles avec ceux du serveur de fichiers.
- **Versions et verrouillage** : s'appuyer sur le verrouillage de Productions quand il existe ; afficher qui travaille sur quel projet, sa version observée et les changements depuis le dernier chargement. Ne pas inventer un second verrou concurrent à celui de Premiere sans preuve de compatibilité.
- **Autosaves** : indexer les sauvegardes automatiques pour la récupération, mais les exclure de la liste des projets de travail et des résultats de montage par défaut. Le dossier `Auto-Save` ou `Recovery Projects` fait foi : une sauvegarde d'urgence peut porter exactement le même nom que le projet principal.
- **Sauvegarde** : sauvegarder la configuration et les annotations indépendamment des rushs. Une copie brute d'un SQLite ouvert n'est pas une procédure de sauvegarde ; utiliser une sauvegarde cohérente du moteur et tester une restauration.
- **Santé** : état de connexion du service, disponibilité de chaque disque, date et résultat du dernier scan, nombre de projets et médias hors ligne, erreurs d'accès.

## Ordre de réalisation

1. Consolider le prototype sur une émission réelle : chemins, scan, bases et vue Santé minimale.
2. Faire du service l'unique propriétaire de l'index ; ajouter identifiants de bases et volumes, disponibilité et journal des scans.
3. Définir groupes, héritage et résolution des droits ; protéger Admin avant accès réseau.
4. Lire les projets et séquences via une intégration Premiere vérifiée ; construire le panneau UXP avec connexion et chargement en Moniteur source.
5. Ajouter synchronisation incrémentale, versions, sauvegarde/restauration et installation Mac/Windows ; éprouver sur deux postes avant proposition à une rédaction.
