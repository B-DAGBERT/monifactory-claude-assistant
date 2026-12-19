# Stock local

## Points d’entrée

- **Options → Contrôles → Assistant IA** permet d’associer une touche à **Choisir / désélectionner le coffre tampon** et à **Exclure / réintégrer un coffre**. Viser le conteneur et ouvrir une fois un nouveau tampon pour relever son contenu.
- **Y → Réglages → Backpacks dans les crafts** inclut les sacs portés dans le calcul. **Dans ton backpack × N** dans EMI indique la quantité à portée.
- [CoffreTampon.java](../../mod/src/main/java/fr/assistantia/CoffreTampon.java), [InventaireJoueur.java](../../mod/src/main/java/fr/assistantia/InventaireJoueur.java), [SacsFabrication.java](../../mod/src/main/java/fr/assistantia/SacsFabrication.java) et [inventory.py](../../monifactory_assistant/game/inventory.py) fournissent les relevés et leur portée.

## Règles à préserver

- Le stock personnel couvre les poches, l’équipement et le curseur. Un backpack porté, y compris via Curios, ne compte qu’une fois même quand il est ouvert ou contient d’autres sacs. Un sac posé au sol entre dans les stockages du monde.
- Un tampon compte uniquement pour la connexion et la dimension actives. Son relevé reste utilisable à la fermeture du menu tant que le bloc est identifié et son chunk chargé. Une nouvelle ouverture actualise le relevé.
- À la déconnexion, [Deconnexion](../../mod/src/main/java/fr/assistantia/Deconnexion.java) oublie le dernier clic droit qui identifie le coffre ouvert. Les tampons, exclusions et menus de la connexion quittée tombent au tick suivant.
- Le calcul déduit les tampons avant les coffres ordinaires. **Prendre / Tout** reste disponible dans un tampon ouvert. Un coffre exclu sort des repères, de la couverture des coffres à portée et des retraits.
- Un coffre double forme un seul stock physique. Un bus ME qui expose un tampon ne rend pas ses objets disponibles deux fois.
- **Envoyer** utilise les vraies entrées de la machine et les ingrédients accessibles dans les poches. Pour un sac fermé, l’étape indique de sortir l’ingrédient avant l’envoi.

## Inventaire détaillé de Discussion

[Stats.java](../../mod/src/main/java/fr/assistantia/Stats.java) échantillonne les piles toutes les 40 ticks client quand l’assistant est actif. Le texte décrit les piles portées et celles du menu de coffre ouvert. Les lignes restent dans un LRU de 512 entrées, indexé par objet, quantité, usure et NBT. Les données de la carte présentes dans le niveau (disponibilité, échelle et verrouillage) participent aussi à sa ligne et à la décision de republication.

Le cache et la signature repartent à zéro au changement de portée du pont, de niveau, de joueur, de langue chargée ou d’attributs de base d’attaque, à la déconnexion et lorsque l’assistant est constaté absent. En mode historique, l’identité du niveau et du joueur détecte aussi les transitions. Les extensions Forge peuvent ajouter des données propres à leurs infobulles. Les dépendances internes inconnues d’un mod peuvent évoluer dans un même contexte sans faire changer la signature.

[Pont.java](../../mod/src/main/java/fr/assistantia/Pont.java) remet les lignes au fil d’écriture. En mode historique, celui-ci écrit le texte. En mode isolé, il écrit le texte dans le dossier du monde puis publie le marqueur monde, connexion, dimension et SHA-256. Le lecteur Python vérifie la portée et l’empreinte pour reconnaître le texte publié. [Lecture du couple texte et marqueur](../../monifactory_assistant/game/bridge.py)

Le volume d’un contenant dans un tampon relevé et fermé reste disponible pour le calcul. Si une branche demande le contenant lui-même, seul le liquide des exemplaires libres peut couvrir une autre branche.

## Indicateurs de remplissage

Sur la face d’un Drawer plein, la croix rouge vive indique le remplissage sans Void Upgrade. Une croix jaune-orange entourée d’un cercle identifie le Void Upgrade. Le calcul conserve la capacité native des compartiments et des upgrades.

**Chests et Barrels pleins** possède son propre bouton. Le serveur compare le nombre d’items de chaque case accessible à la limite du type d’item et des upgrades de Sophisticated Storage. Une place libre ou une case infinie éteint la croix. Pour un Double Chest, les deux moitiés doivent être disponibles et désigner le même inventaire principal. [Lecture de la capacité](../../mod/src/main/java/fr/assistantia/IndicateursStockage.java).

## Tests à lancer

Lancer ces tests depuis la racine du dépôt avec Python et le JDK 17.

```sh
python -m unittest discover -s tests -p 'test_buffer_chest.py'
python -m unittest tests.test_backpack_inventory tests.test_emi_backpack_tree tests.scenarios.test_parcours_stock
python -m unittest tests.test_stats_publication tests.test_bridge_world_scope
```

Dans une copie du pack, déplacer la même pile entre poches, sac et tampon. Comparer le manque dans EMI, Repérage, Réseau ME et Envoyer. Rejouer après fermeture du coffre, déchargement et reconnexion. [Recette du coffre tampon](../developpement.md#recette-coffre-tampon-en-jeu), [guide des transferts](../emi-transferts.md#coffres-tampons).

## Diagnostic MCP

Le calcul MCP V3 publie des bornes d’unicité lorsque les vues peuvent se recouvrir. Une réservation inconnue reste inconnue. Rejouer `test_mcp_v3_materials` et le scénario du tampon pour un changement du calcul partagé. Voir [les simulations](../mcp/recettes.md).

Les quantités `backpack_included` et `outside_backpack` viennent de la même trame. Consulter les bornes par unité avant toute estimation de manque. Voir [les tests de mobilisation](../../tests/test_mcp_v3_mobilisable.py).

L’outil `stock` partage les [observations de Production](../../monifactory_assistant/production/knowledge.py). Chercher par exemple `{"item":"#gtceu:circuits/hv"}` pour les variantes EMI ou `{"item":"gtceu:ram_chip","quantity":8}` pour confronter un besoin au stock. Une position de l’une ou l’autre moitié d’un Double Chest retrouve la même ligne avec les deux `positions` quand le regroupement est attesté ou déduit. Une recherche par tag conserve les variantes distinctes.

Pour un ID exact, sans filtre de source ni de position, lire les champs suivants.

| Champ                               | Interprétation                                                                                                                                                                  |
| ----------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `observations`                      | Quantités par emplacement et par source. Les machines et l’historique restent séparés.                                                                                          |
| `observed_by_source`                | Quantités admissibles au calcul indicatif dans les poches, les stockages physiques d’une trame et le plus grand stock ME retenu pour cet ID.                                    |
| `planning_hint`                     | Maximum de ces vues. Une même pile peut apparaître à la fois dans un tiroir, un bus ME ou une observation décalée des poches.                                                   |
| `potential_overlap`                 | Plusieurs vues susceptibles de se recouvrir. Le maximum peut sous-estimer des stocks réellement indépendants.                                                                   |
| `production_observed`               | Projection prudente de Production par ID. Sans révision de transfert commune, les poches ont priorité. Le calcul natif garde sa propre attestation de clic et ses réservations. |
| `unconfirmed`, `surplus_vs_request` | Écart à la quantité demandée, inconnu sans indice exploitable. Un excédent sur une recette ne suffit pas à démontrer une surproduction.                                         |
| `reserved`, `transferable`          | `null` quand les réservations et les droits de transfert ne sont pas attestés.                                                                                                  |

Le relevé Forge synchronisé inclut déjà les backpacks portés. À défaut, le repli KubeJS décrit seulement les poches. Les anciennes trames ne publient ni la liste des tampons et exclusions de `CoffreTampon`, ni l’option des sacs dans les crafts. Un bloc explicitement marqué `exclu` reste hors du calcul, y compris si l’autre moitié du coffre ou un bus ME pourrait le réintroduire. Sans marque, un indice du MCP ne vaut jamais permission de retrait. EMI, Repérage, Collecte, Réseau ME et Envoyer gardent leurs propres contrôles natifs.

### Conteneurs vérifiés

L’inventaire des ressources `assets/*/blockstates` des JAR et le catalogue EMI local ont permis de vérifier les familles suivantes.

- Functional Storage 1.2.14 et ses extensions Rubber Drawers 1.1 et Thermal Drawers 1.0 utilisent le namespace `functionalstorage`. Les variantes de bois, `framed`, `rubber`, `treated` et `rubberwood` couvrent les suffixes `_1`, `_2` et `_4`. Les quatre formes compactantes partagent une réserve entre leurs conversions. Plusieurs formes visibles à la fois restent hors allocation (`ineligible=shared_forms`).
- Sophisticated Storage 1.4.23.1468 expose Chest, Barrel, Shulker Box et les quatre valeurs de Limited Barrel, du modèle de base au Netherite. Les noms réels incluent `limited_barrel_1` et `limited_iron_barrel_4`. Les six modèles posés de Sophisticated Backpacks 3.24.21.1515 sont distincts du sac porté.
- Vanilla couvre Chest, Trapped Chest, Barrel et Shulker Boxes. Les contrôleurs, extensions, connecteurs, accès distants, Ender Drawers, Armory Cabinets et inventaires de machines restent hors du total physique. Les Fluid Drawers, cellules et seaux ne produisent aucun volume déduit d’un simple ID d’objet. Une cuve observée est exprimée en mB.
- Une vue ME n’entre dans l’indice qu’avec droits de nœud confirmés et trame exploitable. Le script serveur 15 distingue `stock_fluides` et signale les IDs écartés dans `stock_ambigu`. Une ancienne clé ME non typée ne confirme aucun volume de fluide.

Une trame tronquée, des jumeaux contradictoires ou les droits incertains d’une moitié ne donnent aucun stock utilisable sur le conteneur concerné. Une mémoire dont l’horloge est en avance ne remplace jamais une observation actuelle. Voir la [projection MCP](../../monifactory_assistant/mcp_server/stock.py), les [limites](../mcp/architecture.md) et les contrôles `tests.test_mcp_stock_v2`, `tests.test_mcp_server.ScopeTests`, `tests.test_production_knowledge` et `tests.test_production_stock_matrix`.
