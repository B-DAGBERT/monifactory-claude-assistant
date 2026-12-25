# Monifactory dans Codex

Le serveur MCP local donne accès aux relevés de **ta propre instance** en lecture seule. Il fonctionne depuis Codex Desktop et depuis le moteur Codex de Discussion. Chaque client ouvre son propre processus stdio. Le serveur ne lance ni Minecraft ni l’interface de l’assistant.

Le [guide de relevé en jeu](mesures-v3.md) précise les délais, les données requises et les situations où le serveur dédié doit évoluer.

Le lecteur **3.4.1** suit [les grilles ME et les faces des providers](autocrafts-v34.md). Demander « Où attend mon autocraft ? » pour confronter les composants du CPU aux interfaces, filtres et entrées des machines. Le **script serveur 21** et **shared.95** permettent de suivre jusqu’à 64 grilles et de [localiser les patterns avec NBT](autocrafts-v34.md#patterns-avec-nbt). Le script 20 conserve les faces et le plafond de 16 grilles. Le [diagnostic des compteurs](autocrafts-v33.md) reste disponible avec le script 19. Le [suivi des tâches](autocrafts-v32.md) et les [écarts par provider](outils.md#v32--couverture-ae2) restent utilisables sur les versions précédentes selon les champs publiés.

Le lecteur suit aussi les [tampons](flux-v32.md) et les [échéances de prévision](previsions-v32.md). Un nouveau processus charge le lecteur du dépôt. Voir la [qualification](qualification-v3.md).

## Premier essai

1. Installer l’assistant du dépôt et ouvrir **Installer MCP.command** sur Mac ou **Installer MCP.bat** sous Windows. [Guide détaillé](installation.md).
2. Ouvrir une nouvelle discussion Codex avec le serveur `monifactory` disponible. Dans le jeu, attendre le chargement du mod et des scripts. Depuis `shared.93`, le relevé ME se déclenche automatiquement près du réseau, même dans les menus hors pause. **Y** reste facultatif.
3. Demander « Utilise Monifactory. Quel bloc est sous mon viseur et de quand date la mesure ? » Pour une machine en attente, enchaîner avec « Vérifie ses entrées et trace son alimentation jusqu’à la source. »
4. Lire l’état et les limites de la réponse. Si le jeu est fermé, la recherche de recettes reste possible avec le dernier catalogue EMI local. Sans preuve de connexion, les observations personnelles ne sont pas attribuées à une partie.

Pour une vue globale, demander `audit` en premier. Passer à `detail=detailed` pour comparer les chaînes en activité, les recettes installées et les premières étapes IV. Vérifier `coverage_scope`, les dates et les limitations avant de chiffrer un gain.

## Optimiser une base

Commencer par `audit` sans argument. Lire la première action, son emplacement, la date et le contrôle proposé. Quand la sortie indique une pointe simulée, garder le branchement existant tant que le trajet et la charge restent incertains. Un contrôle peut suffire sans achat.

Pour une cadence, préciser le produit et l’unité. Par exemple, demander « Vérifie 120 Graphite Dust/min à tier identique, d’abord sans achat, puis chiffre la différence et vérifie l’alimentation ». Le calcul sépare l’activité des postes, les ressources observées, les hypothèses du plan et les livraisons inconnues. Sans session, seul le catalogue local et les simulations indépendantes d’une base sont exploitables.

## Guides

- [Qualification V3 et migration](qualification-v3.md)
- [Comparaison V2 et V3 sur entrées identiques](comparaison-v2-v3.md)

- [Qualification V2 et scénarios A à O](qualification-v2.md)
- [Comparaison V1 et V2](comparaison-v1-v2.md)
- [Limites connues et vérifications complémentaires](limites-connues.md)

- [Installation, Codex, mise à jour et retour arrière](installation.md)
- [Contrats et exemples des douze outils](outils.md)
- [Diagnostic par symptôme](diagnostic.md)
- [Électricité GregTech, multiblocs et Cleanroom](energie.md)
- [Recettes, patterns et production](recettes.md)
- [Architecture, inventaire des sources et extension](architecture.md)
- [Collecte native](collecte.md)
- [Frontières de sécurité](securite.md)
- [Tests, mesures et bilan par lot](tests.md)

La détection des outils et les diagnostics locaux n’utilisent aucune inférence payante. Les questions envoyées à Codex restent soumises au compte et aux paramètres habituels de chacun.
