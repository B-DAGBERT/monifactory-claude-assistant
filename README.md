# Assistant Monifactory — Claude et Codex

> [!IMPORTANT]
> **Serveur dédié Nitroserv · réponse de l’administrateur à Damien (20 décembre 2026)**
>
> C’est accordé. Benjamin t’envoie en privé un lien d’invitation de sous-admin Nitroserv, valable 24 h. Il te faut un compte sur nitroserv.com. Le panneau te donne la console et le redémarrage. Il donne aussi accès à tout le reste : ne modifie que le script de l’assistant.
>
> - **Emplacement** : le script est désormais seul dans son dossier, `Minecraft/kubejs/server_scripts/assistant_ia/assistant_ia_serveur.js`. N’en remets pas de copie directement sous `server_scripts/`.
> - **État** : la version 16 de `3346df7` (SHA-256 `0c82dd53…4a2d`) tourne depuis le 20 décembre. Le rechargement a donné 145/145 scripts, 0 erreur et 0 avertissement.
>
> Pour publier une nouvelle version :
>
> 1. Pousse la révision sur `main` et note le SHA-256 du fichier tel que dans Git, avec des fins de ligne LF.
> 2. Remplace le fichier sur le serveur, puis relis-le et vérifie son empreinte. Deux façons de le déposer :
>    - dans le panneau, **Fichiers**, ouvre le script, colle le nouveau contenu, puis **Enregistrer** ;
>    - pour Codex, crée-toi dans **Accès SFTP** un accès « Clés seules » limité au dossier `Minecraft/kubejs/server_scripts/assistant_ia`. L’identifiant commence par `107929-`. L’hôte et le port sont affichés sur cette page. Dépose ensuite le fichier avec `sftp` ou `scp`.
> 3. Dans **Console**, tape `kubejs reload server_scripts`. Le résultat attendu est `Loaded 145/145 KubeJS server scripts … with 0 errors`, ainsi que `Loaded script server_scripts:assistant_ia/assistant_ia_serveur.js` dans `logs/kubejs/server.log`. **Redémarrer** prend environ 90 s et déconnecte les joueurs : tape `list` avant. Le serveur redémarre aussi tout seul chaque jour à 07:30.
> 4. Contrôle `logs/kubejs/server.log` et `logs/latest.log`. L’erreur `RuntimeDistCleaner … ClientLevel … DEDICATED_SERVER` est connue et sans effet.
> 5. Pour revenir en arrière, redépose la version précédente depuis Git et recharge.
>
> Préviens Benjamin à chaque déploiement. Il garde la main sur les sauvegardes. [Note pour Claude](CLAUDE.md)

Assistant pour Monifactory avec Claude Code et Codex. Il analyse l’arbre choisi dans EMI (ordre
des étapes, meilleures recettes), retrouve les ingrédients dans les coffres et suit les fabrications
GregTech. Il répond aussi aux questions sur les objets et aide à scanner et suivre les filons connus.

Les deux moteurs utilisent **le même mod et la branche `main`**. Le compte IA se choisit sur
chaque poste. Les conversations, relevés de coffres et filons restent locaux.

## Démarrer

1. Installer Python 3.12 avec Tk, Git, un JDK 17 et le CLI de Claude ou Codex connecté.
2. Ouvrir **Choisir IA.command** sur Mac ou **Choisir IA.bat** sur Windows.
3. Fermer Minecraft, puis lancer **Installer Mac.command** ou **Installer.bat**.
4. Lancer **Lancer Mac.command** ou **Lancer assistant.bat**, puis Minecraft.
5. **Y** ouvre l’assistant sur l’onglet **Recette** ; **I** explique le bloc ou l’objet.

[Installation détaillée, configuration et dépannage](docs/installation.md)

## Interroger ta partie avec Codex

Après l’installation normale, ouvre **Installer MCP.command** sur Mac ou **Installer MCP.bat** sous Windows. Dans un nouveau fil Codex, demande « Quelle machine est sous mon viseur et pourquoi attend-elle ? ». Le serveur local lit les relevés de ta partie et le catalogue EMI. Les simulations laissent le monde intact. Discussion fonctionne aussi sans le MCP.

[Guide MCP](docs/mcp/README.md) · [Installation et retour arrière](docs/mcp/installation.md) · [Qualification V3 par plateforme](docs/mcp/qualification-v3.md) · [Comparaison V2 et V3](docs/mcp/comparaison-v2-v3.md)

## Trouver la bonne fonction

| Besoin                                    | Où aller                                                                                                       |
| ----------------------------------------- | -------------------------------------------------------------------------------------------------------------- |
| Préparer le craft complet                 | Choisir l’objet et ses branches dans **Recipe Tree**.                                                          |
| Savoir quoi fabriquer et dans quel ordre  | **Y → Recette** : plan numéroté ; la prochaine étape s’affiche en haut à gauche.                               |
| Trouver une meilleure recette             | **Y → Recette → Meilleures alternatives**, puis **Appliquer** (cet arbre seulement).                           |
| Calculer les besoins de production        | **Y → Base → Production…**, depuis l’arbre EMI ou un coffre ouvert pour utiliser son relevé courant.           |
| Chercher les ingrédients                  | **Repérage**, à droite de Recipe Tree, doré pendant le scan. Un second clic arrête le scan.                    |
| Récupérer dans un coffre                  | Panneau **Collecte → Prendre / Tout**, pour les besoins du scan actif.                                         |
| Récupérer dans le réseau AE2              | Terminal ME ouvert : panneau **Réseau ME → Prendre / Tout**, un clic, pour l’arbre EMI choisi.                 |
| Utiliser une machine                      | Contour rouge numéroté (avec **Repérage ON**), puis **Envoyer**. Récupérer soi-même les sorties.               |
| Déclarer une fabrication lancée à la main | **Suivi → En cours de craft**, quantité puis confirmation.                                                     |
| Suivre les lots et les priorités          | **Suivi**, groupes À lancer maintenant / À préparer. Le panneau machine classe aussi ses recettes compatibles. |
| Voir les stocks ou les filons connus      | **Y → Base / Filons**.                                                                                         |
| Poser une question                        | **Y → Discussion**.                                                                                            |
| Comprendre un problème                    | **Y → Réglages → Diagnostic…** : connexion, inventaire, EMI, transferts et erreurs.                            |
| Régler l’affichage et la luminosité       | **Y → Réglages**.                                                                                              |
| Choisir les modèles et la réflexion       | **Y → Réglages → Modèles IA…**, choisir dans la liste puis **Appliquer** pour les prochaines demandes.         |

Le contenu des **Sophisticated Backpacks portés** compte par défaut dans les besoins de fabrication.
**Y → Réglages → Backpacks dans les crafts** permet de le retirer du calcul.
Pour envoyer les ingrédients d’un sac fermé, sors-les d’abord dans tes poches.
**Filons → Scanner** parcourt tout le volume du filon et le compte restant suit le minage.
Un minerai épuisé dans un filon (10 % ou moins restant) ne le fait plus sortir quand tu cherches ce minerai.
**Vue**, **Blocs**, **Épaisseur**, **Intensité** et **Remplissage** règlent la surbrillance, sans
toucher aux relevés.
Survole un objet dans EMI pour voir **Dans ton backpack × N** lorsque le sac en contient.

L’onglet Recette, le scan, les retraits, le suivi des machines et les filons ne font **aucun appel IA**.

La Discussion et la voix peuvent expliquer les opérations ; elles n’effacent ni ne remplacent les
mémoires locales (lieux, coffres, filons). Les anciens onglets Objectif et Projet et la touche F7
ont été retirés.

## Guides

- [Utilisation des menus, de l’onglet Recette et des filons](docs/utilisation.md)
- [Collecte EMI, machines, backpack et limites du suivi](docs/emi-transferts.md)
- [Ordre des fabrications, priorités et qualification shared.46](docs/ordonnancement-machines.md)
- [Conversation Codex et panneau en lecture seule](docs/installation.md#suivre-la-discussion-dans-codex-en-lecture-seule)
- [Partager une fonctionnalité avec un collègue](docs/collaboration.md)
- [Scénarios EMI basiques et complexes à la demande](docs/scenarios.md)
- [Production shared.45, preuves natives et qualification Mac/Windows](docs/qualification-v2-native-stock-lots.md)
- [Organisation du code, formatage et tests](docs/developpement.md)
- [Qualification de l’isolation des mondes et procédure de restauration](docs/isolation-mondes.md)
- [Audit d’architecture V1.5](docs/audit-architecture-v1.5.md) et [qualification des correctifs](docs/qualification-v1.5.md)
- [Corrections et validation de la version shared.28](docs/audit-shared28.md)
- [Documentation historique de la version Claude](docs/historique-claude.md)

## Mises à jour

Lancer **l’assistant avant Minecraft** : il vérifie `main` et installe les nouveautés validées avec
sauvegarde. Si le jeu est ouvert, l’installation automatique est reportée. Sans réseau, la version
locale démarre. Le bouton **Masquer** ferme l’avis de cette version.

Un changement du mod Java demande de **quitter complètement puis relancer Minecraft**.
Changer de monde ou recharger les ressources ne recharge pas le mod. Après une modification Python,
relancer aussi l’assistant. Une installation ancienne peut nécessiter **Mettre à jour** une première fois.
Tant que l’ancien mod reste chargé, un bouton retiré (Objectif suivant, Mettre en pause…) répond
« Fonction retirée : relance Minecraft pour charger la nouvelle version du mod. ».

## Développer

Le code Python est dans `monifactory_assistant/`, le mod Forge dans `mod/`, les tests dans `tests/`
et les guides dans `docs/`. Les lanceurs restent à la racine pour les installations existantes.

Travailler sur une branche issue de `main`, valider, fusionner puis publier sur `main`.
Les commandes et le parcours à deux sont dans [le guide de collaboration](docs/collaboration.md).
Ne jamais ajouter les configurations privées, sessions, journaux ou données de jeu au dépôt.

## Contributeurs

- [B-DAGBERT](https://github.com/B-DAGBERT), créateur du projet.
- [Damien Alengrin](https://github.com/damien34760), contributeur à la prise en charge de Codex,
  à l’intégration EMI et au suivi des fabrications GregTech.
