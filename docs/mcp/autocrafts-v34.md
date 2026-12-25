# V3.4.1 · Suivre les autocrafts entre les grilles ME

## Patterns avec NBT

Sur le script serveur 21, commencer par `{"mode":"coverage"}` dans `patterns`. Le nombre `associations` comprend les occurrences avec NBT, comptées aussi dans `specific_occurrences`. Les définitions simples restent dans `definitions`. Par provider, `gap` vaut le nombre de cartes moins les associations et les doublons. Contrôler aussi les masques, la troncature et `count_conflict`. Un écart nul à lui seul ne prouve pas une couverture complète.

1. Utiliser `{"mode":"specific","detail":"summary"}` pour retrouver le provider, la grille et le rang de chaque carte spécifique. L’indice `index` part de zéro dans la liste AE2. La case du terminal peut être différente.
2. Affiner avec `grid`, `position` ou l’ID `item` d’une entrée ou d’une sortie. En détail normal, regrouper les lignes par `provider_index`, `index`, `direction` et `slot`. Suivre `offset` puis le curseur pour réunir les options par groupes de huit. Pour les grandes listes des cartes simples, utiliser `variants` avec l’ID du produit.
3. Dans `options`, une valeur `variant_ref` non nulle désigne une clé AE2 spécifique. Comparer les références uniquement sur la même grille dans le même relevé. Le serveur compare les clés avec `AEKey.equals` et garde le contenu NBT sur place. Deux jetpacks de même ID peuvent exiger des variantes différentes.

Une carte spécifique est localisable sans contribuer aux calculs de stock ou de fabrication par ID. L’analyse peut donc rester partielle même quand toutes les cartes sont comptées. Le serveur admet 128 occurrences spécifiques et 1 024 références par relevé, dont 64 au plus pour un même ID sur une grille. Une entrée peut présenter 512 options et une carte 1 024 au total. Un dépassement retire la carte entière et incrémente les omissions. Les plafonds de transmission et les contrôles d’accès restent actifs.

## Trouver la première entrée à vérifier

Commencer par `patterns` en mode `diagnosis`. Le résultat contient un résumé par CPU et, en détail normal ou étendu, les lignes de Crafting Status. `focus.port_check` localise une piste avec la grille, la position du bloc, la face et, quand elle est identifiable, la clé concernée. Les quantités d’objets utilisent `item` et celles de fluide utilisent `mB`.

| Question                                                                  | Arguments de `patterns`                                                                   |
| ------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------- |
| Quel CPU attend et sur quoi ?                                             | `{"mode":"diagnosis","detail":"summary"}`                                                 |
| Examiner une sortie en attente, même intermédiaire                        | `{"mode":"diagnosis","component":"gtceu:molten_uranium_triplatinum","detail":"detailed"}` |
| Distinguer les réseaux qui portent des CPU des grilles de distribution    | `{"mode":"networks","limit":16}`                                                          |
| Inspecter les faces d’un bloc fictif du réseau 1                          | `{"mode":"ports","grid":1,"position":[0,64,1],"detail":"detailed"}`                       |
| Où le gaz figure-t-il dans les réglages, tampons ou simulations publiés ? | `{"mode":"ports","item":"gtceu:helium","detail":"detailed"}`                              |

`position` filtre le CPU dans `diagnosis`, le bloc qui porte la part dans `ports`. `grid` est un indice de 0 à 63 valable sur le relevé courant. Le script 20 utilise les indices 0 à 15. Les identités internes permettent la comparaison malgré un changement d’ordre. Repartir du début si la preuve de pagination change. Lire les pages jusqu’à `next_cursor=null`. Quand un trajet est condensé, reprendre la position de chaque interface et sa grille dans `ports`.

## Exemple de diagnostic

Un Processing Pattern fictif demande deux poussières et 400 mB d’Helium. Le provider regarde un LV Input Bus. La trame indique une capacité d’objet et aucune capacité fluide sur cette face. Le lecteur signale `input_kind` sur Helium. Vérifier si une autre entrée du même multibloc reçoit le gaz et si son réapprovisionnement suffit. Les liens `other_buses` montrent les Import Bus et Export Bus candidats selon les contrôleurs GT communs et les mesures rapprochées. Un contenu `internal` est une quantité dans le bus ou le réservoir. Un solde ne mesure ni le transfert ni le débit.

Si la machine doit conserver son gaz et qu’un circuit séparé l’alimente déjà, vérifier la possibilité d’enlever cette livraison du pattern. Si le provider doit livrer les deux types d’entrée, vérifier un chemin acceptant les deux. Avant de modifier quoi que ce soit, contrôler la recette, l’entrée réelle, le circuit et les autres utilisateurs du pattern. Le MCP laisse le monde et la commande inchangés.

## Lire les signaux

| Signal                                 | Observation et limites                                                                                                                                                                   |
| -------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `input_kind`                           | La capacité Forge de ce type manque sur la face GT en regard. La clé vient d’une entrée sans variante d’un pattern visible unique pour cette sortie.                                     |
| `input_rejected`                       | Le destinataire AE2 a refusé la simulation d’une unité. Le filtre, la place libre et l’état de la machine restent à départager. Une unité acceptée ne garantit pas la place pour un lot. |
| `provider_inactive`, `provider_locked` | Vérifier les canaux, l’alimentation ou le verrou réel. Un réglage de verrou ne suffit pas à lui seul. L’attente d’un résultat pendant un traitement peut être normale.                   |
| `provider_send`, `provider_return`     | Un envoi est encore en file ou un retour est visible. Le tampon lu est le tampon de retour du provider. AE2 conserve la liste détaillée des envois en interne.                           |
| `interface_wait`                       | La même quantité typée a été observée sur la même interface pendant au moins une minute de relevés comparables. Des entrées et sorties entre deux observations peuvent se compenser.     |
| `subnet_filter`                        | Tous les Storage Bus considérés sur la grille de l’interface écartent la clé ou interdisent l’écriture. Une route concurrente ou un autre stockage peut exister.                         |
| `import_filter`                        | Le produit est présent du côté de la sortie et un Import Bus actif de la grille du CPU écarte cette clé. Les autres voies de retour sont à vérifier.                                     |

Un CPU qui avance, des compteurs qui changent ou une recette en cours priment sur un soupçon de blocage. `blocked`, `routing_confirmed` et `delivered` restent inconnus. Le CPU peut employer un autre pattern ou un autre provider. L’icône du groupe, le voisinage et la présence de stock ne prouvent jamais un trajet.

## Contrat et protection des données

- Le serveur 21 inspecte les chunks déjà chargés dans un rayon de quatre chunks. Il conserve les 64 plus grandes grilles accessibles selon leur nombre de nœuds. `grid_scan.seen` indique combien sont retenues. `limited=true` indique qu’au moins une autre grille a été écartée. Le serveur 20 avertissait dès 16 grilles, même en l’absence de dépassement. Le point d’accès `reseaux[].p` est un bloc autorisé qui permet de découvrir la grille. Les câbles nus ne sont pas cartographiés.
- Chaque grille conserve ses stocks et ses CPU séparément. Maximum de 16 CPU par grille, 400 providers et 2 000 définitions par relevé. L’historique des CPU visibles reste comparable si leurs preuves sont valides et si le seul défaut de couverture des grilles est la saturation. Le serveur 19 conserve sa sélection de quatre. Un refus de droit ou une mesure incohérente interrompt la comparaison concernée.
- Jusqu’à 512 ports et 160 000 octets réservés au maximum pour ces lignes dans une enveloppe de 600 000 octets. Les ports peuvent être réduits avant le retrait des compteurs détaillés. `ports_partial` signale les lacunes. Une ligne absente reste inconnue. Le budget de 4 ms est contrôlé entre des groupes d’opérations. Une opération JVM peut le dépasser.
- L’interface ou le bus porte un identifiant de bloc, une grille, une face et un instant. `block` désigne un bloc plein sans direction unique. Les filtres sont limités à 32 clés simples, les tampons à 16. Une quantité de filtre égale à zéro peut décrire un type sans consigne. Les cartes fuzzy, les clés avec NBT et les listes incomplètes empêchent les conclusions de filtrage exact.
- Les sondes utilisent `PatternProviderTarget.insert` en mode `Actionable.SIMULATE`, sur les seules entrées GT compatibles et autorisées. Elles portent sur au plus huit clés simples réservées liées aux sorties en attente de la grille. Aucune insertion réelle, lecture de NBT ou demande de craft. Les capacités et les filtres peuvent être observés même si aucune clé ne justifie de sonde.
- Les mesures rapprochées du CPU et des machines utilisent une tolérance de 15 secondes. L’historique local garde jusqu’à 512 empreintes horodatées de tampons ME par relevé CPU, sans liste de contenu ni configuration. Une autre tâche, une autre grille, une part remplacée, une interruption de preuve ou un autre monde empêche de prolonger l’observation. Voir aussi les [limites de Crafting Status](autocrafts-v33.md).

Consulter [l’installation et le retour arrière](installation.md) et [la qualification](qualification-v3.md) avant de changer de version.
