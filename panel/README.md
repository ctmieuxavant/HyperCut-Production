# HyperCut Production — panneau Premiere

Ce panneau est un nouveau plugin, indépendant de l'ancien HyperCut. Il lit les emplacements et les autorisations d'Admin HyperCut, puis utilise l'API Premiere pour ouvrir un projet `.prproj` et parcourir ses chutiers.

## Essai local

1. Démarrer Admin HyperCut sur son port par défaut `8765`, créer/scanner une base, activer un utilisateur et lui attribuer les dossiers nécessaires.
2. Ouvrir un projet de montage dans Premiere Pro 25.6 ou ultérieur. Dans UXP Developer Tool, ajouter le dossier `panel/` comme plugin et le charger dans Premiere.
3. Ouvrir `Fenêtre > Plugins UXP > HyperCut Production`, se connecter, puis cliquer **Définir le projet actif comme destination**.
4. Parcourir une base, ouvrir un projet Premiere source, naviguer dans ses chutiers. Cliquer sur un élément pour le charger dans le moniteur Source ; **Importer** ajoute une séquence et **Ajouter** importe un rush dans le projet de destination.

Le panneau ne copie pas le fichier vidéo sur le disque : `importFiles` crée une référence vers son chemin actuel. Les éléments d'un chutier Premiere ne sont visibles qu'après ouverture du projet source dans Premiere ; le scan Admin indexe uniquement l'arborescence du disque. Le rush doit être situé dans un dossier autorisé pour l'utilisateur. L'import d'une séquence passe par `importSequences` depuis le projet source. Les sous-clips, points d'entrée et sortie, interprétations de métrage, proxys et multicam ne sont pas encore transférés comme éléments de projet : pour un rush, seul le fichier source est importé.

**À valider dans Premiere sur macOS et Windows :** ouverture d'un projet source distinct, import de séquence avec médias liés, réimport du rush et fonctionnement de `fetch` vers `http://127.0.0.1:8765` depuis UXP. Adobe indique des restrictions sur HTTP sous macOS ; si le panneau ne peut pas joindre Admin, le transport local devra être adapté avant de distribuer une extension. Le service Admin et son contrôle d'accès ne remplacent pas les permissions du système de fichiers.

## Diagnostic macOS (Premiere 26, 12 décembre 2026)

Admin répond sur `127.0.0.1:8765`, et le compte activé existe. Dans le panneau, UXP renvoie `Permission denied to the url ... Manifest entry not found` **avant toute vérification du mot de passe**. Essais de déclarations réseau avec `127.0.0.1`, `localhost`, port explicite, sans port et slash final : même résultat. Un serveur HTTPS de test n'a pas supprimé l'erreur de manifeste ; installer une autorité de certificats locale ne résoudrait pas cette erreur. Les changements de manifeste ont été testés avec un déchargement puis rechargement complet du plugin dans UXP Developer Tools.

La connexion UXP ↔ Admin reste bloquée sur ce Mac. Ne pas élargir la permission réseau à tous les domaines ni modifier les protections macOS pour masquer le problème. La suite doit établir un transport local pris en charge par UXP et le tester sans compte réel avant de reprendre l'import Premiere.
