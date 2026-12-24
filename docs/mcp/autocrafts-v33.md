# Pourquoi mon autocraft attend-il ?

Demander « Pourquoi mon craft est bloqué ? » Le lecteur V3.3 cherche d’abord les tâches en cours, les retours attendus et les machines qui peuvent les produire. Il propose un contrôle concret. Il ne lance, ne reprend et n’annule aucune commande.

## Démarrer le diagnostic

1. Vérifier `game_status`, la connexion, les versions et l’âge du relevé ME. Pour lire les trois compteurs, il faut le [script dédié 19](installation.md#migration-v3-du-lecteur-local), le client 24 et un processus MCP 3.3. Une tâche déjà active permet de vérifier `readiness.crafting_status_seen`. Ce nombre compte les CPU dont des lignes ont été lues, même partielles.
2. Appeler `patterns` avec `{"mode":"diagnosis","detail":"summary"}`. Chaque ligne `type=cpu` donne la position du CPU, le produit final, l’état, le composant à examiner en premier dans `focus` et le prochain contrôle dans `next_check`.
3. Détailler un CPU par sa position ou filtrer par identifiant. Le produit final va dans `item`. Le composant recherché va dans `component`. Les filtres se combinent. Les lignes `type=component` restent rattachées au CPU par `position` et `grid`. Pour la suite, transmettre `next_cursor` dans `cursor` avec les mêmes filtres et le même niveau de détail.
4. Si la tâche existe toujours, comparer les [relevés automatiques](autocrafts-v32.md#cadence-en-jeu) dans la même connexion. Garder l’assistant actif près d’un nœud autorisé et le processus MCP actif. Avec `shared.93` chargé, les demandes sont espacées de 60 s au repos et de 30 s après détection d’un CPU occupé, y compris dans un menu hors pause. Une mesure peut être retardée.

Exemple de recherche sur des identifiants fictifs de tâche et des positions de test.

```json
{
  "mode": "diagnosis",
  "detail": "detailed",
  "position": [6, 64, 2],
  "item": "ae2:cell_component_16k",
  "component": "ae2:cell_component_4k"
}
```

`jobs` conserve la liste des CPU, y compris les CPU libres, et un résumé des compteurs. `diagnosis` cible les CPU occupés et les difficultés de rangement. Aucun de ces modes ne demande le catalogue EMI. Pour chiffrer une nouvelle commande, utiliser `analysis` avec `item` et `quantity`.

## Lire Crafting Status

Les trois compteurs viennent de la même logique AE2. Une ligne porte un identifiant simple et son unité `item` ou `mB`.

| Champ     | Mesure                                                               | Interprétation                                                                                               |
| --------- | -------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------ |
| `stored`  | Quantité présente dans la réserve du CPU                             | Elle reste affectée à la tâche. Ne jamais l’ajouter au stock ME libre.                                       |
| `active`  | Quantité lancée dont le CPU attend le retour                         | Une recette longue peut maintenir cette valeur. Le même retour dans `job.waiting` est compté une seule fois. |
| `pending` | Quantité de sorties que les étapes restant à lancer doivent produire | Une valeur positive ne désigne pas nécessairement l’entrée manquante.                                        |

Un zéro explicite porte sur cette clé et ce compteur. `null` indique une lecture impossible. Une clé absente, une variante possible et une entrée avec NBT écartée ne prouvent aucun manque. `counts_partial` signale les limites du relevé. Les valeurs contradictoires pour un même retour sont écartées.

Sur une sortie en attente, `candidate_batch` détaille jusqu’à huit entrées non ambiguës d’une fabrication quand un seul pattern visible de la grille a cette sortie principale. `gap_in_cpu` compare la quantité par fabrication et la réserve observée. Par exemple, pour deux 4k dans le pattern et un 4k réservé, l’écart est de un. Si un 4k est déjà en cours, contrôler son retour avant toute nouvelle fabrication. La recette choisie par AE2, le manque global et les quantités à commander restent inconnus.

## Quel contrôle faire ?

| Signal                                                       | Contrôle conseillé                                                                                                                                                  |
| ------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `advancing`, `components_changed`                            | Le compteur global avance ou les composants changent. Suivre la prochaine mesure.                                                                                   |
| `processing`                                                 | Une machine voisine travaille et sa dernière recette indique cette sortie. Vérifier la fin du cycle.                                                                |
| `suspended`, `inactive`, `storage`                           | Vérifier une suspension volontaire dans Crafting Status, la connexion du CPU ou la place pour ses restes.                                                           |
| `pending_inputs`, `pending`                                  | Examiner les entrées, les variantes, les étapes antérieures et les providers disponibles.                                                                           |
| `machine_energy_input`, `machine_output`, `machine_disabled` | Sur la machine indiquée, vérifier respectivement l’alimentation EU, la place en sortie ou la commande redstone. Les autres motifs sont détaillés dans `next_check`. |
| `machine_stopped`                                            | Au cours d’une attente comparable, la machine candidate est passée de `WORKING` à un autre état. Vérifier une fin de lot normale, l’extraction et le retour.        |
| `return_path`                                                | La quantité `output_amount` se trouve dans une sortie physique observée. Vérifier le bus ou la cuve, l’extraction, les filtres et le réseau de destination.         |
| `return_wait`, `plateau`                                     | Contrôler le provider puis la machine et la réinsertion. Un plateau de 60 s permet de prioriser un contrôle, même si la recette peut durer davantage.               |

`routes.providers` présente au plus quatre providers visibles sur la même grille et dans la même unité. Pour un processing, le lecteur examine les six faces et retient jusqu’à deux machines GregTech adjacentes par provider. `matches_icon` compare le bloc à l’icône du groupe. `last_recipe` est la dernière recette connue. Seuls les inventaires directionnels permettent de situer physiquement un objet ou un fluide. Un état distant de plus de 15 s du relevé CPU ou contredit par le voisinage ne déclenche pas de recommandation ciblée.

Un sous-réseau, une Interface, des tuyaux ou un multibloc peuvent éloigner la vraie machine. `routing_confirmed`, `blocked` et `delivered` restent inconnus. La disparition d’une tâche peut signifier une livraison, une annulation ou une perte de visibilité. Un provider exclu conserve son invisibilité et laisse les autres utilisables.

## Distinguer une recette lente d’un arrêt

`trend.unchanged_ms` suit le compteur brut. `trend.plateau_ms` suit les intervalles comparables sans progression, suspension ni changement détecté des composants. `trend.episodes` conserve jusqu’à quatre épisodes récents sur au plus vingt relevés consécutifs de la dernière heure. La reprise, le changement de couverture et la suspension sont distingués. Une horloge AE2 figée exige des identités continues, un compteur identique et, aux deux extrémités, une suspension ou un plan complet en attente sans retour actif. Voir les [règles de continuité](autocrafts-v32.md#comparer-deux-relevés).

`return_unchanged_ms` mesure depuis combien de temps une même quantité est attendue pour une clé et une unité aux instants observés. Des arrivées et de nouveaux lancements entre deux mesures restent possibles. `recent_activity` rapproche cette attente de la dernière minute de voisinage. Il faut une même machine identifiée sur au moins deux mesures consécutives, sans trou supérieur à 7,5 s. Jusqu’à 48 emplacements sont suivis par mesure. Le lecteur ne reconstruit pas les intervalles manquants.

## Couverture et anciennes versions

Le script 19 limite le détail à 32 clés simples par CPU. Les retours passent en premier. Le parcours du plan est limité à 32 tâches, huit sorties par tâche et 32 variantes d’entrée cumulées. En cas de coût excessif ou de trame trop grande, le relevé peut perdre des lignes ou ce détail entier. Le lecteur examine jusqu’à 64 CPU et 64 recherches de trajets par requête. Si `routes_skipped` est positif, filtrer la requête avant de paginer.

Le serveur 18 et les anciennes versions restent lisibles selon les champs fournis. Sur 17 et 18, les attentes courtes peuvent manquer sous Rhino. En solo, `shared.93` conserve le format antérieur. Si le seul indice est le produit final, `target_only` l’indique. Aucun compteur interne n’est extrapolé.

La [qualification](qualification-v3.md) sépare les essais sur données synthétiques, sur copie Forge et en partie réelle.
