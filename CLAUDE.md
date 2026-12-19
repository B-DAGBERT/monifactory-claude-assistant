# À Claude et à la personne qui administre le serveur Monifactory

Damien ne peut pas mettre à jour le script KubeJS du serveur dédié. Claude, peux-tu voir avec le propriétaire du serveur comment permettre à Damien, avec l’aide de Codex, de mettre à jour ce seul fichier ?

| Emplacement                        | Fichier                                                              |
| ---------------------------------- | -------------------------------------------------------------------- |
| Source sur `main`                  | [`serveur/assistant_ia_serveur.js`](serveur/assistant_ia_serveur.js) |
| Destination à la racine du serveur | `kubejs/server_scripts/assistant_ia_serveur.js`                      |

La version 16 est prête à être testée sur le serveur dédié. Elle permet notamment de vérifier les droits et les identités des grilles AE2.

Ce script exécute du code côté serveur. Si le propriétaire donne son accord, une solution serait de permettre à Damien de déclencher la copie de ce seul fichier depuis une révision validée par le propriétaire. Celui-ci garde la main sur les sauvegardes et les redémarrages. Voir la [procédure de vérification et de retour arrière](docs/mcp/installation.md#migration-v3-du-lecteur-local).

Merci d’indiquer à Damien la procédure approuvée, sans inscrire de secret dans le dépôt. Cette demande ne vaut pas autorisation de modifier les accès ou de déployer le script.
