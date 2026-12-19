# Filons GregTech

## Points d’entrée

- **Y → Filons** affiche les gisements connus dans la dimension courante. Sélectionner un filon puis **Scanner** pour vérifier ses blocs ou **Afficher** pour choisir les minerais à surligner.
- [GregTechFilons.java](../../mod/src/main/java/fr/assistantia/GregTechFilons.java) lit le journal client GregTech. [Filons.java](../../mod/src/main/java/fr/assistantia/Filons.java) gère scan, mémoire et contours. [OngletFilons.java](../../mod/src/main/java/fr/assistantia/OngletFilons.java) gère le menu.
- [veins.py](../../monifactory_assistant/game/veins.py) lit le résumé `filons_mod.json` pour la Discussion. Les positions individuelles restent dans la mémoire du mod.

## Règles à préserver

- Le journal GregTech du client est la source des filons. Le scan parcourt le volume du générateur, conserve ce qui a été trouvé et reprend les zones en attente lorsqu’elles sont chargées.
- La fiche distingue un scan complet vide d’un filon jamais scanné. Elle affiche la plage Y du scan lorsque le joueur se trouve au-dessus ou au-dessous du volume sélectionné.
- L’affichage et le scan ont des budgets distincts. **Surface** affiche les minerais visibles. **Total** ajoute ceux derrière la roche. Le plafond de contours s’applique uniquement au rendu.
- Les blocs déjà reconnus sont revérifiés dans les chunks chargés. Le seuil de 10 % pour signaler un filon presque épuisé exige un scan complet et au moins 16 blocs trouvés. **Épuisé / Rétablir** est un choix du joueur.
- En solo, les scans et le marquage **Épuisé** appartiennent à la sauvegarde et au journal GregTech du joueur. Deux copies peuvent partager les découvertes du journal natif. Chacune conserve ses propres scans et marquages. Les anciens fichiers et leurs copies de secours restent dans `kubejs/assistant/filons_gregtech/` sans attribution automatique à une copie. Les sélections restent propres à chaque dimension.
- **TP** utilise les permissions du joueur. En l’absence de point libre connu, l’arrivée peut se faire dans la roche. L’opération ne creuse aucun bloc.

Le bouton de tri propose **Scannable** après **Nom**. Un filon passe devant les autres dès qu’une colonne de son volume de scan est disponible dans un chunk client chargé. Pour un scan en cours, seules les colonnes restant à parcourir comptent. Les deux groupes sont ordonnés par distance. Charger ou décharger un chunk actualise la liste même à l’arrêt. Ouvrir ce tri ne démarre aucun scan.

## Tests à lancer

Lancer ces tests depuis la racine du dépôt avec Python et le JDK 17.

```sh
python -m unittest tests.test_filons tests.test_filons_import
python -m unittest tests.test_filons_persistence tests.test_vein_tab tests.test_world_identity
```

Dans une copie du pack, interrompre et reprendre un scan, miner un bloc surligné et changer de dimension. Vérifier le compteur, la reprise des chunks en attente et le rendu Surface / Total. [Parcours Filons](../utilisation.md#filons--scan-complet-surbrillance-et-téléportation), [mémoire et scan](../developpement.md#filons--scan-complet-compte-en-direct-et-sauvegarde-v2).

## Diagnostic MCP

La V3 conserve la recherche de filons par défaut. `mining` avec `intent=obtain` présente les stocks de remplacement avant d’entreprendre une extraction. Vérifier les droits et la date du [scan](../mcp/outils.md).

En mode `obtain`, une quantité déjà observée peut être utile même sans journal. Conserver l’ID exact de la Dust et le statut du scan. Voir [les tests de reprise](../../tests/test_mcp_v3_reprise.py).

L’outil `mining` lit le journal GregTech du monde et de la dimension attestés. Une mesure mémorisée garde son statut historique. Aucune action de scan ou téléportation. [Contrats](../mcp/outils.md) · `tests.test_mcp_server.ScopeTests`.
