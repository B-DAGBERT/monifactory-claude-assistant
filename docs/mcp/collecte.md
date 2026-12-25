# Relevés natifs lus par le MCP

Le serveur MCP consomme les exports locaux que l’assistant produit déjà. L’ouverture
d’un second client ne déclenche aucun relevé en jeu. Le MCP ne simule
aucun clic, n’envoie aucun paquet et ne prolonge jamais un rayon de sélection.

## Provenance et heures

Les JAR `shared.90`, `shared.91`, `shared.92`, `shared.93` et `shared.94` avec le [script client 24](../../jeu/assistant_ia.js)
marquent les relevés aussi dans le mode historique, sans déplacer les fichiers.
Le [script serveur 21](../../serveur/assistant_ia_serveur.js) conserve les mesures
GregTech des versions 14 et 15. Sur serveur dédié, seul son administrateur peut le mettre à jour.
En solo, `shared.95` utilise le script 20 ou 21 quand il est disponible. Si ce script manque ou ne répond pas, le JAR lit les grilles sur le thread du serveur intégré. Cette lecture de secours reste limitée à 16 grilles, sans ports ni cartes à NBT.
Le premier relevé automatique ME attend 20 s en solo pour laisser les chunks
et les nœuds AE2 se charger. Une ouverture du menu peut toujours lancer un premier
relevé immédiat. Les demandes de la partie multijoueur gardent leur cadence.
Il faut également installer le script serveur dans l’instance solo pour les données
de base qu’il produit.

Le client 24 lit le registre KubeJS au chargement du script. Dans `etat.json`,
`version_script` identifie le client et `version_mod` le JAR utilisé dans le jeu.
`versions_chargees` donne les versions accessibles de Minecraft, Forge, GTCEu,
AE2, EMI et KubeJS. Une valeur absente reste inconnue, même si le fichier de la
nouvelle version a déjà été installé. Côté serveur, lire `monde.v` et, à partir
de la version 15, `version_serveur` sur les relevés de base et de patterns
distants. Le `v` de ces deux relevés reste la version du format, fixée à 1.
Les patterns solo produits par Forge ne portent pas la version du script serveur.

Le serveur 15 isole les erreurs par demande et par canal. Les trames contiennent
au plus huit noms d’étapes en défaut. Les exceptions Java restent dans le journal
du serveur. Avec les scripts antérieurs, la même exception pouvait se répéter
dans les trois trames et concerner une autre demande. L’erreur `m_43908_` de
la version 12 concerne l’accès à une pile d’ingrédient. La version 14 a ajouté
les lectures `getFirst()` et `first` quand Rhino masque `getItems()` et son
nom SRG. La version 15 signale également une ligne manquante ou tronquée.

- Le contexte local associe `monde_actif`, `session_monde` et `dimension_monde`.
  [IdentiteMonde](../../mod/src/main/java/fr/assistantia/IdentiteMonde.java)
  efface les marques réseau entrantes, vérifie la connexion Forge puis inscrit
  sa propre preuve. Le script client vérifie cette preuve avant de traiter les
  paquets. Les publications remplacent les champs de portée fournis à distance.
  La même position après une reconnexion ne rend pas une observation actuelle.
- Les horodatages sont des millisecondes Unix. Dans `monde.json`, `base.json`
  et `patterns_me.json`, `t` vient du producteur et `recu` du client. Ne pas
  confondre une horloge serveur décalée et un relevé ancien. Pour une observation
  datée `sample_ms` au cours du balayage, l’âge estimé est
  `maintenant_client - recu + (t - sample_ms)`, hors temps de transport.
  Vérifier l’ordre des dates avant d’appliquer cette estimation.
  `debut` borne le balayage quand il existe.
- Le `t` de `etat.json` date l’observation client. Le `t` de `filons_mod.json`
  date l’export de la mémoire des filons. La position d’un filon peut être plus
  ancienne et relever d’une autre dimension du même monde. L’horodatage du fichier
  ne démontre ni présence actuelle du minerai ni quantité restante.
- Le catalogue EMI décrit des recettes du modpack. Son manifeste indique la
  génération et le nombre de parties qui vont ensemble. Ses quantités ne
  constituent aucune preuve d’inventaire. Voir [Recettes et AE2](recettes.md).

## Quelle source choisir

| Source             | Portée et limites                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                            |
| ------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `etat.json`        | `cible.p`, `cible.b`, `cible.face` sont la position, le bloc et la face du `BlockHitResult` courant de Minecraft. Un écran ouvert, un `MISS` ou l’absence de cette API laisse la cible indisponible. `pitch` et `yaw` permettent une estimation distincte. L’ancienne cible de menu de `base.json` peut utiliser un rayon étendu.                                                                                                                                                                                            |
| `monde.json`       | Les blocs techniques visibles dans les chunks chargés autour du joueur, jusqu’à 5 × 5 chunks. Examiner `zone`, `chunks_complets`, `blocs_masques`, `droits_indisponibles` et `erreurs` avant tout rapprochement avec un stock mémorisé.                                                                                                                                                                                                                                                                                      |
| `base.json`        | La zone des claims et le voisinage ou, à défaut, le voisinage seul. Le client prévoit une première demande après 20 s puis une toutes les 3 min, avec relance possible par le menu. Le script limite les débuts de relevés à un tous les 600 ticks par joueur. `chunks`, `non_charges`, `incomplets`, `masques`, `tronque` et `erreurs` qualifient la couverture. Les mesures d’état peuvent être retirées pour respecter la taille des pages.                                                                               |
| `patterns_me.json` | Dans les chunks chargés à quatre chunks du joueur au plus, le script 21 retient jusqu’à 64 grilles parmi les plus grandes et le script 20 jusqu’à 16. Les serveurs antérieurs en publient au plus quatre. Avec `shared.93`, `shared.94` ou `shared.95` et l’assistant actif, demande toutes les 60 s ou 30 s si un CPU autorisé travaille, même en menu hors pause. Relance facultative par le menu après 20 s. Sans grille l’ancien fichier peut subsister. Il ne prouve alors rien sur les réseaux à la nouvelle position. |

Le budget du script est de 4 ms par tick pour chacun des parcours de base et
de patterns. C’est une cible contrôlée entre lots de travail. Un appel de mod
peut dépasser ce budget. La base est bornée à 1 024 chunks, 4 000 machines,
30 000 tuyaux ou câbles et huit pages. Un relevé peut s’arrêter à 60 s.
Ne jamais traduire une clé absente en zéro.

## Machines, réseaux et multiblocs

Les positions `p` suivent l’ordre `[x, y, z]`. Les six bits de face vont de
`down` à `east`, dans l’ordre `down, up, north, south, west, east`.

- Dans `machines`, `sample_ms` date le tick de lecture. `t` est ici le tier,
  `s` l’état de la logique, `r` le motif d’attente, `pr` et `du` la progression
  et la durée. `rc` vient de `getLastRecipe()` après les modifications de
  la machine. Une machine IDLE peut donc conserver la recette précédente.
  Les entrées et sorties de recette ne montrent qu’un représentant par ingrédient.
- Le serveur 15 conserve `r` et lit `reason_key` ainsi que `reason_capability`
  sur les composants de traduction natifs. Avec `recipe.capability.eu.name`,
  `gtceu.recipe_logic.insufficient_out` qualifie la sortie et
  `gtceu.recipe_logic.insufficient_in` l’entrée. Pour une machine IDLE,
  `idle_reasons` rassemble jusqu’à six raisons de rejet de recettes candidates.
  `idle_partial` signale une coupe ou un motif non interprétable.
  Un rejet ne prouve aucune demande de fabrication en cours.
- `rc.partial` signale notamment un ingrédient illisible ou une liste de plus
  de 32 lignes par type et par sens. Une ligne absente ne prouve donc pas une
  recette gratuite. `rc.temperature` donne la température EBF si elle est
  fournie. `rc.conditions` contient jusqu’à seize clés de condition avec les
  indicateurs `reverse` et `or`. Les prédicats ne sont jamais exécutés par le scan.
- Le relevé physique exclut les contrôleurs et connecteurs de stockage.
  Le serveur 15 exclut également les Storage Input, Output, IO et Link de
  Sophisticated Storage et les Ender Drawers de Functional Storage. Leur vue
  distante pourrait représenter des piles déjà relevées dans un autre bloc.
- `ei`, `eo` regroupent les objets par identifiant, `fi`, `fo` décrivent les
  cuves en mB. Une liste vide signifie conteneur observé vide. `items_partial`
  signale une coupe à neuf identifiants côté import ou export. `o` et `fl`
  sont des replis pour inventaires et réservoirs propres. `o` est également
  limité à neuf identifiants. `ci` est le circuit lu dans son emplacement dédié.
  Les variantes NBT ne sont pas distinguées par ces totaux.
- `en` regroupe réserve et capacité en EU, puis tension et ampérage d’entrée et
  de sortie. `in_faces` et `out_faces` sont les prédicats directionnels de la
  capacité GregTech. Il faut encore contrôler la connexion du voisin. `amps`
  provient du réglage `getAmps()` de la Diode. `bank` garde deux chaînes décimales
  pour les grandes réserves. Les champs `in_per_sec` et `out_per_sec` concernent
  uniquement les `NotifiableEnergyContainer`. Ils mesurent les mouvements de la
  réserve pendant une fenêtre native de 20 ticks. Une dépense locale ne garantit
  aucune livraison au bloc suivant. Voir [Électricité](energie.md).
- `parts`, `ctrl` et `clean.receivers` ne sont renseignés qu’après contrôle
  des positions référencées. `parts_partial` et `ctrl_partial` signalent une
  relation incomplète. Les agrégats électriques, bobines et informations de
  Cleanroom du contrôleur exigent une structure formée et des pièces vérifiées.
  `maintenance` est le nombre de problèmes indiqué par la hatch.
  `clean.ready` provient de `isClean()`. Le pourcentage facultatif
  `clean.amount` est l’entier de la ligne native
  `gtceu.multiblock.cleanroom.clean_amount`. La progression et la durée du cycle
  ne suffisent pas à déterminer ce pourcentage.
- Chaque ligne de `tuyaux` suit le format
  `[x, y, z, type, connexions, blocages, peinture, moyenne_A, moyenne_EU_par_tick, sample_ms]`.
  Les anciens relevés s’arrêtent au masque de connexions. `type` indexe
  `types_tuyaux`. Les valeurs supplémentaires indisponibles sont nulles au sens
  JSON (`null`). La peinture vaut `-1` pour un bloc sans teinte.
  Dans GTCEu 7.5.3, `CableBlockEntity.incrementAmperage` ajoute le produit
  A × V au compteur lu par `getAverageVoltage()`. Les deux moyennes couvrent
  20 ticks. [Le lecteur calcule la tension pondérée](energie.md#comprendre-les-résultats-électriques)
  uniquement avec un courant strictement positif et une puissance exploitable.
- Les covers sont dans `machines[].cv` ou `covers_tuyaux[].cv`.
  `filter_mode`, `allow_flow`, `filtre` et `rule` sont facultatifs. Une règle
  simple expose `kind`, `ids`, `blacklist` et `ignore_nbt`, lus sur une copie de
  l’objet filtre. Un Smart Filter, un filtre par tag, une dépendance NBT non
  vérifiable ou une règle inconnue laissent la route conditionnelle.

## Peinture des Bus et Hatches GregTech

Avec le script serveur 16, `decrireBloc` et `etatMachine` identifient les machines
proches. `lireMachineBase` fournit les liens et peut signaler `ds=1`. Une valeur
absente laisse Distinct inconnu. La peinture de `tuyaux` concerne le tuyau seul.

Avec `shared.95`, le complément de peinture est activé pour les scripts 16 à 21 avec les mêmes contrôles de droits et de fraîcheur. Sur les serveurs 18 et 19, le lecteur sait valider le format de peinture, mais le contrôle de version de `PeinturesGregTech` dans `shared.93` ne produit pas ce complément. La couleur reste inconnue. Le diagnostic AE2 utilise les compteurs CPU et les sorties directionnelles, indépendamment de la peinture.

Avec le client 24 et le JAR `shared.91` sur serveur 16 ou les JAR `shared.92` et `shared.93` sur serveur 16 ou 17,
[EchangesKubeJS](../../mod/src/main/java/fr/assistantia/EchangesKubeJS.java)
retire tout champ réseau `peintures`. Après contrôle de la marque de connexion,
de la dimension et des droits, [PeinturesGregTech](../../mod/src/main/java/fr/assistantia/PeinturesGregTech.java)
retient au plus 128 Bus et Hatches d'entrée ou de sortie dans les chunks complets
de la zone 5 × 5. Une trame masquée, des identités dupliquées ou un relevé de
15 s ou plus empêchent cette lecture. Une trame plus récente annule le rappel
en attente. Sur le fil client, dans les 1 500 ms suivant la réception, le lecteur
vérifie la session, la dimension, la proximité, le bloc et la BlockEntity déjà
présente dans le chunk chargé. Il ne charge aucun chunk et n'ouvre aucun menu.

`monde.json.peintures.t` date la lecture locale. Chaque ligne de `lignes`
référence par `i` un bloc de **cette même trame**. `rgb` vient de
`MetaMachine.getPaintingColor()`. Pour un Input Bus, `ds` vient séparément
de `isDistinct()`. Le [lecteur commun](../../monifactory_assistant/mcp_server/ports.py)
vérifie les identités `machine_epoch` et les liens réciproques avec les
contrôleurs formés avant de rapprocher peinture et base. Une nouvelle session,
un bloc remplacé, des droits révoqués ou une trame périmée ne réutilisent
jamais une couleur mémorisée.

Dans GTCEu 7.5.3, `-1` est `UNDYED`. Pour une peinture, `ColorSprayBehaviour`
utilise `DyeColor.getMapColor().col`. Seule une correspondance exacte donne
le nom anglais. Ainsi `0` vaut `#000000` sans nom, et Black vaut `#191919`.
Une ligne sans mesure, une lecture impossible ou un ancien client donnent
`unknown`. Voir [les champs MCP](outils.md#couleurs-des-pièces-gregtech).

Pour une nouvelle recette, `RecipeHandlerList` affecte un Input Bus distinct
à `BUS_DISTINCT`, quelle que soit sa peinture. `RecipeRunner` l'essaie seul.
Les capacités d'objets et de fluides ne contournent pas cette isolation.
Le groupe de sortie initial reste `UNDYED`. Hors Distinct,
`RecipeHelper.addToRecipeHandlerMap` partage les entrées sans peinture entre
les groupes de couleur. Une sortie doit être sans peinture ou du groupe choisi.
Une combinaison compatible ne prouve ni quantité disponible, ni place en
sortie, ni alimentation réelle, ni transfert AE2.

## AE2 et droits de lecture

[PatternsMe](../../mod/src/main/java/fr/assistantia/PatternsMe.java) en solo et
le script serveur depuis la version 15 en multijoueur, également utilisé en solo à partir de la version 20, vérifient le bloc de découverte chargé,
la dimension, les droits du monde, les claims FTB et le propriétaire GregTech
le cas échéant. Le script vérifie de nouveau le point d’accès et la grille
avant publication. La perte de connexion en cours de relevé invalide son envoi.

Pour utiliser le cache de stock, exiger `reseaux[g].node_authorized === true`
en plus des contrôles de contexte et de fraîcheur. Une ancienne version serveur
n’acquiert pas cette preuve par la seule installation du JAR client. Le cache
du réseau ne détaille ni les permissions sur chaque stockage distant ni la
possibilité de retrait. Le relevé retient au plus 3 000 références par réseau,
en priorité celles utilisées par les patterns, puis les grandes quantités.
Une clé absente reste inconnue, même quand `stock_partiel` est faux.
Les quantités de `patterns[].i[][2]` sont également issues de ce cache et
ne doivent jamais être additionnées à `reseaux[].stock`.

Le serveur 15 écarte de `stock` les identifiants en collision entre clés AE2,
les clés à NBT et les unités ambiguës. `stock_ambigu_total` les compte et
`stock_ambigu` en donne jusqu’à 64 par grille. `stock_fluides` distingue les
quantités en mB retenues sur cette grille. Le champ racine `fluides` concerne
les patterns. Le producteur Forge solo de `shared.90` et les anciens scripts
ne fournissent pas ces preuves par clé. Leurs sommes par identifiant peuvent
confondre variantes ou unités.

Les providers doivent être autorisés individuellement. Les limites sont de
400 providers et 2 000 patterns. `providers[].g` désigne la grille et
`patterns[].pv` les index de providers de cette trame uniquement.

Le serveur 16 déduplique les patterns à l'intérieur d'une grille. Le même
pattern installé sur deux grilles garde deux lignes et deux soldes distincts.
Il faut pouvoir représenter toutes les entrées, alternatives et sorties sans
lire le contenu des tags. Le script écarte le pattern entier en présence d'une
clé à NBT, d'une clé de type inconnu, de quantités ou d'unités incompatibles,
ou au-delà de 32 entrées, six alternatives par entrée ou huit sorties. Il ne
publie alors aucune de ses lignes et n'accorde aucune priorité de stock à ses
clés. `patterns_omis` compte les occurrences écartées lors de la lecture et les
lignes retirées pour respecter la taille du message. `tronque` et
`stock_partiel` passent à vrai. Aucune conclusion d'absence ou de complétude
n'est alors possible. Les versions antérieures et le JAR solo `shared.90`
ne donnent pas cette garantie sur les patterns.

`reseaux[g].cpus` comprend les Crafting CPU dont tous les blocs sont chargés
et autorisés, jusqu’à 16 clusters et 64 blocs par cluster. `cpus_partial`
signale un dépassement, un refus ou une API indisponible. Chaque ligne donne
`p`, `sample_ms`, `busy`, `active`, `bytes` et `coprocessors`. Si AE2 expose
la tâche, `job` contient `id`, `amount`, `total`, `progress` et `elapsed_ms`.
Le serveur 16 omet la tâche et signale `cpus_partial` quand sa sortie porte
un tag ou que l'API ne permet pas de vérifier la clé.
La progression concerne le travail global, y compris les intermédiaires.
Elle ne prouve ni réception du résultat, ni cause d’attente. Le relevé ne
demande aucun autocraft et n’extrait ni nom de CPU, ni auteur, ni NBT libre.

### Grilles et ports des serveurs 20 et 21

Le [relevé V3.4](autocrafts-v34.md) ajoute `grid_scan`, `reseaux[].p`, les orientations connues des providers, `ports` et `ports_partial`. Le serveur lit chaque cible sous les droits du joueur, revérifie les accès avant l’envoi et écarte les données du groupe lorsque ses voisins ne peuvent pas être contrôlés. Le client `shared.94` accepte seize réseaux et le script client 24 continue de relayer les messages. En solo, une preuve récente du script 20 active la collecte KubeJS. En l’absence du script, le lecteur Java peut publier les points d’accès sans détails de ports.

### Format 2 sur serveurs 17 à 21 et en solo depuis shared.92

Sur le dédié, le script 18 reconnaît aussi le Pattern Core de l’Assembler Matrix ExtendedAE. Ce bloc publie lui-même ses cartes sur sa grille. Le script contrôle le type natif, la dimension, le chargement, les droits sur la position, le bloc courant, son identité, sa visibilité dans le terminal et sa grille. Il appelle uniquement `getAvailablePatterns()` pour les cartes de ce cœur. Il ne parcourt ni les cases internes ni les autres blocs de la structure. Les contrôles sont repris avant envoi. Le JAR et le script client restent inchangés.

Le compteur `masques` des scripts 17 à 21 signale les providers écartés avant lecture. Le total ne donne ni motif individuel ni nombre de cartes concernées. Voir les [contrôles d’accès](securite.md#v3--changement-dautorisation-en-cours-de-lecture).

Dans le pack testé, un bloc AE2 peut renvoyer un nœud nul à `getGridNode(null)` et exposer sa grille sur une ou plusieurs faces. Après les contrôles d’accès, les deux producteurs essaient dans ce cas les six directions. Une face sans nœud est ignorée. Si deux nœuds exposent des grilles différentes ou qu’une lecture échoue, ce point d’accès est écarté. Le dédié reprend le contrôle à l’envoi.

Les alternatives d’une entrée doivent avoir la même quantité et la même unité. Le script 21 accepte jusqu’à 512 options par entrée et 1 024 par carte, contre 256 et 512 sur les scripts 17 à 20 et en secours natif. Une clé simple doit être sans tag et rester identique après `dropSecondary()`. Le script 21 isole les [occurrences avec NBT](autocrafts-v34.md#patterns-avec-nbt) dans `specific_patterns`. Une entrée illisible invalide toute la définition. Les quantités de plusieurs clés équivalentes ne sont pas cumulées deux fois.

`pattern_format=2` ajoute par provider les compteurs `omis`, `doublons` et le tableau `rejets`, limité à 32 lignes par provider et 256 par trame. Le lecteur rapproche les associations distinctes, les doublons et les refus de `n`. Les suppressions pour respecter le budget incluent toutes les occurrences de chaque définition retirée. En cas de conflit, une absence de recette reste indéterminée. [Modes de diagnostic et motifs](outils.md#v32--couverture-ae2).

Sur les serveurs 17 à 21, `cpu_survey_complete` distingue les limites des patterns d’une perte de visibilité CPU. Les droits, les dates, les clés simples et la cohérence des identités restent obligatoires. La sélection courte des retours attendus explore la sortie finale et au plus deux sorties de huit entrées de plan, pour huit retours positifs au plus. Les détails sont facultatifs. [Suivi des autocrafts](autocrafts-v32.md).

### Crafting Status des serveurs 19 à 21

`attentesCpu` garde le relevé court et utilise une expression de fonction compatible avec la portée de Rhino. `statutCpu` publie `job.crafting_status` avec `partial` et `entries`. Une ligne contient `[identifiant, unité, stored, active, pending]`. Le serveur lit les retours actifs même si leur pattern a quitté la liste des démarrages, la cible, les sorties des tâches, les réserves et les entrées simples. Les lectures absentes restent à `null`. Le nombre de clés et le temps de parcours sont bornés. En cas de dépassement de taille, le détail est sacrifié avant les données de base. [Interprétation et plafonds](autocrafts-v33.md).

Le client 24 et `PatternsMe` transportent ce complément sans modifier le format général des patterns. Les tests `tests.test_server_patterns` et `tests.test_mcp_v33_diagnosis` vérifient le trajet synthétique du serveur au client stdio.

## Continuité des observations avec le serveur 16

Les nouveaux champs sont facultatifs. Chaque identifiant est un entier compris entre 1 et
2⁵³ − 1. Comparer uniquement à monde, connexion, dimension et droits compatibles.
Une absence interdit d'affirmer la continuité d'un objet. L'identifiant change aussi
si le jeu recrée l'objet après déchargement. Cela ne prouve pas une intervention du joueur.

| Champ                                                            | Source et signification                                                                                                                                                                                                  |
| ---------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `monde.blocs[].m.machine_epoch`, `base.machines[].machine_epoch` | Même instance Java de `MetaMachine` à cette position. Un autre bloc du même modèle reçoit un nouveau numéro.                                                                                                             |
| `active_ticks` à côté de `machine_epoch`                         | `RecipeLogic.getTotalContinuousRunningTime()` depuis le début de la séquence de travail. Sur GTCEu 7.5.3, la sortie de `WORKING` remet le compteur à zéro. Un changement de recette sans arrêt ne sépare pas les durées. |
| `reseaux[].grid_epoch`                                           | Même objet `Grid` malgré un changement d'ordre des grilles. Le nombre de nœuds et le rang dans le tableau ne prouvent pas l'identité.                                                                                    |
| `reseaux[].cpus[].cpu_epoch`, `job.job_epoch`                    | Même cluster dans cette grille à cette position, puis même tâche fournie par `craftingLogic.getJob()`. Deux commandes identiques successives ont deux tâches distinctes. Le code ne lit ni lien, ni auteur de tâche.     |

Le parcours des grilles du serveur dédié conserve uniquement les identités autorisées
lors des deux lectures successives. Après la lecture du stock, une dernière passe contrôle
les CPU et providers retenus, toujours par pas soumis au budget de 4 ms. Les points d'accès
aux grilles sont revérifiés avant l'envoi. Un refus pendant cette passe écarte la trame entière.
Pour invalider l'ancien cache, le serveur 16 renvoie dans la même connexion et dimension
un témoin vide avec le numéro de demande, `droits_indisponibles=true`, `masques=1`,
`tronque=true` et `stock_partiel=true`. Ce témoin ne contient ni position, ni grille, ni
stock, ni CPU, ni détail d'erreur. Le même signal couvre un contrôle de droits indisponible
ou un parcours sans aucune grille accessible après un refus. Le nombre 1 représente le
refus global, sans indiquer combien de blocs sont protégés.

La vérification reste étalée sur plusieurs ticks. Un ancien fichier peut subsister
si le voisinage est vide sans refus, si le paquet se perd ou si la connexion change.
Sans nouvelle trame, le client ne sait pas dater une révocation intervenue entre deux demandes.
Les patterns solo du JAR `shared.90` et les scripts jusqu'à la version 15 restent sans ces identités.

Le script garde des clés faibles et compare les objets par identité au moyen des collections
Java autorisées par KubeJS. Les numéros partent d'une nouvelle valeur aléatoire au chargement.
Jusqu'à huit connexions et 4 096 positions de machines par connexion sont suivies.
Un contrôle tous les 200 ticks libère les entrées inactives depuis plus de 7 200 ticks.
Au-delà des plafonds, ou si les classes Java sont absentes, les relevés restent disponibles
sans la preuve supplémentaire. Les mêmes limites de taille des trames continuent de s'appliquer.

Sur GTCEu 7.5.3, `getTransferRate()` d'une Pump Cover ou d'une Conveyor Cover donne son réglage.
`ItemPipeBlockEntity.getTransferred()` sert à la répartition des destinations et peut diminuer.
Le script ne sollicite pas `getTransferredItems()`, qui met à jour l'état interne du compteur.
Un masque de faces de réception de Fluid Pipe ne permet pas de chiffrer une arrivée d'Ethylene.

### Installation et retour arrière pour l'administrateur

1. Vérifier la version du pack et les prérequis Forge, KubeJS, FTB Chunks et GregTech.
   Pour ME, vérifier la version AE2 embarquée et les droits sur les nœuds utilisés.
2. Sauvegarder le script existant **hors** de `kubejs/server_scripts`. Vérifier l'empreinte
   SHA-256 de l'archive 19 puis de son unique entrée `kubejs/server_scripts/assistant_ia/assistant_ia_serveur.js`
   après extraction dans un répertoire temporaire. Deux archives étiquetées 15 ont existé.
   La variante de `fb670dd` contient le calcul `canauxLibres` repris de la version 16 à la version 19.
   Pour Nitroserv, suivre la [procédure du propriétaire](../../README.md) et préserver le sous-dossier.
3. Après autorisation, remplacer uniquement ce fichier puis recharger les scripts ou
   redémarrer le serveur. Contrôler `monde.v`, `base.version_serveur` et
   `patterns_me.version_serveur` sur des trames distantes nouvelles. Vérifier les erreurs
   et les champs réellement présents. En cas d'écart, restaurer le fichier sauvegardé,
   contrôler son empreinte et recharger de nouveau. Si le script était absent, retirer
   uniquement le nouveau fichier avant rechargement.

## Vérifier les changements de collecte

Avec Node.js et un JDK 17, ces tests rejouent les deux scripts, les contrôles
de contexte, la visée native, la déconnexion et la cadence des relevés.

```sh
python -m unittest tests.test_mcp_ports tests.test_server_base tests.test_server_patterns tests.test_kubejs_exports tests.test_world_identity tests.test_logout_world_references
```

Les scénarios `diagnostics` et `erreurs` du [banc GregTech](../../tests/js/serveur_base.js)
vérifient les motifs traduits, les ingrédients masqués, les sorties manquantes,
les limites de taille et l’isolation des erreurs. Le scénario `energie` compare
une Diode réglée à 2 A et une Diode sans API de lecture. Il couvre un filtre
simple, une Cleanroom à 94 %, une hatch en défaut et des pièces protégées.
Le [banc AE2](../../tests/js/serveur_patterns.js) vérifie que les nœuds
interdits ne sont pas interrogés, que les CPU partiellement protégés restent
masqués, qu'une déconnexion interrompt l'envoi et que la révocation d'un droit ne
laisse passer que le témoin vide. Le scénario `ambigus` confronte une clé d’objet
et une clé de fluide du même nom ainsi qu’une variante à NBT. Les scénarios
`incomplets`, `variantes`, `tache-nbt` et `deux-grilles` vérifient les omissions
et l'isolation du stock. Ces scénarios sont simulés. Le test Forge doit être réalisé en plus
sur une copie muette, avec une génération de catalogue neuve et un dossier
d’exports initialement vide.

## Essai V1 du 18 décembre 2026 sur copie

Le démarrage de référence a utilisé macOS Apple Silicon, Minecraft 1.20.1,
Forge 47.4.13 et Monifactory 0.13.8 en solo, avec volume principal à zéro.
Le JAR `shared.90` a été compilé sous JDK 17. Les scripts client 23 et serveur
14 étaient chargés. Dans le dossier de test initialement vide, un battement
technique de l’interface Python rendait possibles les exports natifs. Un script
de test assurait uniquement la fermeture. Aucun geste de fabrication ou de
transfert n’a été joué.

- Même portée constatée sur `etat`, `monde`, `base`, `patterns_me`,
  `inventaire_joueur` et `filons_mod`. La visée Minecraft portait sur la
  face supérieure d’un Tin Cable.
- Sur 25 chunks, 19 machines et 10 câbles ont été échantillonnés pendant un
  balayage de 1 973 ms en temps écoulé. Les 29 dates étaient dans l’intervalle.
  Onze machines avaient les deux masques électriques et les deux compteurs.
  Les dix câbles indiquaient 0 A et 0 EU/t en moyenne. La tension reste inconnue. Quatre machines avaient
  une dernière recette avec entrées et sorties. Le relevé n’était pas tronqué.
- Les deux grilles de sept et six nœuds avaient une preuve d’accès et des
  listes de CPU vides. Aucun provider ne figurait dans ce relevé.
- Le catalogue EMI comprenait 134 288 recettes réparties sur neuf parties de
  même génération. Le manifeste ne signalait aucun échec d’export. Parmi les
  22 009 compléments, aucun ne portait `partial`. Ces nombres caractérisent
  cette génération, les listes de recettes pouvant changer au chargement.

Les flux électriques non nuls, la Diode, la Cleanroom, les filtres et un CPU
actif restent couverts par simulation uniquement. Les essais sur serveur dédié,
Mac Intel et Windows sont **PENDING**.

## Essai V2 du 18 décembre 2026 sur copie

**PASS pour la collecte modifiée.** Une nouvelle copie solo muette du pack
0.13.8 a démarré sans ancien export, avec le même témoin de présence et le même
dispositif de fermeture. Aucun geste de jeu. Le JAR `shared.90` construit
avec JDK 17 et les scripts client 24 et serveur 15 ont été vérifiés par
SHA-256 sur la copie. Le registre lu en jeu confirme Minecraft 1.20.1,
Forge 47.4.13, GTCEu 7.5.3, AE2 15.4.10-cosmolite.36, EMI 1.1.22 et
KubeJS 2001.6.5-build.16. `game_status` a confirmé la compatibilité des
trois producteurs et la visée sur la face supérieure d’un Tin Cable.

- Les six trames personnelles avaient la même identité de connexion.
  Les listes d’erreurs de `etat`, `monde`, `base` et `patterns_me` étaient
  vides. Les journaux KubeJS ne signalaient aucune erreur. Les deux essais
  V1 et V2 totalisent chacun 142 événements Forge de niveau ERROR avec les
  mêmes effectifs par journaliseur. Aucun n’a été attribué à l’assistant.
  Les mentions de `m_43908_` dans les mixins ne sont pas un échec d’appel
  Rhino. Le message `Cannot find function m_43908_` n’est pas apparu.
- Le relevé de 25 chunks a duré 3 836 ms en temps écoulé. Les 19 machines
  et 10 câbles ont des dates dans cette fenêtre. Onze machines publient faces
  et compteurs. Les dix câbles publient des courants nuls. Les trois attentes
  portaient les clés d’entrée insuffisante et de capacité EU dans les deux
  trames. Les quatre dernières recettes conservaient entrées et sorties,
  dont une EBF avec température. Deux grilles autorisées de sept et six nœuds
  étaient visibles sans CPU ni provider. La branche de collecte ME distante
  n’a pas été exécutée dans ce monde solo.
- Les douze appels stdio ont répondu sans erreur de protocole pendant la
  session. `machines` a identifié une entrée EU insuffisante, `stock` trois
  références portées et `history` deux mesures. La cause de sortie saturée
  est couverte par simulation. Elle n’était pas présente dans ce monde.

**PARTIAL pour EMI.** Sous forte pression mémoire, quatre retards du serveur
intégré ont atteint jusqu’à 27 166 ms. Aucune mesure n’isole l’effet du MCP.
La sonde qui attendait le catalogue entier a dépassé son délai. Le contrôleur
a demandé la fermeture après 580 itérations. Le dernier état indiquait 59 %
d’export, cinq parties écrites et aucun manifeste. Les appels `recipes` et
`production` ont correctement indiqué `UNKNOWN` avant la fin de l’export.
Forge s’est arrêté normalement (code 0). Le contrôleur a signalé le relevé
incomplet (code 1). Ne pas réutiliser les mesures de ce lancement pour une
comparaison de latence à charge équivalente.

**PENDING sur serveur dédié lors de cet essai V2.** Ce chemin historique de test est remplacé sur Nitroserv par le [sous-dossier de l’installation actuelle](installation.md#migration-v3-du-lecteur-local). Pour reproduire le contrôle sur une copie V2, conserver une
copie du script précédent, installer uniquement
`kubejs/server_scripts/assistant_ia_serveur.js` après autorisation de
l’administrateur et vérifier son empreinte. Après rechargement, contrôler
la version 15 dans `monde` et dans les nouveaux relevés distants, les erreurs
par source et les preuves de droits. Restaurer le fichier précédent puis le
recharger en cas d’écart. Le programme d’installation du MCP n’effectue
aucune de ces opérations sur un serveur distant.

## Essais V3 du 19 décembre 2026 sur trois copies solo

Chaque lancement repart d'une copie du pack 0.13.8 sans export, avec audio coupé,
profil de test et connexions distantes bloquées. Le banc simule uniquement le battement
de présence de l'interface Python. Des scripts locaux comptent les ticks, lisent les FPS
et demandent la fermeture normale de la copie. Aucun geste de fabrication, transfert,
interaction de menu ni changement de bloc. Le registre confirme Minecraft 1.20.1,
Forge 47.4.13, GTCEu 7.5.3, AE2 15.4.10-cosmolite.36, EMI 1.1.22 et
KubeJS 2001.6.5-build.16. Le JAR `shared.90` et les scripts client 24 et serveur 16
sont vérifiés sur disque et dans les relevés.

Le premier lancement a terminé l'export de 134 290 recettes. Il manquait en revanche
les identifiants des 19 machines. Dans le Rhino du pack, les constructeurs à capacité
entière de `WeakHashMap` et `IdentityHashMap` recevaient une carte nulle. Un essai
sur deux objets distincts de valeur égale reproduit ce défaut. La version corrigée
construit chaque carte depuis une entrée unique de type `Map` et distingue les objets.
Le banc Node.js et le Rhino hors jeu ne suffisaient pas à reproduire cette surcharge.

Sur la seconde copie, le collecteur a lu 25 chunks, 19 machines et 10 câbles en 649 ms.
Les 29 horodatages appartiennent à cette fenêtre. Les 19 identités de machine distinctes
concordent entre base et proximité. Dix postes fournissent le compteur de ticks continus.
Le MCP voit les deux grilles autorisées de sept et six nœuds, sans CPU ni provider.
Les six exports personnels partagent la portée de connexion.

Le manifeste est apparu 226,9 s après le lancement de la seconde copie.
Il réunit neuf parties de la même génération, 134 286 recettes et
21 998 compléments. Aucune recette en échec, aucune ligne ignorée, aucun complément
marqué partiel. L'index MCP valide la génération mais relève **42 identifiants
contradictoires**. Ainsi, `generation_complete=true` et `complete=false` sont compatibles.

Deux clients stdio neufs ont reçu les douze réponses sans erreur de protocole.
Ces essais portent sur le code Python disponible au moment de chaque lancement.
La relecture à horloge contrôlée des six captures est distincte du test natif.
`game_status` signale
le décalage entre les trames. `history` retrouve l'identité de la machine interrogée.
Sur six captures, les 19 identités restent inchangées entre les lectures et entre
les deux sources. `patterns`, `transport` et `mining` restent à `UNKNOWN` pour les
demandes sans correspondance exploitable dans ce montage.

Quatre fenêtres de 26 s comparent le collecteur local d'historique MCP, après export et
sans déplacement. Les producteurs du jeu restent actifs. Les mêmes scripts de mesure
observent les FPS une fois par seconde environ et datent chaque groupe de 20 ticks serveur.

| Collecteur MCP | Lectures FPS / serveur | FPS médians | FPS moyens | TPS observés |
| -------------- | ---------------------: | ----------: | ---------: | -----------: |
| Arrêté         |                26 / 26 |          10 |        9,9 |       20,000 |
| Actif          |                26 / 26 |          10 |        9,8 |       19,994 |
| Actif          |                26 / 26 |          10 |        9,8 |       20,001 |
| Arrêté         |                26 / 26 |          10 |        9,8 |       19,982 |

La cadence d'affichage basse de la copie, les fenêtres courtes et l'absence de gestes
limitent cette comparaison. L'effet causal sur une partie active, le coût des producteurs
Forge et KubeJS eux-mêmes et la latence de Discussion restent non mesurés.

Les deux premières copies se sont arrêtées normalement, code 0. Aucune erreur dans les trois
journaux KubeJS de chaque copie. Chacune a produit 148 événements Forge de niveau ERROR,
sans mention de l'assistant dans ces événements. Les six événements supplémentaires
par rapport au lancement V2 se répartissent entre quatre erreurs de résolution de noms
et deux erreurs de chargement de données Placebo. Le réseau distant était bloqué.
Le serveur intégré de la seconde copie a signalé un retard de 4 530 ms pendant le
chargement, avant la comparaison. Aucune mesure ne permet d'en attribuer la cause.

### Contrôle après les corrections des patterns et du refus de droits

Sur la troisième copie, le script serveur est identique à l'unique fichier de
l'archive 16 après extraction. Le manifeste apparaît 204,6 s après lancement,
avec 134 310 recettes et 22 008 compléments sur neuf parties. Aucun échec, aucune
ligne ignorée ni aucun complément partiel. La relecture des deuxième et troisième
générations retrouve dans chacune 42 identifiants contradictoires de l'espace
`toomanyrecipeviewers`. Ils sont absents de l'index par identifiant, des compléments
et des index par catégorie, entrée et sortie. Aucun de ces deux catalogues ne
permet donc de conclure à l'exhaustivité des recettes.

Le relevé couvre 25 chunks sur 459 ms, dont 19 machines et 10 câbles avec
horodatages dans cet intervalle. Les deux captures concordent sur les 19
identités entre base et proximité. Dix machines exposent `active_ticks`. Les
deux grilles restent autorisées, sans CPU ni provider. Les douze outils MCP 3.0
ont répondu sur stdio, dont six observations dans `history`. Le serveur intégré
signale un retard de 3 014 ms au chargement. Sur 148 événements Forge de niveau
ERROR, aucun ne mentionne l'assistant. KubeJS ne signale aucune erreur.
Fermeture de la copie avec code 0.

Hors jeu, le Rhino du pack a traité des tableaux Java de simulation. Il a retenu
le pattern simple et écarté celui avec une entrée à NBT et celui avec une sortie à NBT.
Les cinq témoins de refus issus du banc serveur ont remplacé le fichier précédent
dans une relecture des méthodes `PatternsMe.transmettre`, `publier`, `nommer` et
du rédacteur `Ecritures` avec dépendances Minecraft simulées. Une ancienne
connexion et une autre dimension ont chacune été rejetées dans les cinq cas.

Le parcours ME distant reste **PENDING**. La copie solo utilise le lecteur Forge pour ME.
Le banc Node.js du script serveur vérifie séparément le changement de tâche à sortie
identique, le changement de CPU, le tri des grilles, le refus après lecture d'un CPU ou
d'un provider, la reconnexion, le rechargement du script, les plafonds et le repli sans
collections Java. Pour les machines, il vérifie un remplacement à la même position
et une perte de droit suivie d'un retour d'accès.

## Essai de peinture du 23 décembre 2026 sur copies

Le JAR `shared.91` a été compilé sous JDK 17. Les copies muettes utilisaient
Forge 47.4.13, GTCEu 7.5.3, le script client 24 et le script serveur 16
inchangé. Le pilote de test a appelé les setters natifs sur le serveur de la
copie. Il n'a joué ni clic de bombe de peinture, ni fabrication, ni transfert.

Les cinq pièces étaient un LV Input Bus, un LV Output Bus, une LV Input Hatch,
une EV Nonuple Input Hatch et une HV Output Hatch. Contrôler successivement
l'état sans peinture, Red et Blue sur des pièces différentes, le changement
du bus Red en Blue avec Distinct activé, le retrait des peintures avec Distinct
désactivé, la réapplication puis la reconnexion.

- En solo, les six trames et leurs bases attribuées ont fourni 30 mesures
  concordantes. Le premier arrêt a échoué dans LWJGL pendant l'indexation EMI
  après la sauvegarde. La reprise du monde puis l'arrêt après export EMI ont réussi.
- Sur serveur dédié local, le premier démarrage est resté au menu. La connexion
  directe a permis les cinq premières observations complètes. Le lecteur MCP
  en stdio a restitué Red (`10040115`, `#993333`), Blue (`3361970`, `#334CB2`)
  et le changement de Distinct. Le retrait a produit `-1` sur les cinq pièces.
  Après reconnexion, les cinq valeurs et le mode du bus concordaient encore
  dans la trame Forge de la nouvelle session. Le délai du pilote a expiré avant
  le renouvellement de la base. L'assertion de six paires monde/base a donc
  échoué avec cinq paires valides. La dernière proximité a été vérifiée
  séparément, sans joindre la base précédente. La requête multibloc après
  reconnexion sur serveur dédié reste à vérifier. Les deux processus de ce
  dernier essai se sont arrêtés avec un code nul.
- `tests.test_mcp_ports` utilise une façade fictive. Le test de bout en bout
  simule le niveau client et ses MetaMachines, exerce le pont Java et le fichier
  produit puis interroge `machines` et `multiblocks` par JSON-RPC. Il distingue
  les deux moules et les neuf cuves du Nonuple partagés des références de chaque
  contrôleur. Les cas de refus, de remplacement et de reconnexion sont simulés.
