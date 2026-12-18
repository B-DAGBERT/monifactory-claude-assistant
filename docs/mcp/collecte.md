# Relevés natifs lus par le MCP

Le serveur MCP consomme les exports locaux que l’assistant produit déjà. L’ouverture
d’un second client ne déclenche aucun relevé en jeu. Le MCP ne simule
aucun clic, n’envoie aucun paquet et ne prolonge jamais un rayon de sélection.

## Provenance et heures

Le JAR `shared.90` et le [script client 24](../../jeu/assistant_ia.js)
marquent les relevés aussi dans le mode historique, sans déplacer les fichiers.
Le [script serveur 15](../../serveur/assistant_ia_serveur.js) conserve les mesures
GregTech de la version 14. Sur serveur dédié, seul son administrateur peut le mettre à jour.
En solo, le JAR lit lui-même les réseaux ME sur le thread du serveur intégré.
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

| Source             | Portée et limites                                                                                                                                                                                                                                                                                                                                                                                                                              |
| ------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `etat.json`        | `cible.p`, `cible.b`, `cible.face` sont la position, le bloc et la face du `BlockHitResult` courant de Minecraft. Un écran ouvert, un `MISS` ou l’absence de cette API laisse la cible indisponible. `pitch` et `yaw` permettent une estimation distincte. L’ancienne cible de menu de `base.json` peut utiliser un rayon étendu.                                                                                                              |
| `monde.json`       | Les blocs techniques visibles dans les chunks chargés autour du joueur, jusqu’à 5 × 5 chunks. Examiner `zone`, `chunks_complets`, `blocs_masques`, `droits_indisponibles` et `erreurs` avant tout rapprochement avec un stock mémorisé.                                                                                                                                                                                                        |
| `base.json`        | La zone des claims et le voisinage ou, à défaut, le voisinage seul. Le client prévoit une première demande après 20 s puis une toutes les 3 min, avec relance possible par le menu. Le script limite les débuts de relevés à un tous les 600 ticks par joueur. `chunks`, `non_charges`, `incomplets`, `masques`, `tronque` et `erreurs` qualifient la couverture. Les mesures d’état peuvent être retirées pour respecter la taille des pages. |
| `patterns_me.json` | Dans les chunks chargés à quatre chunks du joueur au plus, jusqu’à 16 grilles repérées, les quatre plus grandes retenues. Demande toutes les 5 min, relance par le menu espacée d’au moins 20 s, assistant actif. Sans grille l’ancien fichier peut subsister. Il ne prouve alors rien sur les réseaux à la nouvelle position.                                                                                                                 |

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
  `[x, y, z, type, connexions, blocages, peinture, moyenne_A, moyenne_V, sample_ms]`.
  Les anciens relevés s’arrêtent au masque de connexions. `type` indexe
  `types_tuyaux`. Les valeurs supplémentaires indisponibles sont nulles au sens
  JSON (`null`). La peinture vaut `-1` pour un bloc sans teinte. Ne pas
  multiplier les deux moyennes pour en déduire une puissance mesurée.
- Les covers sont dans `machines[].cv` ou `covers_tuyaux[].cv`.
  `filter_mode`, `allow_flow`, `filtre` et `rule` sont facultatifs. Une règle
  simple expose `kind`, `ids`, `blacklist` et `ignore_nbt`, lus sur une copie de
  l’objet filtre. Un Smart Filter, un filtre par tag, une dépendance NBT non
  vérifiable ou une règle inconnue laissent la route conditionnelle.

## AE2 et droits de lecture

[PatternsMe](../../mod/src/main/java/fr/assistantia/PatternsMe.java) en solo et
le script serveur 15 en multijoueur vérifient le bloc de découverte chargé,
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
`reseaux[g].cpus` comprend les Crafting CPU dont tous les blocs sont chargés
et autorisés, jusqu’à 16 clusters et 64 blocs par cluster. `cpus_partial`
signale un dépassement, un refus ou une API indisponible. Chaque ligne donne
`p`, `sample_ms`, `busy`, `active`, `bytes` et `coprocessors`. Si AE2 expose
la tâche, `job` contient `id`, `amount`, `total`, `progress` et `elapsed_ms`.
La progression concerne le travail global, y compris les intermédiaires.
Elle ne prouve ni réception du résultat, ni cause d’attente. Le relevé ne
demande aucun autocraft et n’extrait ni nom de CPU, ni auteur, ni NBT libre.

## Vérifier les changements de collecte

Avec Node.js et un JDK 17, ces tests rejouent les deux scripts, les contrôles
de contexte, la visée native, la déconnexion et la cadence des relevés.

```sh
python -m unittest tests.test_server_base tests.test_server_patterns tests.test_kubejs_exports tests.test_world_identity tests.test_logout_world_references
```

Les scénarios `diagnostics` et `erreurs` du [banc GregTech](../../tests/js/serveur_base.js)
vérifient les motifs traduits, les ingrédients masqués, les sorties manquantes,
les limites de taille et l’isolation des erreurs. Le scénario `energie` compare
une Diode réglée à 2 A et une Diode sans API de lecture. Il couvre un filtre
simple, une Cleanroom à 94 %, une hatch en défaut et des pièces protégées.
Le [banc AE2](../../tests/js/serveur_patterns.js) vérifie que les nœuds
interdits ne sont pas interrogés, que les CPU partiellement protégés restent
masqués et qu’une déconnexion ou une révocation pendant le parcours supprime
l’envoi. Le scénario `ambigus` confronte une clé d’objet et une clé de fluide du même
nom ainsi qu’une variante à NBT. Ces scénarios sont simulés. Le test Forge doit être réalisé en plus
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
  Les dix câbles indiquaient 0 A et 0 V en moyenne. Quatre machines avaient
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

**PENDING sur serveur dédié.** Pour reproduire le contrôle, conserver une
copie du script précédent, installer uniquement
`kubejs/server_scripts/assistant_ia_serveur.js` après autorisation de
l’administrateur et vérifier son empreinte. Après rechargement, contrôler
la version 15 dans `monde` et dans les nouveaux relevés distants, les erreurs
par source et les preuves de droits. Restaurer le fichier précédent puis le
recharger en cas d’écart. Le programme d’installation du MCP n’effectue
aucune de ces opérations sur un serveur distant.
