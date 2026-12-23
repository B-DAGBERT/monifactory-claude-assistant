# Électricité GregTech, multiblocs et Cleanroom

Les outils `power` et `multiblocks` travaillent en lecture seule sur le même relevé
`base.json`. Le service contrôle la session, la dimension, la fraîcheur et les
protections avant l'analyse. Une entrée `anc` de la mémoire historique ne rejoint
jamais le graphe. Le serveur complémentaire KubeJS fournit les mesures les plus
riches. Sur une ancienne version, une Diode peut apparaître sans son réglage.

## Interroger la bonne branche

Demander d'abord à `game_status` la position réellement visée. Donner les trois
coordonnées du bloc à `power`. Omettre `position` pour faire le tour des réseaux
observés. Les exemples ci-dessous utilisent les coordonnées synthétiques des
[tests](../../tests/test_mcp_power.py).

Pour une machine reliée à une EV Diode, commencer par cette requête `power`.

```json
{ "position": [3, 1, 0], "detail": "normal" }
```

Dans la réponse, lire les observations dans cet ordre.

1. `branch` étudie la distribution locale en supposant ses premiers émetteurs alimentés.
   Une Diode ou un Transformer ciblé donne son côté aval.
2. `network` vérifie les contraintes communes en amont et les branches parallèles.
   Si le sous-réseau est identique au réseau entier, seul ce bilan est nécessaire.
3. `path` décrit une route courte par source. Un groupe de câbles indique
   `from`, `to`, sa longueur, le plus faible calibre et la perte par ampère.
   Le niveau normal montre deux sources au maximum, le niveau détaillé seize.
4. Le niveau `detailed` donne également les voisins amont et aval de chaque bloc.
   Suivre `next_cursor` quand il reste des observations.

Pour tester une Diode à 4 A et chiffrer une machine supplémentaire de 1 920 EU/t,
envoyer une seconde requête `power`.

```json
{
  "position": [3, 1, 0],
  "simulation": {
    "amps": [{ "position": [2, 0, 0], "amps": 4 }],
    "extra_machine_eut": 1920
  }
}
```

`observed_amps` demeure le réglage lu. `input_a` et `output_a` prennent la valeur
hypothétique. Les positions doivent être celles des Diodes ou des Energy Input
Hatches. L'outil refuse les doublons et toute modification qui vise un autre réseau
lorsqu'une branche est sélectionnée. Limite de 64 entrées par liste.

## Comprendre les résultats électriques

Dans GTCEu 7.5.3, le compteur de câble nommé `getAverageVoltage()` représente des EU/t. Le [format du relevé](collecte.md) reste identique. Pour deux ampères et 4 096 EU/t, la tension pondérée vaut 2 048 V. Pour 0,25 A et 1 024 EU/t, elle atteint 4 096 V. Ce second exemple dépasse un calibre de 2 048 V malgré la faible puissance moyenne. Une pointe plus brève peut rester invisible. Ne pas additionner les compteurs des tronçons successifs.

Le diagnostic conserve la position et le calibre dans les actions classées. Un départ déjà en marche doit garder un délai nul. Si un ajout de poste se heurte à une limite électrique démontrée, `production` conserve le gain théorique hors réseau dans `nominal_extra_station_gain_per_min` et retire le gain proposé de la ligne et du diagnostic.

| Champ                                                                               | Sens et limites                                                                                                                                                                                        |
| ----------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `recipe_demand_eut`                                                                 | Somme des recettes chiffrées en marche, après overclock et parallèles. `loads` en donne le nombre et `unknown_loads` signale les lacunes.                                                              |
| `nominal_ceiling_eut`                                                               | Capacité de transport maximale calculée aux arrivées des lignes, hors pertes et avant la limite propre de chaque consommateur.                                                                         |
| `modeled_delivery_eut`, `deficit_eut`                                               | Débit modélisé et déficit minimal pour ces charges, limites des consommateurs comprises. Une valeur nulle de déficit ne garantit aucun fonctionnement continu.                                         |
| `empty_buffers_peak_eut`                                                            | Appel théorique possible au démarrage avec tampons vides. Un câble peut chauffer avant que le régime de croisière soit atteint.                                                                        |
| `radial_losses`                                                                     | Pour un arbre à émetteur unique, pertes du trajet de chaque charge et fraction de service avec répartition proportionnelle.                                                                            |
| `stored_eu`, `capacity_eu`                                                          | Réserve locale et taille du conteneur. Le Power Substation possède aussi ses propres champs `bank_stored_eu` et `bank_capacity_eu`, chaînes décimales pour les grands entiers.                         |
| `internal_loaded_eu`, `buffer_upper_ticks`                                          | Énergie connue des consommateurs chargés, puis borne optimiste de temps en déficit. Un Controller utilise les réserves de ses hatches une seule fois. Le premier consommateur peut s'arrêter plus tôt. |
| `extra_at_branch_eut`, `extra_average_amps_at_voltage`, `additional_machines_upper` | Marge du flot résiduel au point de raccordement et nombre additionnel maximal. Disponibles sur une branche chiffrée hors pertes, sans surcharge de tension détectée.                                   |
| `avg_a_20t`, `avg_eut_20t`, `avg_v_20t`                                             | Sur 20 ticks au même câble, courant moyen, puissance moyenne locale, puis tension pondérée déduite des deux compteurs. Sans courant ou puissance exploitable, la tension est inconnue.                 |
| `meters`, `buffer_gain_eut_20t`, `buffer_draw_eut_20t`                              | Hausses et baisses de réserve des NotifiableEnergyContainer sur leurs dernières fenêtres de 20 ticks. Couverture par catégorie. Les intermédiaires sont exclus de la somme des extrémités.             |
| `observed_instant_eut`                                                              | Inconnu avec ce format de relevé. Les compteurs ne distinguent pas toujours l'alimentation d'une machine de la charge d'une batterie.                                                                  |

Les limites restent locales. Le [graphe dirigé](../../monifactory_assistant/mcp_server/power.py)
exige les bits de connexion réciproques des câbles, retire les faces bloquées et
croise les masques natifs `in_faces` et `out_faces`. En leur absence, les règles
connues de façade GregTech sont signalées comme déduites. Deux machines adjacentes
sans câble exigent des masques lus de chaque côté. Le Controller rejoint uniquement
ses hatches électriques observés. Ni la Diode ni le Machine Hull d'une Cleanroom ne
sont des entrées électriques de la salle.

Chaque sommet n'offre sa capacité qu'une fois dans un calcul de flot maximal.
Une dérivation parallèle peut donc secourir une autre branche si les connexions le
permettent. Une coupe de capacité explique le goulot possible. Le calibre d'un
câble représente une limite thermique. Le jeu peut laisser passer davantage et le
faire chauffer. Le calcul de recharge teste aussi le courant possible sans cette
limite. Les pertes détaillées suivent les câbles de chaque trajet. Le modèle
n'impose ni ordre de livraison des paquets, ni priorité entre consommateurs.
Les calculs sont bornés à 256 blocs de profondeur et 1 500 000 visites d'arêtes par
flot. Un arrêt à la limite est signalé.

### Scénario A

Trois EV Circuit Assemblers à 1 920 EU/t demandent ensemble 5 760 EU/t.
Sur le montage de test EV 32 A → EV Diode → câble EV 16 A, hors pertes et avec
alimentation amont disponible, les résultats attendus sont les suivants.

| Diode    | Plafond en EU/t | Déficit en EU/t |
| -------- | --------------: | --------------: |
| Inconnue |         inconnu |         inconnu |
| 1 A      |           2 048 |           3 712 |
| 2 A      |           4 096 |           1 664 |
| 4 A      |           8 192 |               0 |
| 16 A     |          32 768 |               0 |

Avec des réserves internes vides, le délai de couverture d'un déficit vaut zéro.
Avec trois trajets de 1, 2 et 3 câbles à 3 EU perdus par ampère et par bloc, le
besoin à la sortie de la Diode atteint environ 5 776,933 EU/t. Le débit réellement
livré dépend du jeu et des tampons en amont.

## V3 · Marge commune pour une extension

Quand `production` simule une cadence, le [calcul de marge](../../monifactory_assistant/mcp_server/power.py)
utilise la même trame que le plan. Il alimente d'abord les charges chiffrées,
puis teste tous les ajouts ensemble sur le flot résiduel. Un nouveau poste
suppose un raccordement aux mêmes arrivées que son modèle. Un poste IDLE
remis en service conserve ses propres limites d'entrée, hatches compris.
Chaque poste consomme sa part de la capacité commune une seule fois.
La simulation accepte jusqu'à 64 positions regroupées sur 16 réseaux.

Dans le scénario A à 4 A, les trois machines demandent 5 760 EU/t sur
8 192 EU/t. Un ajout de 1 920 EU/t tient dans la marge de 2 432 EU/t.
Deux ajouts sur cette même Diode exigent 3 840 EU/t et dépassent la marge
de 1 408 EU/t. Le second ajout impose donc une nouvelle étude de la branche.

Lire `simulation.power` dans le résultat de `production`.

- `conditional` indique un flot nominal possible sous les hypothèses de
  raccordement et d'alimentation. Contrôler les faces déduites, la place,
  le transport et la puissance durable avant tout investissement.
- `limited` signale une insuffisance sur le modèle. Lire `limiting_segments`,
  `requested_eut`, `routable_eut` et `shortfall_eut`. Si une partie de la
  distribution reste inconnue, `shortfall_lower_eut` peut déjà exclure la
  proposition sur un tronçon chiffrable, même en négligeant les pertes.
- `unknown` demande une mesure complémentaire. Suivre `issues`, la position
  ou l'ancre de réseau. Une liaison manquante, des pertes, une charge non
  chiffrée, une Diode sans réglage ou une tension contradictoire peuvent
  empêcher d'établir la marge. Un excès moyen observé garde son alerte
  locale dans `power`.

Les moyennes de courant et les mouvements de réserve gardent leur fenêtre
de mesure de 20 ticks. `generation.active_recipe_eut` décrit des recettes
en cours. La puissance acceptée par le réseau reste inconnue
(`generation.accepted_eut`). Un débit ou un partage entre branches parallèles
exige une observation de livraison.

## Diagnostics V2 des branches électriques

Commencer par `audit`, puis appeler `power` avec la position `device` d'une
anomalie ou celle de l'entrée `hatch`. La réponse normale contient les preuves
et la comparaison d'options. Le détail ajoute les blocs individuels et la ligne
de référence avant raccordement. Les calculs ne changent aucune face dans le jeu.

| Code                                                | Interprétation et vérification                                                                                                                                                                                                                                                                             |
| --------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `isolated_output`                                   | Des sorties n'ont aucun consommateur identifié. Vérifier `last_link`, la sortie `device`, le câble `wire` et la face manquante **sur ce câble**. `blocked` signale une interdiction de passage. `device_face_inferred` signale une orientation déduite. Une réserve volontairement isolée reste plausible. |
| `reconnection_overload`, `branch_overload`          | Une recharge à pleine acceptation pourrait dépasser la capacité de transport après raccordement ou sur le montage existant. Examiner la ligne `charging`.                                                                                                                                                  |
| `unfed_diode`                                       | Une Diode n'a pas d'entrée raccordée et une seule face de câble voisine est candidate. Sans charge active privée de source, le constat reste informatif.                                                                                                                                                   |
| `diode_limit`, `distribution_limit`, `supply_limit` | Distinguer une Diode limitante, un segment limitant et une hypothèse de production continue insuffisante. Un tampon peut temporairement masquer le déficit modélisé.                                                                                                                                       |
| `possible_contact`, `asymmetric_wire`               | Deux machines adjacentes avec faces déduites ne confirment aucune alimentation. Un masque de câble non réciproque ne crée aucune arête. Relever les faces natives et contrôler les autres chemins.                                                                                                         |
| `transformer_direction`                             | Tension amont identique à la tension de sortie et différente de l'entrée attendue. Vérifier le sens et les charges des deux côtés avant d'envisager une inversion.                                                                                                                                         |
| `measured_overcurrent`, `measured_overvoltage`      | Le courant moyen ou la tension pondérée dépasse le calibre sur 20 ticks. Le risque constaté est classé P0. Une tension d'émission seulement théorique donne `possible_overvoltage`. L'absence de dépassement moyen n'exclut aucun pic court.                                                               |

Une même composante peut inclure plusieurs branches, des boucles (`loops`),
des jonctions (`junctions`) et des extrémités encore inexpliquées
(`unresolved_ends`). `generation.active_recipe_eut` additionne la valeur des
recettes de production en marche connues. Comparer `priced` avec `working`.
Les batteries sont comptées dans `batteries`, indépendamment des recettes.
La Power Substation et ses sorties ne créent aucune production additionnelle.
`generation.waiting_outputs` rassemble les attentes de sortie EU. Une réserve
remplie à au moins 98 % avec une telle attente et une recette génératrice est
compatible avec une demande faible. Examiner aussi la continuité de la branche.
Les réserves et les recettes ne suffisent pas à mesurer le solde de puissance.

### Lire la simulation de recharge

Le [calcul de recharge](../../monifactory_assistant/mcp_server/power_charging.py)
part de l'entrée de la Power Substation et remonte les câbles réciproques
jusqu'aux premières sorties. Le Transformer et les batteries qui l'alimentent
ne s'additionnent pas. Chaque sortie déconnectée candidate est testée séparément.
Le [flot maximal](../../monifactory_assistant/mcp_server/power.py) est calculé avec
les calibres des câbles (`rated_a`), puis sans leur limite thermique, en conservant
les limites des appareils. `cut` représente une coupe limitante possible.
Sur un arbre à arrivée unique, `at_risk` indique pour chaque tronçon concerné
`[position, calibre_A, pointe_possible_A]`, dans l'ordre depuis l'entrée.
Comparer le nombre affiché avec `at_risk_count` car la liste est limitée à 32.
Même si le débit global reste atteignable, une sortie de 4 A sur une dérivation
de 2 A peut l'échauffer selon la répartition effective. Le risque local subsiste
tant que cette sortie peut dépasser 2 A. Le diagnostic distingue un excès déjà
possible d'un excès qui apparaîtrait à la reconnexion.
Sur des chemins parallèles, le partage réel reste inconnu même si un flot
théoriquement admissible existe.

| Profil indépendant   | Hypothèse sur un tick                                                                                                            |
| -------------------- | -------------------------------------------------------------------------------------------------------------------------------- |
| `no_drain_a`         | Nombre maximal de paquets entiers acceptables si l'entrée conserve son remplissage initial et que la banque ne lui retire rien.  |
| `buffer_discharge_a` | Décharge simultanée des seules réserves locales des sorties, sans régénération, si l'entrée peut tout accepter dans son calibre. |
| `max_acceptance_a`   | Sorties toutes alimentées et entrée disponible à pleine capacité.                                                                |
| `measured_a`         | Moyenne native disponible sur le dernier câble quand il est unique. Une valeur inconnue reste `null`.                            |

Dans le [montage synthétique K](../../tests/test_mcp_electricity.py), huit
sorties de 4 A alimentent une entrée EV de 64 A. Une neuvième sortie porte le
total nominal à 36 A. Sur l'arrivée simple, le dernier câble est limité à 32 A.
Un hatch presque plein peut ne plus accepter de paquet sans vidange. Si la
banque libère de la place, la pointe théorique réapparaît. Conserver la coupure,
limiter la somme des injections avant la jonction ou redimensionner les chemins
communs sont trois options à comparer. Le gain de 4 A au mieux dépend d'une
demande suffisante. Le coût matériel demande le tracé et les recettes de câble.

La simulation spécialisée exige un ensemble de câbles sans pertes connu, une
seule entrée de station, une tension d'émission homogène, des limites d'appareils
déterminées et une couverture suffisante. Une coupure masquée ou bloquée ne
devient jamais une connexion virtuelle. Une troncature ou une asymétrie sur la
ligne suspend la conclusion de surcharge hypothétique. Un dépassement mesuré
sur un câble encore visible conserve sa valeur locale. L'analyse s'arrête à
512 câbles par ligne et à douze lignes et hypothèses cumulées par appel.

## Electric Blast Furnace et Vacuum Freezer

Une simulation `power` peut déclencher virtuellement les dernières recettes
connues avec `simultaneous`, remplacer un ou plusieurs hatches et supposer une
production continue de 48 000 EU/t avec une réserve amont de 832 000 EU.

```json
{
  "position": [1, 2, 0],
  "simulation": {
    "amps": [{ "position": [1, 1, 0], "amps": 16 }],
    "simultaneous": true,
    "supply_eut": 48000,
    "reserve_eu": 832000
  }
}
```

Une hypothèse `demand` remplace la charge à la **position de la machine**,
par exemple `[{"position":[1,2,0],"eut":20000}]`. Les quantités sont en EU/t
après overclock. Elles ont priorité sur l'estimation des dernières recettes.
La production supposée concerne le réseau complet. `continuous_deficit_eut`
et `upstream_reserve_ticks` séparent la pénurie durable d'une limite de ligne.
Une réserve amont ne court-circuite aucune Diode.

Pour comparer les caractéristiques d'une machine seule, appeler `multiblocks`.

```json
{
  "position": [1, 2, 0],
  "simulation": { "hatches": [{ "voltage": 2048, "amps": 16 }] }
}
```

Un seul Energy Input Hatch EV 4 A admet 8 192 EU/t avec un tier de recette EV
et un plafond d'overclock IV. À 16 A il admet 32 768 EU/t, toujours avec un
tier de recette EV, et un plafond d'overclock LuV. Le relevé `ot` seul ne suffit
pas pour conclure sur ce dernier. Deux hatches de même tension maximale peuvent
augmenter le tier de recette. Pour l'EBF, la température estimée comprend le bonus
de 100 K par tier au-dessus de MV.

La projection d'une recette EBF ou Vacuum Freezer sur un palier supplémentaire
suppose les mêmes conditions thermiques, le même tier de recette et un cycle
encore assez long. Les EU/t sont alors multipliés par quatre. Un cycle trop court,
des parallèles ou un changement plus large laissent la nouvelle demande inconnue.
Renseigner `demand` pour tester une autre hypothèse.

Le scénario D lance quatre EBF à 7 680 EU/t et quatre Vacuum Freezers à
6 400 EU/t. La ligne EV 32 A limite le débit à 65 536 EU/t. Avec zéro, un,
deux puis huit remplacements dans cet ordre, les demandes théoriques valent
56 320, 79 360, 102 400 et 225 280 EU/t. Avec les huit hatches d'origine et
48 000 EU/t de production, la réserve de 832 000 EU masque le déficit de
8 320 EU/t pendant 100 ticks au mieux.

### V3 · Deux Electric Blast Furnaces et un Vacuum Freezer

L'option `simulation.starts` de `power` isole de 1 à 16 consommateurs d'un
même réseau. Chaque `position` est celle du poste ou de son Controller.
`delay_ticks` est un entier de 0 à 72 000, par défaut 0. Une position
n'apparaît qu'une fois. Ne pas combiner cette liste avec
`simultaneous=true`, qui sélectionne toutes les dernières recettes.
Les autres machines déjà en marche gardent leur demande. Un poste en marche
ne peut être retardé. Les remplacements de `demand` restent possibles,
avec un coût positif pour chaque départ ciblé.

Exemple sur trois des huit machines du montage D, aux positions fictives
des [tests V3](../../tests/test_mcp_v3_networks_power.py).

```json
{
  "position": [1, 2, 0],
  "simulation": {
    "starts": [
      { "position": [1, 2, 0] },
      { "position": [2, 2, 0], "delay_ticks": 40 },
      { "position": [5, 2, 0], "delay_ticks": 80 }
    ],
    "supply_eut": 14000,
    "reserve_eu": 352000
  }
}
```

Le calcul suppose une alimentation de 14 000 EU/t et une réserve amont
de 352 000 EU **déjà mobilisable sur cette voie**. Chaque cycle continue à
plein régime. Le modèle ne crédite aucune recharge pendant un excédent initial.

| Début en ticks | Demande en EU/t | Déficit d'apport en EU/t | Réserve restante en EU au début |
| -------------: | --------------: | -----------------------: | ------------------------------: |
|              0 |           7 680 |                        0 |                         352 000 |
|             40 |          15 360 |                    1 360 |                         352 000 |
|             80 |          21 760 |                    7 760 |                         297 600 |

`start_comparison` compare l'état `current`, le départ `simultaneous`
des trois postes et les `phases` décalées. En simultané, la réserve couvre
352 000 / 7 760, soit environ 45,36 ticks. En décalé, les 40 ticks à
1 360 EU/t laissent 297 600 EU. Le temps total atteint environ
80 + 297 600 / 7 760 = 118,35 ticks, soit **118 ticks entiers** et environ
5,92 secondes à 20 TPS. Le décalage reporte la pénurie. Il reste à couvrir
7 760 EU/t en continu. Vérifier également `empty_buffers_peak_eut` sur la
ligne de réseau. Ce pic suppose tous les tampons vides et acceptants.

Si `details_limited` est vrai, les calculs incluent tous les départs.
Le mode `summary` affiche au plus trois phases, dont la dernière, et trois
contrôleurs en donnant priorité aux blocages. Le mode `normal` affiche
toutes les phases et jusqu'à huit contrôleurs. Choisir `detailed` pour
voir les contrôles de tous les postes ciblés.

`all_starts_covered` concerne au moins un tick entier de fonctionnement de
l'ensemble dans cette hypothèse. Si `reserve_limits` contient
`distribution`, la réserve amont ne peut compenser une limite de ligne.
Une lacune sur le trajet ou les charges peut aussi suspendre le calcul.
Dans le cas A à 1 A, même avec 84 800 EU en amont et un apport supposé de
1 200 EU/t, la Diode ne livre au mieux que 2 048 des 5 760 EU/t requis.
La V3 écarte les 100 ticks de réserve calculés auparavant pour la seule
part acheminable. Les tampons des appareils conservent leur borne
optimiste distincte.

Dans `multiblocks`, `last_recipe_check` confronte la dernière recette
aux hatches, à la formation, à la maintenance, aux bobines et à la
Cleanroom quand le receveur est identifié. Le même contrôle accompagne les
départs ciblés dans `controller_checks`. Une incompatibilité observée donne
`admissible=false`. Sinon la valeur reste inconnue. Vérifier les éléments de
`unknown`, notamment le tier de la recette avant overclock, les intrants
et l'énergie livrée. Une charge hypothétique ne valide ni une recette, ni
la disponibilité en jeu.

## Cleanroom

`multiblocks` rapporte la formation native, les pièces effectivement observées,
les bobines, les problèmes de maintenance et, lorsqu'ils sont exportés, le
résultat de `isClean()` et les receveurs reconnus par la salle. Les portes et
filtres individuels restent hors couverture. Le champ `cleanAmount` est privé
dans le JAR vérifié. La ligne traduisible `gtceu.multiblock.cleanroom.clean_amount`
de `CleanroomMachine.addDisplayText` expose sa valeur sous forme d'argument
entier. Le calcul accepte cette observation facultative dans `clean.amount`.
La progression du cycle ne permet pas de reconstruire le pourcentage. Si la
salle est sale, le temps restant exige une propreté initiale, une progression,
une durée de cycle et un état de maintenance connus.

Pour comparer les quatre configurations du scénario C, appeler `multiblocks`.

```json
{
  "simulation": {
    "compare_cleanroom": true,
    "size": [5, 5, 5],
    "cleanliness": 0,
    "maintenance": 0,
    "progress": 0
  }
}
```

La taille extérieure est dans l'ordre X, Y, Z. Sans `size`, l'outil privilégie
la durée native du relevé. En l'absence de Controller observé et sans position
ciblée, la comparaison produit uniquement un modèle avec `formed: null`.
Le motif accepte une ou deux entrées électriques. Ce critère seul ne valide
jamais une structure. Les coûts ci-dessous excluent les machines qui se trouvent
dans la pièce.

| Entrées     | Tier calculé | Gain par cycle | Cycles de 0 à 95 % | Nettoyage en EU/t | Maintien en EU/t |
| ----------- | ------------ | -------------: | -----------------: | ----------------: | ---------------: |
| 2 × HV 2 A  | EV           |             14 |                  7 |             1 920 |              384 |
| 1 × EV 4 A  | IV           |             17 |                  6 |             7 680 |            1 536 |
| 2 × EV 4 A  | IV           |             17 |                  6 |             7 680 |            1 536 |
| 1 × EV 16 A | LuV          |             20 |                  5 |            30 720 |            6 144 |

La seconde entrée EV 4 A conserve la même vitesse. Passer de 4 A à 16 A
économise un cycle depuis zéro et multiplie le coût total de nettoyage par
environ 3,33. Le moteur compare la progression **avant** incrément. Pour une
durée native de 954, le gain arrive après 955 ticks. Une comparaison suppose
20 TPS, une alimentation ininterrompue et des conditions environnementales
normales. Le nombre de défauts de maintenance réduit le gain.

## Reproduire les contrôles

```sh
python -m unittest -v tests.test_mcp_power tests.test_mcp_electricity tests.test_mcp_v3_networks_power
```

Les règles des [multiblocs](../../monifactory_assistant/mcp_server/multiblocks.py)
ont été comparées avec le bytecode du JAR local GTCEu 7.5.3 pour Minecraft 1.20.1.
À chaque mise à jour, vérifier avec `javap -p -c` les classes
`EnergyContainerList`, `WorkableElectricMultiblockMachine`, `GTRecipeModifiers`,
`OverclockingLogic`, `CleanroomMachine`, `CleanroomLogic`, `DiodePartMachine`,
`TransformerMachine`, `EnergyHatchPartMachine`, `NotifiableEnergyContainer` et
`EnergyNetHandler`. Les tests synthétiques contrôlent le calcul Python. La lecture
des masques en jeu et le débit effectivement transféré demandent une qualification
séparée dans une copie.

### V3.1 · Un cycle de chaque poste

`start_comparison.first_cycle` simule une exécution de chaque recette sélectionnée, sans relance ni crédit de recharge, les autres charges restant continues. Le calcul change de charge à chaque début et fin. Il vérifie de nouveau le réseau quand la distribution simultanée est insuffisante. Une durée inconnue, une recette modifiée par hypothèse, un cycle déjà en cours ou une limite de calcul donne `issues`. Un déficit local reste bloquant même avec une réserve amont.

Pour le [montage D](../../tests/test_mcp_v3_continuity.py), deux postes à 7 680 EU/t et un à 6 400 EU/t travaillent chacun 64 ticks. Supposer un apport constant de 14 000 EU/t et une réserve accessible de 352 000 EU.

| Départs en ticks | Fin |      Pointe | Réserve nécessaire |     Manque |
| ---------------- | --: | ----------: | -----------------: | ---------: |
| 0, 0, 0          |  64 | 21 760 EU/t |         496 640 EU | 144 640 EU |
| 0, 40, 80        | 144 | 15 360 EU/t |          34 560 EU |       0 EU |

Avec les départs décalés, les deux recouvrements de 24 ticks consomment 24 × (1 360 + 80) EU de réserve. Si les cycles se répètent sans arrêt, les trois postes finissent par tirer 21 760 EU/t ensemble. Après 40 ticks à 1 360 EU/t de déficit, le solde de 297 600 EU couvre 38 ticks entiers à 7 760 EU/t. Le régime continu atteint donc 118 ticks depuis le premier départ. Vérifier la puissance réellement admise, les pointes de recharge, les hatches et chaque tronçon avant toute décision. `production` suspend `operating_point` en cas de branche insuffisante.
