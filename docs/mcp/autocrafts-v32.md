# Suivi des autocrafts AE2 en V3.2

Demander « Quels Crafting CPU travaillent et quels retours attendent-ils ? » Pour suivre une tâche, laisser un autocraft déjà en cours et comparer plusieurs relevés près du réseau ME. L’outil `patterns` lit les observations locales. Il ne lance, ne reprend et n’annule aucune commande.

Depuis la V3.3, utiliser [`patterns` en mode `diagnosis`](autocrafts-v33.md) pour localiser une attente et distinguer l’évolution des composants de celle du compteur global. `jobs` conserve le récapitulatif des CPU.

## Cadence en jeu

Avec le JAR `shared.93`, l’assistant actif et une partie hors pause, le mod demande un relevé chaque minute, même si le terminal reste ouvert. Dès qu’une grille autorisée signale un CPU occupé, la prochaine demande est prévue 30 secondes après la précédente. Chaque nouvelle réponse doit confirmer cette activité pour maintenir la cadence. En cas de refus, de réponse absente ou de déconnexion, le suivi rapide s’arrête. Les serveurs 18 et 19 et le script client 24 restent compatibles.

Le MCP reste en lecture seule. Garder son processus actif pour comparer les relevés reçus pendant le même autocraft. Les intervalles concernent les demandes du mod. Un scan retardé ou une tâche très courte peuvent laisser une seule mesure exploitable.

## Lire le réseau

Appeler `patterns` avec ces arguments.

```json
{
  "mode": "jobs",
  "detail": "detailed",
  "limit": 8
}
```

Sans filtre, `observations` contient les CPU occupés, puis les CPU au repos. Ajouter `"item": "ae2:cell_component_16k"` pour chercher uniquement les tâches dont ce produit est la cible finale. Un composant intermédiaire attendu ne suffit pas pour sélectionner la tâche. Le mode `jobs` fonctionne sans le catalogue EMI. Garder le mode `analysis` pour évaluer la faisabilité d’une nouvelle commande et `coverage` pour examiner les omissions de patterns.

- Les compteurs `cpus_seen` et `busy_seen` portent sur les CPU visibles avant filtrage. `cpus_matching` donne le nombre de lignes correspondantes. Le mode `jobs` examine jusqu’à 16 CPU par grille et 64 au total. Le mode `analysis` conserve sa liste courte de 16 CPU.
- Repasser `next_cursor` dans `cursor` avec les mêmes arguments pour continuer. La pagination ne mélange pas deux relevés. Un changement de preuve demande de recommencer la lecture.
- `job_tracking` résume les tâches sélectionnées sur toutes les pages. `jobs_seen` reste inconnu si aucune tâche ne correspond dans une vue incomplète. `identified` compte les identités disponibles. `advanced` et `unchanged` comptent les tendances comparables. `suspended`, `waiting` et `storage_issues` comptent les signalements observés. L’absence de signal ne permet pas d’exclure une attente. `delivered` reste inconnu.

## Interpréter une ligne

| Champ                                               | Interprétation                                                                                                                                                                                                                          |
| --------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `sample_ms`                                         | Date de lecture du CPU en millisecondes depuis l’époque Unix.                                                                                                                                                                           |
| `active`, `busy`                                    | Disponibilité du CPU et présence d’une tâche, deux états distincts.                                                                                                                                                                     |
| `job.item`, `job.amount`, `job.unit`                | Produit et quantité demandée initialement. Depuis la version 17, le serveur précise l’unité `item` ou `mB` lorsqu’elle est disponible. La quantité restante est inconnue.                                                               |
| `job.progress`, `job.total`, `job.progress_percent` | Indicateur interne pondéré. Quand `total` vaut 2 147 483 647, `progress_basis` indique `fixed_scale`. Aucune conversion en objets livrés ou en durée restante.                                                                          |
| `job.suspended`                                     | Suspension signalée par AE2. Vérifier si elle est volontaire.                                                                                                                                                                           |
| `job.tasks_count`                                   | Nombre d’entrées du plan avec des démarrages encore à faire. Une valeur nulle peut coexister avec des retours attendus.                                                                                                                 |
| `job.waiting`                                       | Jusqu’à huit quantités positives attendues par clé simple, en `item` ou en `mB`. Sur les versions 17 et 18, le serveur n’interroge qu’une sélection de sorties. `waiting_partial` vaut donc toujours `true` quand la liste est fournie. |
| `candidate_providers`                               | Jusqu’à quatre positions de Pattern Providers proposant cette sortie sur la même grille et dans la même unité. Leur participation à la tâche reste à vérifier.                                                                          |
| `cant_store_items`                                  | Sur un CPU actif sans tâche, AE2 signale une difficulté à ranger des restes. Vérifier le stockage du réseau.                                                                                                                            |
| `next_check`                                        | Contrôle proposé pour ce CPU lorsque les observations le justifient.                                                                                                                                                                    |

Les témoins facultatifs des serveurs 17 et 18 peuvent manquer. Une liste vide, un identifiant non représentable ou un provider non relevé ne prouve aucune absence. Une attente observée peut correspondre à une machine qui travaille normalement.

## Comparer deux relevés

Le relevé ME doit être autorisé et dater d’au plus six minutes. Chaque échantillon CPU est horodaté pendant la collecte et au plus 65 secondes avant la publication. Le stockage historique conserve une projection des identités, des positions et des compteurs. Il exclut les listes de retours, le contenu du plan et les stocks ME.

Sur les versions 16 à 19, une tendance requiert la même position et les trois identités `grid_epoch`, `cpu_epoch`, `job_epoch`. Un changement d’indice de grille seul est toléré. Le produit, la quantité cible et l’échelle doivent rester identiques. Les unités doivent coïncider quand elles sont fournies. Deux anciens relevés dépourvus d’unité restent comparables. Le temps écoulé doit avancer avec le temps des mesures, à 1,5 seconde près, sauf [pause ou attente sans retour actif attestée](autocrafts-v33.md#distinguer-une-recette-lente-dun-arrêt). Une baisse du compteur peut correspondre à du travail ajouté. Elle interrompt la comparaison sans établir qu’un nouvel autocraft a démarré.

La fenêtre remonte jusqu’à 20 mesures consécutives dans la dernière heure. Une interruption d’accès observée, une grille incomplète, une trame illisible, un CPU au repos, une identité remplacée ou un intervalle supérieur à six minutes coupe la comparaison. Les actions entre deux échantillons restent inconnues.

Sur macOS, les métadonnées du fichier peuvent changer après sa publication. Le lecteur invalide la preuve, relit la trame et vérifie les droits. Si seul `ctime` a changé, le collecteur conserve le point existant sans compter une nouvelle mesure. À date de mesure identique, un changement de fichier, de date d’écriture, de taille ou de contenu rompt la série. L’empreinte de comparaison reste en mémoire.

- `trend.status` compare les deux derniers relevés avec `advanced` ou `unchanged_samples`. `span_ms` et `progress_delta` décrivent cet intervalle.
- `samples`, `window_ms` et `window_progress_delta` couvrent toute la fenêtre comparable. `unchanged_ms` mesure uniquement la suite récente de relevés identiques.
- Après au moins une minute de valeurs identiques sur une tâche inachevée sans suspension signalée, le diagnostic propose un contrôle P2. Vérifier les entrées, la machine et le retour du produit avant de relancer. Ce signal ne prouve aucun blocage.

Un export tronqué du serveur 16 conserve les observations ponctuelles et interrompt le suivi. En versions 17 à 19, une omission de patterns peut laisser `job_tracking.cpu_coverage_complete` à `true` si le serveur confirme séparément la collecte complète des CPU et si toutes les vérifications locales aboutissent. La couverture des recettes reste partielle.

Quand le serveur 17, 18 ou 19 a exclu un provider avant la lecture, les CPU autorisés restent comparables si leurs listes sont complètes sur les grilles visibles et si les trois identités concordent. `cpu_coverage_complete` reste faux. Sans tâche visible, `jobs_seen` vaut `null`. Un CPU redevenu libre clôt la comparaison. Cette observation ne permet pas de distinguer une livraison, une annulation ou une autre fin de tâche.

Si le serveur repère plus de quatre grilles, il publie les quatre plus grandes. Le même suivi partiel s’applique lorsque la trame du format 2 confirme cette limite, sans exclusion de provider ni saturation de leur liste. Les compteurs de providers doivent correspondre à chaque grille, les nœuds doivent être autorisés et toutes les listes de CPU publiées doivent être complètes. Une seule liste de CPU partielle interrompt la série. La comparaison ne fournit aucune information sur les tâches des grilles écartées.

## Vérification locale

```sh
python -m unittest tests.test_mcp_v32_jobs tests.test_mcp_v3_observations tests.test_mcp_v31_provider.ActiveJobs tests.test_mcp_v2.CPUComparison
```

Ces tests utilisent des relevés synthétiques et un client MCP local. La qualification en jeu demande des mesures sur un même autocraft déjà en cours.
