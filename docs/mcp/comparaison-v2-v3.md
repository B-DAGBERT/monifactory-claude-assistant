# MCP Monifactory · comparaison V2 et V3

## Du serveur 19 au serveur 20 · 24 décembre 2026

Le plafond de découverte passe de 4 à 16 grilles. Le script 20 conserve les plus grandes grilles accessibles, par nombre de nœuds. Une saturation laisse ouverte la possibilité d’autres grilles. Le lecteur 3.4 continue de suivre les CPU dont les preuves restent valides. Avec un serveur 19, il indique que les ports sont inconnus.

Les deux charges suivantes sont synthétiques. Elles exercent le [script distribué](../../serveur/assistant_ia_serveur.js) sous Node et le lecteur Python. Les tailles désignent le JSON compact UTF-8 avant transport. Chaque charge contient 11 grilles, 10 CPU dont un occupé, 176 providers, 984 définitions et 1 114 occurrences.

| Charge            |  Octets | Ports lisibles | Patterns omis | Détail du CPU actif |
| ----------------- | ------: | -------------: | ------------: | ------------------- |
| Courante          | 343 558 |    218 sur 218 |             0 | Conservé            |
| Proche du plafond | 599 784 |    122 sur 218 |             0 | Conservé            |

Dans le deuxième cas, `ports_partial` avertit que la liste des faces est incomplète. Aucun stock n’a été retranché sur ces deux cas. Un essai distinct portant sur 16 grilles de 16 CPU retrouve les 256 positions une seule fois à travers les pages du mode `jobs`. Les mesures ne prédisent ni le nombre de nouveaux réseaux sur une partie, ni une réduction du temps de craft.

Sur le Mac Apple Silicon de test, quatre parcours par charge et par mode, en détail normal avec une limite de 50 lignes, ont retrouvé les 218 ports en six pages et les 122 ports en quatre pages. Les médianes par page sont respectivement de 25,29 et 24,28 ms pour `ports`, de 28,18 et 28,53 ms pour `diagnosis`. Le chronométrage inclut les échanges stdio et exclut la collecte en jeu, le démarrage du lecteur et l’inférence. Ces mesures locales ne chiffrent pas la charge du serveur de jeu.

Reproduire avec `python -m unittest tests.test_server_me34 tests.test_mcp_v34` et `python -m tests.benchmarks.mcp_v34`. La [qualification](qualification-v3.md) sépare ces essais des contrôles de terrain sur copies Forge.

## Du lecteur 3.1 au lecteur 3.2 · 23 décembre 2026

**Le premier diagnostic d’une grille vide évite l’indexation EMI.** Sur deux grilles sans provider, le premier appel à `patterns` lit 20 807 octets en 6 lectures, contre 33 675 079 octets en 18 lectures avec la version 3.1. La médiane passe de 954,15 à 4,33 ms. La réponse reste `UNKNOWN`. Ce gain ne s’applique pas à l’analyse EMI d’une grille pleine.

### Douze outils sur une copie solo

Les chronométrages précèdent l’ajout de la vérification des Universal Circuits. La capture commune ne contient pas de carte à évaluer. Le lecteur 3.1 de `b677a35` et le lecteur 3.2 utilisent la même copie de qualification, les mêmes arguments, une horloge figée et le même historique initial. Le premier outil alterne entre les versions. Pour chaque outil et version, trois premiers appels dans trois processus distincts mesurent le froid. Trois autres processus font chacun un tour d’amorçage puis cinq tours comptés, soit quinze mesures à chaud. Les 216 appels mesurés par version aboutissent sans erreur de protocole. Les douze statuts concordent, dont trois `UNKNOWN` pour `patterns`, `transport` et `mining`.

Chaque paire donne la médiane et le P95 en millisecondes. Pour trois essais, le P95 est le maximum. Les colonnes stdio couvrent l’aller-retour local après initialisation. Les mesures directes utilisent quinze passages du service dans le même processus après amorçage. Les octets sont les médianes de 18 réponses JSON compactes hors enveloppe JSON-RPC.

| Outil         |         Froid 3.1 |         Froid 3.2 |     Chaud 3.1 |     Chaud 3.2 |    Direct 3.1 |    Direct 3.2 | Octets 3.1 / 3.2 |
| ------------- | ----------------: | ----------------: | ------------: | ------------: | ------------: | ------------: | ---------------: |
| `game_status` |      7,48 / 10,55 |       8,75 / 9,28 |   3,70 / 8,02 |  3,83 / 17,98 |   3,45 / 8,86 |   3,17 / 3,79 |    3 636 / 3 703 |
| `machines`    |     12,87 / 27,73 |     21,07 / 25,18 |   2,68 / 5,13 |   3,23 / 5,75 |   2,49 / 5,29 |   2,21 / 2,79 |    3 428 / 3 428 |
| `power`       |       6,22 / 7,05 |       5,19 / 6,68 |   1,78 / 4,51 |   1,94 / 7,20 |   1,16 / 1,61 |   1,01 / 1,37 |    2 974 / 2 974 |
| `audit`       |     13,82 / 17,55 |     20,70 / 24,98 |   3,16 / 9,83 |  3,75 / 14,61 |   2,62 / 5,71 |   2,33 / 2,95 |    8 355 / 8 355 |
| `recipes`     | 1031,73 / 1074,41 | 1055,50 / 1823,11 |   4,15 / 8,12 |   4,38 / 8,15 |   3,34 / 5,24 |   3,20 / 6,21 |    5 112 / 5 112 |
| `patterns`    |  954,15 / 1083,15 |       4,33 / 4,41 |   3,47 / 8,54 |   2,13 / 3,75 |   2,91 / 3,92 |   1,43 / 2,33 |    2 395 / 2 160 |
| `multiblocks` |       4,63 / 5,03 |     12,25 / 13,26 |   1,52 / 5,64 |   1,52 / 2,24 |   0,85 / 0,97 |   0,77 / 2,59 |    2 762 / 2 762 |
| `stock`       |       2,80 / 3,67 |       2,54 / 3,97 |   1,18 / 1,86 |   1,10 / 2,60 |   0,47 / 0,90 |   0,47 / 0,60 |    1 250 / 1 250 |
| `production`  | 1160,97 / 1175,96 | 1165,29 / 1205,60 | 26,91 / 30,18 | 25,84 / 31,26 | 28,67 / 95,31 | 26,06 / 76,55 |    7 623 / 7 623 |
| `transport`   |       3,74 / 4,97 |       7,61 / 8,57 |   1,69 / 4,25 |   1,55 / 3,26 |   0,85 / 1,31 |   0,77 / 1,31 |    1 832 / 1 832 |
| `mining`      |      9,49 / 10,77 |     11,46 / 14,34 |   1,64 / 4,63 |   1,56 / 4,06 |   0,92 / 1,84 |   0,90 / 3,36 |    2 078 / 2 078 |
| `history`     |     10,19 / 16,95 |     32,68 / 35,53 |  2,11 / 17,45 |   2,00 / 4,20 |   1,63 / 2,51 |   1,52 / 3,16 |    3 019 / 3 019 |

| Coût                            |               3.1 |               3.2 | Mesure                                           |
| ------------------------------- | ----------------: | ----------------: | ------------------------------------------------ |
| Démarrage et initialisation     |   363,19 / 550,85 |   365,77 / 679,87 | 39 processus, ms                                 |
| Découverte des outils           |       2,08 / 3,43 |       1,58 / 6,96 | 39 processus, ms                                 |
| Temps CPU cumulé                | 1877,66 / 2164,02 | 1844,73 / 2107,80 | 3 processus, ms par processus avec les six tours |
| Pic mémoire                     |   181,05 / 181,55 |   181,19 / 181,38 | 3 processus avec les six tours, Mio              |
| Temps CPU à froid               |  448,79 / 1621,74 |  452,38 / 1688,45 | 36 processus, ms par processus                   |
| Pic mémoire à froid             |    64,84 / 181,14 |    64,82 / 181,27 | 36 processus, Mio                                |
| Indexation EMI isolée           | 1040,68 / 1106,10 | 1054,58 / 1071,37 | 3 reconstructions, ms                            |
| Résumé de base de Discussion    |       0,19 / 0,52 |       0,19 / 0,48 | 30 appels locaux, ms                             |
| Catalogue des outils            |            23 474 |            23 627 | Octets JSON des douze contrats                   |
| Descriptions                    |             1 515 |             1 573 | Octets UTF-8                                     |
| Somme des médianes des réponses |            44 464 |            44 296 | Octets                                           |

Les deux lecteurs lisent 33 679 915 octets en 43 opérations au premier circuit complet et 4 368 octets en 24 opérations au deuxième. Les mesures comptent les lectures logiques des fichiers de l’assistant. Ce circuit utilise `recipes` avant `patterns` et charge donc EMI dans les deux versions. Les pics de démarrage, notamment pour `history`, varient fortement avec la charge. Le détail des calculs et les nouvelles vérifications ne permettent pas de conclure à une accélération générale. Aucune mesure du coût en tokens, du délai du modèle ou de la latence complète de Discussion.

### Grille synthétique avec 1 000 définitions

Le [banc reproductible](../../tests/benchmarks/mcp_v32.py) utilise 100 providers, dix CPU, six emplacements avec 23 écarts et une trame de 107 711 octets. L’horloge est réelle et les fichiers sont renouvelés avant chaque essai. Les 20 appels directs suivent un premier passage. La taille concerne le résultat paginé du service.

| Mode           | Médiane / P95 en ms | Octets | Appels au catalogue sur 21 passages |
| -------------- | ------------------: | -----: | ----------------------------------: |
| Analyse 3.1    |       48,89 / 75,46 |  9 886 |                                  42 |
| Analyse 3.2    |       55,74 / 76,25 | 10 683 |                                  22 |
| Couverture 3.2 |       15,07 / 39,84 |  3 756 |                                   0 |
| CPU 3.2        |       20,53 / 34,52 |  5 049 |                                   0 |

La médiane d’analyse complète augmente de 6,85 ms sur ce passage. Le lecteur 3.2 fournit notamment la synthèse des tâches et des champs de contrôle supplémentaires. Le coût propre de chaque ajout n’a pas été isolé. Le nombre d’appels au catalogue inclut les consultations du cache. Les modes ciblés ne vérifient pas les recettes dans EMI. Ils répondent chacun en un appel pour la synthèse, avec pagination des détails.

La [qualification V3.2](qualification-v3.md) distingue ce banc des mesures sur AE2 dans Forge et des contrôles restant en partie.

## Serveur 16 · nouvelle campagne du 20 décembre 2026

Le changement le plus utile concerne les calculs avec plusieurs étapes. Sur les cas synthétiques ciblés, le lecteur donne neuf réponses justes supplémentaires sur douze calculables. La mesure en jeu confirme que les compteurs d’activité et les identités de tâche sont lisibles sur le serveur dédié. Elle ne permet pas de créditer un gain de fabrication à cette version.

| Critère                                 | V2                              | V3.1                                                                       | Écart                       | Preuve                                                                                                         | Limites                                                                                                     |
| --------------------------------------- | ------------------------------- | -------------------------------------------------------------------------- | --------------------------- | -------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------- |
| Réponses de référence                   | 18/18                           | 18/18                                                                      | 0                           | [Oracle historique](../../tests/benchmarks/mcp_oracle.py)                                                      | 10 positifs, 8 négatifs. Pour les deux versions, 0 faux positif sur 8 et 0 faux négatif sur 10.             |
| Résultats calculables justes            | 3/12                            | 12/12                                                                      | +9                          | [Oracle des neuf questions](../../tests/benchmarks/mcp_v3_oracle.py)                                           | Les nouveaux paramètres expliquent une partie de l’écart.                                                   |
| Abstentions justifiées                  | 1/6                             | 6/6                                                                        | +5                          | Six inconnues prévues                                                                                          | Deux réponses V2 sans motif.                                                                                |
| Affirmations erronées sur une inconnue  | 1/6                             | 0/6                                                                        | −1                          | Branche à Diode                                                                                                | Une simulation électrique.                                                                                  |
| Abstentions excessives                  | 1/12                            | 0/12                                                                       | −1                          | Amont partagé                                                                                                  | Hors contrat séparé.                                                                                        |
| Hors contrat                            | 10/18                           | 0/18                                                                       | −10                         | Deux cas par question                                                                                          | Voir la [matrice détaillée](#neuf-questions-et-dix-huit-contrôles-ciblés).                                  |
| Appels communs sans erreur de protocole | 46/46                           | 46/46                                                                      | 0                           | Deux captures à horloge figée, 23 appels chacune                                                               | 12 outils et 11 requêtes ciblées. Dix essais de cadence propres à la V3 sont exclus du dénominateur commun. |
| Outils donnant autre chose que UNKNOWN  | 10/12                           | 10/12                                                                      | 0                           | Même circuit à détail normal                                                                                   | Patterns et Mining restent sans preuve sur cette capture.                                                   |
| Faisabilité dans le modèle              | Hors contrat                    | 3/3 tailles sous deux ordres, 96 cas de cycles                             | Nouvelles réponses          | [Cas réservés](../../tests/test_mcp_v3_holdout.py) et [investissements](../../tests/test_mcp_v3_production.py) | La taille entière est contrôlée. Pose, transfert et alimentation soutenue ne sont pas prouvés.              |
| Prévision régulière                     | Hors contrat                    | Erreur absolue moyenne nulle pour 46, 31 et 1 échéances                    | Nouvelle mesure             | [Points futurs synthétiques](../../tests/benchmarks/mcp_v31_windows.py) à 15, 30 et 60 min                     | Une seule échéance à 60 min. Aucun score de pénurie réel disponible.                                        |
| Travail manuel                          | Analyse des historiques séparés | Un appel par comparaison de tampons, pénurie ou comparaison avec la veille | Trois lectures spécialisées | Contrat de history et chronologie de test                                                                      | Relevés compatibles préalables. Aucun temps humain ni économie de tokens mesurés.                           |
| Lectures du premier circuit             | 69 147 159 octets, 52 lectures  | 35 457 199 octets, 43 lectures                                             | −33 689 960 octets          | Somme des lectures logiques                                                                                    | Le cache système intervient.                                                                                |
| Réponses, somme des médianes            | 50 891 octets                   | 60 574 octets                                                              | +9 683                      | JSON compact des douze résultats                                                                               | Hors enveloppe JSON-RPC.                                                                                    |
| Calcul de production à chaud            | 13,79 ms                        | 19,37 ms                                                                   | 5,58 ms                     | Médiane de 15 appels stdio                                                                                     | Valeurs arrondies après calcul.                                                                             |

### Comparaison des douze outils sur entrées communes

Les deux versions utilisent la même capture privée, l’horloge du manifeste, un historique initial identique et les mêmes arguments en détail normal. Les versions alternent en premier sur les essais à froid. Chaque outil est premier dans trois processus par version. Trois autres processus par version effectuent un tour de chauffe puis cinq tours comptés, soit 15 appels chauds par outil. Le temps stdio court de l’envoi à la réception par le client local. Les deux colonnes directes isolent les appels au service dans un même processus, sans JSON-RPC, sur 15 tours après amorçage. Les paires sont des médianes / P95 en millisecondes, au rang supérieur. Le P95 de trois essais est leur maximum. Les tailles sont des médianes de 18 réponses par outil.

| Outil         |          Froid V2 |         Froid 3.1 |      Chaud V2 |     Chaud 3.1 |     Direct V2 |    Direct 3.1 | Octets V2 / 3.1 |
| ------------- | ----------------: | ----------------: | ------------: | ------------: | ------------: | ------------: | --------------: |
| `game_status` |     24,45 / 64,62 |     62,62 / 76,76 |   4,67 / 6,72 |   7,07 / 8,73 |  3,89 / 10,67 |   5,69 / 7,03 |   2 626 / 3 548 |
| `machines`    |     12,23 / 61,89 |     18,94 / 19,73 |   6,26 / 7,44 |  7,58 / 68,66 |   5,91 / 9,70 |   6,12 / 9,39 |   1 365 / 1 387 |
| `stock`       |   115,35 / 130,52 |   127,64 / 203,28 |   7,28 / 8,08 |  8,19 / 11,65 |  7,28 / 12,25 |  7,19 / 12,23 |   2 653 / 2 893 |
| `recipes`     | 1028,04 / 1530,57 | 1188,83 / 1351,63 |   7,50 / 8,04 |  8,52 / 11,86 |  7,64 / 12,25 |   7,00 / 9,42 |   4 954 / 5 692 |
| `power`       |     73,36 / 73,56 |     71,14 / 74,67 | 17,96 / 22,45 | 19,36 / 25,07 | 18,45 / 33,64 | 19,17 / 77,34 |   9 593 / 9 735 |
| `patterns`    | 1015,76 / 1055,89 | 1108,48 / 1163,13 |   5,82 / 6,89 |   6,54 / 9,54 |  4,88 / 12,71 |  5,44 / 13,13 |   1 780 / 1 957 |
| `multiblocks` |     11,96 / 12,87 |     15,15 / 15,73 |   5,30 / 6,93 |  6,59 / 11,35 |   4,54 / 9,66 |  5,15 / 23,90 |   7 725 / 7 747 |
| `transport`   |     10,54 / 12,28 |     12,77 / 85,30 |   5,03 / 6,47 |   5,75 / 9,47 |   4,12 / 7,58 | 4,82 / 149,42 |   2 355 / 2 750 |
| `production`  | 1028,87 / 1672,19 | 1174,34 / 1212,87 | 13,79 / 16,07 | 19,37 / 28,64 | 14,05 / 69,47 | 18,51 / 54,11 |  6 489 / 10 825 |
| `mining`      |   157,74 / 184,91 |   161,09 / 182,29 | 26,64 / 28,57 | 27,88 / 43,42 | 27,87 / 34,76 | 26,66 / 32,03 |   2 156 / 2 199 |
| `audit`       |   148,91 / 220,57 |   150,79 / 151,47 | 22,26 / 26,92 | 23,13 / 35,96 | 22,45 / 27,41 | 22,46 / 65,88 |   7 061 / 8 913 |
| `history`     |     17,02 / 55,60 |     22,06 / 22,12 |  5,57 / 11,57 |  6,71 / 18,12 |   5,67 / 7,46 |   5,53 / 6,39 |   2 134 / 2 928 |

| Mesure                                |                V2 |              V3.1 | Effectif par version                                     |
| ------------------------------------- | ----------------: | ----------------: | -------------------------------------------------------- |
| Démarrage et initialisation           |   369,89 / 500,64 |   389,62 / 528,11 | 39 processus                                             |
| Liste des outils                      |       1,52 / 2,59 |       1,56 / 2,68 | 39 appels                                                |
| CPU à froid en ms                     |  584,41 / 1676,96 |  604,94 / 1753,51 | 36 processus, un appel                                   |
| Pic RSS à froid en Mio                |    72,91 / 195,94 |    73,52 / 183,73 | 36 processus, un appel                                   |
| CPU à chaud en ms                     | 2338,80 / 2347,42 | 2603,75 / 2697,11 | 3 processus, 72 appels chacun                            |
| Pic RSS à chaud en Mio                |   196,77 / 200,27 |   183,95 / 187,64 | 3 processus, 72 appels chacun                            |
| Index EMI dans un lecteur neuf        |  977,97 / 1183,75 |  970,48 / 1072,82 | 3 lectures                                               |
| Aperçu de Discussion sans MCP         |      8,84 / 10,58 |      8,57 / 20,63 | 30 appels directs                                        |
| Définitions et descriptions en octets |    19 761 / 1 204 |    23 354 / 1 395 | Douze outils, descriptions incluses dans les définitions |
| Deuxième circuit, lectures et octets  |        24 / 4 128 |        24 / 4 128 | Douze appels directs                                     |
| Collecte initiale, lectures et octets |       7 / 599 353 |       7 / 599 353 | Une capture                                              |
| Trames et fichier SQLite en octets    | 102 010 / 118 784 |   68 289 / 86 016 | Deux trames initiales                                    |

Toutes les durées CPU et tous les pics RSS incluent le processus enfant complet, du lancement à la fermeture. La suppression de neuf relectures des fragments EMI explique la baisse des lectures. Les vérifications supplémentaires des identifiants, des unités, des branches et des réserves coûtent du calcul. Les temps ne justifient pas de promettre une accélération générale.

Sous charge concurrente lors d’un autre passage, le P95 chaud de `power` atteignait 117,01 ms en 3.1 contre 31,74 ms en V2. Celui de `audit` atteignait 87,58 contre 42,07 ms. Ce passage précédait le dernier ajout au texte des simulations avec apport externe. Il n’est pas mélangé à la série du tableau.

Le banc distinct du dépôt a été relancé après une lecture de recette à froid indisponible pendant la campagne. La cause exacte de cet essai n’a pas été établie. Le passage complet suivant, sans modification ni assouplissement, donne 26,48 / 47,11 ms pour 50 audits chauds sur 504 postes et 400 câbles synthétiques. Le catalogue local de 134 543 lignes donne 1 253,34 / 1 339,61 ms sur dix recherches à froid et 7,05 / 109,92 ms sur 50 recherches à chaud.

Sur 61 minutes virtuelles, les 1 221 captures prennent 3,511 / 5,920 ms et la base occupe 2 682 880 octets. Un réapprovisionnement imprévu produit des erreurs absolues moyennes de 166,67, 416,67 et 500 unités sur 45, 30 et 1 échéances. La fenêtre interrompue ne livre aucune échéance vérifiable à 60 minutes. Ces essais utilisent uniquement des observations ultérieures pour noter la prévision. Aucun test de FPS, TPS, latence de Discussion avec modèle ni coût en tokens n’est déduit de ces durées. Le [contrôle de transport précédent](#transport-de-discussion) reste distinct.

## Reprise du 19 décembre 2026 · V2 et V3.1

Les chronométrages précèdent le correctif de détection du Macerator. La [qualification avant publication](qualification-v3.md) décrit les contrôles rejoués après ce correctif et les limites observées avec le script serveur 12.

Sur les neuf questions et leurs contre-exemples, le lecteur répond aux douze calculs attendus et motive les six inconnues. Le nouveau suivi confronte aussi des prévisions aux relevés suivants. Les validations de cadence et de pénuries en partie personnelle restent en attente. L’archive 3.0 ci-dessous conserve le détail de chaque question, ses entrées, la règle de calcul et les cas réservés. Les deux oracles ont été rejoués avec les mêmes verdicts individuels.

| Critère                                  | V2                              | V3.1                                                                       | Écart                       | Preuve                           | Limites                                                                                      |
| ---------------------------------------- | ------------------------------- | -------------------------------------------------------------------------- | --------------------------- | -------------------------------- | -------------------------------------------------------------------------------------------- |
| Justesse historique                      | 18/18                           | 18/18                                                                      | 0                           | Oracle V2                        | Sur huit négatifs et dix positifs, zéro faux positif et zéro faux négatif dans les deux cas. |
| Résultats calculables justes             | 3/12                            | 12/12                                                                      | +9                          | Oracle V3                        | Plusieurs nécessitent de nouveaux paramètres.                                                |
| Abstentions justifiées                   | 1/6                             | 6/6                                                                        | +5                          | Même matrice                     | Deux cas sans explication en V2.                                                             |
| Affirmation erronée sur une inconnue     | 1/6                             | 0/6                                                                        | −1                          | Branche à Diode                  | Une simulation électrique.                                                                   |
| Abstentions excessives                   | 1/12                            | 0/12                                                                       | −1                          | Amont partagé                    | Hors contrat comptabilisé séparément.                                                        |
| Contrôles hors contrat                   | 10/18                           | 0/18                                                                       | −10                         | Deux contrôles par question      | Ne mesure aucune livraison en jeu.                                                           |
| Couverture du circuit normal             | 10/12                           | 10/12                                                                      | 0                           | Même capture et même horloge     | `patterns` et `mining` restent UNKNOWN.                                                      |
| Plans d’investissement et de recyclage   | Hors contrat                    | 3/3 tailles sous deux ordres, 96 comparaisons de cycles                    | Nouveaux calculs            | Énumérations indépendantes       | Temps de transport et compatibilité réelle non prouvés.                                      |
| Prévision régulière                      | Hors contrat                    | Erreur absolue moyenne nulle pour 46, 31 et 1 vérifications                | Nouveau suivi               | Observations futures simulées    | Un seul résultat à 60 min.                                                                   |
| Travail manuel                           | Analyse des historiques séparés | Un appel pour comparer les tampons, un pour les alertes, un pour la veille | Trois lectures spécialisées | Contrat de `history`             | La collecte préalable reste nécessaire.                                                      |
| Lectures logiques sur le premier circuit | 69 147 159 octets, 52 lectures  | 35 457 199 octets, 43 lectures                                             | −33 689 960 octets          | Accès aux fichiers du jeu        | Cache système non contrôlé.                                                                  |
| Somme des tailles médianes de réponse    | 50 891 octets                   | 60 520 octets                                                              | +9 629                      | JSON compact des douze résultats | Sans enveloppe JSON-RPC, aucun comptage de tokens.                                           |
| Médiane chaude de `production`           | 13,21 ms                        | 17,59 ms                                                                   | +4,37 ms                    | 15 appels par version            | Écart calculé avant arrondi.                                                                 |
| Médiane chaude de `audit`                | 21,24 ms                        | 23,30 ms                                                                   | +2,06 ms                    | 15 appels par version            | Charge concurrente variable.                                                                 |

### Vérification des prévisions sur des points futurs

Le [banc de 61 minutes](../../tests/benchmarks/mcp_v31_windows.py) écrit des fichiers de jeu synthétiques toutes les trois secondes. Le collecteur réel reçoit 1 221 mises à jour, avec une horloge avancée pour le test. La première prévision part de 15 000 unités à −200/min et vaut 12 000, 9 000 et 3 000. Le cas de l’oracle à 12 000 unités de départ reste distinct. La première erreur signée vaut observation moins prévision. Chaque cellule donne le nombre d’échéances évaluées puis l’erreur absolue moyenne en unités.

| Série                        | 15 min      | 30 min      | 60 min      | Première prévision                                            |
| ---------------------------- | ----------- | ----------- | ----------- | ------------------------------------------------------------- |
| Stable                       | 46 / 0      | 31 / 0      | 1 / 0       | Écarts 0, 0 et 0                                              |
| Apport imprévu de 500        | 45 / 166,67 | 30 / 416,67 | 1 / 500     | Écarts 0, +500 et +500                                        |
| Clé invisible trois secondes | 38 / 0      | 23 / 0      | 0 / inconnu | Prévision initiale écartée, reprise sur de nouvelles fenêtres |

Les échantillons se recouvrent, ils ne sont pas indépendants. Chronométrage local de la capture seule, 4,273 / 7,050 ms en médiane et P95. Fichier SQLite de 2 682 880 octets en fin de parcours, 1 201 trames de chaque source et 46 trames de validation. Ces durées excluent l’écriture des fichiers par le producteur et l’attente entre deux captures.

### Mesures finales sur les douze outils

Mac Apple Silicon, Python 3.12.16, mêmes entrées figées de référence et niveau normal dans les deux versions. Ordre alterné entre versions. Trois processus froids par outil après découverte. Trois autres processus par version effectuent un circuit de chauffe puis cinq circuits de douze appels. Le direct utilise quinze répétitions après chauffe, sans transport ni collecteur concurrent. Chaque paire de temps donne médiane et P95 au rang supérieur en millisecondes. À trois échantillons le P95 est le maximum. Les tailles médianes portent sur 18 résultats par outil. Le direct et le transport sont chronométrés séparément et leur différence n’isole pas le coût du protocole.

| Outil         | Froid V2        | Froid 3.1         | Chaud V2      | Chaud 3.1     | Direct V2     | Direct 3.1    | Octets V2 / 3.1 |
| ------------- | --------------- | ----------------- | ------------- | ------------- | ------------- | ------------- | --------------- |
| `game_status` | 54,98 / 60,57   | 60,98 / 67,03     | 4,07 / 4,51   | 6,52 / 8,70   | 3,07 / 3,59   | 5,12 / 5,84   | 2626 / 3548     |
| `machines`    | 12,68 / 16,07   | 13,83 / 18,67     | 5,68 / 6,38   | 6,94 / 52,63  | 4,63 / 5,38   | 5,27 / 5,53   | 1365 / 1387     |
| `stock`       | 116,96 / 144,71 | 59,55 / 103,73    | 6,74 / 7,44   | 7,99 / 9,66   | 5,59 / 6,36   | 6,29 / 6,87   | 2653 / 2893     |
| `recipes`     | 897,58 / 908,00 | 1076,47 / 1103,25 | 6,95 / 7,25   | 8,25 / 9,28   | 5,57 / 6,42   | 6,25 / 6,90   | 4954 / 5692     |
| `power`       | 38,19 / 70,45   | 24,90 / 61,48     | 17,90 / 19,63 | 18,93 / 23,41 | 15,71 / 17,32 | 16,26 / 50,11 | 9593 / 9735     |
| `patterns`    | 902,92 / 911,26 | 958,22 / 1017,58  | 5,17 / 5,72   | 6,23 / 7,99   | 4,11 / 5,18   | 4,75 / 4,92   | 1780 / 1957     |
| `multiblocks` | 11,64 / 58,37   | 11,93 / 12,18     | 4,80 / 5,67   | 6,03 / 7,60   | 3,67 / 4,12   | 4,53 / 4,94   | 7725 / 7747     |
| `transport`   | 11,38 / 16,02   | 11,43 / 16,37     | 4,40 / 4,92   | 5,48 / 6,87   | 3,41 / 3,88   | 4,13 / 4,48   | 2355 / 2750     |
| `production`  | 945,78 / 981,59 | 1061,70 / 1117,91 | 13,21 / 13,73 | 17,59 / 20,89 | 11,21 / 13,13 | 14,66 / 16,25 | 6489 / 10825    |
| `mining`      | 142,07 / 162,83 | 145,06 / 173,85   | 26,05 / 29,99 | 27,17 / 31,43 | 23,82 / 63,73 | 24,23 / 27,35 | 2156 / 2199     |
| `audit`       | 134,16 / 139,39 | 125,47 / 131,24   | 21,24 / 22,45 | 23,30 / 25,92 | 19,11 / 20,95 | 19,96 / 58,44 | 7061 / 8859     |
| `history`     | 56,18 / 63,27   | 59,67 / 61,09     | 5,29 / 5,80   | 6,42 / 6,82   | 4,36 / 4,89   | 4,78 / 5,11   | 2134 / 2928     |

| Mesure                                              | V2                 | V3.1               | Effectif par version          |
| --------------------------------------------------- | ------------------ | ------------------ | ----------------------------- |
| Démarrage et initialisation                         | 402,95 / 431,78    | 328,84 / 365,38    | 39 lancements                 |
| Découverte stdio                                    | 1,35 / 1,65        | 1,42 / 1,89        | 39 appels                     |
| CPU en ms du processus froid                        | 557,16 / 1498,76   | 485,68 / 1575,34   | 36 processus, un appel        |
| Pic RSS en Mio à froid                              | 75,08 / 198,89     | 73,51 / 184,55     | 36 processus, un appel        |
| CPU en ms du processus chaud                        | 2219,46 / 2253,63  | 2463,78 / 2581,64  | 3 processus, 72 appels chacun |
| Pic RSS en Mio à chaud                              | 202,56 / 202,56    | 188,56 / 188,94    | 3 processus, 72 appels chacun |
| Indexation EMI seule                                | 789,30 / 796,52    | 924,11 / 970,26    | 3 index neufs                 |
| Aperçu de Discussion seul                           | 8,80 / 9,11        | 8,71 / 9,21        | 30 appels directs             |
| Descriptions et schéma en octets UTF-8              | 1 204 / 19 761     | 1 395 / 23 203     | Douze outils                  |
| Lectures logiques à chaud                           | 24 / 4 128 octets  | 24 / 4 128 octets  | Deuxième circuit              |
| Lecture du collecteur                               | 7 / 599 353 octets | 7 / 599 353 octets | Une capture                   |
| Charge utile des trames et octets du fichier SQLite | 102 010 / 118 784  | 68 289 / 86 016    | Deux trames initiales         |

Le premier parcours commun lit le détail EMI une seule fois. La validation des ambiguïtés et les vérifications supplémentaires restent coûteuses. L’indexation, le calcul de production et le poids des réponses augmentent. L’essai distinct sur 504 postes et 400 câbles synthétiques donne 18,45 / 21,65 ms pour 50 audits chauds. Avec 134 543 lignes du catalogue local, les recherches de recettes prennent 889,98 / 895,78 ms à froid sur dix appels puis 3,12 / 3,48 ms sur 50 appels chauds. Ces valeurs ne mesurent aucun effet sur le jeu.

### Transport de Discussion

Un processus par profil, un démarrage et un premier circuit puis vingt répétitions à chaud de l’aperçu avec ou sans appel `audit` par `PersistentCodex`. Même horloge de jeu. Valeurs en ms.

| Profil   | Démarrage | Premier circuit | Circuit chaud | Dont audit à chaud |
| -------- | --------- | --------------- | ------------- | ------------------ |
| Sans MCP | 73,03     | 10,81           | 8,92 / 10,43  | Sans appel         |
| V2       | 420,97    | 152,09          | 31,36 / 45,03 | 21,62 / 36,84      |
| V3.1     | 425,50    | 153,52          | 32,11 / 48,58 | 23,16 / 40,27      |

La comparaison ne comprend ni inférence, ni génération vocale, ni temps d’affichage. L’ordre fixe et la charge concurrente limitent l’interprétation. Les versions ont effectué les mêmes onze appels de diagnostic sur chacune des deux captures extrêmes, en plus du circuit normal des douze outils. Le détail par question figure dans l’archive. En complément, `audit(iv_target=…)` caractérise un projet en une requête suivie des pages nécessaires. `history(mode="yesterday")` peut maintenant comparer les activités si les deux fenêtres ont été collectées. Le [guide des mesures](mesures-v3.md) détaille les observations encore nécessaires.

## Archive de la qualification 3.0

**19 décembre 2026 · Mac Apple Silicon.** Les mesures portent sur les services locaux sans modèle. Elles ne quantifient ni les gains de production du joueur ni la qualité d’une conversation entière. La [qualification](qualification-v3.md) décrit les producteurs et les plateformes.

## Tableau de décision

| Critère                                                     | V2                           | V3                                                    | Écart             | Preuve                                      | Limites                                                                                                    |
| ----------------------------------------------------------- | ---------------------------- | ----------------------------------------------------- | ----------------- | ------------------------------------------- | ---------------------------------------------------------------------------------------------------------- |
| Justesse du contrôle historique                             | 18/18                        | 18/18                                                 | 0                 | `tests.benchmarks.mcp_oracle`               | 10 positifs et 8 négatifs sur stock, sens et électricité                                                   |
| Faux positifs et faux négatifs du même contrôle             | 0/8 et 0/10                  | 0/8 et 0/10                                           | 0                 | Même oracle                                 | Pas un taux en population                                                                                  |
| Réponses explicites correctes sur les 12 résultats attendus | 3/12                         | 12/12                                                 | +9 contrôles      | Matrice ci-dessous                          | Le contrat V2 ne propose pas toutes les opérations                                                         |
| Abstentions étayées lorsque la preuve manque                | 1/6                          | 6/6                                                   | +5                | Motif ou base de preuve vérifiés            | Deux absences de champ en V2 sans motif explicite, deux opérations absentes et une valeur indue            |
| Affirmation indue devant une inconnue                       | 1/6                          | 0/6                                                   | −1                | Autonomie derrière une Diode                | Une seule erreur chiffrée relevée dans ce groupe                                                           |
| Abstention excessive sur les 12 calculs                     | 1/12                         | 0/12                                                  | −1                | Amont commun de deux branches               | En V2, huit autres calculs hors contrat                                                                    |
| Contrôles hors contrat                                      | 10/18                        | 0/18                                                  | −10               | Contrats et accès directs                   | Hors contrat ne compte ni comme résultat faux ni comme abstention correcte                                 |
| Couverture historique des 12 outils                         | 10/12 hors UNKNOWN           | 10/12 hors UNKNOWN                                    | 0                 | Même capture, 12 appels par version         | Les droits ME et la recherche de filon restent insuffisants. État de transport distinct du résultat métier |
| Plans entiers réservés                                      | Hors contrat                 | 3/3 tailles, 2 ordres chacune et 72/72 autres graphes | Nouvelle capacité | Énumérations indépendantes                  | Objectif de nombre de postes, sans validation du placement                                                 |
| Prévision sur des soldes ultérieurs simulés                 | Hors contrat                 | Erreur absolue moyenne 0, sur 3 horizons              | Nouvelle capacité | `test_forecast_on_three_unseen_endpoints`   | Loi constante synthétique. Sur données de jeu admissibles, 0 fenêtre et validation PENDING                 |
| Travail de calcul restant                                   | 10/18 contrôles hors contrat | 0/18 absentes                                         | −10               | Matrice                                     | Aucune mesure de durée humaine. Les contrôles de terrain restent nécessaires                               |
| Lecture logique du premier circuit                          | 69 147 159 octets            | 35 457 199 octets                                     | −33 689 960       | 12 appels directs                           | Lectures Python des exports, caches système non vidés                                                      |
| Réponses des douze outils                                   | 50 891 octets                | 59 869 octets                                         | +8 978            | Somme des médianes de 18 réponses par outil | JSON compact du résultat, sans enveloppe JSON-RPC                                                          |
| Temps chaud de production                                   | 14,65 ms                     | 18,55 ms                                              | +3,90 ms          | 15 appels par version                       | Pas de cible chiffrée dans la comparaison de latence V2                                                    |
| Temps chaud de l’audit                                      | 25,48 ms                     | 23,94 ms                                              | −1,54 ms          | 15 appels par version                       | Bruit de charge important, aucune promesse de gain                                                         |

## Neuf questions et dix-huit contrôles ciblés

Les valeurs attendues sont indépendantes de la réponse V2. Les données, recettes, quantités et l’horloge sont synthétiques. Le protocole est testé à part. La commande `python -m tests.benchmarks.mcp_v3_oracle` exécute [les contrôles](../../tests/benchmarks/mcp_v3_oracle.py). Pour comparer un ancien moteur, extraire ses sources dans un répertoire temporaire, charger le paquet `tests` courant puis donner la priorité à ces sources pour l’import de `monifactory_assistant`. Le pilote ne demande pas les nouveaux paramètres à une V2 qui les refuse. Les simulations de bilan et de démarrage différé n’ont aucun équivalent direct en V2. Les champs absents ne sont jamais une preuve d’abstention motivée.

| Question et contrôle     | Entrée et calcul indépendant           | Attendu               | V2                    | V3                            |
| ------------------------ | -------------------------------------- | --------------------- | --------------------- | ----------------------------- |
| 1 · Amont partagé        | 12 fertilizer / 2                      | 6                     | abstention excessive  | 6 · juste                     |
| 1 · Cycle incomplet      | partial cycle, no EMI row              | inconnu               | sans preuve explicite | abstention justifiée          |
| 2 · Postes à ajouter     | ceilings 5+5+10+10 minus 24            | 6                     | hors contrat          | 6 · juste                     |
| 2 · Priorité d’eau       | (10000-2000)/100 mB                    | 80                    | hors contrat          | 80 · juste                    |
| 3 · Manque ME            | (2*2-1)*3-8 on grid 0, grid 1 excluded | 1                     | hors contrat          | 1 · juste                     |
| 3 · Clé non typée        | (2*2-1)*3-8 on grid 0, grid 1 excluded | inconnu               | hors contrat          | abstention justifiée          |
| 4 · Sorties possibles    | east and up on the same trunk          | 2                     | 2 · juste             | 2 · juste                     |
| 4 · Livraison par sortie | no transfer counters                   | inconnu               | sans preuve explicite | abstention justifiée          |
| 5 · Bilan avec apport    | max(0,12000+(in-300)\*t)               | 9000 · 6000 · 0       | hors contrat          | 9000 · 6000 · 0 · juste       |
| 5 · Apport interrompu    | max(0,12000+(in-300)\*t)               | 7500 · 3000 · 0       | hors contrat          | 7500 · 3000 · 0 · juste       |
| 6 · Démarrage décalé     | 80+floor((352000-40\*1360)/7760)       | 118                   | hors contrat          | 118 · juste                   |
| 6 · Diode limitante      | 2048 EU/t < 5760 EU/t                  | inconnu               | 100 · erreur          | abstention justifiée          |
| 7 · Accès IV observé     | one IV station                         | oui                   | oui · juste           | oui · juste                   |
| 7 · Fabrication assurée  | no common allocation                   | inconnu               | abstention justifiée  | abstention justifiée          |
| 8 · Variation d’activité | 2/2 active then 0/3, or gap of 12 s    | -100                  | hors contrat          | -100 · juste                  |
| 8 · Fenêtre lacunaire    | 2/2 active then 0/3, or gap of 12 s    | inconnu               | hors contrat          | abstention justifiée          |
| 9 · Première action      | 9\*4 > 32 A, before closing gap        | reconnection_overload | hors contrat          | reconnection_overload · juste |
| 9 · Danger confirmé      | no measured excess                     | non                   | non · juste           | non · juste                   |

Les deux premiers contrôles utilisent une bifurcation puis une réunion. La grille du troisième cas pratique a un stock isolé de l’autre grille. Les deux sorties de fluide partagent le même tronc et n’ont aucun compteur de réception. Pour la comparaison d’activité, deux relevés actifs précèdent trois relevés au repos. Deux seuls relevés à 12 s d’écart sont insuffisants. L’alarme électrique porte sur une reconnexion hypothétique. La V2 signalait déjà le risque de reconnexion et qualifiait les routes de possibles. La V3 classe explicitement le contrôle de cette reconnexion avant les autres actions et expose le débit livré comme inconnu. Dix contrôles hors contrat peuvent concerner plusieurs aspects d’une même fonctionnalité.

Les 19 situations [réservées](../../tests/test_mcp_v3_holdout.py) sont distinctes de cette matrice. Une première exécution a révélé une abstention excessive quand la première sortie était aléatoire et quatre faux positifs sur des contradictions entre EMI et le cycle partiel. Après correction et relecture, 14 réponses attendues et cinq abstentions justifiées. Les 3 515 combinaisons admissibles sont énumérées sous deux ordres d’observation. Les cibles 133,75/min avec budgets 12 puis 11 donnent 144 et 132/min, avec ajouts respectifs (2, 2, 4, 4) et (2, 2, 3, 3). Pour la ligne redimensionnée, 87,625/min avec sept ajouts donne 96/min (2, 1, 1, 3). La contre-revue indépendante a aussi exploré 72 graphes mine, coproduits A+B, conversion B→C et assemblage A+C, graine 98453, un à quatre postes par groupe et budget de zéro à sept. Aucun écart d’optimum sur ces graphes homogènes.

## Temps de réponse

Mesures en millisecondes, médiane / P95 au rang supérieur. Même capture locale anonymisée dans ce tableau, même catalogue, horloge du manifeste figée, même interpréteur et niveau normal pour les deux versions. Clients alternés. 36 processus pour le froid par version (3 par outil) puis 3 processus chauds par version. Chacun effectue un circuit de chauffe suivi de 5 circuits de 12 appels. Historique préalimenté par le même échantillon initial. Les statuts inconnus de `patterns` et `mining` mesurent cette voie courte. Les P95 à trois essais sont les maxima. Les autres tests locaux et les caches système peuvent influer sur les écarts.

| Outil         | Froid V2         | Froid V3          | Chaud V2       | Chaud V3      | Direct V2     | Direct V3     | Octets V2 / V3 |
| ------------- | ---------------- | ----------------- | -------------- | ------------- | ------------- | ------------- | -------------- |
| `game_status` | 61,91 / 70,59    | 29,27 / 63,39     | 5,45 / 20,18   | 7,32 / 13,97  | 3,89 / 4,12   | 6,22 / 10,63  | 2626 / 3257    |
| `machines`    | 13,02 / 14,65    | 15,27 / 20,97     | 7,54 / 38,12   | 8,41 / 70,77  | 5,91 / 6,37   | 6,45 / 12,24  | 1365 / 1387    |
| `stock`       | 176,98 / 210,98  | 73,56 / 79,53     | 8,57 / 27,22   | 8,40 / 15,85  | 6,91 / 7,99   | 7,76 / 8,79   | 2653 / 2850    |
| `recipes`     | 921,28 / 1088,87 | 1075,46 / 1200,02 | 9,02 / 32,93   | 10,04 / 12,77 | 6,98 / 7,75   | 7,74 / 10,24  | 4954 / 5667    |
| `power`       | 29,44 / 87,29    | 36,46 / 39,16     | 21,57 / 137,99 | 20,02 / 24,05 | 19,40 / 20,97 | 20,00 / 64,86 | 9593 / 9735    |
| `patterns`    | 872,18 / 970,36  | 1097,17 / 1218,95 | 6,98 / 23,24   | 8,33 / 13,06  | 5,18 / 6,33   | 5,85 / 7,60   | 1780 / 1957    |
| `multiblocks` | 15,92 / 20,09    | 15,91 / 21,11     | 6,57 / 27,07   | 6,62 / 19,68  | 4,63 / 4,86   | 5,52 / 11,50  | 7725 / 7747    |
| `transport`   | 13,05 / 16,16    | 16,64 / 24,01     | 6,15 / 14,74   | 6,89 / 10,51  | 4,27 / 4,76   | 5,00 / 6,31   | 2355 / 2750    |
| `production`  | 944,32 / 1145,72 | 1093,88 / 1199,82 | 14,65 / 42,55  | 18,55 / 30,55 | 14,34 / 58,72 | 17,89 / 29,56 | 6489 / 10825   |
| `mining`      | 140,88 / 144,31  | 144,47 / 301,55   | 29,52 / 148,56 | 29,30 / 33,14 | 29,01 / 33,91 | 29,32 / 43,93 | 2156 / 2199    |
| `audit`       | 133,91 / 232,19  | 138,43 / 242,88   | 25,48 / 152,86 | 23,94 / 37,30 | 23,32 / 25,10 | 25,15 / 35,29 | 7061 / 8721    |
| `history`     | 50,30 / 58,85    | 18,91 / 59,05     | 7,72 / 25,04   | 6,94 / 12,41  | 5,53 / 7,50   | 6,29 / 10,27  | 2134 / 2774    |

Le froid commence après initialisation et découverte. Les colonnes stdio incluent le transport, le calcul et le décodage client. Le direct inclut validation, service et construction de l’enveloppe sans stdio, sur 15 répétitions à chaud par version avec historique préparé et sans collecteur concurrent. Les deux chronomètres sont distincts. Leur différence ne mesure pas isolément le protocole. Les sondes directes ont aussi compté les lectures des fichiers. Les réponses incluent le contenu structuré et le résumé.

| Mesure                                  | V2                        | V3                        | Protocole                                                          |
| --------------------------------------- | ------------------------- | ------------------------- | ------------------------------------------------------------------ |
| Création et initialisation              | 345,93 / 485,78 ms        | 336,10 / 740,96 ms        | 39 processus par version                                           |
| `tools/list`                            | 1,49 / 6,62 ms            | 1,53 / 5,80 ms            | 39 allers-retours                                                  |
| Descriptions UTF-8 / tableau des outils | 1 204 / 19 761 octets     | 1 255 / 22 810 octets     | 12 outils, JSON compact                                            |
| Indexation EMI seule                    | 957,84 / 1 019,94 ms      | 1 219,00 / 1 261,89 ms    | 3 index neufs par version, en processus                            |
| CPU utilisateur + système               | 2 269,71 / 3 214,15 ms    | 2 555,09 / 2 924,00 ms    | 3 processus, 72 appels chacun, lancement et fermeture compris      |
| Pic RSS                                 | 199,27 / 200,33 Mio       | 189,81 / 190,16 Mio       | `wait4` par processus chaud, macOS                                 |
| E/S logiques à chaud                    | 4 128 octets, 24 lectures | 4 128 octets, 24 lectures | Deuxième circuit des 12 outils                                     |
| Capture initiale de l’historique        | 599 353 octets lus        | 599 353 octets lus        | 7 lectures, 2 trames, 102 010 octets utiles, SQLite 118 784 octets |
| Aperçu Discussion sans MCP              | 10,51 / 15,89 ms          | 9,44 / 14,05 ms           | 30 appels à `overview(BaseModel(...))` sur la même entrée          |

Le traitement du détail EMI pendant la lecture commune supprime neuf relectures de fragments. Le contrôle des doublons et des métadonnées, la revalidation et les nouveaux calculs ont un coût. Les mesures ne décomposent pas leur contribution causale. Les lectures qui n’ont pas besoin du catalogue ne paient pas son indexation. Le banc standard `python -m tests.benchmarks.mcp` teste aussi 504 postes et 400 câbles synthétiques et un catalogue local distinct. À chaud, 50 appels de `audit` y prennent 19,43 / 32,04 ms et 50 recherches de recettes 3,67 / 12,04 ms. Les résultats des deux bancs ne s’additionnent pas.

### Effort par question sur la relecture datée

Le protocole de référence comprend onze appels identiques par version et par capture, deux captures, en plus du circuit des douze outils. Chaque question ci-dessous compte une vérification manuelle distincte encore nécessaire sur les données antérieures. Le nombre décrit le protocole choisi, pas le minimum de manipulations de l’utilisateur. La rétention suffit à exclure une comparaison à hier sans appel supplémentaire. La V3 a en complément cinq simulations ciblées par capture, dont la cadence de Graphite Dust. Aucun appel n’a déplacé d’objet.

| Question               | Appels V2 / V3 du protocole commun | Travail restant sur les deux versions                                                   |
| ---------------------- | ---------------------------------- | --------------------------------------------------------------------------------------- |
| Rubber                 | 3 / 3                              | Comparer les stocks intermédiaires et la demande sous charge                            |
| Graphite               | 1 / 1                              | Vérifier les apports et le raccordement. Dimensionnement supplémentaire explicite en V3 |
| Autocraft              | 1 / 1                              | Obtenir une observation autorisée de la tâche                                           |
| Ethylene               | 1 / 1                              | Relever des compteurs synchronisés par destination                                      |
| Pénuries               | 1 / 1                              | Constituer une fenêtre continue pour chaque emplacement                                 |
| Deux EBF et un Freezer | 2 / 2                              | Identifier les recettes et la réserve réellement accessible                             |
| IV                     | 1 / 1                              | Contrôler les conditions du premier projet                                              |
| Hier                   | 0 / 0                              | Fournir deux fenêtres indépendantes datées, hors rétention automatique                  |
| Priorités              | 1 / 1                              | Vérifier la première cause proposée sous charge                                         |

Aucune inférence payante, aucune estimation de tokens sans compteur adapté. Le temps de bout en bout avec modèle et synthèse vocale reste non mesuré. Les résultats FPS et TPS de la [copie solo](collecte.md) ne permettent pas d’isoler l’effet du MCP. Les écarts de stocks entre les captures de jeu décrivent le monde et restent dans le rapport privé.

## Chemin de Discussion sans inférence

Un contrôle complémentaire charge trois profils Codex temporaires, sans MCP, avec les sources V2 puis avec la V3. Le même export figé alimente `overview(BaseModel(...))`. Pour les deux versions MCP, le banc enchaîne cet aperçu avec `audit` au niveau normal via le transport `PersistentCodex` de Discussion, dans un fil éphémère. Le contrôle vérifie les outils réellement découverts, le schéma chargé, la portée et le statut du résultat. Aucune question envoyée à un modèle.

| Profil   | Chargement du fil et découverte, 1 essai | Premier circuit, 1 essai | Circuit chaud, médiane / P95 | Dont appel audit, médiane / P95 |
| -------- | ---------------------------------------: | -----------------------: | ---------------------------: | ------------------------------: |
| Sans MCP |                                 72,23 ms |                 10,98 ms |              9,46 / 11,33 ms |                      Sans appel |
| V2       |                                431,77 ms |                147,90 ms |             31,24 / 47,41 ms |                22,18 / 39,26 ms |
| V3       |                                415,03 ms |                 76,50 ms |             30,76 / 55,60 ms |                22,34 / 46,74 ms |

Vingt circuits chauds par profil, un seul processus par profil. L’aperçu seul ne fournit pas le diagnostic de l’audit. Le P95 du circuit chaud est plus élevé en V3 que dans cette série V2. La médiane diffère de moins d’une milliseconde. L’ordre fixe, les caches et l’effectif ne permettent pas d’en déduire une accélération. Le banc ne mesure ni toute la construction du contexte, ni l’affichage, la voix ou le temps de raisonnement du modèle.
