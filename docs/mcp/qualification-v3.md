# Qualification du MCP Monifactory V3

## V3.4.1 · Étendre les grilles et relire les patterns spécifiques · 24 décembre 2026

Le [lecteur des grilles](autocrafts-v34.md) et le client 24 conservent la lecture des anciens relevés. Les nouveaux champs demandent le [script 21](installation.md#migration-v3-du-lecteur-local) et le JAR `shared.95` pour la cadence automatique. La qualification locale ne prouve pas le chargement de ces versions sur une partie distante.

| Livrable                                                     | SHA-256                                                            |
| ------------------------------------------------------------ | ------------------------------------------------------------------ |
| `Monifactory-serveur-21.zip`                                 | `6df72a0e2c8b361eb1aae8050f2486e7a3a03f0708a610c4bb99781c0b35e783` |
| `kubejs/server_scripts/assistant_ia/assistant_ia_serveur.js` | `082ba57edbb6b68acd749aa73de4450750f57b01ee5abdc97e3f2ed6b50579eb` |
| `assistantia-1.0.0-shared.95.jar` compilé sur le Mac de test | `52155cb18edd2de89ed68d2b20417fdc0e02e402278aaf0c2779d71f8a0d3ac2` |

- **Serveur Forge isolé.** Le banc simule le joueur, les droits et la transmission autour de véritables blocs AE2 et GTCEu. Les sept lectures donnent 16, 12, 0, 4, 20, 16 et 0 grilles. Le scénario de 20 grilles présente 20 ports et six providers, sans dépassement. Les voisins refusés restent masqués et les deux révocations produisent des trames vides. Les inventaires et les cuves restent inchangés. Le serveur de test a été arrêté.
- **Variantes natives.** Sur des clés AE2 créées dans le laboratoire, le même ID apparaît avec deux NBT différents, une répétition et une clé simple. La boucle corrigée conserve exactement trois options. Un second groupe utilise 459 objets distincts issus du registre Forge. La relecture composée place ces deux résultats sur la trame des 20 grilles. Le MCP retrouve les trois options et les 459 alternatives au fil des pages. La relecture des quatre diagnostics utilise des CPU simulés.
- **Copie solo isolée.** Forge 47.4.13 a chargé `shared.95`, le script 21 et le client 24. Le MCP 3.4.1 a vérifié trois relevés de deux grilles sans CPU, espacés de 59,797 s puis de 59,948 s. Le banc simule la présence de l’assistant et ouvre puis ferme un écran. L’index EMI a vérifié les neuf parties et 134 307 entrées. Les 42 identifiants ambigus maintiennent `complete=false`. La copie a été fermée.
- **Cas simulés.** Le script retient 64 grilles sans alerte lorsqu’il n’en voit que 64. Avec 65, il conserve les plus grandes et signale le dépassement. Le lecteur retrouve 1 024 positions de CPU au repos après passage en mémoire historique. Une autre série vérifie six cartes avec NBT en entrée, quatre en sortie et un groupe de 459 alternatives distinctes. Les onze occurrences sont comptées et le NBT brut reste absent. Trois occurrences au-delà du budget de 128 cartes spécifiques restent signalées.
- **Limite de taille.** Sur les deux bases fictives de `tests.benchmarks.mcp_v34`, le transport stdio restitue 218 ports pour 343 581 octets, puis 122 ports pour 599 807 octets avec une couverture partielle explicite. Le plafond de 600 000 octets reste en vigueur. Les 18 questions ciblées de comparaison donnent dix vrais positifs et huit vrais négatifs.
- **Historique.** Un test injectait des changements temporaires au moment où le collecteur automatique démarrait. Le test pilote maintenant ses trois captures sur une horloge contrôlée. Quarante répétitions consécutives ont réussi avec les contrôles de rupture et de reprise. Le collecteur de la partie reste automatique.
- **Rhino du pack.** Dans la première boucle de développement, une `const` gardait la première clé de dédoublonnage d’une entrée. La comparaison sous Rhino 2001.2.3 avec des tableaux Java a donné une seule option sur 459 et une seule variante sur trois. Avec `let`, les 459 options et les trois variantes restent visibles. Le test `tests.test_kubejs_rhino` détecte aussi ce cas sans fermeture. Node seul ne reproduisait pas l’erreur.
- **Tests.** Sur le passage général précédant cette dernière correction, 1 561 tests ont réussi et les onze tests du miroir ont réussi séparément sur la boucle locale. Après correction, les 106 tests KubeJS et serveur, les 448 tests MCP et les 73 scénarios ont réussi. Les suites se recouvrent. La compilation et le format du JAR ont été vérifiés avec JDK 17. Le lecteur annonce douze outils.

## V3.4 · Seize grilles ME et entrées des machines · 24 décembre 2026

**Qualification locale réussie sur Mac Apple Silicon.** Le [guide V3.4](autocrafts-v34.md) explique la lecture des grilles et le diagnostic des entrées. Le [passage du serveur 19 au 20](installation.md#migration-v3-du-lecteur-local) concerne un seul fichier. Le JAR et le lecteur MCP restent locaux. La validation sur la partie multijoueur attend le chargement du script par le propriétaire.

| Livrable                                                     | SHA-256                                                            |
| ------------------------------------------------------------ | ------------------------------------------------------------------ |
| `Monifactory-serveur-20.zip`                                 | `f40df2e11745f62c671097c76fae122328aec148cfc1ef0f67936e68b1d24e61` |
| `kubejs/server_scripts/assistant_ia/assistant_ia_serveur.js` | `1a6f52c5fbc05ea04df2dfee5b69e35612e5df5982df8b3c7553da09a1df3616` |
| `assistantia-1.0.0-shared.94.jar` compilé sur le Mac de test | `628df908d2625d8117d9d01e41396601468459fa6e96f91b461bb08fa470c67c` |

### Forge 47.4.13, Monifactory 0.13.8

- Sur le **serveur de laboratoire** lié à la boucle locale, le banc crée 16 grilles de parts et quatre de blocs pleins avec AE2 15.4.10-cosmolite.36 et GTCEu 7.5.3. Les machines, les filtres et les réseaux sont natifs. Le banc simule le joueur, les droits, les clés attendues et la transmission. Les sept relevés couvrent 16 grilles, 12 accessibles, un retrait de droit, quatre blocs pleins, 20 grilles limitées à 16, les voisins masqués et la perte d’accès après lecture. La relecture Python contrôle les grilles, les ports et les refus.
- **Simulation d’entrée.** Un EV Input Hatch 9x vide refusait à tort l’eau lors d’un appel direct au gestionnaire Forge depuis Rhino. La cible utilisée par AE2 accepte 1 et 400 mB d’eau lors du contrôle, et refuse un Iron Ingot. Le LV Input Bus accepte un lingot et n’expose aucune capacité fluide sur la face testée. Les 16 inventaires témoins sont inchangés. Le script distribué simule une unité par clé admissible. La place pour le lot et le débit restent inconnus.
- Sur la **copie solo isolée**, le JAR final, le client 24, le script 20 et le MCP 3.4 concordent. Les trois relevés de deux grilles sans CPU sont espacés de 59,659 s et 60,042 s, écran ouvert puis fermé. La présence de l’assistant et le changement d’écran sont pilotés par le banc. L’index EMI a vérifié la génération de 134 292 entrées en neuf parties, sans échec, avec 42 identifiants ambigus. Le catalogue garde donc `complete=false`. Les copies ont été fermées.
- **Tests du dépôt.** 1 564 tests réussis après reprise, dont 440 tests MCP. Les 11 tests du miroir ont été lancés séparément avec accès à la boucle locale. Pendant le chargement simultané des copies, une lecture d’arbre EMI a dépassé son budget de 100 ms. Le module a réussi après fermeture, sans modification du seuil. Les 73 scénarios du lanceur sont inclus dans le périmètre et ont aussi été exécutés séparément. Compilation et format Java sous JDK 17. Les [charges synthétiques](comparaison-v2-v3.md) mesurent la couverture aux limites et la taille des messages. Le cas Helium sur un LV Input Bus et le rythme de 30 secondes avec tâche active sont simulés.
- **Limites.** Aucune commande d’autocraft, livraison ou modification de droits sur la partie personnelle. Le diagnostic reste une piste. La couverture effective, les transitions d’un autocraft et les performances sur le dédié distant restent à vérifier. Windows et Mac Intel ne sont pas qualifiés par cette campagne.

Lors de la relecture des sept captures via le SDK MCP, quatre tâches fictives ajoutées à la première capture ont permis de vérifier l’attribution par grille et par clé. Le lecteur signale trois refus de type pour l’eau sur les bus et une simulation refusée pour le fer sur le hatch. Après révocation, aucun trajet n’est restitué. [Commandes de qualification](tests.md#rejouer-la-version-341).

## V3.3 · Diagnostic des autocrafts · 24 décembre 2026

**Lecteur et script 19 validés localement. Réception sur le serveur distant à confirmer.** Le [guide de diagnostic](autocrafts-v33.md) décrit les quantités internes, les machines candidates et l’historique. La migration depuis le serveur 18 change [un seul fichier KubeJS](installation.md#migration-v3-du-lecteur-local). Le JAR `shared.93` apporte séparément la cadence automatique dans les menus.

| Fichier                                                      | SHA-256                                                            |
| ------------------------------------------------------------ | ------------------------------------------------------------------ |
| `Monifactory-serveur-19.zip`                                 | `c3074fc2152a1810fd2023780ff631ac429fda52bde4067c0b8df5a1f94d55bd` |
| `kubejs/server_scripts/assistant_ia/assistant_ia_serveur.js` | `cc0e647c6a6af6954dff45f1d669849c52a163eac1b2efe148081260e1dc5034` |

- **Copie dédiée locale** sous Forge 47.4.13, isolée sur la boucle locale et arrêtée après contrôle. Le script 19 a été chargé et rechargé avec KubeJS. Quatre essais ont vérifié deux providers dont un Pattern Core de l’Assembler Matrix, une exclusion partielle, un refus global et le retour des droits. Le réseau AE2, la Matrix et le CPU au repos étaient natifs. L’autorisation et la réception du message étaient simulées. Les trois lectures du CPU au repos ont rendu zéro. Les inventaires étaient accessibles.
- **Tâche simulée sous Rhino** avec des clés et un `KeyCounter` du pack. Le banc a vérifié trois Coal en réserve, deux Stick attendus, quatre Torch en attente de démarrage et 1 250 mB de Water en réserve avec 450 mB attendus. La 33ᵉ tentative d’ajout a interrompu le parcours borné. Le script corrige aussi une déclaration de fonction dans un bloc `try` que Rhino pouvait laisser inaccessible en version 18.
- **Contrats locaux** avec trame JavaScript simulée, vrai transport stdio, historique SQLite temporaire et comparaisons de mesures. Les 39 tests des trois modules V3.3 couvrent les filtres, les coupures de droits et d’identité, les variantes, les pauses, les reprises et la distinction entre sortie physique et dernière recette. Les contrôles `check` et `doctor` retrouvent les douze outils.
- **Charge synthétique** avec quatre grilles, 64 CPU occupés et 32 lignes par tâche. Les 2 112 lignes ont été lues une fois chacune sur 43 pages détaillées. La médiane locale a été de 16,5 ms par page avec horloge d’observation fixe. Les 64 résumés ont tenu sur huit pages et le filtre CPU et composant sur une seule page. Ce banc mesure le lecteur Python hors transport. Il ne chiffre ni le temps de tick du serveur ni le délai en jeu.
- **Vérification en partie à faire après migration** sur une tâche existante. Confirmer les trois versions serveur concordantes et une valeur positive de `crafting_status_seen`. Comparer les lignes de Crafting Status et la progression sur plusieurs relevés de la même commande. Un CPU au repos ne suffit pas pour qualifier ce trajet.

Voir les [commandes reproductibles](tests.md#rejouer-la-version-33).

## Vérification en partie du serveur 18 · 23 décembre 2026

**La réception est confirmée sur le dédié.** Les trois sources du voisinage, de la base et des patterns annoncent la version 18 avec le client 24 et le mod `shared.92`. La comparaison des positions de la base et des providers vérifie la présence des Pattern Cores. Les cartes lisibles et les rejets assortis d’une recette sont distingués des sorties avec NBT sans identifiant de recette. Le doublon est compté séparément. La couverture des cartes reste partielle.

Le relevé a aussi permis de reproduire une interruption du suivi CPU quand le serveur limite le nombre de grilles. Le test `identites-demande-cinq-grilles` exécute le script avec cinq grilles simulées. Les quatre plus grandes sont retenues. Le lecteur corrigé compare une tâche autorisée sur deux mesures tout en maintenant `cpu_coverage_complete=false`. Les tests couvrent la perte de droits, une identité de grille dupliquée, des compteurs contradictoires et des CPU partiellement visibles. Cette correction concerne uniquement le lecteur et ne change pas l’empreinte du script 18.

Sur le dédié 18, le lecteur reconnaît la tâche active et accepte le premier point pour le suivi. Une deuxième mesure de la même tâche dans cette connexion reste à vérifier. Les 384 tests MCP, 164 tests ciblés incluant les mises à jour et les retours arrière, et 73 scénarios ont réussi sur Mac. Les sélections se recouvrent.

## Correctif du lecteur 3.2 et script dédié 18 · 23 décembre 2026

**Serveur 17 en partie, lecture partielle vérifiée.** Un nouveau processus stdio 3.2 a parcouru toutes les pages de couverture et d’analyse d’une même révision malgré des providers exclus. Les sorties secondaires et les identifiants de recette ont aussi été comparés. Les compteurs et les motifs de refus concernent les providers visibles. La vue ne permet pas de confirmer l’absence d’une recette ni de déduire le stock global. Deux observations ont confirmé la continuité d’une tâche, suivie du retour du CPU au repos puis d’une nouvelle tâche. Une deuxième tâche a progressé entre deux relevés puis a été signalée en pause. Aucune livraison n’a été vérifiée.

**Continuité des mesures.** Un changement de métadonnées quelques secondes après publication pouvait supprimer la tendance. Le test a reproduit la perte à contenu inchangé. Après correction, la relecture conserve les deux points. Une modification du contenu, de la date d’écriture ou du fichier à date de mesure identique coupe toujours la série. La preuve antérieure est invalidée dans tous les cas.

**Serveur 18 sur copie locale uniquement.** Forge 47.4.13 a chargé les 147 scripts serveur de la copie sans erreur de chargement KubeJS. Le banc sans joueur utilise les fonctions de collecte du script, deux grilles AE2, un CPU, un Pattern Provider et une Assembler Matrix formée avec un Pattern Core ExtendedAE 1.4.11. Le destinataire et la décision d’autorisation sont simulés. Le lecteur Python a vérifié les quatre trames.

| Cas                      | Observation                                                                                                                         |
| ------------------------ | ----------------------------------------------------------------------------------------------------------------------------------- |
| Accès autorisé           | Une carte de crafting pour quatre Torches dans le cœur et une définition de processing sur l’autre grille.                          |
| Cœur exclu initialement  | Seul le provider ordinaire reste lisible. Le CPU reste observable, la couverture globale reste partielle et le stock ME est écarté. |
| Accès retiré avant envoi | Avis de refus vide, sans grille, CPU ni pattern.                                                                                    |
| Accès rétabli            | Les deux providers et la recette de Torch sont de nouveau lisibles.                                                                 |

Les contrôles ont réussi sur Mac avec 382 tests MCP, 102 tests ciblés et 73 scénarios. Ces suites se recouvrent. La dernière qualification intégrale du dépôt figure dans le bilan précédent. Le transport vers un vrai client du serveur 18 et la couverture effective des cœurs sur la partie personnelle restent à vérifier après [mise à jour par le propriétaire](installation.md#migration-v3-du-lecteur-local). Le JAR et le script client restent inchangés.

| Fichier contrôlé                                                                    | SHA-256                                                            |
| ----------------------------------------------------------------------------------- | ------------------------------------------------------------------ |
| `serveur/assistant_ia_serveur.js` en LF                                             | `9a30aab04fa0fed87f1acfce50fe4cd4785d8a40a25d2b4807c67c49eb5b43da` |
| `Monifactory-serveur-18.zip`, une entrée sous `kubejs/server_scripts/assistant_ia/` | `4cd610c8c61f924e17414b185bf56e62739aa8539a51a4bdb18847634efd552e` |

## Lecteur 3.2 · 23 décembre 2026

**Qualification initiale réussie sur Mac Apple Silicon.** Le lecteur 3.2 et les douze outils ont été vérifiés avec un nouveau client stdio et par découverte dans Codex. L’ancien processus testé reste en 3.1. Le script serveur 17 a été essayé sur une copie locale avant la vérification en partie décrite plus haut. Aucun changement à distance.

| Contrôle                                        | Résultat et preuve                                                                                                                                                                                                                                                                              | Limite                                                                                                                 |
| ----------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------- |
| [Couverture AE2](outils.md#v32--couverture-ae2) | Les tests distinguent 23 écarts sur six emplacements, les doublons, les refus d’accès et les limites de volume. Sur Forge, 3 cartes de test donnent 1 association, 1 doublon et 1 entrée refusée pour NBT.                                                                                      | Les motifs des omissions du serveur 16 restent inconnus. Le rang publié ne situe pas la carte dans le terminal.        |
| [Circuits](recettes.md#circuits-universels)     | L’export du client 24 peut s’arrêter à trois membres. Une vérification de la déclaration locale signale un candidat, puis le lecteur compare les options de la carte. Tests avec registre modifié, recette différente et quantité incohérente.                                                  | Le registre local ne confirme ni la configuration du dédié ni une substitution réelle.                                 |
| [Autocrafts](autocrafts-v32.md)                 | Deux mesures Forge du même CPU libre conservent les identités de grille et de CPU. Le retrait simulé du droit rend la troisième trame vide et les deux diagnostics MCP indisponibles. Les tests synthétiques suivent la progression, les attentes, les suspensions et les changements de tâche. | Aucun lancement de craft. Progression et retour du résultat sur une commande réelle du serveur 17 en attente.          |
| [Flux par tampon](flux-v32.md)                  | Les tests reconstituent les mouvements minimaux sur plusieurs mesures, y compris à solde final nul. Le calcul sépare les unités et les champs.                                                                                                                                                  | Une variation de réserve ne prouve ni le trajet ni la quantité livrée à chaque consommateur.                           |
| [Prévisions](previsions-v32.md)                 | En 61 minutes simulées, 1 221 captures. Sur la série régulière, erreur absolue moyenne nulle pour 46, 31 et 1 contrôles respectivement à 15, 30 et 60 min. Après un apport de 500 unités, les premiers écarts sont 0, +500 et +500. Une interruption invalide les échéances.                    | Pas de score réel sur les trois horizons ni de comparaison démontrée avec la veille.                                   |
| [Performances](comparaison-v2-v3.md)            | Les douze outils conservent leur statut sur entrées communes. Les modes ciblés et les grilles vides évitent le chargement du catalogue.                                                                                                                                                         | L’analyse complète peut coûter davantage. Les machines, le modèle et la charge du serveur de jeu n’ont pas été isolés. |

La suite intégrale passe avec **1 474 tests**, dont les cas de la visionneuse repris avec ses ports locaux. Les exécutions ciblées donnent 374 tests MCP, 73 scénarios sans échec ni test ignoré et 7 tests d’indicateurs visuels. Ces effectifs se recoupent. L’oracle historique confirme 10 cas positifs et 8 négatifs. L’oracle V3 confirme 12 réponses calculables et 6 abstentions justifiées. Compilation, format Java, syntaxe JavaScript, Ruff, Prettier et vérification des blancs Git réussis.

### Essais natifs et périmètre

- **Copie solo muette** avec Minecraft 1.20.1, Forge 47.4.13, Monifactory 0.13.8, AE2 15.4.10-cosmolite.36, JAR de qualification `shared.92`, client 24 et première révision du script 17. Génération EMI vérifiée, 134 285 recettes, 9 parties, 22 009 compléments, aucun échec déclaré. L’index écarte 42 ID contradictoires. Deux grilles sans provider. Les douze appels ont abouti, certaines réponses sont inconnues. Arrêt normal.
- **Rythme de la copie** sur quatre périodes successives sans, avec, avec et sans le lecteur. Les 26 observations de chaque période donnent les mêmes médianes de 55 FPS et 20 TPS. Cette mesure courte sur un seul monde ne permet pas de prédire l’impact sur la partie personnelle.
- **Dédié local avec client de test**. Échange 17 reçu. Le premier montage n’a pas préparé les cartes. Une erreur native dans `liblwjgl.dylib` a été signalée à la fermeture du client pendant le chargement EMI. Cette exécution ne valide pas l’arrêt client. La cause n’a pas été attribuée au mod.
- **Dédié local sans joueur**. Les trois patterns de test ont été encodés dans un Pattern Provider AE2 du monde jetable. Les six blocs ne publiaient leur nœud que par face. Le script final les rattache à une même grille. Le banc exécute les fonctions du collecteur sur les objets natifs avec une zone autorisée simulée, un destinataire local de test et trois lectures, dont un refus à l’envoi. Les trames ont été relues en stdio sur une portée de test avec dates adaptées. CPU actif, libre, 1 024 octets. L’essai couvre aussi huit alternatives de planches. Sauvegarde et arrêt normaux.
- **JAR final**. La correction de découverte par face est postérieure à la copie graphique. Compilation JDK 17 et format validés. Six contrôles directs de la classe du JAR sur les directions de Minecraft et des nœuds de test. L’installation personnelle a été sauvegardée et contrôlée sur disque. Restauration de la paire précédente sur un dossier jetable. Le chargement du JAR final sur la partie, Windows et Mac Intel restent à vérifier.

### Reproduire et terminer

Voir les [commandes V3.2](tests.md#rejouer-la-version-32), les [mesures à prendre](mesures-v3.md) et la [migration](installation.md#migration-v3-du-lecteur-local). Pour la partie sur serveur 17, contrôler les versions de proximité, base et ME, le format 2, les droits et la fraîcheur. Relever les providers par pages. Si une tâche est déjà active, comparer deux mesures espacées d’environ 30 secondes et conserver les trois preuves d’identité. Aucune commande à lancer pour ce contrôle.

## Serveur dédié 16 · 20 décembre 2026 · Lecteur 3.1

**Verdict global PARTIAL. La lecture en partie sur le serveur dédié visé est validée.** Le voisinage, la base et la sonde ME ont tous annoncé le script 16. Les identités de poste, les compteurs d’activité, les grilles autorisées et plusieurs tâches simultanées sont effectivement lisibles. Un changement de dimension a invalidé les sources incompatibles. Les corrections portent sur le lecteur Python. Aucun changement de script, de JAR ou de configuration n’est nécessaire pour cette révision. La version annoncée par le serveur ne vérifie pas le contenu de son disque.

| Lot                | Verdict | Contrôle terminé                                                                                                                            | Limite restante                                                                                                              |
| ------------------ | ------- | ------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------- |
| 0 · Référence      | PASS    | 90 fichiers de cinq références contrôlés. Rejeu de 23 appels communs sur deux captures pour chaque version.                                 | Les changements de la partie ne mesurent aucun gain logiciel.                                                                |
| 1 · Observations   | PASS    | Trois sources 16, chronologie, droits et changement de dimension.                                                                           | Le manifeste valide la génération. Les identifiants ambigus restent écartés.                                                 |
| 2 · Matières       | PARTIAL | Bornes par unité, outils réutilisables, lots, tags et lecture de coffres en partie.                                                         | Réservations réelles, périmètres qui se recouvrent, variantes absentes du catalogue et grilles tronquées.                    |
| 3 · Chaînes        | PARTIAL | Comptage de chaque poste, coproduits, stocks de tampons et activité réelle sur plusieurs révisions.                                         | Aucun compteur de réception attribuable au destinataire. Boucles imbriquées non résolues.                                    |
| 4 · Investissement | PARTIAL | Dimensionnement entier à cycles identiques et confrontation aux recettes de l’instance. Les gains sont suspendus si le réseau les interdit. | Cycle du produit cible au repos, autres tiers, pose et nouveaux raccordements non qualifiés.                                 |
| 5 · Électricité    | PARTIAL | Lecture des hatches et réserves, fours actifs, démarrages simulés, correction de la tension pondérée.                                       | Recette simultanée du refroidisseur, réserve délivrable et charge continue non prouvées.                                     |
| 6 · AE2            | PARTIAL | Accès réel à des grilles et tâches distinctes sur les mêmes CPU. Rejeu des refus et révocations sur montages isolés.                        | Omissions de patterns. Pas de preuve de continuité, du retour de la commande ciblée ou d’une révocation réelle sur le dédié. |
| 7 · Historique     | PARTIAL | Horodatage décimal, rupture de fenêtre, deux sessions, échéances et comparaisons synthétiques.                                              | Aucun triplet de prévisions réelles évaluables ni deux fenêtres de jours successifs compatibles.                             |
| 8 · Priorités      | PARTIAL | Audit et premier projet IV rétablis. Priorités, contrôle électrique, emplacement et condition de réussite.                                  | Demande, variantes, coûts de pose et matériel mobilisable encore incomplets.                                                 |
| 9 · Validation     | PARTIAL | Suites, deux oracles, transport Codex et [mesures V2 et V3](comparaison-v2-v3.md) sur entrées communes.                                     | FPS, TPS, latence avec modèle et coût en tokens non isolés.                                                                  |
| 10 · Installation  | PARTIAL | PASS pour le client Mac Apple Silicon, le chargement natif personnel et les lectures dédiées.                                               | Copie solo antérieure partielle. Windows et Mac Intel PENDING.                                                               |
| 11 · Bilan         | PASS    | Reprise des neuf questions, relevé privé, guides, revue indépendante et nouvelles régressions.                                              | Les observations de la partie restent hors dépôt.                                                                            |

### Défauts corrigés et reproduction

- `snapshots.py` conserve les millisecondes entières du JSON, y compris les valeurs écrites avec une partie décimale nulle. L’horodatage courant et les anciennes valeurs SQLite entraient avec des types différents dans le quotient de prévision. Il pouvait échouer pour les pénuries, le détail d’un coffre et les deux audits. `activity.py` précise le plus grand intervalle et les ruptures. [Contre-exemples de chronologie](../../tests/test_mcp_v3_reprise.py).
- `power.py`, `electrical.py` et `priorities.py` distinguent puissance et tension à partir du bytecode de GTCEu 7.5.3. Les [tests de courant fort et faible](../../tests/test_mcp_electricity.py) vérifient les deux sens de l’erreur, les mesures manquantes et l’action localisée. `service.py` signale un départ différé impossible et retire une promesse de gain en cas de [limite de branche](../../tests/test_mcp_v3_networks_power.py).
- `capacity.py`, `chains.py`, `line_graph.py` et `throughput.py` dédupliquent les parcours par poste, séparent moyenne aléatoire et minimum garanti et rapprochent les postes au repos des recettes EMI. La contre-revue a reproduit des contradictions avec une sortie répartie sur deux piles, un changement d’ordre des coproduits, la maintenance et des tampons en unités incompatibles. [Tests des chaînes](../../tests/test_mcp_v31_chaines.py).
- `contracts.py` et le calcul des apports permettent de [tester un fournisseur indépendant](recettes.md#tester-une-alimentation-séparée) quand les producteurs visibles ne sont pas affectés à un atelier précis. Un contrôle direct sur une ligne active a retrouvé les bornes attendues avec un apport explicite, un seul ajout, les seules machines en stock et un apport réduit. La relecture indépendante a montré que le résumé pouvait perdre cette hypothèse après troncature. Le texte et le compteur compact la conservent désormais. [Tests du dimensionnement](../../tests/test_mcp_v3_production.py).
- `health.py` et `patterns.py` conservent uniquement des témoins positifs de tâches avec preuve d’accès et signalent le cas conditionnel d’un Processing Pattern associé à une icône Extended Molecular Assembler. `autocraft.py` conserve les besoins directs au-delà du budget du graphe. [Tests des providers](../../tests/test_mcp_v31_provider.py) et [tests de coûts directs](../../tests/test_mcp_v3_networks_ae2.py).
- La revue indépendante a utilisé le code, les producteurs, des agrégats privés et des contre-exemples synthétiques. Le lecteur analytique a refusé la relecture des grandes captures par le réviseur. Les mesures de la partie restent celles du contrôle principal. Les tests de non-régression couvrent les défauts confirmés.

### Vérifications finales

Les [commandes de reproduction](#reproduction-et-effectifs) et [tests complémentaires](tests.md) s’appliquent avec JDK 17. Pour la sélection des 23 modules de collecte, rendre également `tests` importable afin de résoudre le paquet `scenarios`. Le premier essai sans ce chemin a échoué à l’import. Le contrôle final l’inclut. Les tests du miroir Discussion et la découverte Codex ont besoin de leurs accès locaux. Un processus éphémère a découvert et appelé les douze outils sans lancer d’inférence. Une réponse de portée `CONFLICT` pendant un changement de dimension vérifie le transport et le refus du mélange des relevés. Un nouveau client stdio sur une révision compatible a ensuite obtenu des réponses sur les douze outils. Les lectures avec une divergence de bloc ont été écartées. Le [banc de temps de réponse](comparaison-v2-v3.md) a nécessité une relance après un échec isolé sur une recette à froid.

| Contrôle                           |    V2 | 3.1 précédente |       3.1 actuelle |
| ---------------------------------- | ----: | -------------: | -----------------: |
| Suite intégrale                    | 1 229 |          1 383 | 1 407 en 332,114 s |
| MCP · environnement de l’assistant |   147 |            289 |    313 en 17,167 s |
| MCP · SDK isolé                    |     — |            289 |    313 en 15,366 s |
| Collecte · mêmes 23 modules        |   217 |            229 |                229 |
| Indicateurs visuels                |     7 |              7 |                  7 |
| Scénarios du dépôt                 |    73 |             73 |                 73 |

Les 24 tests supplémentaires depuis le contrôle du 19 décembre relèvent du MCP. Les suites se recouvrent. Aucun échec ou test ignoré dans les passages finaux. Les 22 exemples des guides passent la validation et le transport sur montage isolé. Le build hors ligne et `checkJavaFormat` passent. Gradle n’a pas de tests Java dans la tâche `test`. Les contrôles natifs utilisent les sondes du projet. Aucun nouveau lancement de copie Forge, essai de craft, changement de câble, changement de droit ou redémarrage de l’instance principale.

**Empreintes et reprise.** Le lecteur 3.1 sur le dépôt de départ `3346df7` avait l’empreinte `a8895d522af795d2e372eb541149526261f808b2e2d306bc08fa4befa1ada3ac`. La version vérifiée après correction donne `dcf3741d624f969911454b8bad75e44f6c5ae3ff8b9c6d598aaeee9ab947cee1` en SHA-256 des noms UTF-8 et contenus des modules Python de `mcp_server` dans l’ordre lexical. L’archive serveur 16, le script client 24 et le JAR installé conservent les empreintes du [tableau historique](#point-de-départ-et-empreintes). L’instance charge le même numéro de version. Les processus MCP déjà lancés peuvent garder les modules précédents. Un nouveau processus charge les corrections directement depuis le dépôt.

En cas de retour arrière, arrêter uniquement le client MCP concerné, conserver les modifications locales et rétablir les modules modifiés depuis la révision de départ après examen du diff. Relancer le client et contrôler `check`, `doctor` puis `game_status`. Aucun retour arrière Minecraft, de base SQLite ou de configuration Codex n’est requis. Les états et essais antérieurs ci-dessous sont datés.

## Contrôle avant publication du 19 décembre 2026 · Lecteur 3.1

**Verdict global PARTIAL.** Une lecture en partie active a confirmé le lecteur 3.1, le JAR `shared.90`, le script client 24 et le script dédié 12. La version 12 permet une observation partielle. Des erreurs de lecture des ingrédients et l’absence d’identités de postes et de preuves AE2 limitent le diagnostic. La [migration du seul script KubeJS vers la version 16](installation.md#migration-v3-du-lecteur-local) et les essais sur le serveur dédié avec cette version restent **PENDING**, de même que Windows et Mac Intel.

Le lecteur pouvait exclure un Macerator compatible avec la catégorie EMI `gtceu:ore_crushing`. Le [test de régression](../../tests/test_mcp_v31_ore_crushing.py) reproduit le défaut et vérifie aussi le rejet d’un bloc, d’un préfixe ou d’un mode incompatible. Après correction, la relecture locale retrouve les machines compatibles sur les deux recettes témoins. Ce contrôle ne mesure aucun débit en jeu.

Sur Mac Apple Silicon, les 1 383 tests de la suite intégrale et les 73 scénarios du dépôt passent sans échec ni test ignoré. Les 289 tests MCP passent dans l’environnement de l’assistant et dans celui du SDK isolé. Ces suites se recouvrent.

Les deux oracles ont conservé leurs résultats. Le premier valide 18 cas sur 18. Le second retrouve les 12 calculs attendus et les 6 inconnues justifiées. L’empreinte SHA-256 du lecteur corrigé, calculée comme dans le tableau ci-dessous, est `a8895d522af795d2e372eb541149526261f808b2e2d306bc08fa4befa1ada3ac`.

## Première qualification du 19 décembre 2026 · Lecteur 3.1 avant le correctif de broyage

**Verdict global PARTIAL.** Le lecteur et les bancs locaux passent sur Mac Apple Silicon. Le [guide de relevé](mesures-v3.md) distingue les contrôles avec le joueur, les capacités du script dédié et les données qui restent indisponibles. L’archive 3.0 conserve le premier passage, les scénarios A à O, les versions natives et les commandes de reproduction. La [comparaison avec la V2](comparaison-v2-v3.md) sépare les deux campagnes.

| Lot                 | Local | Verdict du lot | Preuve et portée restante                                                                                                                                                                    |
| ------------------- | ----- | -------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 0 · Référence       | PASS  | PASS           | 77 empreintes vérifiées avant reprise. Cinq captures, 90 fichiers, appels, horloges et attentes conservés.                                                                                   |
| 1 · Observations    | PASS  | PASS           | Les douze noms et appels usuels V2 sont préservés. `game_status.readiness` sépare version déclarée, provenance et présence des compteurs et identités.                                       |
| 2 · Matières        | PASS  | PARTIAL        | Bornes par unité, mêmes sacs et grilles comptés une fois, amorces, moules, tags et lots. Réservations, transfert réel, variantes et alias non publiés restent inconnus.                      |
| 3 · Chaînes         | PASS  | PARTIAL        | 96 comparaisons de circulation, pertes, temps de tour, tampons sur deux scans. Boucles imbriquées et livraison attribuable par destination non résolues.                                     |
| 4 · Investissements | PASS  | PARTIAL        | Recherche de paliers, alternative avec moins de postes, panier commun et marge propre à chaque option. Place, coûts de pose, énergie réelle et optimum entre tiers non établis.              |
| 5 · Électricité     | PASS  | PARTIAL        | Premier cycle, relances continues, contrôle des hatches et de la branche. Mesures de puissance admise, recharge et réserve accessible nécessaires sur site.                                  |
| 6 · AE2             | PASS  | PARTIAL        | Tâche et manque simulés de bout en bout avec deux grilles, puis révocation. Qualification d’une tâche réelle sur le serveur dédié en attente.                                                |
| 7 · Historique      | PASS  | PARTIAL        | Pénuries et erreurs vérifiées sur 61 minutes virtuelles. Veille, remise à zéro, lacunes et changement de session testés. Mesure prospective personnelle et deux journées réelles en attente. |
| 8 · Priorités       | PASS  | PARTIAL        | Une action de baisse par cause et projet IV chiffré sur un panier unique. Le contexte de demande et le coût complet de toutes les actions ne sont pas observables.                           |
| 9 · Validation      | PASS  | PARTIAL        | Suites, oracles, sondes et comparaison sur entrées communes. Effet causal sur les FPS et TPS et conversation intégrale avec modèle non mesurés.                                              |
| 10 · Installation   | PASS  | PARTIAL        | Transport Codex neuf et profils réversibles, relecture des deux dernières copies solo. Jeu personnel actif, serveur dédié et autres plateformes en attente.                                  |
| 11 · Bilan          | PASS  | PASS           | Guides, tableau de décision, rapport privé, contre-exemples indépendants et vérification après corrections.                                                                                  |

Le verdict local concerne les contrôles exécutés. **PENDING** pour le jeu personnel actuel, le serveur dédié visé, Windows et Mac Intel. La copie solo reste **PARTIAL**. Aucun nouveau lancement de Minecraft pour cette reprise Python. Les trois essais en jeu précédents et leurs limites sont détaillés dans [la collecte](collecte.md). La relecture des deux derniers jeux de fichiers avec 3.1 a vérifié la découverte et les réponses des douze outils. Sur la dernière génération, 134 310 lignes sur neuf fragments, 22 008 compléments et aucun échec d’export. Les 42 identifiants contradictoires restent écartés. Les deux grilles solo autorisées ne montrent aucun CPU ni provider. La connexion à une partie active reste UNKNOWN sur le poste de qualification.

### Défauts corrigés et cas discriminants

- [Stock et recettes](recettes.md) · Une même grille pouvait majorer la borne haute. Les compteurs de grille concordants, les poches et le backpack sont rapprochés dans leur portée. Une unité ambiguë empêche le cumul. Les lots réaffectent les tags partagés, conservent les amorces et distinguent moules et retours. En l’absence de journal, `mining` conserve le stock de l’ID demandé.
- [Capacité et réseau](energie.md) · Les supports d’un anneau ne peuvent circuler plus vite que leur temps de tour. Une cuve incohérente ne finance aucune amorce. Une branche insuffisante ne conserve plus un point de fonctionnement fictif. Les charges du poste réactivé et du nouveau hatch sont vérifiées séparément. Le test du premier cycle compare aussi l’intégration par événements à un décompte tick par tick.
- [Trames AE2](../../tests/test_mcp_v3_continuity.py) · Le script serveur et le script client exécutés sous Node avec dépendances simulées, la publication de fichier simulée et le transport stdio réel permettent d’isoler la grille. Pour un 16k ME Storage Component, le chemin 16k → 4k → 1k laisse trois 1k à couvrir malgré le stock de l’autre grille. Un zéro exige un compteur typé complet. Après refus, l’ancienne preuve est rejetée et les détails disparaissent. Un CPU dupliqué à l’identique dans une grille ne compte qu’une fois et reste partiel. Une attribution contradictoire empêche la conclusion.
- [Historique et audit](../../tests/test_mcp_v3_reprise.py) · Une dernière livraison pouvait manquer dans le calcul précédant l’écriture de l’échantillon. La lecture courante est intégrée et les retours en arrière sont filtrés. Les états de formation booléens, un poste remplacé et les variations d’ordre sur 49 postes sont testés. Une tendance irrégulière ne justifie aucun horizon. Le panier IV garde les unités et partage une seule allocation entre coque et composants.
- La contre-revue a notamment reproduit la double attribution de CPU, le point de fonctionnement au-delà d’une limite, la formation booléenne, la trame tardive, la sélection sous permutation et le contenu de cuve impossible. Une première correction trop stricte sur deux lignes de CPU identiques a échoué sur un test préexistant. La règle a été affinée, puis toute la suite rejouée.

### Résultats finaux

| Contrôle                           |    V2 |   3.0 |                3.1 |
| ---------------------------------- | ----: | ----: | -----------------: |
| Suite intégrale                    | 1 229 | 1 323 | 1 382 en 243,473 s |
| MCP, environnement de l’assistant  |   147 |   229 |     288 en 9,991 s |
| MCP, SDK isolé                     |     — |   229 |     288 en 8,948 s |
| Collecte élargie, mêmes 23 modules |   217 |   229 |    229 en 29,381 s |
| Indicateurs visuels                |     7 |     7 |       7 en 1,464 s |
| Scénarios du dépôt                 |    73 |    73 |     73 en 54,657 s |

Aucun échec ni test ignoré sur ces passages finaux. Les suites se recouvrent. Les 59 ajouts depuis 3.0 comprennent 16 tests de mobilisation, 12 de recyclage, 10 de continuité et 21 de reprise. Par rapport à la V2, 141 tests MCP et 12 tests producteurs supplémentaires. `check`, `doctor`, les deux oracles, le banc standard, le banc de 61 minutes et la compilation hors ligne avec JDK 17 ont abouti. La tâche de test Gradle n’a aucune source de test. Les essais Rhino et Java sont lancés par les suites Python. Reproduction avec les [commandes antérieures](#reproduction-et-effectifs) et [les contrôles complémentaires](tests.md#rejouer-la-version-31).

Les 22 exemples JSON des guides d’énergie, de recettes et d’outils ont été validés par le schéma et envoyés au serveur stdio sur un montage isolé. Aucun rejet de contrat. Vingt réponses UNKNOWN et deux ESTIMATED selon les données disponibles sur ce montage. Les valeurs métier sont évaluées séparément par les oracles. Ruff sur 250 fichiers, Prettier, les quatre contrôles de syntaxe Node, les liens locaux des guides touchés et `git diff --check` passent.

Un processus Codex neuf voit 3.1, `history.mode` et `audit.iv_target`. Les douze appels passent sans inférence. L’ancien processus du fil consulté annonce encore 3.0. Dans un profil isolé, deux installations, une mise à jour, deux retours arrière et deux désinstallations ont préservé le témoin et restauré les octets initiaux. La configuration réelle est inchangée. Aucun déploiement, remplacement dans le jeu, commit, tag ou push.

### Empreintes de la reprise

| Élément                                                                      | SHA-256                                                            |
| ---------------------------------------------------------------------------- | ------------------------------------------------------------------ |
| MCP 3.1, noms puis contenus des fichiers Python du dossier par ordre lexical | `008ca8cfe1bc85450e4af6095e52c4025ff3116610a38638aac248ecbf9657ed` |
| Nouvelle construction locale de shared.90                                    | `8ba441d269a53fb1bad54509c0191843355a38aed86cc65f0642519d60736cd9` |
| Archive prête pour l’administrateur `Monifactory-serveur-16.zip`             | `89e38f6dac98949da97a1686b375d16c05658d89cd4c77132c8f662ed00f1cd9` |
| Unique script extrait et comparé au dépôt                                    | `0c82dd53f6605c7b8001da6fff61ddfa4430dd38dc2ef515b8aa2385d4644a2d` |

Sur les 509 entrées du JAR, seul le manifeste diffère de la version déjà sur disque. Le JAR cible et le script client 24 conservent les empreintes indiquées dans l’archive. La [migration du serveur](installation.md#migration-v3-du-lecteur-local) demeure une opération séparée. Le retour au lecteur antérieur requiert la restauration des sources sauvegardées et un client neuf. Le retour arrière du profil Codex ne rétablit que la configuration.

## Archive de la qualification 3.0

**19 décembre 2026 · PARTIAL.** Le lecteur 3.0 est utilisable sur le Mac Apple Silicon vérifié. Les tests fonctionnels et le transport local passent. Sur la copie solo, les producteurs aboutissent jusqu’au MCP et l’export EMI est terminé. Les livraisons réelles par destination, l’accès à une tâche complète sur le serveur dédié et la réalisation d’un plan dans la partie personnelle restent à mesurer.

## Décision par lot

| Lot                 | Verdict | Résultat et réserve                                                                                                                                               |
| ------------------- | ------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 0 · Référence       | PASS    | Source V2 figée avant modification, cinq entrées datées vérifiées, catalogue, horloges, paramètres et attentes séparés. Pas de connexion personnelle confirmée.   |
| 1 · Observations    | PASS    | Portée et révisions revalidées, génération contrôlée, trames incompatibles écartées. Capacités V16 optionnelles.                                                  |
| 2 · Matières        | PARTIAL | Bornes d’unicité, règles communes, tags et unités contrôlés. Les réservations, la disponibilité réelle et certaines variantes restent inconnues.                  |
| 3 · Chaînes         | PARTIAL | Bifurcations, regroupements, coproduits et retours simples couverts. Boucles multistades indécidables, pas de compteurs de livraison par destination.             |
| 4 · Investissements | PARTIAL | Quantités, horizons, contraintes, dimensionnement entier et allocation du panier vérifiés au même tier. Optimalité hors modèle, pose et raccordement non établis. |
| 5 · Électricité     | PARTIAL | Calculs de charge et de réserve sur branches connues. Distribution, demande exacte et puissance admise restent à mesurer sur site.                                |
| 6 · AE2             | PARTIAL | Simulation par grille, preuves de droits, première dépendance et témoin de refus vérifiés. Pas de CPU ni de provider sur les grilles de la copie.                 |
| 7 · Historique      | PARTIAL | Projection et rejets de fenêtres vérifiés. Pas de validation prospective réelle ni de comparaison automatique avec hier.                                          |
| 8 · Priorités       | PARTIAL | Classement et premières conditions IV. Coûts et gains ne sont pas prouvables pour toutes les alertes.                                                             |
| 9 · Validation      | PARTIAL | Suites automatisées, oracles, cas réservés et mesures locales réussis. Effet causal sur le jeu et latence avec modèle non isolés.                                 |
| 10 · Installation   | PARTIAL | Nouveau client local validé. Trois copies solo fermées. Archive serveur contrôlée et non déployée.                                                                |
| 11 · Bilan          | PASS    | Guides, comparaison, preuves privées, revue contradictoire et contrôles après corrections.                                                                        |

| Environnement                                                                           | Verdict |
| --------------------------------------------------------------------------------------- | ------- |
| macOS Apple Silicon, Python 3.12.16 et SDK MCP 1.30.0, stdio et nouveau processus Codex | PASS    |
| Minecraft 1.20.1 solo isolé sur ce Mac                                                  | PARTIAL |
| Jeu actif sur l’instance personnelle                                                    | PENDING |
| macOS Intel                                                                             | PENDING |
| Windows                                                                                 | PENDING |
| Serveur dédié visé                                                                      | PENDING |

## Point de départ et empreintes

Branche `main`, HEAD `cc6f952b2e6cea22bf359c06baf6df2ea650fe66` à l’ouverture. Aucun changement suivi à ce stade. Le dossier local hors suivi préexistant a été préservé. `41d6dc0` introduit la V2, `fb670dd` les canaux encore disponibles et `cc6f952` les instructions d’installation personnelle. Le contrôle Git final laisse les modifications de travail non indexées. Aucun commit, tag, push ou déploiement.

| Élément contrôlé                                                                                                | SHA-256                                                            |
| --------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------ |
| Archive serveur 15 issue de `41d6dc0`                                                                           | `e72d6a1f9f9ccc137af4947408fae85b03341077c8b6f7ce9f4db3344f930598` |
| Fichier serveur 15 avant canaux libres                                                                          | `19da7f49765c30d5abe08fc8f3bf07869ccba40647bd483e8eaf93f634fa6498` |
| Archive serveur 15 avec canaux libres                                                                           | `13aa00f02856c17a6a6e9921e0d801ba3ba7730d89a5503ff46a21cb203280b4` |
| Script 15 du HEAD, avec `canauxLibres`                                                                          | `37898e3620b15fed2fe519363acc62f2cbd84c4f9eedcbdcee1d439d21a93386` |
| `Monifactory-serveur-16.zip`                                                                                    | `89e38f6dac98949da97a1686b375d16c05658d89cd4c77132c8f662ed00f1cd9` |
| Unique fichier extrait `kubejs/server_scripts/assistant_ia_serveur.js`                                          | `0c82dd53f6605c7b8001da6fff61ddfa4430dd38dc2ef515b8aa2385d4644a2d` |
| JAR `shared.90` reconstruit localement                                                                          | `9993953bd5d552f188b1e049dd27b916f67446c77f80f00d43496c4943e5653a` |
| JAR `shared.90` unique sur le poste cible                                                                       | `17842a6b45c031069be301577e832e6d919be00962ffab01b968e89875036bfd` |
| Script client 24 sur disque                                                                                     | `0cd919dab329641e45bb47aba6204892d07843f2124a00dfdd035b63635886b3` |
| Serveur MCP 3.0, concaténation des noms UTF-8 et contenus de chaque fichier Python du dossier par ordre lexical | `1d9f13a3864fb7d558d8d237d078e9b14b1d0b971e8611697bc8fa354a1b0039` |

Les deux JAR ont les mêmes entrées et seul le manifeste diffère par l’horodatage de construction. Aucun changement client ou Java à installer. L’instance principale n’avait pas de script serveur. Les sources Python du dossier de travail sont directement utilisées par le MCP installé. La sauvegarde antérieure permet un retour au code V2, la commande de retour arrière du profil ne restaure que le bloc TOML. Voir [installation](installation.md). Le TOML réel est identique avant et après. Le serveur a été exercé sans inférence avec le transport qu’utilise Discussion. Les réponses inconnues hors partie sont attendues. Un ancien processus conserve potentiellement la V2.

## Ce qui a changé

| Point d’entrée               | Modification et preuve                                                                                                                                                                    |
| ---------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `game_status`, `machines`    | Versions chargées, identités, âges, erreurs filtrées, états et conditions. `health.py`, `inspection.py`, `snapshots.py`.                                                                  |
| `stock`, `recipes`, `mining` | Unités et bornes, variantes, chance et amorces, stock avant extraction selon l’intention. `stock.py`, `recipes.py`, lecteur commun `game/recipes.py`.                                     |
| `production`, `transport`    | Cycles, postes, buffers, directions et liens possibles, dimensionnement et investissement. `chains.py`, `throughput.py`, `line_graph.py`, `capacity.py`, `investment.py`, `transport.py`. |
| `power`, `multiblocks`       | Départs, réserves, pointe et limites. `power.py`, `electrical.py`, `multiblocks.py`.                                                                                                      |
| `patterns`                   | Vérification de grille et attribution unique du stock des dépendances. `patterns.py`, `autocraft.py`, script serveur 16.                                                                  |
| `history`, `audit`           | Estimation sur intervalle compatible, conditions IV et priorités datées. `history.py`, `forecast.py`, `priorities.py`.                                                                    |
| Contrats et accès            | `contracts.py`, `service.py`, `server.py`, `providers/codex.py`. Aucun droit d’action ajouté.                                                                                             |

## Matrice et corrections

Les [cas historiques A à O](qualification-v2.md#scénarios-rejoués) ont été repris avec les mêmes attentes. Les 18 assertions de l’oracle antérieur passent dans les deux versions. La [comparaison](comparaison-v2-v3.md) détaille les neuf questions, leurs contre-exemples, les cas réservés et les performances.

| Cas   | Précondition et attendu                                                                                      | Résultat                                                                                                                                                                        |
| ----- | ------------------------------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| A à F | Diodes 1/2/4/16 A, 16k ME Storage Component, Cleanroom, démarrages, rendement statistique et routes filtrées | PASS des contrôles V2. Une Diode limitante annule désormais toute autonomie amont irréalisable.                                                                                 |
| G     | Trames incomplètes, déconnexion, monde, concurrence, annulation et reprise                                   | PASS local. Autres plateformes PENDING.                                                                                                                                         |
| H     | 39 tiroirs, casier à plusieurs cases, recouvrement, ME et variantes                                          | PASS. Deux fixtures plaçaient un tiroir dans un Circuit Assembler. Déplacement des tiroirs fictifs de huit blocs, assertions conservées, test explicite de la collision ajouté. |
| I à L | 54 générateurs presque pleins, sortie isolée, 32→36 A simulés sur 32 A, Diode sans charge                    | PASS. Une erreur de recette ne doit pas masquer une pointe simulable sur des ports connus. Confiance réduite. Aucun danger immédiat déduit.                                     |
| M     | Deux groupes de Macerators distincts, lavage et centrifugation                                               | PASS. Démonstration ci-dessous.                                                                                                                                                 |
| N     | Synthèse de Tungsten Steel, refroidissement, circuits et conditions des postes                               | PASS des contrôles automatisés. Première production et cadence IV en jeu PENDING.                                                                                               |
| O     | Relecture des fichiers par les douze outils, couverture, erreurs et reprise                                  | PASS local, données privées séparées. La copie native ne qualifie pas le serveur distant.                                                                                       |

### Démonstration synthétique M

À 20 TPS, le premier cycle transforme un minerai en deux produits en 100 ticks, soit 24 unités finales/min par poste. Le lavage traite un produit en 50 ticks avec 100 mB, soit 24/min. Les deux derniers cycles traitent chacun un produit en 100 ticks, soit 12/min. Le minimum de 4×24, 4×24, 8×12, 8×12 vaut 96. Un ajout isolé laisse au moins trois contraintes identiques. Pour 120/min les plafonds entiers imposent 5, 5, 10 et 10 postes, donc 1+1+2+2 ajouts. C’est une borne nécessaire et atteinte pour ces quatre groupes dédiés.

Le besoin passe de 48 à 60 minerais/min et de 9 600 à 12 000 mB/min. Le gain nominal atteint 24/min ou 25 %. À 10 000 mB/min au total, 100/min sont possibles dans le modèle. Avec 2 000 mB/min prioritaires, la limite est 80. Sans priorité, 6 000 mB de réserve couvrent trois minutes à la cible, puis 100/min. Sur cinq minutes, plafond moyen 112/min. Une étape disparue devient un apport externe explicite. Une alimentation nulle borne la cadence à zéro. Un budget de cinq ajouts atteint au plus 108/min. L’énumération indépendante et les résultats réservés sont distincts.

### Défauts avérés pendant la campagne

- Ordre des sorties, coproduits aléatoires et repli EMI. Le lecteur vérifie toutes les quantités connues et les catalyseurs avant de compléter un cycle. Le stock utilise les allocations communes et les tests de variantes ont vérifié 74 088 affectations exhaustives sur petits cas.
- Une moyenne de 8 EU/t pouvait autoriser un cycle de 32 EU/t. La borne instantanée est désormais appliquée. Les besoins à la cible et au plafond installé sont séparés. Le poste sélectionné reste l’ancre de l’extension. Une limite de 256 lignes de transport est signalée.
- Une révocation publiée après une première sonde absente pouvait échapper à la revalidation. La surveillance inclut le fichier absent, invalide ou trop ancien. Un retrait pendant le scan AE2 publie un témoin vide. Un conflit de stock d’entrée suspend la projection. Voir [les cinq cas rejoués](collecte.md).
- Une initialisation SQLite concurrente pouvait rendre une erreur technique. Une lecture précoce annonce une indisponibilité puis reprend après création du schéma. Série temporaire de dix ouvertures par version, cinq erreurs V2 et aucune en V3 après correction. La première mesure à froid sans historique a été interrompue, puis refaite avec une première trame commune pour les chronométrages.
- Un changement de circuit séparé par un relevé incomplet, une remise à zéro et des fenêtres mal couvertes bloquent la comparaison. L’audit conserve la date de la source réelle et ne transforme pas le texte libre en preuve de maintenance.
- Rhino choisissait le mauvais constructeur Java de carte malgré les tests Node. La seconde puis la troisième copie confirment les identifiants sur 19/19 machines. [Résultats détaillés des trois copies](collecte.md), avec export EMI, incidents Forge, grille et limites.

La revue indépendante a cherché des contre-exemples au calcul des investissements, aux mesures de flux et aux preuves d’accès. Les cas corrigés ont été rejoués. Les deux dernières réserves, témoin de retrait et qualification abusive des champs absents, ont été levées pour les essais réalisés. Les flux non mesurés et les environnements manquants conservent leur statut.

## Reproduction et effectifs

Utiliser Python 3.12 avec le SDK préparé, Node et le JDK 17. Le Mac vérifié utilisait le JDK 17.0.21.1. Les tests de Discussion nécessitent le bouclage local. Les suites se recouvrent.

```sh
python -m monifactory_assistant.commands.mcp check
python -m monifactory_assistant.commands.mcp doctor
python -m unittest discover -s tests -p 'test_mcp*.py' -v
python -m unittest tests.test_visual_indicators tests.test_visual_access tests.test_visual_measurements -v
python -m unittest discover -s tests -v
python -m monifactory_assistant.commands.scenarios tous
python -m tests.benchmarks.mcp_oracle
python -m tests.benchmarks.mcp_v3_oracle
python -m tests.benchmarks.mcp
python -m ruff check .
python -m ruff format --check .
npm run format:check
node --check jeu/assistant_ia.js
node --check serveur/assistant_ia_serveur.js
bash mod/gradlew -p mod --offline --console=plain -Dnet.minecraftforge.gradle.check.certs=false build checkJavaFormat
git diff --check
```

La commande Gradle locale suppose les dépendances en cache. En environnement neuf, suivre les [commandes de développement](../developpement.md). Pour la collecte élargie, ajouter `tests` au chemin d’import de la session de test puis lancer la commande suivante.

```sh
python -m unittest -v tests.test_bridge_resilience tests.test_bridge_world_scope tests.test_change_only_exports tests.test_collecte_variantes tests.test_gregtech_reflexion tests.test_kubejs_exports tests.test_kubejs_rhino tests.test_logout_world_references tests.test_mcp_export tests.test_me_export_bus tests.test_patterns tests.test_server_base tests.test_server_patterns tests.test_storage_memory tests.test_storage_snapshots tests.test_upstream_parity tests.test_visual_access tests.test_visual_indicators tests.test_visual_measurements tests.test_world_freshness tests.test_world_identity tests.test_world_routing tests.test_world_save_recovery
```

| Suite                     | V2    | Dernier résultat V3                                                                                                                                                                |
| ------------------------- | ----- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Découverte intégrale      | 1 229 | 1 323 réussis en 245,015 s, aucun ignoré                                                                                                                                           |
| Tests MCP                 | 147   | 229 dans l’environnement de l’assistant et 229 dans celui du SDK                                                                                                                   |
| Collecte élargie          | 217   | 229 réussis en 29,355 s, même sélection de 23 modules                                                                                                                              |
| Tests visuels             | 7     | 7 réussis                                                                                                                                                                          |
| Scénarios du dépôt        | 73    | 73 réussis, aucun échec ni test ignoré                                                                                                                                             |
| Format et intégrité       | PASS  | Ruff, Prettier, syntaxe JavaScript, Gradle et diff                                                                                                                                 |
| Installation et transport | PASS  | Profil temporaire avec MCP témoin inchangé, installation, mise à jour, désinstallation, retour arrière puis désinstallation. Douze outils sur client stdio et processus Codex neuf |

Les 94 ajouts à la suite intégrale correspondent à 82 tests MCP et 12 tests des producteurs (deux pour la base, dix pour les patterns). Un ciblage intermédiaire de 228 tests de collecte avait omis `test_collecte_variantes`, retrouvé dans la trace de référence de 217. Le dernier passage inclut ce module. Le JAR a été assemblé et réobfusqué. Gradle n’a pas de tests Java dans sa tâche `test`, les bancs Java et Rhino sont lancés par les tests du dépôt. Les deux tâches facultatives de packaging `jarJar` sont désactivées. L’avertissement de compatibilité future de Gradle 9 reste ouvert.
