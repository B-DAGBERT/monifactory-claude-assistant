# Recettes, patterns AE2 et production

Ces outils lisent les relevés déjà publiés par le jeu. Ils ne demandent aucune
capture, n’attestent aucun retrait et ne modifient ni la sélection EMI ni les
autocrafts. Le catalogue local peut servir hors connexion. Les stocks, les
machines et les patterns nécessitent une portée reconnue par le lecteur MCP.

## Trouver une recette

Passer les arguments suivants à `recipes` pour rechercher un nom anglais,
vérifier le contenu visible d’un tag ou comparer les voies pour 1 000 objets.

```json
{ "item": "Exquisite Diamond" }
```

```json
{ "item": "#gtceu:circuits/hv" }
```

```json
{ "item": "ae2:cell_component_16k", "quantity": 1000, "sort": "time", "detail": "detailed" }
```

`item` accepte aussi un ID de recette. Chaque résultat donne la catégorie, le
tier nominal, les ticks, la puissance de recette, les entrées, les sorties et les
postes observés. `quantity` est une cible finale. Si des unités sont déjà visibles
dans le stock indicatif, seules les autres restent à fabriquer. `unconfirmed`
indique la part des besoins que le relevé ne couvre pas. Aucun manque physique
n’est déduit d’un conteneur inconnu.

| `sort`     | Priorité                                                                     |
| ---------- | ---------------------------------------------------------------------------- |
| `stock`    | Sortie garantie, couverture des besoins et compatibilité des postes          |
| `time`     | Durée nominale du lot, si connue                                             |
| `energy`   | EU du lot, si connus                                                         |
| `cost`     | Sortie garantie puis nombre d’objets consommés, puis mB identifiés           |
| `machines` | Poste compatible, puis conditions inconnues, bloquantes ou poste à confirmer |
| `yield`    | Quantité moyenne produite par opération                                      |

Le coût ne pondère ni la rareté ni la valeur des objets. Les temps utilisent
20 ticks par seconde, avant overclock. Les pourcentages de l’ancien export EMI
sont arrondis. Une sortie à 5 % donne en moyenne 0,05 unité par opération pour
une pile de taille 1. Elle ne contribue jamais à la quantité garantie, même si
un affichage arrondi indique 100 %. Pour une cible uniquement probabiliste,
`batches` est inconnu et les besoins décrivent un lot.

## Comparer les routes en V2

`readiness_counts` dénombre les résultats analysés avant pagination. Chaque
`readiness` qualifie une route pour **la quantité demandée**.

| Valeur                | Sens                                                                                                                                          |
| --------------------- | --------------------------------------------------------------------------------------------------------------------------------------------- |
| `covered_target`      | Le stock indicatif couvre déjà la cible.                                                                                                      |
| `probabilistic`       | Aucune quantité garantie par lot.                                                                                                             |
| `machine_unconfirmed` | La couverture ne confirme aucun poste du type demandé.                                                                                        |
| `conditions`          | Une condition du meilleur poste reste à confirmer ou bloque cette recette.                                                                    |
| `missing_inputs`      | Le relevé ne couvre pas toutes les entrées.                                                                                                   |
| `candidate`           | Entrées couvertes par ID et aucune incompatibilité détectée. Confirmer le transfert, les variantes, les conditions natives et l’alimentation. |

Une entrée précise indique `stock_seen` avant affectation, `covered` pour sa
part du lot et `unconfirmed` pour le solde. Une entrée par tag liste des
alternatives. Une même quantité ne couvre pas deux entrées concurrentes.
Les outils et catalyseurs réutilisables sont requis une fois. Le réglage du
circuit relève de la machine quand EMI donne sa configuration. Le tri par
stock place les recyclages sans poste confirmé ou bloqués après les voies
de fabrication ordinaires. Pour privilégier les équipements, utiliser
`sort=machines`.

`best_machine` donne un poste du type compatible, ses coordonnées, son tier,
ses obstacles constatés dans `blockers` et les vérifications manquantes dans
`unknown`. Comparer ces informations à `missing_inputs` même si le premier
obstacle concerne une machine. Une structure non formée ou un tier
insuffisant sort du décompte `machines_seen`. Une désactivation, un mode
incompatible et un circuit incorrect restent visibles sur le poste.

Pour une Electric Blast Furnace, le calcul réutilise la règle de température
des [multiblocs](energie.md) avec le voltage de recette du contrôleur.
Une bobine à 2 800 K et un tier de recette EV donnent par exemple un
`max_recipe_kelvin` estimé de 3 000 K. L’overclock seul ne suffit pas.
La Cleanroom peut renseigner `room` sur un poste si la salle est formée et
le receveur explicitement listé dans la trame. Une contradiction entre le
pourcentage et le drapeau natif, ou plusieurs salles revendiquant ce même
poste, rendent cette condition inconnue.

Les [règles de stock](../fonctionnalites/stock-local.md#diagnostic-mcp)
s’appliquent également à `production`. Vérifier ces comparaisons avec
`python -m unittest -v tests.test_mcp_stock_v2 tests.test_mcp_recipes`.

## Vérifier une carte AE2 en V3.2

Consulter d’abord [la couverture et les variantes](outils.md#v32--couverture-ae2). Les producteurs au format 2 acceptent au plus 256 alternatives par entrée et 512 par occurrence. Un dépassement écarte le pattern entier. La vue `analysis` présente au plus douze choix par entrée. Le mode `variants` donne accès aux autres choix publiés. Le planificateur garde son budget propre de 256 choix pour le parcours. La possibilité d’un remplacement dépend de la recette et de la configuration de la carte.

Un [autocraft observé](autocrafts-v32.md) peut avoir déjà réservé une partie des ingrédients. La simulation de `patterns` estime les besoins d’une nouvelle commande. Un déficit calculé ne suffit donc pas à expliquer le blocage de la commande observée.

### Circuits universels

Le client 24 raccourcit certaines listes EMI à trois choix dans `decrireIngredient`. La requête `recipes` sur un tag tel que `#gtceu:circuits/mv` peut omettre `kubejs:mv_universal_circuit`. Le serveur MCP vérifie séparément l’empreinte de `kubejs/startup_scripts/registry/item_registry.js` dans le pack local. Cette version déclare les Universal Circuits de ULV à UEV. Le fichier est surveillé et son contenu n’est jamais exécuté par le MCP.

- `universal_candidate` indique l’objet déclaré par ce registre et `visible_in_emi_export` sa présence effective dans la liste exportée. La valeur peut apparaître pour le tag ou sur la ligne d’entrée de la recette. Elle ne modifie ni le coût ni les stocks affectés au calcul.
- Dans `patterns` en mode `analysis`, `circuit_review` compare l’entrée d’un Crafting Pattern à la recette identifiée. Il faut une sortie et une quantité concordantes, un tag de tier connu et des choix attribuables à ce tag. Une entrée fixe explicitement requise par la recette ne doit pas être remplacée. Un Processing Pattern ou un circuit programmé ne bénéficie d’aucune substitution implicite.
- `visible_in_pattern` indique si le circuit universel figure dans les alternatives observées. `verify_universal_circuit` invite à vérifier une carte qui ne le montre pas. Comparer les substitutions activées et le tag du serveur. L’absence de diagnostic ne garantit rien sur une carte omise ou ambiguë.

Voir les [tests de correspondance et de révocation](../../tests/test_mcp_v32_circuits.py).

## Diagnostiquer une machine IDLE ou un pattern

Pour le bloc visé et le groupe qui l’entoure, utiliser `machines`.

```json
{ "mode": "group", "item": "ae2:cell_component_16k", "radius": 8 }
```

Sans produit précisé, une machine IDLE est rapprochée des recettes utilisant les
entrées visibles. Sans entrée visible ni produit, aucun candidat n’est imposé.
Chaque ligne distingue les quantités trouvées, les variantes EMI, le type de
machine, le tier et les conditions connues. Une condition Cleanroom requise
n’indique pas à elle seule une Cleanroom défaillante.

Utiliser ensuite `patterns` pour rechercher les fournisseurs et les dépendances
du produit. Sans filtre, les types de machines suspects viennent en premier.

```json
{ "item": "ae2:cell_component_16k", "detail": "detailed" }
```

Le contrôle utilise `PatternCheck` et compare les entrées et les sorties
observées avec les recettes candidates, indépendamment de la machine associée.
`machine_mismatch` signale une incompatibilité avec l’icône du groupe du
Pattern Provider. Vérifier la connexion physique à sa position avant toute
intervention. Plusieurs patterns du même produit peuvent être volontaires.
Les graphes de dépendances restent séparés par réseau, à huit niveaux et
80 relations au maximum. Une boucle possible peut avoir une alternative.
Les stocks de substitution ne sont pas cumulés entre réseaux.

`crafting_cpus` indique les CPU accessibles et, si disponibles, les quantités
et la progression de leurs jobs. En présence du filtre, seuls les jobs de ce
produit sont listés. La liste présente au maximum 16 CPU, ceux qui travaillent
en premier. `cpus_partial` signale une collecte incomplète ou indisponible.
Un ancien relevé sans CPU donne `cpus_seen: null`. Les échantillons incohérents
avec la période de capture sont écartés. Un seul relevé ne permet pas de dater
un blocage. Les files d’attente internes et les livraisons restent inconnues.

### Cas B reproduit sur données synthétiques

Trois EV Circuit Assemblers reçoivent chacun deux 4k ME Storage Components,
deux Glass, un Engineering Processor, un `gtceu:micro_processor_assembly` et
144 mB de Polyethylene. Les IDs et quantités correspondent à la recette
`kubejs:assembler/ae2/16k_storage_assembler`. Le microprocesseur figure dans
`#gtceu:circuits/hv`. La recette demande un Assembler classique et une
Cleanroom, avec 200 ticks à 240 EU/t. Augmenter l’alimentation ne rendrait pas
le Circuit Assembler compatible. Seul un relevé AE2 peut associer le problème
à un fournisseur particulier.

## Examiner une chaîne

```json
{ "item": "gtceu:exquisite_diamond_gem", "quantity": 624, "detail": "normal" }
```

`production` réutilise le choix des branches de `CraftTree` et le calcul des
allocations de `production.planner.plan`. Les observations distinguent le plan
conditionnel (`conditional_plan`), la cible déjà vue (`stock_seen`) et les derniers
cycles des machines (`last_machine_recipe`). Le champ `material_plan` décrit
uniquement la résolution des quantités sous ces hypothèses. Le plan ne remplace
pas un calcul Production attesté par le client. Les stocks sont des indices par
ID. Les masques, la fraîcheur et les recouvrements ME sont contrôlés en amont.

La projection utilise au plus 40 recettes candidates par produit, 600 produits
dans l’estimation des coûts, 64 étapes et dix niveaux. Les cycles non résolus,
les branches sans membres de tag et les produits uniquement probabilistes
restent à vérifier. `chain_truncated`, `excluded`, `issues` et `unconfirmed`
rendent ces limites visibles. Une recette ancienne avec des variantes NBT ou
des conditions manquantes ne démontre jamais la faisabilité native.

Pour un dernier cycle GT, la durée et les sorties du relevé comprennent déjà
les parallèles et les overclocks. Un cycle IDLE n’atteste aucun débit actuel.
Les postes compatibles et leurs catalyseurs visibles sont indiqués séparément.
La charge dominante regroupe les étapes partageant les mêmes postes. Le gain
d’un poste supplémentaire est théorique et local, sous alimentation constante.
Il ne s’agit pas d’une mesure de cadence soutenue.

### Cas E reproduit sur données synthétiques

Avec 3 328 Diamond Dust et 832 Industrial TNT, 832 opérations d’Implosion
Compressor donnent 2 496 Diamonds. Deux passages au Laser Engraver donnent
1 248 Flawless Diamonds puis 624 Exquisite Diamonds, sous réserve d’une
lentille blanche compatible et des autres conditions. Un seul exemplaire de la
lentille suffit pour des étapes successives sur le même poste. Un Sifter peut
également fournir des Exquisite Diamonds par tirage. `conditional_yields` décrit
les rendements de branches isolées, toutes les autres entrées supposées
fournies. Ne pas additionner ces résultats.

## Sources et vérification

Le serveur étend `game.recipes.RecipeIndex` sans publier de copie texte.
Il vérifie le groupe actif, les générations et les effectifs du manifeste
`recettes_info.json`. Les parties actives et `machines_recettes.txt` sont
surveillées. Une modification invalide l’index. Un fichier lié ou anormalement
volumineux est refusé. Les détails GT peuvent ajouter catalyseurs, conditions,
fluides, circuit, température et ampérage. La capture n’expose aucun texte NBT,
nom personnalisé de fournisseur ou commande du jeu.

Sur les anciens exports sans détails, deux règles sont conditionnées à la fois
par la signature de recette et par l’empreinte SHA-256 exacte du fichier du
pack. Les Storage Assemblers utilisent la condition du script KubeJS
`server_scripts/mods/AE2.js`. Les gravures de gemmes utilisent la lentille
`#forge:lenses/white` de `MaterialRecipeHandler` dans GTCEu 7.5.3. Ce sont des
indices locaux signalés par `inferred_from`. Un pack distant peut avoir été
modifié. Si l’empreinte diffère, ces compléments sont désactivés.

Exécuter les contrôles ciblés depuis la racine du dépôt.

```sh
python -m unittest tests.test_mcp_recipes
```

Voir aussi [EMI](../fonctionnalites/emi.md),
[Production](../fonctionnalites/production-projets.md) et
[Réseau ME](../fonctionnalites/reseau-me.md).

## Vérifier les quantités en V3

Pour contrôler si huit RAM suffisent au calcul d’un lot, commencer par `stock`.

```json
{ "item": "gtceu:ram_chip", "quantity": 8, "detail": "detailed" }
```

Sans filtre de source ni de position, un ID exact expose les grandeurs suivantes.

| Champ                                    | Interprétation                                                                                                                                                                                                           |
| ---------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `observations`                           | Quantités par source, avec unité, date et exclusion lorsqu’elles sont connues. Dans `source=personal`, `backpack_included` fait déjà partie du total.                                                                    |
| `physically_unique`                      | Quantité par ID dans une seule vue physique dédupliquée exploitable. Inconnue si plusieurs vues peuvent désigner les mêmes unités ou si seule une grille ME est disponible.                                              |
| `observed_bounds`                        | Borne basse et borne haute de l’union des vues admissibles, uniquement si leurs unités sont connues et concordantes. Ces bornes supposent le stock stable pendant les relevés. Elles ne couvrent que les vues observées. |
| `available_for_calculation`              | Indice conditionnel V2 `planning_hint` utilisé pour comparer les recettes. Un transfert entre deux dates ou une variante NBT peut l’invalider.                                                                           |
| `production_observed`                    | Projection prudente du moteur commun de Production, avec priorité aux poches en l’absence de révision de transfert commune.                                                                                              |
| `reserved`, `unreserved`, `transferable` | Inconnus tant que les réservations, les variantes et les droits de transfert ne sont pas attestés sur la même révision.                                                                                                  |

Exemple synthétique avec 10 objets portés dont 3 dans un backpack, un Double Chest
contenant 3 328 objets et deux grilles ME typées qui en voient 3 328 et 500.
Les moitiés du coffre comptent une seule fois. La borne basse vaut 3 328, la
haute 7 166 si les quatre vues sont indépendantes. Le plan retient 3 328 et
laisse 672 objets à confirmer pour une demande de 4 000. Le contenu des
machines et les anciennes observations restent séparés. Une clé de pattern
ne s’ajoute jamais au cache ME de sa grille. Une ancienne grille sans unités
peut fournir un indice par ID, sans établir de volume en mB ni de borne physique.
Le serveur ne devine jamais le volume d’une cellule ou d’un drum à partir du nom.

Pour vérifier le rendement du lot et les outils, interroger `recipes`.

```json
{ "item": "gtceu:flawless_diamond_gem", "quantity": 4, "detail": "detailed" }
```

Lire `condition_matches`, `idle_matches`, `equipped_matches` et le détail du
meilleur poste. Ces compteurs dépendent des conditions publiées. Ils ne
garantissent ni la commande du poste ni son alimentation. Une lentille
compatible déjà observée dans le poste retenu couvre la ligne
`already_equipped`. Elle ne rejoint jamais le stock général. Pour les tags
concurrents, l’affectation des variantes préserve les quantités déjà couvertes
et cherche les échanges possibles dans une limite de 32 768 visites par
comparaison. `allocation_partial` signale la limite. Le choix de variantes
pour un arbre entier reste celui d’une branche conditionnelle.

`yields` agrège les lignes par ID de sortie. `minimum` exclut les sorties
aléatoires et `mean` utilise les probabilités arrondies de l’export. Le calcul
porte sur `batches` opérations ou sur un seul lot si la cible est uniquement
probabiliste. Une recette qui consomme puis rend la cible indique
`startup_required` et `net_per_batch`. Avec une amorce et deux sorties
garanties pour une unité consommée, il faut deux cycles pour passer
d’une à trois unités. `recycled_from_batches` décrit les réutilisations internes.
Une boucle sans gain garanti ne fournit pas de nouvelle unité.

### Coût d’une extension

Le calcul de [coût matériel](../../monifactory_assistant/mcp_server/investment.py)
réunit tous les postes d’une solution dans une seule demande au planificateur
de Production. Les deux étapes qui emploient un même type de machine partagent
le même stock. `gross` regroupe les postes demandés, `covered` ceux déjà
affectés sur stock et `remaining` le nombre encore à obtenir. Toutes ces
quantités sont en objets. `materials` regroupe les apports externes sur
la branche choisie, y compris les manques. `unconfirmed` indique le solde
après l’affectation unique des postes, des composants et des intermédiaires.
Les objets et les fluides conservent leurs unités. `steps` donne les recettes
et nombres de lots. Le coût exclut la pose et le raccordement. Comparer les
effectifs `*_count` aux listes rendues, en tenant compte de `details_limited`
et des plafonds de l’enveloppe.

### Contrôler une génération EMI

Le manifeste seul annonce un nombre de lignes. Après indexation,
`catalog.generation_verified` confirme la concordance des fragments de
version 3 et du manifeste. `generation_complete` exige aussi un nombre de
lignes conforme, zéro échec déclaré et aucune ligne écartée pour son format
ou sa taille. `complete` exige en plus des compléments disponibles sans
erreur déclarée et des identifiants univoques. Une génération entière peut
donc contenir plusieurs variantes d’un même ID. `ambiguous_ids` compte ces
conflits, écartés du calcul. Les valeurs d’une ancienne génération restent
historiques. Aucun de ces indicateurs ne confirme le pack distant actuel.

Pendant un export, le groupe publié reste lisible tant que son manifeste et
ses fragments restent valides. Une bascule vers des fragments absents, mélangés,
illisibles ou des compléments sans ligne correspondante invalide l’index.
La requête suivante réessaie sans restaurer de fichiers.

Rejouer les tests des [quantités V3](../../tests/test_mcp_v3_materials.py)
avec `python -m unittest -v tests.test_mcp_v3_materials tests.test_mcp_stock_v2 tests.test_mcp_recipes`.
Le contrôle indépendant des variantes couvre les 74 088 combinaisons de
trois choix non vides parmi trois ID, de besoins de 1 à 2 par entrée et de
stocks de 0 à 2 par ID.

## Mesures des lots 3, 5 et 8

Mesures locales sur Mac, sous charge, avant pagination, validation du protocole
et sérialisation MCP. L’essai a rejoué 502 machines et 814 patterns en mémoire
avec 3 328 Diamond Dust synthétiques et une cible de 1 000 objets. Ces chiffres
ne décrivent pas une partie en direct. Le catalogue EMI local comportait
134 540 lignes dans neuf parties, sans complément natif. Le test de diagnostic
B utilisait le contenu synthétique d’une machine sans préciser le produit.

| Opération                                                    | Répétitions | p50 en ms | p95 en ms |
| ------------------------------------------------------------ | ----------: | --------: | --------: |
| Construction de l’index historique, sans écriture de fichier |          10 |    854,93 |  2 014,57 |
| Construction de l’index MCP, y compris les entrées inversées |          10 |  1 479,64 |  4 792,82 |
| Recettes du 16k ME Storage Component                         |          20 |      5,25 |     23,14 |
| Diagnostic de la machine du cas B                            |          20 |     10,19 |     32,67 |
| Patterns du 16k ME Storage Component                         |          20 |     20,20 |     56,02 |
| Contrôle des 814 patterns                                    |          20 |    119,41 |    293,13 |
| Plan Exquisite Diamond                                       |          20 |     96,39 |    245,12 |
| Plan 16k ME Storage Component                                |          20 |     88,74 |    168,12 |
| Plan Titanium Ingot                                          |          20 |    101,95 |    548,36 |

Chaque construction a utilisé un index neuf sans purge du cache disque du
système. Les autres lignes ont réutilisé l’index après un premier appel
d’échauffement avec contrôle de révision à chaque appel. Les plans sont
partiels, celui du 16k a atteint la limite de 64 étapes. La construction initiale
est plus lente que la lecture historique. Les résultats à chaud ne comprennent
pas ce délai.

## Chaîne installée et diagnostics IV en V2

`installed_line` décrit les postes en marche pour la cible, même si les réserves couvrent la demande du plan. `audit` détaillé recherche plusieurs chaînes. Les quantités natives complètes prennent la priorité. Un complément EMI exige l’identifiant exact, des données concordantes et une multiplicité compatible. Les marqueurs de dimension des Gas Collectors ne sont jamais traités comme des ingrédients à fournir. La projection ne fabrique pas d’air dans une dimension non vérifiée.

Les postes de même recette et durée s’additionnent. Chaque débit se convertit en unités finales par minute à 20 TPS. Le minimum des étapes et des fournisseurs identifiés fixe le plafond conditionnel. `extra_station_gain_per_min` teste le gain isolé. L’égalité de plusieurs goulots explique un gain nul. La présence d’un fournisseur ne prouve aucun transfert.

Pour le démarrage IV, l’audit privilégie le Mixer puis le refroidissement du lingot chaud quand les récupérations et remises en forme ne sont pas alimentées. Une alternative déjà couverte garde sa priorité. Les circuits sont des alternatives du tag. Le choix n’effectue aucune réservation entre étapes. Rejouer `tests.test_mcp_v2.InstalledLines` et `tests.test_mcp_v2.Diagnosis`.

## Recyclage et disponibilité des postes

Dans GTCEu 7.5.3, `RecyclingRecipes` utilise le type de machine ordinaire et une catégorie EMI distincte pour Macerator, Extractor et Arc Furnace. La compatibilité avec un type natif différent de la catégorie exige à la fois la catégorie connue, le préfixe de recette du bon type, un bloc listé dans le catalogue et le mode natif correspondant. Un mode actif différent reste un obstacle. Une simple terminaison `_recycling` ne suffit pas.

Pour une poussière, le tri par stock préfère, à couverture et compatibilité égales, une forme simple du matériau à la destruction d’un autre objet. `recycling_input=material_form` signale cette correspondance. `review` exige d’examiner l’objet sacrifié. Le classement ne décide jamais de consommer un moule ou une pièce. La projection Production continue d’écarter le recyclage automatique. À obstacles et conditions inconnues égaux, un poste IDLE ou déjà sur la recette demandée est préféré à un poste occupé par une autre recette. Voir `tests.test_mcp_stock_v2.InstalledRoutes`.

Le broyage de minerai s’affiche dans EMI sous `gtceu:ore_crushing`. Le lecteur le rapproche du type natif `gtceu:macerator` si le préfixe de recette, le bloc du catalogue et le mode de la machine concordent. Cette correspondance ne classe pas la recette en recyclage. Voir le [test de broyage](../../tests/test_mcp_v31_ore_crushing.py).

## Mobiliser une quantité avec le lecteur 3.1

- `stock` distingue les sacs inclus dans le total Forge et les poches de la même trame. Une même grille identifiée compte une fois. Les contrôleurs et autres vues susceptibles de dupliquer un stockage portent une réserve explicite. Pour une quantité demandée Q et des bornes d’union L et H, `unconfirmed_bounds` va de max(0, Q − H) à max(0, Q − L). Les bornes supposent le stock stable. En cas d’unités incompatibles, consulter `observed_bounds_by_unit`. Les étiquettes, réservations et droits de déplacement absents ne sont pas déduits.
- `recipes` calcule `stock_batches_for_request`, `stock_net_output` et `stock_output_unit` quand les entrées sont connues. Le nombre de lots est borné par la demande, hors rendement aléatoire. Le calcul commun réaffecte les options de tags à chaque essai, dans la limite de 256 options et 24 essais. Une amorce de la cible reste nécessaire au premier cycle. Les moules et autres outils réutilisables sont nécessaires une fois. `returned_inputs_not_credited` liste les autres retours dont la réutilisation n’est pas acquise.
- `production` borne les anneaux simples à lot constant par le temps de tour et le nombre de lots amorcés. La consommation nette de support tient compte des pertes. Un même support ne peut être présent à deux étapes du tour à la fois. Une boucle complexe ou une variante indécidable limite l’analyse. Comparer `simulation.fewer_stations`, le panier principal, leurs amorces, leurs besoins par minute et leurs limites électriques. Ne jamais additionner deux simulations.
- `patterns` peut s’appuyer sur un zéro explicite du compteur exact et complet de la bonne grille. Vérifier `first_gap.stock_basis` et le chemin. Une autre grille, une clé absente ou un CPU contradictoire ne lèvent aucune incertitude sur une commande réelle.
- Avec `mining`, préciser `intent=obtain` pour examiner le stock même sans journal de filons. Pour une demande de minage, exiger un scan du minerai correspondant et vérifier date et dimension.

Voir les contrôles de [mobilisation](../../tests/test_mcp_v3_mobilisable.py), de [recyclage](../../tests/test_mcp_v3_recycling.py) et de [reprise](../../tests/test_mcp_v3_reprise.py).

## Production et grilles partielles avec le serveur 16

- Sur une ligne au repos, `production_graph.idle_candidates` propose des voies EMI et leurs besoins pour la cadence visée. L’examen s’arrête à 256 recettes candidates et 32 768 couples recette et poste. Un poste compatible peut servir plusieurs voies. Aucun débit actuel ne découle de sa présence.
- `production_graph.chance_output` estime la moyenne des coproduits à 20 TPS pour les cycles publiés en marche. La probabilité est celle du relevé. Un bonus éventuel de tier reste à vérifier. Les piles garanties d’un même cycle s’additionnent. Un poste atteint depuis deux coproduits ne compte qu’une fois. Le graphe traite les embranchements que la chaîne linéaire ne peut pas représenter.
- `patterns` s’arrête à 80 patterns, huit niveaux et 256 choix d’ingrédients. Avec un seul pattern visible, une sortie principale unique et jusqu’à 16 entrées sans variante, `direct_requirements` en détail indique le nombre de lots et les quantités brutes. Seule une grille complète avec un stock direct cohérent et suffisant peut alors éviter le calcul des sous-recettes. Le code `plan_limit` conserve le manque inconnu.
- Exemple synthétique pour quatre sorties avec trois unités par lot, deux composants et 144 mB par lot. Les deux lots exigent quatre composants et 288 mB. L’absence de total autorisé laisse le stock et le manque indéterminés.

### Tester une alimentation séparée

Quand deux ateliers produisent le même fluide, leurs recettes seules ne disent pas lequel alimente la ligne. Par défaut, `production` signale `alternative_recipes`. Si la ressource ambiguë est un intrant, on peut tester une hypothèse chiffrée avec [l’exemple de cadence](outils.md#dimensionner-une-ligne), en déclarant `{"item":"test:water","unit":"mB","per_min":10000,"priority_per_min":2000,"buffer":6000,"external":true}` dans `supplies`.

À 100 mB par objet, les 8 000 mB/min libres plafonnent la ligne à 80 objets/min. À 120 objets/min, la réserve de 6 000 mB couvre le déficit de 4 000 mB/min pendant 90 secondes. Le modèle suppose la livraison de l’apport externe. Il n’ajoute aucune production locale à cette quantité. Pour réexaminer les fournisseurs, retirer `external` et relever les cycles et les raccordements.
