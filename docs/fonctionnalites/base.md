# Base

## Points d’entrée

- **Y → Base** montre le nombre de coffres mémorisés et les machines connues. Chercher une machine par son nom ou utiliser **Toutes / À vérifier / En marche**. Cliquer sur le groupe pour voir les machines et leurs emplacements.
- **Production…** ouvre un calcul sur l’arbre EMI. La provenance et la fraîcheur des stocks sont contrôlées par [Production](production-projets.md).
- [OngletBase.java](../../mod/src/main/java/fr/assistantia/OngletBase.java) et [GroupesMachines.java](../../mod/src/main/java/fr/assistantia/GroupesMachines.java) construisent la liste. [world.py](../../monifactory_assistant/game/world.py), [storage.py](../../monifactory_assistant/game/storage.py) et [snapshots.py](../../monifactory_assistant/game/snapshots.py) suivent les observations et alimentent le pont.

## Règles à préserver

- Grouper par identifiant de type. Les tiers et les emplacements restent distincts. Une machine unique s’affiche directement. Appliquer recherche et filtre avant de construire les groupes.
- Une observation fraîche du serveur et un relevé ancien ont des statuts différents. Si la liaison cesse, conserver les derniers relevés et indiquer leur âge. Leur présence ne confirme pas l’état actuel de la machine.
- Les coffres mémorisés servent d’indice. Le scanner serveur transmet une liste `jumeau` vide pour un coffre simple et la position X/Z de l’autre moitié pour un coffre double. Deux coffres simples adjacents gardent chacun leur stock. Un coffre double représente un seul stock physique. Les anciens relevés sans cette indication restent lisibles avec la règle historique. Si le chunk de l’autre moitié est déchargé, le premier chunk a une couverture incomplète et le dernier contenu reste daté de sa précédente observation. Respecter les exclusions, la dimension et le monde actif.
- L’interface est en lecture seule. Le résumé provient des données du pont. Garder le dernier relevé valide si une lecture échoue et retrier la liste seulement si le relevé ou le filtre change.
- Le scanner transmet les tiroirs Functional Storage en bois et encadrés, y compris les compactants. Il contrôle les droits FTB Chunks avant la lecture et exclut les contrôleurs et extensions qui exposent d’autres stocks.
- **Y → Réglages → Indicateurs visuels… → Drawers pleins** marque les tiroirs Functional Storage proches dont toutes les cases de stockage ont atteint leur capacité réelle. Le Void Upgrade se reconnaît à la croix jaune-orange entourée. Le Drawer plein sans cet upgrade porte une croix rouge. [Calcul de capacité](../../mod/src/main/java/fr/assistantia/compat/storage/CapaciteDrawers.java)

## Fraîcheur des observations

- **Mémoire vive Python.** La boucle de suivi cherche une trame serveur environ toutes les secondes. Chaque trame acceptée actualise le contenu, les dates et les niveaux de machine qu’elle couvre. Base, la fusion des coffres et le contexte de Discussion utilisent ce relevé. Une observation serveur est en direct si elle appartient à la dernière trame de la dimension active et si sa réception locale date de moins de 15 s. Un bloc hors couverture conserve sa date. Un bloc toujours absent garde la date de sa première absence. À la perte du direct, les derniers relevés restent consultables comme historique.
- **Persistance serveur.** `monde_memoire.json` est chargé à l’ouverture de la mémoire du monde. Le premier relevé modifié déclenche normalement un enregistrement. Ensuite une trame acceptée déclenche l’écriture si la mémoire diffère et si sa date est au moins 30 s après la dernière sauvegarde. Sans nouvelle trame, une écriture différée ordinaire peut attendre la sortie du direct (monde, connexion ou dimension) ou l’arrêt normal. La copie `.bak` est refaite seulement par un enregistrement qui porte un contenu nouveau. Ce contenu inclut les blocs, les objets et l’état visible des machines (`s`, `f`, `se` et le passage en marche ou à l’arrêt). Les dates, la progression, la raison d’attente et les niveaux d’eau, de température et de vapeur peuvent être enregistrés avec une `.bak` inchangée.
  - Si l’écriture échoue, les observations restent en mémoire et la boucle de suivi peut relancer l’écriture en arrière-plan à partir de 5 s, même sans trame serveur. Lorsque le monde est quitté, le contrôleur conserve un enregistrement en attente par chemin et indique son chemin dans le journal. Un retour dans ce monde récupère les observations historiques et laisse l’écriture déjà lancée se terminer avant d’enregistrer un relevé plus récent. À l’arrêt, l’assistant lance une dernière tentative par partition en attente et attend au plus 2 s les écritures. Les partitions dont l’écriture reste non confirmée sont signalées dans le journal et sur la sortie d’erreur. Une interruption du processus peut perdre les observations présentes uniquement en mémoire.
- **Publication serveur pour Java.** `coffres_connus.json` part de la mémoire vive, indépendamment de la sauvegarde. Dès qu’une trame acceptée change le contenu projeté (objets y compris un coffre vidé, blocs ou positions), le contrôleur transmet le texte au fil d’écriture. La projection contient les emplacements des machines. Leurs statuts et niveaux restent dans la mémoire du monde.
  - Pour des changements de date seuls dans le fichier projeté, deux seuils de 60 s s’appliquent. La mémoire renouvelle l’état à publier à la réception d’un changement de contenu du monde ou quand 60 s se sont écoulées depuis son dernier renouvellement. Le contrôleur compare ensuite cet état au dernier export et peut le sauter s’il arrive moins de 60 s après cet export. Un changement de statut de machine à +57 s peut ainsi renouveler l’état sans déclencher d’export et reporter la date suivante à +117 s avec des trames toutes les 3 s. Les seuils règlent la cadence. L’arrêt des trames, l’absence de portée active et les retards ou erreurs d’écriture peuvent prolonger l’attente. Le fil d’écriture peut remplacer un instantané en attente par un plus récent et retenter un échec tant que sa portée est valide. [Mémoire serveur](../../monifactory_assistant/game/world.py), [publication](../../monifactory_assistant/application/game.py), [fil d’écriture](../../monifactory_assistant/game/bridge.py)
- **Mémoire client et lecture Java.** Le script client enregistre le contenu observé dans les menus de stockage suivis. La première modification d’un menu est écrite aussitôt dans `stockage.json`. Les modifications suivantes du même menu sont regroupées pendant 2 s environ, avec écriture au changement ou à la fermeture de l’écran. Un contenu identique ne renouvelle pas sa date. `CoffresConnus` vérifie la présence, la taille, l’identité et la date des deux fichiers environ toutes les 3 s en jeu, hors rendu et si le lecteur est libre. Une lecture instable ou illisible conserve le dernier relevé valide de la connexion. En mode isolé les fichiers sont lus dans le dossier du monde. La fusion prend le plus récent par position, serveur à date égale, avec les dates disponibles sur disque. Un ancien relevé client peut donc rester retenu par Java quand la mémoire vive Python a déjà reçu un relevé serveur plus récent dont la date n’est pas encore publiée. Les relevés restent des indications de collecte et peuvent être anciens sans limite d’âge. [Script client](../../jeu/assistant_ia.js), [CoffresConnus.java](../../mod/src/main/java/fr/assistantia/CoffresConnus.java)
- **Production.** À l’acquisition du calcul, Production relit ses sources propres. Les fichiers de mémoire isolés fournissent des observations historiques, même si leur fichier vient d’être réécrit. Les preuves de stock courant suivent les règles de portée, d’âge, de complétude et de révocation de Production. [Production et anciens projets](production-projets.md#règles-à-préserver)

Le scanner serveur vérifie l’interaction du monde et FTB Chunks avant de lire un bloc. Il
appelle aussi le contrôle natif du propriétaire GregTech avant de lire l’état ou l’inventaire
d’une machine. Le script serveur 5 marque les positions protégées et signale les droits
indisponibles. Base garde la dernière observation datée et suspend l’affichage des quantités.
Seul un relevé complet avec les droits confirmés permet de constater une absence.
La règle couvre aussi les coffres vus seulement dans `stockage.json`. Le masque est publié
dans `coffres_connus.json` et prime sur les quantités mémorisées par Java jusqu’à une observation
autorisée ou à une absence constatée.
Une chaudière avec une mesure d’eau seule affiche le volume et « température inconnue ».

`test_storage_snapshots` rejoue les décisions du scanner, leur effet sur un coffre mémorisé
uniquement par le client et le passage de huit observations à six conteneurs logiques.
`test_world_freshness` vérifie
le résumé et le tableau Base avec et sans température, y compris après redémarrage.

## Peinture et Distinct

[Le lecteur des pièces](../../monifactory_assistant/mcp_server/ports.py) est commun
à `machines` et `multiblocks` en détail. Garder les contenus et la peinture datés
séparément. Vérifier les liens dans les deux sens et compter une seule fois
chaque position partagée. Rejouer `tests.test_mcp_ports`, `tests.test_server_base`
et `tests.test_mcp_electricity`. Voir [les groupes GregTech](../mcp/collecte.md#peinture-des-bus-et-hatches-gregtech).

## Tests à lancer

Lancer ces tests depuis la racine du dépôt avec Python et le JDK 17.

```sh
python -m unittest tests.test_base_groups tests.test_dashboard_layout
python -m unittest tests.test_world_freshness tests.test_storage_snapshots tests.test_world_routing tests.test_world_save_recovery
```

Dans une copie du pack, vérifier deux machines du même type et une d’un autre tier. Replier et déplier leur groupe, filtrer par état puis couper la liaison de test. Vérifier l’affichage des derniers relevés. [Machines regroupées dans Base](../utilisation.md#machines-regroupées-dans-base), [isolation par monde](../isolation-mondes.md).

## Diagnostic MCP

En V3, `audit.actions` borne les interventions de 1 à 10. Les positions et révisions suivent la sonde d’origine. Une sortie isolée et son risque de reconnexion partagent la même action. Les trames incompatibles suspendent le graphe global. Voir [le diagnostic](../mcp/diagnostic.md).

Le [guide de relevé](../mcp/mesures-v3.md) précise les délais et la portée. Comparer deux scans de cuves avec `history` en mode `buffers`, ou deux fenêtres d’activité avec `yesterday`.

Les outils `audit`, `machines`, `transport` et `history` utilisent les [trames attribuées](../mcp/collecte.md). [Inspection](../../monifactory_assistant/mcp_server/inspection.py) sépare motifs d’attente, limites de couverture et mesures historiques. Voir `tests.test_mcp_server`.

En V2, contrôler `coverage_scope`, `waiting_outputs` et les diagnostics topologiques. Les périodes non observées restent explicites dans [les tendances](../../monifactory_assistant/mcp_server/trends.py). Rejouer `tests.test_mcp_v2` et `tests.test_mcp_electricity`.
