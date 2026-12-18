# Contrat des outils

Noms du serveur `monifactory`. Les noms qualifiés affichés par Codex peuvent inclure son préfixe. Pour une question sur la partie, préférer ces lectures aux fichiers bruts. Consulter `game_status` si la position, la connexion ou la cible sont déterminantes. Utiliser les relevés habituels en cas d’absence du serveur.

## Arguments et exemples

Tous acceptent `detail` parmi `summary`, `normal` (défaut) et `detailed`, `limit` de 1 à 50 (12 par défaut), `cursor` et `expected_proof` facultatifs. Les positions sont des tableaux de trois entiers X, Y, Z dans la dimension active. Un ID est complet, par exemple `gtceu:diamond_dust`. Une quantité est un entier de 1 à 10 000 000. Les champs inconnus, mauvais types et dépassements sont refusés.

| Outil         | Arguments spécifiques                                                                                                                                                                                             | Exemple JSON                                                                                          |
| ------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------- |
| `game_status` | Aucun. Position en blocs, orientation, objet, menu et cible si le client les connaît.                                                                                                                             | `{}`                                                                                                  |
| `machines`    | `mode` parmi `target` par défaut, `column`, `group`, `nearby`, `nearest`, `idle`, `blocked`. `position`, `search`, `radius` de 1 à 256 (24), `item` attendu. Bloquées et IDLE portent sur la couverture complète. | `{"mode":"group","item":"ae2:cell_component_16k","detail":"detailed"}`                                |
| `stock`       | `source` parmi `all`, `personal`, `me`, `container`, `machine`, `history`. `item`, `position` et `quantity` facultatifs.                                                                                          | `{"item":"gtceu:diamond_dust","quantity":1000}`                                                       |
| `recipes`     | `item` obligatoire, texte anglais, ID ou #tag. `quantity` et `sort` parmi `stock`, `time`, `energy`, `cost`, `machines` et `yield`.                                                                               | `{"item":"gtceu:exquisite_diamond_gem","quantity":100,"sort":"time"}`                                 |
| `power`       | `position` facultative, sinon tous les réseaux. `simulation` peut fixer ampères, charges EU/t, simultanéité, réserve et production.                                                                               | `{"position":[10,65,20],"simulation":{"amps":[{"position":[9,65,20],"amps":4}],"simultaneous":true}}` |
| `patterns`    | `item` facultatif, sortie ou recette exacte. Compare entrées, providers et dépendances visibles, signale les CPU accessibles.                                                                                     | `{"item":"ae2:cell_component_16k"}`                                                                   |
| `multiblocks` | `position` de contrôleur ou de pièce facultative, `simulation` pour les entrées, les dimensions extérieures et la propreté.                                                                                       | `{"simulation":{"compare_cleanroom":true,"size":[9,7,9],"cleanliness":0}}`                            |
| `transport`   | `position` de départ ou bloc visé, `kind` parmi `item` et `fluid`, `item` facultatif, `depth` de 1 à 128, par défaut 48 sauts par segment.                                                                        | `{"position":[10,64,5],"kind":"item","item":"gtceu:raw_diamond"}`                                     |
| `production`  | `item` exact obligatoire et `quantity` (1 par défaut).                                                                                                                                                            | `{"item":"gtceu:titanium_ingot","quantity":1000}`                                                     |
| `mining`      | `item` facultatif, nom de matériau, par exemple `diamond` ou `iron`.                                                                                                                                              | `{"item":"diamond","limit":5}`                                                                        |
| `audit`       | Aucun. Machines par tier, états, multiblocs, progression, déficits par réseau et activité AE2 accessible.                                                                                                         | `{"detail":"summary"}`                                                                                |
| `history`     | `position` ou cible réelle, `seconds` de 1 à 3 600 (60).                                                                                                                                                          | `{"position":[10,65,20],"seconds":900,"detail":"detailed"}`                                           |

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

`history.periods` sépare proximité et base. Avec quatre échantillons, les moitiés de la fenêtre sont comparées. Les intervalles de plus de 7,5 s restent sans mesure. Les arrêts comptés sont des transitions observées. Les variations nettes de réserves sont en EU par seconde écoulée. L’autonomie `seconds_at_net_draw` suppose une baisse sans remontée avec couverture continue de l’intervalle entre le premier et le dernier point. Voir les [limites](limites-connues.md).
