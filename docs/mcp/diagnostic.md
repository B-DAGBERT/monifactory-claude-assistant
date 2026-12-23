# Diagnostic en jeu

## Par où commencer

- **Pourquoi cette machine est-elle IDLE ?** Appeler `game_status` puis `machines` avec `mode=target`. Pour vérifier une intention précise, passer l’ID du produit en `item`. Examiner `candidates`, les quantités, le tag, la machine, le circuit, puis la Cleanroom. Le champ `last_recipe` peut être antérieur au blocage. Pour une colonne utiliser `column`, pour le voisinage du même type `group`.
- **Manque de courant** — sur la position de la machine ou de l’Energy Hatch, appeler `power`, puis comparer une simulation à la lecture initiale. Un ampérage inconnu rend la marge incertaine. Une réserve pleine à un instant donné ne prouve pas une production durable. Utiliser `history` sur 60, 300, 900 ou 3 600 secondes pour suivre les intervalles disponibles.
- **Pattern introuvable** — ouvrir [la couverture par provider](outils.md#v32--couverture-ae2) avec `patterns`, `mode=coverage` et `detail=detailed`. Comparer les totaux et les motifs avant de déplacer une carte. Pour les substituts possibles, rechercher la sortie dans `mode=variants`.
- **Autocraft en attente** — chercher la sortie avec [`mode=jobs`](autocrafts-v32.md). Vérifier la progression sur deux relevés, les retours attendus et les éventuelles suspensions. Utiliser ensuite `mode=analysis` pour simuler une nouvelle commande. Comparer le stock et les entrées de la machine avec `stock` et `machines`. Une quantité non reçue n’indique pas à elle seule quel CPU a échoué.
- **Flux ou rupture de stock** — consulter [les variations de tampons](flux-v32.md) et [l’état des prévisions](previsions-v32.md) dans `history`. Une série interrompue ne permet pas de dater une rupture.
- **Quel trajet pour Raw Diamond ?** Cibler le coffre, relever sa position, puis appeler `transport` avec `item=gtceu:raw_diamond`. Les embranchements sont des possibilités. Les filtres indisponibles, capacités et autres ingrédients restent des vérifications à faire. La simulation ne consomme aucun objet.
- **Production de masse** — rechercher le stock de la cible, puis `recipes` et `production`. Un débit nominal suppose 20 ticks/s et des entrées alimentées. Contrôler le maillon dominant avant de dimensionner une deuxième machine. Pour une ressource à miner utiliser `mining` dans la bonne dimension.
- **Audit de base** — commencer par `audit`, vérifier la zone, puis détailler `machines` en `blocked` ou `idle`. Le signalement classe les symptômes, sans convertir automatiquement le nombre de machines arrêtées en pertes.

## Si un relevé manque

| Symptôme                           | Vérification                                                                                                                                                               |
| ---------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Aucun monde actif                  | Le jeu est-il en partie avec le bon profil ? Comparer l’instance configurée et la version réellement chargée. Les lectures échouent volontairement à la déconnexion.       |
| Position connue, cible vide        | Fermer le menu et pointer un bloc à portée. Le rayon est celui de Minecraft, sans extension artificielle.                                                                  |
| Diode reconnue sans réglage        | Le script serveur doit pouvoir lire `getAmps()`. Simuler des valeurs explicites en gardant la valeur actuelle inconnue.                                                    |
| Pas de `base.json` récent          | Laisser les chunks se charger et attendre le balayage normal ou ouvrir le menu de l’assistant. En multijoueur vérifier avec l’administrateur la version du script serveur. |
| ME sans preuve de nœud             | Un ancien script ou une lecture non autorisée ne fournit pas `node_authorized`. Aucune quantité ne doit être extrapolée.                                                   |
| Carte ou coffre ancien             | Vérifier les dates des observations, la dimension et la partition. Les fichiers d’une autre session ne doivent pas être recopiés dans la session courante.                 |
| Recettes manquantes                | Attendre la fin de l’export EMI et vérifier la génération complète. Une publication partielle n’est pas exploitable.                                                       |
| Historique vide                    | Vérifier que le MCP était actif et qu’une trame a été publiée avec la machine visible. La rétention ne crée pas de mesures avant le premier appel.                         |
| Résultat partiel ou contradictoire | Relire les preuves et les limites, puis faire une nouvelle requête ciblée. Ne jamais lever un masque ni réutiliser un résultat révoqué.                                    |

Les compareurs de [recettes](recettes.md) et de [réseaux électriques](energie.md) détaillent les calculs et leurs limites.

## Raccourcis V2

- **Relevé global** — `audit` donne les états et les causes groupées. Avec `coverage_scope=nearby`, la topologie complète reste inconnue. Utiliser `game_status` pour situer l’âge du relevé manquant. Les versions installées sur disque peuvent différer des versions chargées.
- **Énergie** — lire `waiting_outputs`, puis les diagnostics `isolated_output`, `reconnection_overload` et `unfed_diode`. Une attente en sortie peut coexister avec une vraie branche interrompue. Valider chaque tronçon avant d’envisager une reconnexion.
- **Rentabilité** — comparer `production.installed_line` et `history`. Une étape supplémentaire ne relève pas le plafond si une autre reste limitante. Contrôler d’abord l’intrant au débit maximal de la ligne.
- **Accès IV** — demander `audit` détaillé. Reprendre chaque étape avec `recipes` et la quantité voulue, puis viser le contrôleur pour vérifier température, alimentation et environnement. Comparer les membres du tag de circuits, sans les compter comme autant de prérequis cumulatifs.
- **Autocraft** — les grilles visibles et les CPU comparables bornent l’analyse. En cas d’identité ou de droits absents, aucune tâche ne peut être déclarée à l’arrêt. [Limites](limites-connues.md).

## V3 · Une action avant un investissement

1. Lire `audit`, son horodatage et les limites de couverture. Un poste IDLE n’autorise pas de diagnostic de panne. Si une reconnexion présente un risque, contrôler le câble commun, les injections et le courant avant tout changement. Ne pas additionner le gain d’une branche isolée et celui de son raccordement.
2. Comparer `production` à budget nul puis avec le budget envisagé. Vérifier les intrants externes, les apports réservés, la place et la puissance sur les branches proposées. Relire le stock local si le coût reste partiel. Une quantité en machine ne constitue pas un stock libre.
3. En cas d’arrêt AE2, demander la sortie exacte et sa quantité à `patterns`. Vérifier la première dépendance, les droits et la réception à la machine. Un CPU stable peut simplement attendre. Pour un fluide, rapprocher la cuve et les compteurs d’émission et de réception sur le même intervalle. Si seuls les niveaux existent, conserver l’attribution inconnue.
4. Après un changement manuel, comparer deux fenêtres de même portée et demande avec `history`. Les trames brutes couvrent au plus une heure. Pour les relevés d’activité d’hier, voir [les fenêtres comparables](mesures-v3.md). Quand les états divergent entre proximité et base, utiliser la date individuelle et attendre des trames concordantes.
