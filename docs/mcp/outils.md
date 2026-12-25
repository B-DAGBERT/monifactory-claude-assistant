# Contrat des outils

Noms du serveur `monifactory`. Les noms qualifiés affichés par Codex peuvent inclure son préfixe. Pour une question sur la partie, préférer ces lectures aux fichiers bruts. Consulter `game_status` si la position, la connexion ou la cible sont déterminantes. Utiliser les relevés habituels en cas d’absence du serveur.

## Arguments et exemples

Tous acceptent `detail` parmi `summary`, `normal` (défaut) et `detailed`, `limit` de 1 à 50 (12 par défaut), `cursor` et `expected_proof` facultatifs. Les positions sont des tableaux de trois entiers X, Y, Z dans la dimension active. Un ID est complet, par exemple `gtceu:diamond_dust`. Une quantité est un entier de 1 à 10 000 000. Les champs inconnus, mauvais types et dépassements sont refusés.

| Outil         | Arguments spécifiques                                                                                                                                                                                                                                                        | Exemple JSON                                                                                          |
| ------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------- |
| `game_status` | Aucun. Position en blocs, orientation, objet, menu et cible si le client les connaît.                                                                                                                                                                                        | `{}`                                                                                                  |
| `machines`    | `mode` parmi `target` par défaut, `column`, `group`, `nearby`, `nearest`, `idle`, `blocked`. `position`, `search`, `radius` de 1 à 256 (24), `item` attendu. Bloquées et IDLE portent sur la couverture complète.                                                            | `{"mode":"group","item":"ae2:cell_component_16k","detail":"detailed"}`                                |
| `stock`       | `source` parmi `all`, `personal`, `me`, `container`, `machine`, `history`. `item`, `position` et `quantity` facultatifs.                                                                                                                                                     | `{"item":"gtceu:diamond_dust","quantity":1000}`                                                       |
| `recipes`     | `item` obligatoire, texte anglais, ID ou #tag. `quantity` et `sort` parmi `stock`, `time`, `energy`, `cost`, `machines` et `yield`.                                                                                                                                          | `{"item":"gtceu:exquisite_diamond_gem","quantity":100,"sort":"time"}`                                 |
| `power`       | `position` facultative, sinon tous les réseaux. `simulation` peut fixer ampères, charges EU/t, simultanéité, réserve et production.                                                                                                                                          | `{"position":[10,65,20],"simulation":{"amps":[{"position":[9,65,20],"amps":4}],"simultaneous":true}}` |
| `patterns`    | `mode` parmi `analysis` par défaut, `coverage`, `variants`, `jobs`, `diagnosis`, `networks`, `ports`, `specific`. `quantity` en analyse, `component` en diagnostic, `position` pour `diagnosis`, `ports`, `specific`. `grid` de 0 à 63 pour `networks`, `ports`, `specific`. | `{"mode":"diagnosis","item":"ae2:cell_component_16k"}`                                                |
| `multiblocks` | `position` de contrôleur ou de pièce facultative, `simulation` pour les entrées, les dimensions extérieures et la propreté.                                                                                                                                                  | `{"simulation":{"compare_cleanroom":true,"size":[9,7,9],"cleanliness":0}}`                            |
| `transport`   | `position` de départ ou bloc visé, `kind` parmi `item` et `fluid`, `item` facultatif, `depth` de 1 à 128, par défaut 48 sauts par segment.                                                                                                                                   | `{"position":[10,64,5],"kind":"item","item":"gtceu:raw_diamond"}`                                     |
| `production`  | Un produit exact, une position ou le poste visé. Quantité finie ou cadence. Voir les hypothèses V3.                                                                                                                                                                          | `{"item":"gtceu:graphite_dust","target_per_min":120,"detail":"detailed"}`                             |
| `mining`      | Matériau anglais et intention mine ou obtain. Les anciens scans restent historiques.                                                                                                                                                                                         | `{"item":"diamond","intent":"obtain","limit":5}`                                                      |
| `audit`       | De 1 à 10 interventions, trois par défaut. Réseaux, équipements, progression et activité AE2 accessible.                                                                                                                                                                     | `{"detail":"detailed","actions":3}`                                                                   |
| `history`     | Position ou cible, de 1 à 3 600 secondes, 60 par défaut. Filtre item ou bilan autonome.                                                                                                                                                                                      | `{"position":[10,65,20],"seconds":900,"detail":"detailed"}`                                           |

Les valeurs de `audit.network_checks` concernent des réseaux distincts, classés par déficit modélisé puis par nombre de charges inconnues. L’ancre `anchor` sert de position à `power`. Les compteurs `meters` portent sur des mouvements de réserves. Les tâches occupées `me.busy_seen` ne démontrent aucun blocage. Sans le catalogue EMI, `patterns` montre les CPU et les associations accessibles avec une compatibilité inconnue.

Les coordonnées ci-dessus sont fictives. Pour les simulations électriques, voir [champs et calculs](energie.md). Pour les critères de choix de recette, les rendements et les allocations, voir [recettes et chaînes](recettes.md). Le schéma envoyé par `tools/list` fait foi.

## Résultat

Le champ MCP `structuredContent` contient les données. `content` comporte un court résumé texte. Une erreur de validation porte `isError=true` et une explication sans valeur privée. Une lecture indisponible peut répondre avec succès et `status=UNKNOWN`. Une liste vide signifie « aucune observation exploitable dans cette portée ».

| Champ                                           | Sens                                                                                                                                                                                                                                            |
| ----------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `summary`, `status`, `analysis`                 | Résumé, statut global et nature du calcul. Les diagnostics ont leur propre confiance.                                                                                                                                                           |
| `scope`                                         | Monde et connexion pseudonymisés, dimension. Absent ou nul sans portée.                                                                                                                                                                         |
| `sources`                                       | Nom logique, date d’observation en millisecondes Unix, âge, révision, zone ou couverture, éventuelle réception. Une date d’export historique ne rajeunit pas le contenu.                                                                        |
| `observations`                                  | Lignes de la page, positions, unités et éléments de preuve selon l’outil.                                                                                                                                                                       |
| `diagnosis`                                     | Causes possibles, justification et correction quand elles sont identifiées.                                                                                                                                                                     |
| `limitations` et `conflicts`                    | Droits, parties non chargées, incohérences temporelles, troncatures et hypothèses.                                                                                                                                                              |
| `proof`                                         | Empreinte de la sélection et des observations ordonnées de toutes les pages. Répéter la même requête avec cette valeur dans `expected_proof` pour relire ces observations ou détecter un changement. Ce n’est ni un secret ni une autorisation. |
| `total`, `returned`, `truncated`, `next_cursor` | Effectif dans l’analyse bornée, effectif rendu, contenu limité, page suivante. Une liste imbriquée peut être raccourcie sans page suivante.                                                                                                     |

Passer `next_cursor` comme `cursor` en conservant la même recherche, le même détail et la même portée. Un changement du résultat refuse l’ancien curseur. Pour examiner une preuve, cibler ensuite la position ou la recette exacte en `detailed` et comparer les révisions des sources. Le serveur ne donne pas accès à l’arborescence ni à une ancienne session.

| Statut       | Interprétation                                                                                   |
| ------------ | ------------------------------------------------------------------------------------------------ |
| `LIVE`       | Observation récente directement confirmée par le producteur et la portée.                        |
| `RECENT`     | Observation identifiable dans la fenêtre de son producteur.                                      |
| `HISTORICAL` | Journal, mémoire ou mesure antérieure datée.                                                     |
| `ESTIMATED`  | Calcul ou projection sur les données accessibles, même si certaines sont LIVE.                   |
| `PARTIAL`    | Résultat exploitable mais incomplet. Lire les limites avant d’agir.                              |
| `UNKNOWN`    | Information indisponible ou absence de correspondance attestée.                                  |
| `CONFLICT`   | Contradiction de portée ou de données. Les lignes contestées ne doivent pas servir de certitude. |

Le résultat structuré est limité à 6 000, 14 500 ou 32 000 octets UTF-8 en JSON compact selon le détail. Les listes et textes internes ont aussi des plafonds. Une requête trop large peut nécessiter un filtre plus précis.

## Lecture des champs V2

`game_status.compatibility` expose les versions du mod et des scripts effectivement déclarées et la version du processus MCP. Une version omise reste inconnue. `collection_errors` classe les messages sans restituer leur contenu brut. `catalog.indexed` concerne le processus interrogé.

`audit` regroupe les signaux par cause et sépare les attentes de sortie. `coverage_scope=nearby` borne les conclusions à la proximité. `normal` ajoute les stocks stratégiques et recettes actives. `detailed` demande aussi les chaînes installées et les contrôles IV, avec un coût initial d’indexation. La présélection IV est calculée pour une unité par ressource. `ready_confirmed` reste inconnu tant que la disponibilité commune manque.

`stock` accepte aussi un tag, par exemple `{"item":"#gtceu:circuits/iv"}`. Les provenances concurrentes restent séparées. La quantité proposée pour une recette est indicative. Une seule position admissible peut fournir `recent_changes` en détail. `machines` rapproche une cible des observations de la même zone. Le filtre `blocked` écarte les attentes EU en sortie. `power` examine la continuité indépendamment.

`patterns` différencie contenu visible dupliqué et solutions distinctes par grille. Le champ `trend` d’un CPU n’est fourni que pour des échantillons comparables. `transport.interruptions` conserve au plus dix exemples. Le nombre total de coupures observées est `interruptions_seen`. `mining` expose la quantité au scan complet, le centre connu le plus proche et les variantes disponibles en stock quand elles sont observées.

`history.periods` sépare proximité et base. Avec quatre échantillons, les moitiés de la fenêtre sont comparées. Les intervalles de plus de 7,5 s restent sans mesure. Les arrêts comptés sont des transitions observées. Les variations nettes de réserves sont en EU par seconde écoulée. Le ratio historique `seconds_at_net_draw` suppose une baisse sans remontée avec couverture continue de l’intervalle entre le premier et le dernier point. Voir les [limites](limites-connues.md).

## Couleurs des pièces GregTech

Consulter `game_status` et `coverage.port_paint`, puis `machines` avec
`{"mode":"nearby","search":"vacuum_freezer","detail":"detailed"}`.
Passer la position d'un contrôleur ou d'une pièce à `multiblocks`, par exemple
`{"position":[10,64,20],"detail":"detailed"}`. Suivre les curseurs. On peut
aussi chercher directement `input_bus` ou `output_hatch` dans `machines`.

Sur chaque pièce, lire `paint.state` (`painted`, `undyed` ou `unknown`),
`raw`, `rgb`, `dye` ou `reason` dans `paint`. Comparer ses `source` et
`age_ms` à ceux des contenus. `distinct` et `handler_group` distinguent
le réglage du bus du groupe effectif. Examiner `ctrl`, `circuit`, `o`, `fl`
et les éventuels indicateurs de couverture partielle. Pour chaque contrôleur,
`port_routing.groups` énumère les entrées et sorties compatibles par couleur,
`unknown` les positions non classées. Un conflit de modes suspend le classement.
Le bilan `physical_ports` déduplique les pièces par position sur la sélection
entière. Ne pas additionner ses répétitions sur plusieurs pages ni compter une
cuve par contrôleur. [Collecte et règles natives](collecte.md#peinture-des-bus-et-hatches-gregtech).

## V3 · Cibles, contraintes et preuves

La négociation stdio annonce `3.2`. Les douze noms et les appels V2 restent admis. Lire `status`, `scope`, `sources`, `source_skew_ms`, `limitations`, `truncated` et les dates avant les chiffres. Une preuve relie les paramètres au contenu, aux diagnostics et aux révisions des sources. Pour paginer, conserver les filtres et le niveau de détail. Après changement de révision, reprendre sans curseur et sans réutiliser l’ancienne preuve.

### Dimensionner une ligne

Exemple pour `production` sur des identifiants fictifs.

```json
{
  "item": "test:dust",
  "target_per_min": 120,
  "horizon_minutes": 5,
  "keep_tier": true,
  "max_additions": 6,
  "max_eut": 1024,
  "stock_only": false,
  "avoid_dimension": "test:moon",
  "supplies": [
    {
      "item": "test:water",
      "unit": "mB",
      "per_min": 10000,
      "priority_per_min": 2000,
      "external": true,
      "buffer": 6000
    }
  ],
  "detail": "detailed"
}
```

- Choisir `item`, `position` ou `use_target=true`. Une sortie unique peut être inférée du poste. Préciser `item` si nécessaire. Position et viseur s’excluent. Le poste sélectionné est distingué des totaux de tous les postes au même cycle. Contrôler sa branche avant toute pose.
- `quantity` est une quantité finie. `target_per_min` est une cadence de 0,001 à 10 millions, en objets ou mB par minute. Ne pas les combiner. `horizon_minutes` de 1 à 1 440 donne le minimum moyen pour une quantité, ou un plafond temporaire pour une cadence. Les contraintes suivantes nécessitent une cadence.
- Au plus 32 apports externes ou intermédiaires, une seule enveloppe par ID participant au calcul. `unit` vaut `item` ou `mB`. Les débits compris entre 0 et un milliard sont des hypothèses. La priorité s’impute une fois sur le total. La réserve `buffer` de 0 à 10¹² comprend uniquement le volume utilisable. Tout apport externe non borné est supposé suffisant. Les postes producteurs imposent aussi leur propre plafond.
- Par défaut, `external` vaut `false`. Si plusieurs recettes peuvent alimenter la ligne, `alternative_item` identifie la ressource à vérifier. Pour tester une alimentation indépendante, `external: true` remplace **tous** les producteurs de cet intrant par la limite déclarée. Le graphe signale cette hypothèse dans `external_inputs`. Si le détail est tronqué, le résumé garde cet avertissement et `simulation.external_supply_count` indique combien de ressources sont concernées. La limite est commune aux branches. La cible est exclue. Les machines en amont de cette limite ne sont plus dimensionnées pour cet apport. Vérifier séparément leur consommation électrique, le trajet et le débit effectivement livré.
- `max_additions` de 0 à 256 vaut 64 par défaut. Zéro autorise la reprise conditionnelle de postes inactifs compatibles. `stock_only` borne les ajouts aux blocs finis vus par ID après prise en compte des amorces. Leur réservation, le transport, les composants dérivés et l’installation restent à confirmer. `avoid_dimension` peut écarter la dimension observée. Les autres mondes ne sont jamais sondés. `keep_tier` vaut vrai par défaut. Même à faux, la recherche actuelle ne sait comparer que les cycles observés au même tier. Lire `other_tiers_searched`.
- `max_eut` de 0 à 10¹² porte sur la ligne. Un cycle trop puissant interdit la production. Le bilan en EU/t moyens borne la cadence. Si la pointe simultanée des postes nécessaires dépasse le plafond, `needs_scheduling` impose de vérifier l’échelonnement et la cible reste indéterminée. La marge de la branche est évaluée séparément.
- `production_graph` indique les cycles, coproduits garantis, amorces, stock intermédiaire, autres consommateurs, liens et branches non résolues. `buffers` rapporte jusqu’à douze entrées et sorties visibles, y compris au repos. `simulation` compare l’existant, la reprise, l’ajout isolé et les ajouts groupés. Les besoins et gains principaux décrivent le plafond. `operating_point` donne les besoins à la cible si l’arrondi à des machines entières donne davantage. `target_met` concerne le modèle uniquement. Le gain réalisé et la faisabilité physique restent inconnus. Les coûts détaillés volumineux continuent dans les lignes paginées `investment_*`.
- Si une catégorie est coupée pour tenir dans 6 000, 14 500 ou 32 000 octets, essayer `detailed` ou cibler le poste. Un curseur ne récupère que la suite des observations.

### Bilan autonome et comparaison réelle

Appel de `history` sans position ni `seconds` pour une hypothèse constante.

```json
{
  "item": "test:feed",
  "simulation": {
    "unit": "item",
    "usable": 12000,
    "consumed_per_min": 300,
    "received_per_min": 100
  }
}
```

Le stock utilisable et la capacité facultative `capacity` sont des entiers de 0 à 10¹². La capacité doit au moins contenir le stock. Mêmes bornes de débits que les apports ci-dessus. Les soldes à 15, 30 et 60 minutes distinguent manque cumulé et débordement.

Sur un emplacement réel, les variations sont nettes. Trois mesures ou plus sur au moins six secondes, sans écart supérieur à 7,5 s et avec des vitesses à ±20 % du solde moyen sont nécessaires à une projection. Une bascule de circuit, un compteur qui recule en marche, des trous ou une sortie bloquée suspendent la comparaison d’activité. `working_sample_delta_points` compare des fractions de relevés actifs, sans mesure de pièces produites.

### Contrôles complémentaires

Pour `power`, exemple de trois départs différés, à des positions fictives. Les autres charges déjà actives restent comptées. Ne pas combiner `starts` avec `simultaneous=true`. Jusqu’à 16 départs de 0 à 72 000 ticks. L’alimentation acceptée et la réserve exploitable sont des hypothèses, à confirmer sur le même trajet.

```json
{
  "simulation": {
    "supply_eut": 14000,
    "reserve_eu": 352000,
    "starts": [
      { "position": [1, 2, 0], "delay_ticks": 0 },
      { "position": [2, 2, 0], "delay_ticks": 40 },
      { "position": [5, 2, 0], "delay_ticks": 80 }
    ]
  }
}
```

`patterns.autocraft` simule une nouvelle commande. Suivre `first_gap.path`, `providers` et `cpu` dans la même grille. `stock_conflict` écarte les comptes incompatibles. Les champs `blocked_job` et `result_returned` restent inconnus sans preuve spécifique. `mining` avec `intent=obtain` privilégie les stocks visibles. Avec `mine`, le journal des filons est prioritaire. `audit` permet de remonter d’une intervention à sa preuve, si elle tient dans la réponse. L’ordre ne suppose aucun objectif réactivé.

## V3.4.1 · Grilles, bus et interfaces

Avec le script 21, `{"mode":"specific","detail":"summary"}` donne une ligne par carte à NBT. Pour examiner les quantités et les options, reprendre la même recherche avec `detail` à `normal`. Les filtres `grid`, `position` du provider et `item` sont facultatifs. Voir [la portée des références](autocrafts-v34.md#patterns-avec-nbt).

Le [guide des grilles ME](autocrafts-v34.md) détaille les champs `me_coverage`, `routes.providers[].me_port` et les vérifications de `focus.port_check`. Utiliser `{"mode":"networks","limit":16}`, puis `{"mode":"ports","grid":0,"detail":"detailed"}`. En mode `ports`, `item` recherche un ID publié dans les filtres, les tampons ou les simulations. Un filtre absent ou partiel laisse la compatibilité incertaine.

## V3.3 · Autocraft en attente

Le [mode `diagnosis`](autocrafts-v33.md) examine les tâches en cours sans EMI. Filtrer les CPU par `position`, les produits finaux par `item` ou les compteurs par `component`. Les identifiants sont exacts. La position vise le CPU. Les coordonnées des providers et machines voisines sont dans `routes`.

Le détail `summary` donne une ligne par CPU sélectionné et son premier contrôle. Les deux autres niveaux ajoutent les lignes des composants. `job_tracking` résume la sélection avant pagination. Si un composant est absent, la couverture des CPU ne garantit pas celle des composants. Une sélection vide garde alors `jobs_seen=null`.

## V3.2 · Couverture AE2

Pour faire le tour d’une base, commencer par les trois lectures suivantes. Elles fonctionnent sans charger le catalogue EMI. Un curseur reste valable pour le même relevé et les mêmes filtres.

| Demande à `patterns`                           | Lecture                                                                                                                            |
| ---------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------- |
| `{"mode":"coverage","detail":"detailed"}`      | Tous les providers accessibles. Les incohérences et les plus grands écarts passent en tête.                                        |
| `{"mode":"variants","item":"minecraft:stick"}` | Alternatives d’une sortie exacte, par définition et entrée. Reprendre par `offset` sur les pages suivantes jusqu’à `option_count`. |
| `{"mode":"jobs"}`                              | [Tâches en cours et retours attendus](autocrafts-v32.md). `item` facultatif pour une sortie précise.                               |

`pattern_coverage` distingue les définitions de recettes, les associations distinctes à des providers et les occurrences annoncées par AE2. Une recette installée sur deux providers de la même grille donne une définition et deux associations. Une seconde copie sur le premier provider ajoute une occurrence et un doublon. Le format 2 retranche les doublons avant de calculer `gap`. Un écart du serveur 16 reste inexpliqué à l’échelle de l’occurrence.

`masked_providers` compte les providers exclus avant lecture. Les occurrences, doublons et écarts portent uniquement sur les providers visibles. `visible_reasons_complete` indique si leurs refus sont tous détaillés. En présence d’exclusions, `complete` et `reasons_complete` restent faux même si `gap` vaut zéro.

Le curseur de `patterns` tolère le seul renouvellement du voisinage à version, session, résultat et autres sources inchangés. Chaque page revalide les droits et la fraîcheur. Une nouvelle trame ME invalide le curseur. Un appel avec `expected_proof` reste lié à toutes les révisions, y compris celle du voisinage.

En format 2, lire `rejections` en détail. `index` désigne le rang dans la liste d’AE2 à partir de zéro. L’emplacement physique d’une carte reste inconnu. `recipe` ne figure que si l’ID de recette est disponible et valide. `reasons_complete=false` interdit de ventiler l’intégralité des refus.

| Motif                                                                                           | Contrôle utile                                                                                                                    |
| ----------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------- |
| `tagged_input`, `tagged_output`, `secondary_key`                                                | Vérifier le pattern dans le terminal. Une clé avec données propres ne peut pas être remplacée automatiquement par son ID de base. |
| `variant_limit`, `variant_budget`, `mixed_options`                                              | Vérifier le nombre, les quantités et l’unité des alternatives.                                                                    |
| `input_count`, `output_count`, `invalid_key`, `invalid_amount`, `invalid_pattern`, `read_error` | Comparer les lignes avec la recette dans le jeu. Le collecteur n’accorde aucun stock sur une entrée illisible.                    |
| `provider_limit`, `pattern_limit`, `payload_limit`                                              | Limite du relevé. Ne pas supprimer une carte sur ce seul motif.                                                                   |

Pour les [circuits universels](recettes.md#circuits-universels), contrôler `circuit_review` et le signal `verify_universal_circuit` sur les Crafting Patterns dont la recette est identifiée.

En analyse, les grandes listes présentent douze choix et `more_options` invite à interroger `variants`. Les plafonds du planificateur de quantité restent distincts des capacités de lecture. `history` complète le diagnostic par les [variations des tampons](flux-v32.md) et [l’état des prochaines vérifications](previsions-v32.md).

## V3.1 · Mesures locales et simulation

Avec `game_status`, vérifier `readiness` et `coverage`. Les capacités dépendent des champs présents. Les premières preuves d’identité apparaissent avec le serveur 16. Le serveur 17 complète le diagnostic. Le 18 reconnaît les Pattern Cores ExtendedAE. Voir [les mesures et les délais de collecte](mesures-v3.md).

| Outil     | Exemple                                                             | Résultat et limites                                                                                                                                                                                   |
| --------- | ------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `history` | `{"mode":"shortages","seconds":60}`                                 | Stockages locaux en baisse menacés à 60 min, sans cumul. De 6 à 60 s, filtre `item` possible.                                                                                                         |
| `history` | `{"mode":"yesterday"}`                                              | Deux fenêtres de 60 s au même emplacement, sans `position` ni `item`. Un appel ordinaire par position sur au moins 60 s renvoie aussi `yesterday` si disponible.                                      |
| `history` | `{"mode":"validation","item":"gtceu:graphite_dust","seconds":3600}` | Écarts observés après les prévisions. Position et ID facultatifs. `score` par horizon uniquement avec un ID. La durée filtre les dates de vérification.                                               |
| `history` | `{"mode":"buffers","item":"gtceu:ethylene"}`                        | Séquence récente de scans de base compatibles, en 600 s par défaut. ID obligatoire, position facultative. Chaque variation situe le poste, l’unité, le côté et les deux dates.                        |
| `audit`   | `{"detail":"detailed","iv_target":"gtceu:iv_macerator"}`            | `iv_project` chiffre un projet unique pour un ID `gtceu:iv_*`. Les huit premiers manques sont intégrés. Au-delà, suivre les lignes `iv_project_gap`. Ne pas y additionner le scénario de coque seule. |

Le mode `position` reste la valeur par défaut. Les modes spécialisés excluent `simulation`. La limite habituelle de 1 à 3 600 secondes s’applique à `validation` et `buffers`. Si `forecast_eligible=false`, ne pas annoncer d’autonomie sur la seule foi de `seconds_at_net_draw`. Même quand une tendance est admise, le stock utilisable après réservations reste inconnu.

Dans `audit`, une baisse locale régulière donne au plus une intervention `stock_draw` pour cette cause. Vérifier le détail avec `shortages`. L’absence de risque chiffrable ne garantit aucun stock.

En détail, `production` peut montrer `buffer_changes` pour une quantité et `simulation.fewer_stations` pour une cadence. Cette seconde option réduit le budget d’au moins un ajout, avec son propre panier et sa propre vérification électrique. Si elle est abrégée, réutiliser son `max_additions`. Une branche insuffisante suspend le point de fonctionnement et le gain. `startup_unconfirmed` indique les amorces non couvertes. `production_graph.recycling` expose le support, les pertes et le plafond d’un anneau résolu. Ni le délai réel de transport ni la réception ne sont mesurés.
