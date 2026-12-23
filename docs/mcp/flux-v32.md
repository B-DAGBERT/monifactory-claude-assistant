# Suivre les tampons d’Ethylene

Appeler [`history`](outils.md) en lecture seule avec l’ID de la ressource. La fenêtre par défaut est de 600 secondes. Ajouter `position` pour isoler un poste.

```json
{ "mode": "buffers", "item": "gtceu:ethylene", "seconds": 600, "detail": "detailed" }
```

Le résultat détaillé de `production` sans cadence cible reprend aussi ce bilan dans `buffer_changes` si des tampons sont comparables. Les quatre premiers exemples accompagnent les groupes. Utiliser les pages de `history` pour parcourir tous les postes.

## Lire le bilan

Un tampon correspond à une ressource, une position, une unité et un champ d’entrée, de sortie ou de stockage interne. Les cuves du même champ se lisent ensemble. Exemple synthétique sur trois relevés espacés d’une minute, en mB d’Ethylene.

| Tampon | Départ | Après 1 min | Après 2 min | Solde `delta` | Ajouts minimaux `min_in` | Retraits minimaux `min_out` |
| ------ | -----: | ----------: | ----------: | ------------: | -----------------------: | --------------------------: |
| Sortie |    100 |         180 |         100 |             0 |                       80 |                          80 |
| Entrée |    110 |          95 |         110 |             0 |                       15 |                          15 |

Un solde nul peut cacher de l’activité. Les hausses successives donnent une borne basse des ajouts et les baisses donnent celle des retraits. Des mouvements qui se compensent entre deux relevés restent invisibles. `net_per_min` décrit la variation moyenne de réserve par minute réelle entre les deux dates du poste. La dernière variation figure dans `last_delta`.

Les groupes de `flow.groups` séparent les entrées, les sorties et les réserves internes par unité. Une même quantité peut passer par plusieurs tampons. Additionner les groupes compterait cette quantité plusieurs fois. Deux contrôleurs qui partagent un hatch peuvent tous les deux afficher sa réserve. Seul le hatch indépendant contribue au groupe. Les lignes `grouped=false` restent consultables séparément.

### Localiser une coupure possible

Si une sortie prend 70 mB et qu’une entrée perd 60 mB au même moment, `flow.check` peut signaler leurs positions et les deux variations. Vérifier d’abord que ces postes doivent être reliés, puis la demande en aval, les faces de sortie, les filtres et le trajet avec `transport`. Ces signes peuvent aussi venir de deux lignes indépendantes. Le contrôle porte uniquement sur le dernier intervalle commun, dans la même unité et à deux positions distinctes.

Sans compteur de réception par ressource, les débits de production, de consommation, de livraison et la part inexpliquée restent inconnus (`null`). Un transfert entre les deux postes reste à démontrer.

## Contrôler la couverture

- `window` donne la durée demandée, la durée couverte par les scans retenus, leur nombre, l’écart maximal entre scans et le décalage entre postes. Les dates par poste priment pour son solde par minute.
- La dernière paire fixe les tampons comparables. La série remonte tant que chaque tampon reste identifiable et renseigné. Une mesure absente, une identité remplacée, une trame inexploitable ou un écart supérieur à quatre minutes coupe la série. `break_reason` donne la cause et `excluded` dénombre les exclusions de la dernière paire. Une cuve sans ID ne démontre aucun solde pour le fluide précédent.
- Un poste sans témoin de continuité ou sans heure individuelle conserve son solde local. Les bornes et la variation par minute exigent ces deux preuves et une vue indépendante. Les groupes exigent en plus des scans sans recouvrement et au plus quinze secondes de décalage entre postes par scan.
- `flow.partial` signale une couverture limitée. Un relevé actuel tronqué donne `coverage=truncated` sans positions. Une vue indisponible ou révoquée donne `coverage=unavailable`. La couverture `observed` se limite aux tampons visibles de la série.
- Le calcul retient jusqu’à 24 scans dont l’actuel. Le décodage de l’historique est borné à 1 Mio par scan et 8 Mio au total. Un changement de la série invalide le curseur.

Les cas synthétiques et les contre-exemples de double comptage se trouvent dans [les tests du bilan](../../tests/test_mcp_v32_flux.py).
