# Réseau ME et terminal AE2

## Points d’entrée

- Ouvrir un terminal de stockage ou de fabrication AE2 avec un **Recipe Tree** sélectionné.
  Le panneau **Réseau ME** propose **Prendre** pour l’objet choisi et **Tout** pour le reste.
  Pendant un retrait, **Arrêter** ou un autre clic dans le terminal interrompt la suite.
- **Commander** ouvre la quantité de fabrication dans AE2. **Suivi AE2** ouvre l’état des CPU
  et permet de consulter ou d’annuler un job dans le terminal natif.
- [TerminalMe](../../mod/src/main/java/fr/assistantia/compat/emi/TerminalMe.java) lit les
  entrées natives, affiche les quantités et déclenche les retraits. [StockFabricationEmi](../../mod/src/main/java/fr/assistantia/compat/emi/StockFabricationEmi.java)
  partage le stock utile avec l’arbre EMI et déduplique le chevauchement possible avec les tampons.
- [PatternsMe](../../mod/src/main/java/fr/assistantia/PatternsMe.java) relève les patterns AE2
  des réseaux ME proches pour Discussion, sans rien retirer ni commander.
  [Vérification des patterns](discussion-ia.md#vérification-des-patterns-ae2)

## Règles à préserver

- Compter le stock annoncé par le terminal même avec un filtre de recherche. Pour une même
  variante issue du terminal et d’un tampon, conserver la plus grande quantité. Un bus de stockage
  peut déjà compter ce tampon.
- Déduire les poches, les sacs pris en compte et les tampons. Retenir les composants prêts avant
  les matières de leur branche. Seules les entrées natives en stock autorisent le retrait.
  Le volume du réseau couvre la branche fluide de
  l’arbre tant que le terminal est ouvert. **Prendre** et **Tout** mesurent ce volume en mB.
- Pour un retrait sous 1 000 mB, essayer d’abord une **Glass Vial** compatible, puis un drum.
  À partir de 1 000 mB, utiliser un drum. Si les poches ne contiennent aucun contenant
  utilisable, prendre un drum vide compatible dans les objets stockés dans ME. Il faut
  une case libre pour y ranger ce drum ou pour isoler un contenant empilé.
  AE2 remplit le contenant jusqu’à sa capacité ou à épuisement du stock.
  Le volume peut dépasser le besoin affiché. Après confirmation du dépôt dans les poches,
  le volume porté est pris en compte par EMI et peut servir à **Envoyer**. Chaque liquide
  différent demande un contenant distinct. Si le contenant manque, **Tout** poursuit avec
  les autres ingrédients disponibles.
- Relire le terminal et l’arbre au clic. Prendre les piles entières lorsque la quantité et
  la place le permettent, puis les demi-piles. Pour le solde, compléter en priorité une pile
  de même variante. Le solde rejoint le curseur avant un seul dépôt par case. En solo, ses
  prises unitaires s’exécutent dans une même tâche serveur. Sur serveur distant, le client
  envoie ces prises à la suite. Dès le premier gain du curseur, il demande le dépôt dans
  une case pouvant recevoir tout le lot. Il compte uniquement le gain confirmé dans les poches.
- En solo, le panneau relit les entrées objet sur le thread du serveur intégré. Il examine les
  postes visités pour la recette sélectionnée et les machines desservies par un bus d’export du
  réseau ouvert, y compris les sous-classes ExtendedAE. La recherche parcourt les classes
  concrètes indexées par la grille AE2, dans les chunks chargés de la dimension du joueur, à 48 blocs au plus. Les droits
  du monde, de GregTech et de FTB Chunks sont vérifiés avant la lecture de l’inventaire.
  Si le seul bus est démonté pendant cette ouverture, le panneau peut encore vérifier le même
  bloc déjà identifié. Un changement d’arbre, de menu serveur, de réseau, de bloc ou un
  déchargement invalide cette association. À la réouverture, sans poste identifié ni baisse ME
  observée, le quota repart du besoin de l’arbre. Une nouvelle visite permet de vérifier le bain.
  Une case d’entrée couvre uniquement les consommables de son opération, à concurrence de son contenu.
  Une livraison par bus laisse Suivi à son état précédent. Seule une réception de la sortie
  peut faire avancer le compteur du papier reçu.
- **Prendre** et **Tout** actualisent ce calcul au clic puis avant chaque nouveau lot à retirer.
  Une ligne entièrement couverte reste visible à zéro. Si plusieurs postes sont ambigus, si leur
  lecture est refusée ou si du stock quitte le réseau sans destination vérifiable, le panneau
  indique **Poste à vérifier** si la quantité à retirer en dépend. Une icône **?** signale que
  tout le retrait de cet objet dépend d’entrées machine inconnues. Son survol indique le nombre
  exact d’objets en stock dans AE2 et rappelle la possibilité d’un retrait manuel. Pour une
  variante commune à deux branches, la part certaine reste disponible avec **Prendre** et **Tout**.
  Une baisse ME entre le clic et la première prise suit cette même règle.
  Le serveur intégré suit les quantités natives en 64 bits par clé AE2, y compris
  au-dessus du plafond utilisé pour le calcul du plan. Après chaque retrait, il déduit de sa référence le gain
  physique du curseur ou de la poche. Un import ultérieur actualise cette référence.
  Au traitement de la demande, il relit les entrées et les quantités sur le même thread que
  l’interaction native AE2. Si le bain a changé depuis le calcul client, il demande un nouveau
  calcul du quota avant de retirer. Une baisse sans poste vérifiable suspend les branches concernées.
  Sur serveur distant, **Prendre** et **Tout** retirent aussi les ingrédients GregTech.
  Le quota utilise le besoin de l’arbre, les stocks personnels et tampons et le stock natif
  du terminal. Le survol précise que les entrées des machines distantes échappent à ce calcul.
  Des matières déjà chargées au poste peuvent donc être proposées à nouveau.
  [Observation des entrées](../../mod/src/main/java/fr/assistantia/compat/emi/EntreesTerminalMe.java)
- Fermer le terminal invalide son relevé. Un curseur occupé empêche le départ. Après un arrêt,
  vérifier le curseur et le stock restant avant de reprendre.
- Pour le plan des moules, garder le dernier relevé des moules de fonderie et d’extrusion
  après la fermeture du terminal. Une nouvelle ouverture, une déconnexion ou un changement
  de dimension remplace ou efface ce relevé. Au clic, **Prendre** relit le stock du terminal ouvert.
- **Prendre** et **Tout** signalent à Suivi les quantités déposées dans les poches. Le passage
  par le curseur reste une étape intermédiaire. Après Échap, seul le dernier dépôt déjà envoyé
  peut encore être confirmé, y compris par la mise à jour serveur de la case dans le menu fermé.
  Suivi déduit ce dépôt de la réapparition dans la même case des poches, même après 120 secondes.
  Le dépôt est rapproché dès qu’il apparaît dans le relevé des cases, même si le départ simultané
  d’un objet identique maintient le total constant. Un gain indépendant de la même variante
  dans une autre case reste éligible. Un retrait ME ne
  prouve pas la machine d’origine.

Le volume d’un fût porté ou relevé dans le tampon réduit le quota liquide. Un fût visible par un bus de stockage ME est dédupliqué comme objet. Le quota est calculé en mB, et le retrait reste confirmé par le transfert natif.
Si la recette accepte deux fûts pour le même besoin d’objet, elle peut réserver le plus petit et utiliser le volume de l’autre. `ParcoursStockTest` vérifie le quota dans les deux ordres du tampon.

## Commander depuis l’arbre EMI

- Le plan du terminal alloue d’abord les poches, le backpack, le tampon et le stock physique ME.
  Pour 12 Fused Quartz demandés, 3 portés et 4 en cellule, il affiche **Prendre 4** et **Commander 5**.
  Au premier composant manquant que le réseau sait fabriquer, la proposition couvre cette quantité
  dans le panneau et la recherche s’arrête sur cette branche. Un autre besoin des mêmes ingrédients
  reste visible. Les autres vues de l’arbre continuent à utiliser leurs relevés et leurs lots confirmés.
- L’option **Commander** dépend de la clé exacte annoncée par AE2, qui inclut le NBT, même à
  stock zéro. Au clic, le panneau relit le terminal et l’arbre avant d’envoyer l’action native
  `AUTO_CRAFT`. Le champ du menu de quantité s’initialise côté client. Le joueur poursuit dans AE2,
  qui calcule le plan, vérifie le CPU et traite la confirmation, les erreurs et l’annulation.
- La version AE2 du pack (`15.4.10-cosmolite.36`, embarquée par Moni Labs) synchronise des
  informations de suivi natives. Elles ne fournissent pas de lien vérifiable entre un clic du
  panneau et le job accepté. Les commandes restent dans **Suivi AE2**. Les sous-recettes restent
  actives dans EMI, et une sortie est comptée au prochain relevé physique du terminal.
- Si le pattern manque, **Recette** ouvre la recette choisie dans EMI. Sur le terminal d’encodage,
  **Transférer** utilise le remplisseur EMI. Pour la recette Fused Quartz du pack, la grille
  reçoit **3 Quartz → 1 Fused Quartz**. Le moule bloc reste dans le bus d’entrée du Multi Smelter.

## Canaux sur les câbles

Activer **Réglages → Indicateurs visuels… → Canaux AE2**. En bout de câble, `+8/16` signifie que tu peux encore raccorder huit appareils à un canal chacun. Si deux branches partagent le même tronçon, leurs réserves ne s’additionnent pas. Le nombre après la barre donne la capacité du câble sur cette face, limitée par le câble adjacent.

Le serveur suit le chemin actuel vers le ME Controller et retient le plus petit nombre de canaux libres sur les nœuds traversés. Il s’arrête à la face du contrôleur. Sans contrôleur, le plafond du réseau entier s’applique. Le calcul est refait à chaque relevé. Pendant le démarrage du réseau, les repères disparaissent. `+0/16` indique une saturation, `+∞` le mode illimité et `?` un trajet impossible à vérifier (par exemple une liaison sans direction physique ou un accès refusé en amont).

Sur une copie en mode ×2, raccorder six ME Drives au tronc et deux à la branche. Vérifier `+8/16` à l’extrémité, puis `+9/16` après retrait d’un Drive sur le tronc. [Calcul de la capacité disponible](../../mod/src/main/java/fr/assistantia/IndicateursReseaux.java).

## Tests à lancer

Depuis la racine du dépôt, dans l’environnement de développement avec JDK 17.

```sh
python -m unittest tests.test_visual_indicators
python -m unittest tests.test_me_terminal_panel tests.test_me_export_bus tests.test_emi_backpack_tree
python -m unittest tests.test_me_autocraft tests.test_mouse_release
python -m unittest discover -s tests -p test_native_production_lots.py -v
python -m monifactory_assistant.commands.scenarios parcours-stock
```

Sur une copie du pack, vérifier **Commander 5** avec 3 Fused Quartz portés et 4 en ME, puis
**Commander 12** avec les deux stocks à zéro et le pattern présent. Rejouer sans pattern et
vérifier le transfert de la recette. Essayer une variante NBT différente, un double clic,
un refus du CPU, une annulation, un changement d’arbre et une reconnexion. Comparer les quantités
avant confirmation, dans le suivi natif et après retour physique des sorties dans ME.

Pour AS-008, demander un papier, laisser le bain à 0 EU avec une canne et 100 mB de distillat,
puis conserver une canne en cellule et les poches vides. Comparer la visite préalable du bain
et la livraison par bus pendant l’ouverture du terminal. Dans les deux cas, le quota doit être
zéro et le curseur vide après **Tout**. Pour deux papiers, **Prendre** retire juste la deuxième canne.

Dans une copie du pack, vérifier le retrait en piles, le changement de filtre et un tampon
exposé par bus de stockage. Après Échap pendant un dépôt, rejouer la resynchronisation à 5 s
et à 125 s. Dans les deux cas, le second lot attend l’arrivée d’un autre objet physique.
Le test `collecte_me_total_constant` rejoue à 125 s le départ de l’ancien engrenage de la case 8
au moment où le dépôt apparaît en case 4. Seule la nouvelle arrivée en case 9 complète le lot 2.
Voir [Le terminal ME](../emi-transferts.md#terminal-me)
et [le test de retrait en jeu](../recette-fabrication.md#retrait-par-piles-dans-le-terminal-ae2).

Le contrat de retrait rejoue **Tout** avec 207 objets et vérifie trois piles de 64 et une de 15.
Pour **Prendre**, il vérifie que 15 objets complètent en un dépôt une pile de 49 en solo.
Il couvre aussi le protocole d’un serveur distant, un refus en cours de lot et la livraison
entre le clic et la première prise, avec un bain inconnu ou vérifié.

Le contrat rejoue aussi un import compensant la première pile, suivi d’un export avant la
troisième prise, une baisse d’une unité sur un stock supérieur au plafond du plan et une
livraison après l’émission de la requête. Il mesure la cellule, le bain, les poches, le curseur
et les extractions natives effectuées.

## Diagnostic MCP

Avec le [lecteur V3.4.1](../mcp/autocrafts-v34.md), `networks` et `ports` montrent les grilles et les faces. Le script 21 passe de 16 à 64 grilles et distingue les variantes à NBT en mode `specific` sans les ajouter au stock par ID. Sur les serveurs 20 et 21, `diagnosis` compare le lot prévu aux capacités de l’entrée GT, aux filtres et aux tampons. Vérifier `tests.test_mcp_v341`, `tests.test_mcp_v34`, `tests.test_server_me34`, `tests.test_server_ports34` et `tests.test_mcp_v32_solo`.

Pour une commande bloquée, [`patterns` en mode `diagnosis`](../mcp/autocrafts-v33.md) utilise `attentesCpu` et `statutCpu` sur le serveur 19, puis `crafting_status.read`, `job_machines.inspect_routes` et `job_diagnosis.diagnose`. `History.adjacent_activity` vérifie les transitions d’état. Les réserves du CPU restent exclues du stock libre. Rejouer `tests.test_mcp_v33_diagnosis`, `tests.test_mcp_v33_history` et `tests.test_mcp_v33_machines`.

En V3.2, contrôler les [occurrences par provider](../mcp/outils.md#v32--couverture-ae2) et [les tâches actives](../mcp/autocrafts-v32.md) indépendamment. Les scripts serveur 17 et 18 et le collecteur solo `PatternsMe.Lecture` des JAR `shared.92` et `shared.93` produisent le format 2. Avec `shared.93`, le [suivi automatique](../mcp/autocrafts-v32.md#cadence-en-jeu) continue dans un terminal ouvert tant que le jeu tourne. Le lecteur passe par `patterns.survey_of`, `pattern_coverage.counts`, `jobs` et `History.compare_jobs`. Rejouer `tests.test_mcp_v32_coverage`, `tests.test_mcp_v32_solo`, `tests.test_mcp_v32_jobs` et `tests.test_server_patterns`.

La V3 simule une nouvelle quantité séparément par grille. Le serveur 16 omet les patterns à représentation incertaine et transmet un témoin vide lors d’un refus détecté. Seuls des identifiants concordants de grille, CPU et tâche permettent une comparaison de progression. Contrôler `first_gap` et la réception séparément. Voir [les contrats](../mcp/outils.md).

La simulation accepte un zéro explicite exact dans la grille. Un CPU attribué à deux grilles suspend la conclusion. Rejouer [les cas de reprise](../../tests/test_mcp_v3_reprise.py) et vérifier la portée par [deux relevés](../mcp/mesures-v3.md).

Le script serveur 15 et le JAR solo `shared.90` publient la preuve `node_authorized` et les CPU accessibles. L’outil `patterns` vérifie les associations par grille. Le cache ne garantit aucun retrait. [Droits et tests AE2](../mcp/collecte.md) · [Correspondances EMI](../mcp/recettes.md) · `tests.test_mcp_recipes`.

En V2, distinguer doublon exact, variante de recette, provider voisin et alimentation prouvée. La comparaison temporelle d’un CPU exige des échantillons autorisés de la même tâche. Voir `tests.test_mcp_v2.CPUComparison`.

### Qualification du lecteur 3.1 avec le serveur 16

Le [guide de mesure](../mcp/mesures-v3.md) décrit les témoins positifs de CPU sur une trame tronquée. Le [diagnostic des recettes](../mcp/recettes.md) précise les besoins directs encore calculables. L’alerte `molecular_pattern_mismatch` exige le type exact `ae2:processing_pattern` et un provider reconnu sur une grille autorisée. L’icône Extended Molecular Assembler justifie une vérification de destination. La liaison physique reste inconnue. Rejouer [les cas de provider](../../tests/test_mcp_v31_provider.py) et [les budgets de planification](../../tests/test_mcp_v3_networks_ae2.py).
