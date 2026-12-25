# Qualification initiale du MCP Monifactory (V1)

Ce bilan est historique. Voir la [qualification V3](qualification-v3.md), la [comparaison V2 et V3](comparaison-v2-v3.md) ainsi que la [qualification V2](qualification-v2.md).

## Rejouer la version 3.4.1

Avec JDK 17 et les dépendances MCP du dépôt, partir de la racine.

```sh
node --check serveur/assistant_ia_serveur.js
node --check tests/js/serveur_ports34.js
node --check tests/js/serveur_patterns.js
python -m unittest -v tests.test_kubejs_rhino tests.test_server_me34 tests.test_server_ports34 tests.test_mcp_v34 tests.test_mcp_v341 tests.test_mcp_v32_solo
python -m tests.benchmarks.mcp_v34
python -m unittest discover -s tests -v
python -m monifactory_assistant.commands.scenarios tous
python -m monifactory_assistant.commands.mcp check
python -m monifactory_assistant.commands.mcp doctor
```

Le [banc de charge](../../tests/benchmarks/mcp_v34.py) lit deux réseaux fictifs via le script serveur exécuté sous Node puis le MCP local sur des dossiers temporaires. Il vérifie la pagination, les compteurs des CPU et les réductions du paquet. Le scénario à 256 CPU est un test séparé. La suite intégrale ouvre des ports de test sur la boucle locale pour le miroir.

Pour la [qualification native](qualification-v3.md), garder la copie solo muette, attendre l’index EMI et observer trois relevés en ouvrant puis fermant un écran sans mise en pause. Sur un dédié de laboratoire, comparer les inventaires avant et après les simulations et tester la perte d’accès pendant la collecte. La [procédure en partie](mesures-v3.md) décrit les contrôles à refaire après migration.

## Rejouer la version 3.3

```sh
node --check serveur/assistant_ia_serveur.js
python -m unittest -v tests.test_server_patterns tests.test_mcp_v33_diagnosis tests.test_mcp_v33_history tests.test_mcp_v33_machines
python -m unittest discover -s tests -p 'test_mcp*.py' -v
python -m tests.benchmarks.mcp_v33
python -m monifactory_assistant.commands.mcp check
python -m monifactory_assistant.commands.mcp doctor
```

Le test stdio lit la trame produite par le script exécuté avec un réseau simulé. Le suivi utilise de vraies bases SQLite temporaires. Vérifier séparément le chargement sous Rhino, les API natives et la réception sur une [tâche déjà active](autocrafts-v33.md). Un essai Node ne valide pas à lui seul la portée des fonctions sous Rhino.

## Rejouer la version 3.2

Exécuter aussi les contrôles ci-dessous. Le banc AE2 compare les modes sur 1 000 définitions synthétiques et 100 providers. Les essais Java utilisent JDK 17. La [qualification](qualification-v3.md) distingue ces contrôles des essais sur copie.

```sh
python -m unittest -v tests.test_kubejs_rhino tests.test_server_patterns tests.test_mcp_v32_solo tests.test_mcp_v32_coverage tests.test_mcp_v32_circuits tests.test_mcp_v32_jobs
python -m unittest -v tests.test_mcp_v32_flux tests.test_mcp_v32_forecast tests.test_mcp_ports
python -m tests.benchmarks.mcp_v32
```

Le test du Pattern Core simule un bloc visible, un refus initial, un bloc masqué dans le terminal, une autre grille, un type de bloc incorrect, un remplacement et un retrait d’accès avant envoi. Le lecteur rejoue les contrats dédiés 17 et 18. Vérifier la lisibilité des autres providers, le refus du stock global, la pagination, les tendances limitées aux CPU autorisés et l’interruption sur révocation. Voir la [qualification sur Forge](qualification-v3.md).

## Rejouer la version 3.1

Exécuter les [commandes de qualification](qualification-v3.md#reproduction-et-effectifs) avec le JDK 17, puis les contrôles complémentaires depuis la racine. Les modules de test utilisent des montages isolés. Le dernier banc avance une horloge synthétique durant 61 minutes virtuelles et vérifie aussi les échéances invalidées par une clé absente.

```sh
python -m unittest -v tests.test_mcp_v3_mobilisable tests.test_mcp_v3_recycling tests.test_mcp_v3_continuity tests.test_mcp_v3_reprise
python -m tests.benchmarks.mcp_v3_oracle
python -m tests.benchmarks.mcp_v31_windows
python -m unittest -v tests.test_mcp_v31_chaines tests.test_mcp_v31_provider tests.test_mcp_v3_production tests.test_mcp_electricity tests.test_mcp_v3_networks_power tests.test_mcp_v3_networks_ae2
node --check tests/js/serveur_patterns.js
```

Le banc `mcp_v31_windows` vérifie les fenêtres temporelles sur un monde synthétique. La plateforme Windows nécessite un essai séparé. Rejouer les tests MCP dans l’environnement du SDK. Garder les sorties de jeu locales et comparer les résultats aux [critères et dénominateurs](comparaison-v2-v3.md). La procédure de [mesure en jeu](mesures-v3.md) explique les contrôles supplémentaires.

**18 décembre 2026 · PARTIAL**. Le serveur est installé et utilisable sur le Mac Apple Silicon vérifié. Les appels Codex et les observations sur une copie de jeu sont réels. La couverture native varie avec les versions et les permissions. Les valeurs des cas A à F ci-dessous décrivent des montages de test.

## 1. Architecture

Le processus Python local utilise le SDK MCP 1.30.0 sur stdio. Le client Forge et les scripts KubeJS restent les seuls producteurs de données du jeu. L’analyse reprend les lecteurs, l’index de recettes, CraftTree et le planificateur Production du projet. Les clients partagent l’historique local borné, avec un seul collecteur par instance et installation. [Inventaire et décisions d’architecture](architecture.md).

## 2. Fichiers

- Nouveaux modules sous `monifactory_assistant/mcp_server/`. Le démarrage et le protocole résident dans `__init__.py`, `entry.py`, `server.py`, `contracts.py` et `service.py`. Les lectures et l’historique résident dans `snapshots.py` et `history.py`. Les analyses résident dans `inspection.py`, `stock.py`, `recipes.py`, `patterns.py`, `power.py`, `multiblocks.py`, `transport.py` et `chains.py`.
- Installation ajoutée dans `monifactory_assistant/commands/mcp.py`, `requirements-mcp.in`, `requirements-mcp.txt`, `Installer MCP.command` et `Installer MCP.bat`. Instructions de sélection ajoutées à `monifactory_assistant/providers/codex.py` et `AGENTS.md`.
- Collecte modifiée dans `jeu/assistant_ia.js`, `serveur/assistant_ia_serveur.js`, `mod/gradle.properties` et, sous `mod/src/main/java/fr/assistantia/`, `EchangesKubeJS.java`, `Filons.java`, `IdentiteMonde.java`, `PatternsMe.java`, `Pont.java`, `ReleveBase.java` et `mixin/OrigineMondeKubeJSMixin.java`.
- Ajouts sous `tests/` dans `mcp_client.py`, `benchmarks/mcp.py`, `test_mcp_export.py`, `test_mcp_power.py`, `test_mcp_recipes.py` et `test_mcp_server.py`. Adaptations de `java/fr/assistantia/ReleveBaseTest.java`, `js/serveur_base.js`, `js/serveur_patterns.js`, `test_kubejs_exports.py`, `test_logout_world_references.py`, `test_server_base.py`, `test_server_patterns.py`, `test_upstream_parity.py` et `test_world_identity.py`. Les compléments de trois fonctions d’export EMI sont vérifiés séparément de la parité historique.
- Nouveaux guides sous `docs/mcp/`, exemple TOML compris. Renvois depuis le README et les fiches Base, Discussion, EMI, Filons, GregTech, Installation, Pont, Production, Réseau ME et Stock local.
- Le checkout contenait déjà un chantier sur les indicateurs visuels et les canaux. Ses modifications sont conservées et présentes dans la compilation locale. Aucun staging, commit, tag, push ou publication.

## 3. Outils disponibles

`game_status`, `machines`, `stock`, `recipes`, `power`, `patterns`, `multiblocks`, `transport`, `production`, `mining`, `audit` et `history`. Les douze sont appelés par le [client indépendant](../../tests/mcp_client.py). Voir les [paramètres et réponses](outils.md).

## 4. Données supplémentaires

[Collecte native](collecte.md) avec identité par connexion, cible et face du raycast, dates de balayage, masques, covers, compteurs, Diodes, maintenance, relations entre pièces, état de Cleanroom, droits AE2 et CPU. [Catalogue enrichi](recettes.md) avec fluides, catalyseurs, circuits et conditions lorsque le mod les expose.

## 5 à 7. Bilan par lot

| Lot | État    | Périmètre vérifié et limite principale                                                                                                                                                                      |
| --- | ------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 0   | PASS    | Audit des versions installées, sources, fréquences et recouvrements sur Mac.                                                                                                                                |
| 1   | PASS    | SDK, schémas, sécurité des appels, environnement isolé, installation et découverte sur ce poste.                                                                                                            |
| 2   | PARTIAL | Cible, inventaire, groupe, colonne, voisins et attente native vérifiés. Certains noms viennent de l’ID. Les NBT privés et les conditions internes non publiées restent inconnus.                            |
| 3   | PARTIAL | Catalogue réel et stocks par provenance. Les doubles coffres et le sac inclus sont testés. Aucun total simultané entre système ME, coffre et joueur sans preuve commune.                                    |
| 4   | PARTIAL | Connexions par face, calibre, pertes et branches en simulation. Un débit net réellement livré par tick à chaque machine reste indisponible.                                                                 |
| 5   | PARTIAL | Deux grilles autorisées observées. Providers, cycles, erreurs de machine et tâches CPU testés en simulation. L’icône du groupe ne confirme pas la machine raccordée.                                        |
| 6   | PARTIAL | Multiblocs formés observés. Calculs Cleanroom, hatches et overclock confrontés à GTCEu 7.5.3 et simulés. Pas de validation exhaustive de la géométrie.                                                      |
| 7   | PARTIAL | Objets, fluides, filtres, saturation et branches testés sur montages synthétiques. Le premier trajet possible ne prouve ni priorité effective, ni insertion.                                                |
| 8   | PARTIAL | Étapes du plan, cycles observés et rendements conditionnels. Le débit réel continu, la compétition entre chaînes et le coût complet des améliorations ne sont pas établis.                                  |
| 9   | PARTIAL | Échantillons réels, transitions et rétention. Audit par causes, progression de quêtes, réseaux et activité AE2. Une panne entre deux mesures peut passer inaperçue. L’ordre de vérification est qualitatif. |
| 10  | PARTIAL | Documentation, deux lanceurs et vérifications sur Apple Silicon. Windows, Mac Intel et serveur dédié mis à jour restent PENDING.                                                                            |

**Non disponibles** — Fabrication, commandes et modifications du monde sont exclues de la V1. La liste de tous les résultats non réceptionnés d’un autocraft, les données masquées, les chunks absents, le contenu des livres et les périodes antérieures au collecteur ne sont pas accessibles. L’outil `mining` utilise le journal du monde et de la dimension, sans prospection théorique ni nouveau scan.

## 8. Tests et reproduction

Depuis le dépôt, utiliser le Python de l’assistant, JDK 17 et Node. Installer le MCP avant les tests stdio, sinon ceux-ci peuvent être ignorés. Sur Windows, utiliser `.venv\Scripts\python.exe` et `mod\gradlew.bat`. Le lancement complet requiert des ports de bouclage pour le miroir Discussion.

```sh
python -m monifactory_assistant.commands.mcp check
python -m unittest discover -s tests -p 'test_mcp*.py' -v
python -m unittest discover -s tests -v
python -m monifactory_assistant.commands.scenarios tous
python -m tests.benchmarks.mcp
python -m monifactory_assistant.commands.mcp doctor
bash mod/gradlew -p mod build checkJavaFormat
node --check jeu/assistant_ia.js
node --check serveur/assistant_ia_serveur.js
python -m ruff check .
python -m ruff format --check .
npm run format:check
git diff --check
```

| Contrôle                       | Résultat                                                                                                                                                             |
| ------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Suite intégrale                | PASS sur 1 156 tests en 241,806 s, aucun ignoré. Le dernier test d’audit a été ajouté pendant cette exécution puis contrôlé dans la suite ciblée.                    |
| Tests MCP ciblés               | PASS sur 81 tests, dont les derniers contrôles AE2 pendant l’export, extraction par cover et audit.                                                                  |
| Collecte élargie               | PASS sur 205 tests ciblés.                                                                                                                                           |
| Scénarios du dépôt             | PASS sur 73, aucun ignoré. Les suites se recouvrent, les totaux ne se somment pas.                                                                                   |
| Protocole indépendant          | PASS pour initialisation, `tools/list`, 12 appels, erreurs, pagination, preuve périmée, annulation, deux clients, arrêt brutal d’un processus et reprise.            |
| Compilation et format          | PASS pour JDK 17, format Java, syntaxe Node, Prettier, Ruff lint et format Python des fichiers touchés. Les 258 liens locaux de la documentation contrôlée existent. |
| Format Python de tout le dépôt | FAIL sur deux mises en forme préexistantes de `game/craft_tree.py`. Aucun changement dans ce fichier.                                                                |

Le premier lancement de la suite a donné 10 erreurs de ports bloqués et une erreur d’attente dans le banc de déconnexion. Les 11 tests Discussion ont été relancés avec le bouclage disponible. Le banc de déconnexion a été adapté au nettoyage de la nouvelle identité et les cinq tests concernés ont été rejoués.

### Scénarios A à G

| Cas         | Résultat reproduit                                                                                                                                                                                                                                                                                                          |
| ----------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| A · PASS    | 5 760 EU/t demandés. Déficits hors pertes de 3 712, 1 664, 0 et 0 EU/t à 1, 2, 4 et 16 A. Réglage absent, déficit inconnu.                                                                                                                                                                                                  |
| B · PASS    | Trois EV Circuit Assemblers de test. Entrées compatibles, circuit HV et 144 mB de Polyethylene. La recette `kubejs:assembler/ae2/16k_storage_assembler` exige un Assembler et la Cleanroom. Le changement de machine est nécessaire même avec une réserve pleine. L’association au provider reste à confirmer physiquement. |
| C · PASS    | Comparaison calculée à partir de zéro, sans défaut. Tiers EV, IV, IV et LuV. Respectivement 7, 6, 6 et 5 cycles vers 95 %. [Consommation et hypothèses](energie.md).                                                                                                                                                        |
| D · PASS    | Quatre EBF et quatre Vacuum Freezers. Avec zéro, un, deux et huit remplacements, 56 320, 79 360, 102 400 et 225 280 EU/t demandés au démarrage simulé. Une réserve de 832 000 EU couvre 8 320 EU/t pendant 100 ticks au mieux.                                                                                              |
| E · PASS    | 3 328 Diamond Dust synthétiques. Route conditionnelle vers 624 Exquisite Diamonds avec explosif, lentille et postes disponibles. Les chances du Sifter restent séparées.                                                                                                                                                    |
| F · PASS    | Diamond, Raw Diamond, Crushed Diamond Ore et Purified Diamond Ore. Filtres connus, NBT inconnu, embranchement, face bloquée, sortie saturée, pompe et convoyeur désactivé.                                                                                                                                                  |
| G · PARTIAL | Mondes, reconnexion, dimensions, données absentes ou anciennes, droits refusés, fichiers incomplets ou remplacés, conflits, troncature, accents, autres MCP, réinstallation et reprise. Chemins Windows simulés uniquement.                                                                                                 |

## 9. Mesures

[Banc reproductible](../../tests/benchmarks/mcp.py) sur Apple Silicon, Python 3.12.16. Aller-retour stdio jusqu’au résultat JSON-RPC, hors modèle et affichage. Dix processus neufs puis cinq répétitions par processus. La première mesure de chaque opération suit l’ordre du tableau et peut bénéficier des lectures précédentes. Pas de purge du cache disque. Pour les recettes, dix processus séparés sur le catalogue local de 134 540 lignes. Les autres appels portent sur 504 machines et pièces, 400 câbles et 100 branches synthétiques.

| Opération                            | Froid p50 / p95 en ms | Chaud p50 / p95 en ms | Octets médians du résultat compact |
| ------------------------------------ | --------------------: | --------------------: | ---------------------------------: |
| Processus et initialisation          |       358,92 / 460,37 |                     — |                                  — |
| Découverte                           |           1,42 / 4,77 |                     — |                             19 846 |
| Session                              |           2,13 / 7,97 |           1,36 / 2,45 |                                855 |
| Machine ciblée                       |          9,52 / 15,02 |           2,84 / 4,34 |                              1 171 |
| Réseau ciblé                         |           7,55 / 9,26 |           7,08 / 9,13 |                              3 613 |
| Audit                                |         19,99 / 23,38 |         18,27 / 22,80 |                              3 840 |
| Stock personnel                      |           1,59 / 2,58 |           1,27 / 2,35 |                                839 |
| Recettes du 16k ME Storage Component |     901,79 / 1 216,80 |          4,72 / 11,75 |                              3 842 |

P50 médian et p95 au rang supérieur. Les douze descriptions totalisent 1 250 caractères, environ 313 tokens à quatre caractères par token. Cette approximation exclut les schémas. La taille réelle de la découverte les inclut. Le coût exact dans le contexte du modèle n’a pas été mesuré.

L’aperçu Python de Discussion sur la même base a pris 3,33 / 3,91 ms sur 60 essais pour 379 octets. Il réalise une synthèse plus courte sans transport. Le contexte automatique est conservé. Voir la [comparaison des deux index](recettes.md) et les chronométrages des plans. Les objectifs à chaud sont atteints sur ce banc. Le premier chargement EMI peut dépasser une seconde.

## 10. Sécurité

[Contrôles de sécurité](securite.md). Tests de refus des chemins, liens, SQL, paramètres surnuméraires, types erronés, contrôles de texte, accès protégés, changements de joueur et de dimension. Les simulations vérifient la conservation des données d’entrée. L’installateur a préservé les octets du TOML extérieur au bloc, commentaires et dix autres serveurs compris. La mise à jour à l’identique n’a pas réécrit la configuration. Les tests de retrait et de réversion utilisent des fichiers temporaires. Aucun chemin personnel, identifiant de monde au format attendu ou motif courant de clé privée trouvé dans les nouveaux fichiers et les lignes ajoutées au contrôle local. Cette recherche par motifs ne garantit pas l’absence de tout secret. Les caches, historiques et sauvegardes sont ignorés par Git. Exclure aussi les traces locales préexistantes du navigateur de tout futur partage.

## 11. Ce qui a réellement été observé

- **PASS sur copie** — Quatre lancements Forge isolés et muets, fermés après essai. Les premières exécutions ont fait corriger des lectures Rhino et le moment de la première découverte AE2. Un témoin local de présence a permis aux producteurs de fonctionner. Aucun geste manuel de fabrication. [Résultats de la dernière copie](collecte.md).
- **PASS via stdio sur copie** — Cible réelle sur la face supérieure d’un Tin Cable, quatre connexions horizontales, turbine LV au repos, Electric Furnace en attente d’énergie, deux multiblocs dont une EBF formée, 16 observations de turbine sur une fenêtre d’une minute. Deux recettes 16k et une simulation de 1 000 Titanium Ingots. Deux réseaux ME autorisés sans CPU ni provider visible. Un diagnostic de compatibilité AE2 complet reste à reproduire sur une installation équipée.
- **PASS via Codex** — Deux processus app-server Codex 0.178.0-alpha.5 utilisant le transport de Discussion et des fils éphémères, dans le dépôt et dans le dossier du jeu. Les deux ont découvert les 12 outils et exécuté `game_status` et `recipes`. Deux recettes 16k retournées. Aucune inférence demandée.
- **PARTIAL sur la partie personnelle** — Lecture de session et d’inventaire. Les anciennes données sans marque concordante ont été écartées. Installation vérifiée sur disque de `shared.90` et du client 23 avec sauvegarde. Le JAR de la copie et celui installé ont le même SHA-256 `17842a6b45c031069be301577e832e6d919be00962ffab01b968e89875036bfd`. Le script client vérifié a pour SHA-256 `f78a9da83390d9dd9a3f421e63204dcfa8bcd33622e76b160bb17d0f700b6cb6`. Les compilations sur un autre poste peuvent différer. Au contrôle, le jeu ouvert utilisait encore `shared.89` et le client 22. Aucun redémarrage imposé. Aucun déploiement distant.
- **PENDING** — Rendu dans un nouveau fil graphique Desktop, invocation spontanée par un modèle en Discussion, serveur dédié équipé du script 14, charge en jeu prolongée, flux non nuls sur la copie, Mac Intel et Windows.

## 12 et 13. Installer et connecter un autre poste

Après partage des sources, installer normalement l’assistant, puis ouvrir **Installer MCP.command** ou **Installer MCP.bat**. Connecter le compte Codex du poste. Vérifier la sortie du diagnostic automatique et ouvrir un nouveau fil. Demander « Utilise Monifactory pour lire ma cible et indique l’âge du relevé ». [Procédure et retour arrière](installation.md).

Pour qualifier une nouvelle plateforme, répéter les tests ci-dessus, vérifier deux clients simultanés, l’intégrité du TOML et les chemins avec espaces, puis refaire une lecture de cible sur copie muette, fermer la copie et noter les versions chargées. Enregistrer séparément les résultats du protocole et de l’interface.

## 14 et 15. Limites et verdict

**PARTIAL**. Les lectures et le calcul local sont utilisables sur le poste testé. Les diagnostics qui dépendent d’un raccordement, d’une livraison, d’un gain de production ou d’un débit soutenu exigent les observations correspondantes. Les tests synthétiques ne valident pas ces situations dans la partie personnelle. Le dépôt permet une installation indépendante. La qualification des autres plateformes et du serveur dédié reste ouverte.
