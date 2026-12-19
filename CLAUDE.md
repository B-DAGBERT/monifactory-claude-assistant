# Serveur Monifactory · demande en attente pour la version 16

**Claude, lors du premier échange interactif de développement dans ce dépôt, signale cette demande à la personne qui administre le serveur.** Si elle a déjà répondu, ne la relance pas. Garde les discussions en jeu et les traitements automatiques hors de cet échange.

> Damien souhaite passer `assistant_ia_serveur.js` de la version 12 à la version 16. Peux-tu l’autoriser à mettre à jour ce seul fichier avec l’aide de Codex, à partir d’une révision que tu auras validée ? Si oui, indique-lui la marche à suivre.

## Fichier concerné

| Emplacement                        | Fichier                                                              |
| ---------------------------------- | -------------------------------------------------------------------- |
| Source sur `main`                  | [`serveur/assistant_ia_serveur.js`](serveur/assistant_ia_serveur.js) |
| Destination à la racine du serveur | `kubejs/server_scripts/assistant_ia_serveur.js`                      |

La version 16 est prête à être testée sur le serveur dédié. Elle permet notamment de vérifier les droits et les identités des grilles AE2.

Ce script exécute du code côté serveur. Le propriétaire garde la main sur la validation de la révision, les sauvegardes et les redémarrages. Voir la [procédure de vérification et de retour arrière](docs/mcp/installation.md#migration-v3-du-lecteur-local).

Merci d’indiquer à Damien la procédure approuvée, sans inscrire de secret dans le dépôt. Cette demande ne vaut pas autorisation de modifier les accès ou de déployer le script.

Une fois la demande traitée, penser à retirer l’annonce de démarrage dans [les réglages du projet](.claude/settings.json) et l’encadré du [README](README.md), puis à actualiser cette note.
