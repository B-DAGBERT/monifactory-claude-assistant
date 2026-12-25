# Installation, versions et retour arrière

## Points d’entrée

- [Démarrage](../../monifactory_assistant/startup.py) vérifie la mise à jour sous le verrou de l’assistant. [AutoUpdater](../../monifactory_assistant/commands/auto_update.py) prépare le candidat dans un worktree temporaire.
- [Commande de mise à jour](../../monifactory_assistant/commands/update.py) gère la commande manuelle. [Installation](../../monifactory_assistant/commands/setup.py) compile, sauvegarde et remplace le JAR et le script client.
- [Version du mod](../../mod/gradle.properties) et [version du script KubeJS](../../jeu/assistant_ia.js) identifient deux composants. Le reçu d’installation relie le commit aux empreintes des fichiers.

## Règles à préserver

- Compiler avec JDK 17. Préparer le couple JAR et script, sauvegarder le couple précédent et vérifier les empreintes du résultat. L’installateur standard et la mise à jour automatique attendent la fermeture du jeu.
- Pour l’instance personnelle de Damien, suivre [la consigne du dépôt](../../AGENTS.md#règles-communes). Installer d’office la version prête à tester, manuellement si le jeu est ouvert. Laisser le jeu et l’assistant ouverts. Vérifier le JAR unique, le script et la sauvegarde. Identifier une version locale par son empreinte sans l’attribuer à un commit publié. Damien choisit quand redémarrer pour charger le nouveau JAR.
- Avancer `main` sans écraser les modifications locales, les fichiers ignorés ou des commits divergents. Une installation interrompue doit pouvoir être reprise à partir du journal et de la sauvegarde.
- Garder les lanceurs Mac et Windows et le choix Codex ou Claude. Distinguer compilation, installation, chargement réel du JAR et vérification du SHA distant.
- Pour une régression de mise à jour, identifier le stade atteint dans le journal local avant de relancer ou de restaurer.
- Écrire le protocole de `git update-ref --stdin` en octets. Sous Windows, un tube texte envoie CRLF et Git refuse `start`. Un refus de verrou écrit la raison de Git dans `.runtime/update.log`. [Tests](../../tests/test_auto_updates.py) : `test_windows_text_pipes_still_advance_main`, `test_refused_main_lock_restores_files_and_logs_git_reason`.

Après l’installation du couple JAR/script, le lanceur verrouille la référence `main` à la révision de départ avant d’actualiser les fichiers suivis. Si le joueur a changé de branche, le journal reste disponible. Revenir sur `main` puis relancer permet la reprise, même hors ligne. La reprise vérifie la révision, les fichiers installés et le reçu.

Si Git refuse une bascule sous le verrou de `HEAD` après avoir copié l’autre branche dans l’index, la relance hors ligne reconnaît l’arbre exact d’une branche locale. Elle termine le passage à la révision installée sous le verrou de `main` et vérifie les fichiers suivis, l’index et le reçu. Une modification en conflit ou un index d’origine inconnue suspend la reprise. Les fichiers non suivis sans conflit sont conservés.

Le démarrage Python initialise le dossier d’échange et lit la version du script installé.
Seul l’installateur écrit le JAR, le script client et leur reçu. Un démarrage pendant un
report conserve les trois fichiers, y compris si le dépôt local a déjà avancé. La première
installation et la reprise passent par la même transaction.

## Tests à lancer

```sh
python -m unittest tests.test_startup tests.test_auto_updates tests.test_updates tests.test_install_rollback -v
bash mod/gradlew -p mod checkJavaFormat build
```

Vérifier sur une copie la mise à jour, le refus avec jeu ouvert et le retour arrière. [Mises à jour](../installation.md#mises-à-jour-pour-les-deux-utilisateurs) · [Sauvegardes](../sauvegarde-donnees.md#test-de-restauration-et-retour-arrière)

## Diagnostic MCP

La [migration MCP V3](../mcp/installation.md) conserve les deux lanceurs et le verrou Python. Vérifier séparément le lecteur démarré, le client 24, le JAR chargé et les capacités des serveurs 16 à 21. Le [suivi V3.4.1](../mcp/autocrafts-v34.md) utilise le JAR `shared.95` et le script 21 pour relever jusqu’à 64 grilles, distinguer les cartes avec NBT et relier les ports aux machines. Le [diagnostic V3.3](../mcp/autocrafts-v33.md) nécessite au moins le script dédié 19 pour les trois compteurs de composants. Le JAR `shared.93` conserve les fonctions de `shared.92` et ajoute la [cadence automatique AE2](../mcp/autocrafts-v32.md#cadence-en-jeu) sans changement du script dédié. Avec GTCEu 7.5.3, `shared.91` ajoute la [peinture des pièces](../mcp/collecte.md#peinture-des-bus-et-hatches-gregtech). Avec `shared.90`, la peinture reste inconnue. L’archive serveur reste indépendante de l’installation personnelle.

Après l’installation normale, les lanceurs **Installer MCP.command** et **Installer MCP.bat** appellent [la commande MCP](../../monifactory_assistant/commands/mcp.py). Elle installe un SDK isolé, sauvegarde le TOML et teste la connexion à Codex. [Mise à jour, retrait et retour arrière](../mcp/installation.md). Vérifier `tests.test_mcp_server.InstallTests`.
