# Installer le MCP sur un poste

## Prérequis communs

Utiliser le [guide de l’assistant](../installation.md) avec Python 3.12, Git, le JDK 17 et Codex connecté au compte du poste. Garder un checkout local de confiance. Le serveur s’exécute depuis ses sources. Un changement de ce dossier peut changer le code exécuté par Codex.

Installer le mod et le script client par le lanceur habituel. Avec le script client 24, le JAR `shared.93` [actualise les relevés AE2 dans les menus](autocrafts-v32.md#cadence-en-jeu). Redémarrer Minecraft pour charger le JAR. Le script dédié 17 apporte les motifs d’omission et les attentes AE2. Le script 18 ajoute les Pattern Cores de la Matrix. Le [script 19](autocrafts-v33.md) ajoute les réserves, les retours actifs et les sorties en attente des CPU. Les trois scripts acceptent les demandes automatiques. La migration 18 vers 19 ne demande aucun nouveau fichier client. Les scripts 15 et 16 restent lisibles. Une collecte plus ancienne conserve une couverture partielle. Pour la V3, relancer le processus MCP dans une nouvelle conversation et vérifier `game_status.compatibility`. Le serveur Python lit les sources de ce dépôt. Si ses dépendances ne changent pas, le même environnement convient. Le lanceur MCP ne le téléverse pas. Les fonctionnalités locales restent utilisables sans cet accès.

## macOS Apple Silicon ou Intel

Utiliser un Python adapté au processeur du Mac. Depuis le Finder, ouvrir **Installer Mac.command**, puis **Installer MCP.command**. Depuis le terminal, la seconde étape s’exécute aussi à la racine du dépôt.

```sh
.venv/bin/python -m monifactory_assistant.commands.mcp install
```

## Windows

Ouvrir **Installer.bat**, puis **Installer MCP.bat**. Si les extensions sont masquées, vérifier le nom du dossier et utiliser le fichier de commandes Windows. L’équivalent en PowerShell est le suivant.

```powershell
.\.venv\Scripts\python.exe -m monifactory_assistant.commands.mcp install
```

Les chemins absolus, espaces, accents et antislashs sont encodés par l’installateur. Chaque utilisateur crée son environnement et se connecte lui-même à Codex. Ne jamais copier le dossier `.runtime`, les comptes ni la configuration d’un autre poste. Windows et Mac Intel doivent être qualifiés sur du matériel correspondant.

## Ce que fait l’installation

- Elle réutilise la configuration Minecraft du projet. `MINECRAFT_DIR` est prioritaire, suivi du réglage `minecraft_dir`, puis des dossiers CurseForge sous Documents et dans le dossier utilisateur. Si le terminal et l’application ont des environnements différents, préférer le réglage local persistant de l’assistant.
- Elle crée un environnement dédié sous `.runtime/mcp/env-…`, identifié par la version de Python et le verrou `requirements-mcp.txt`. Le premier lancement nécessite PyPI. Seuls les paquets binaires correspondant aux empreintes sont acceptés. Aucun changement de dépendance audio ou graphique.
- Elle sauvegarde le TOML dans `monifactory-backups` à côté de la configuration personnelle Codex, puis ajoute un bloc géré `[mcp_servers.monifactory]`. La configuration de l’utilisateur est celle de `CODEX_HOME` ou `~/.codex`. Le choix du périmètre utilisateur permet au même serveur d’être découvert dans le dépôt et dans le dossier Minecraft où s’exécute Discussion. Il est donc disponible dans les autres projets de ce profil Codex. [Exemple de configuration](config.example.toml).
- Elle lance `check` puis `doctor`. Ce dernier démarre un processus Codex local, ouvre un fil éphémère en lecture seule via le transport du jeu, interroge `mcpServerStatus/list`, puis `mcpServer/tool/call` sur `game_status`. Aucun tour de modèle, aucun message à un tiers. Une réponse `UNKNOWN` signifie que l’appel a réussi sans partie attestée.

## Vérifier et gérer

Utiliser la commande de la plateforme en remplaçant le dernier mot.

| Opération   | Effet attendu                                                                                                 |
| ----------- | ------------------------------------------------------------------------------------------------------------- |
| `install`   | Installer et tester. Une exécution identique ne réécrit pas le TOML.                                          |
| `check`     | Importer et construire les outils dans l’environnement attendu.                                               |
| `configure` | Rattacher l’environnement déjà préparé après déplacement du dépôt.                                            |
| `doctor`    | Afficher les outils effectivement découverts et le statut du premier appel.                                   |
| `update`    | Après la mise à jour habituelle de l’assistant, préparer le nouveau verrou, reconfigurer et tester.           |
| `uninstall` | Retirer seulement le bloc géré. Les sauvegardes, dépendances et mesures restent locales pour la restauration. |
| `rollback`  | Remettre seulement le bloc de la dernière sauvegarde, sans toucher aux autres modifications du TOML.          |

La réversion de configuration ne restaure pas le code du dépôt. Pour revenir à un ensemble antérieur, rétablir les sources correspondantes selon le [guide de sauvegarde](../sauvegarde-donnees.md) puis relancer `update`. Pour effacer les caches locaux après désinstallation, fermer les clients concernés et supprimer uniquement le dossier technique `.runtime/mcp` du dépôt si aucun retour arrière n’est nécessaire. Les sauvegardes du TOML peuvent contenir des secrets, les garder privées.

## Connexion et dépannage

Dans un nouveau fil Codex Desktop, vérifier la liste du serveur **monifactory**. Si une ancienne session a gardé son inventaire d’outils, recharger les MCP ou ouvrir une nouvelle session. Le moteur Codex déjà démarré par le jeu peut également conserver l’ancienne configuration jusqu’à son prochain démarrage. Nul besoin de lancer une seconde interface.

- **CLI introuvable** — ouvrir Codex, vérifier la commande `codex` ou définir `CODEX_BIN` pour le profil. `doctor` distingue l’absence du CLI de l’absence d’outils.
- **Configuration manuelle détectée** — l’installateur laisse l’entrée et ses commentaires intacts. Comparer les chemins avec l’exemple. Ne pas ajouter un second bloc portant le même nom. Idem si la signature du bloc géré a changé.
- **Import ou paquet absent** — vérifier la version de Python, la connexion PyPI et l’architecture. Relancer `install`. Une dépendance sans roue compatible interrompt l’installation avant la configuration.
- **Serveur découvert, données absentes** — consulter [les relevés attendus](diagnostic.md). Le jeu doit avoir chargé le JAR installé. La version sur disque ne garantit pas la version chargée.
- **MCP indisponible** — Discussion conserve sa collecte habituelle, ses protections et son contexte. Les permissions individuelles des autres outils Codex restent en vigueur.

Références officielles [configuration MCP de Codex](https://developers.openai.com/codex/mcp/) et [API locale app-server](https://developers.openai.com/codex/app-server/).

## Migration V3 du lecteur local

Avec le lecteur 3.3, contrôler aussi les modes `coverage`, `variants`, `jobs` et `diagnosis` de `patterns`. Le verrou du SDK est inchangé. Avec un MCP déjà configuré sur ce dossier, un nouveau client suffit après mise à jour des sources. Contrôler la version MCP dans `game_status.compatibility.mcp`, y compris hors partie, la présence de `production.target_per_min` ainsi que de `history.mode` et `audit.iv_target` en 3.1 dans `tools/list` et le résultat de `doctor`. Un ancien processus peut conserver les contrats précédents. Pour un poste neuf, conserver les lanceurs Mac et Windows ci-dessus.

Ne pas installer le script de serveur dédié dans les mods ni dans les scripts client. La V3 reste lisible avec `shared.90` et le script 24. La [peinture GregTech](collecte.md#peinture-des-bus-et-hatches-gregtech) requiert GTCEu 7.5.3, le client 24 et l’un des JAR `shared.92` ou `shared.93` avec le serveur 16 ou 17. Sur les serveurs 18 et 19, ces JAR laissent la peinture locale inconnue. Ce complément est indépendant du diagnostic AE2. Le couple `shared.91` et serveur 16 reste reconnu. Relancer le lecteur MCP pour charger le nouveau code Python. Si le propriétaire autorise ultérieurement la migration du serveur, utiliser la procédure suivante.

Sur le serveur 19, vérifier `readiness.server_19=reported`, `base_server=19` et `patterns_server=19` après renouvellement des relevés. `crafting_status_seen` nécessite une tâche déjà active. Il peut rester inconnu au repos. [Contrôles en jeu](mesures-v3.md).

1. Vérifier la compatibilité avec Minecraft 1.20.1, Forge 47.4.13, le pack Monifactory 0.13.8, GTCEu 7.5.3, AE2 15.4.10-cosmolite.36 et KubeJS 2001.6.5-build.16. Prévoir une fenêtre de maintenance, sauvegarder hors du dossier des scripts le fichier en place et noter son empreinte. Préserver les données de jeu.
2. Préparer hors serveur le [script du dépôt](../../serveur/assistant_ia_serveur.js) à la révision validée par le propriétaire. L’archive facultative `Monifactory-serveur-19.zip` contient ce même fichier sous son chemin de destination `kubejs/server_scripts/assistant_ia/assistant_ia_serveur.js`. Si elle est utilisée, vérifier son empreinte et son unique entrée avant extraction en dossier temporaire. Dans les deux cas, vérifier le SHA-256 du script avec le tableau de [qualification](qualification-v3.md). Sur Mac, `shasum -a 256` prend le fichier à vérifier en argument. Sous Windows, utiliser `Get-FileHash -Algorithm SHA256`.
3. Après accord du propriétaire, remplacer ce seul fichier sous le chemin indiqué. Pour la migration 18 vers 19, exécuter `kubejs reload server_scripts` dans la console du serveur ou procéder à un redémarrage planifié. Vérifier absence d’erreur KubeJS liée au script, numéro chargé, dates, identités des postes, droits AE2, témoin vide de refus, canaux et fonctionnement avec un client ancien. L’absence de grille autorisée empêche de qualifier le parcours ME.
4. Si nécessaire, restaurer le script sauvegardé, vérifier son empreinte, recharger puis contrôler la version réellement chargée. Ne pas conserver une seconde copie active sous `server_scripts`. Deux versions 15 ont existé. Le résultat des canaux et les empreintes permettent de les distinguer.

Cette procédure décrit une opération distincte, non réalisée pendant la qualification locale.

Le serveur dédié Nitroserv est passé à la version 16 le 20 décembre 2026, par rechargement de KubeJS avec un joueur en ligne. Le script y est seul dans `kubejs/server_scripts/assistant_ia/`. Damien le met à jour comme sous-admin selon la [procédure de l’administrateur](../../README.md).
