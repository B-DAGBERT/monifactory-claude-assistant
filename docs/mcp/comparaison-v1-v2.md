# Comparaison MCP V1 et V2

**18 décembre 2026 · PARTIAL.** La V2 permet de répondre à davantage de questions en un appel. Le bilan de latence et de volume est mixte. Les chiffres ci-dessous sont agrégés et anonymisés. Les fichiers de la partie, positions, identifiants de connexion et réponses brutes restent hors du dépôt partagé.

## Référence et méthode

La référence est la copie du répertoire de travail avant intervention, incluant la V1 non suivie et les modifications locales. Des empreintes SHA-256 couvrent ses sources et ses entrées. Le rejeu utilise la même capture privée, la même heure de lecture, un processus stdio par client et les deux ensembles de sources. Les données figées contiennent les exports, sans les JAR du pack ni ses scripts de recettes complémentaires. Les deux versions voient les mêmes absences. Le lancement sur l’instance active vérifie séparément le catalogue installé.

La seconde comparaison porte sur deux instants de jeu. Le nombre de blocs industriels est resté stable. Le nombre de machines en activité a varié dans les deux sens et termine quatre unités sous la référence lors de la capture complète. La demande chiffrée du principal réseau a également changé. Aucun de ces écarts ne constitue un gain logiciel. Les premiers relevés ME ont dépassé leur limite d’âge. Une capture plus récente manque encore de preuve d’accès au nœud. Les résultats des grilles du monde de test restent séparés.

## Justesse et travail restant

[Les 18 questions binaires](../../tests/benchmarks/mcp_oracle.py) ont des réponses établies à partir du montage, des règles d’exclusion, de la direction d’attente et des calibres. Les étiquettes sont indépendantes de la sortie du MCP. Les deux versions reçoivent les mêmes objets de test. L’échantillon est ciblé et plusieurs contrôles partagent un montage. Il ne permet pas de déduire une précision générale ou celle d’AE2.

| Critère                                         | V1                                            | V2                                                          | Gain ou coût                                                 | Preuve                                                                                            |
| ----------------------------------------------- | --------------------------------------------- | ----------------------------------------------------------- | ------------------------------------------------------------ | ------------------------------------------------------------------------------------------------- |
| Diagnostics corrects                            | 8/18                                          | 18/18                                                       | +10                                                          | 5 cas de stock, 2 de direction, 11 d’électricité                                                  |
| Faux positifs                                   | 2/8 négatifs                                  | 0/8                                                         | −2                                                           | Stock exclu et sortie saturée                                                                     |
| Faux négatifs                                   | 8/10 positifs                                 | 0/10                                                        | −8                                                           | Deux tiroirs et six signaux électriques                                                           |
| Stocks reconnus                                 | 74 stockages physiques                        | 121                                                         | +47                                                          | Même capture, reclassement dans le moteur commun                                                  |
| Disponibilités correctes                        | 2/5                                           | 5/5                                                         | +3                                                           | Contrôleur, exclusion et trois variantes. Sur la recette de contrôle, le solde de 8 RAM passe à 0 |
| Signaux électriques, contrôles négatifs compris | 6/13                                          | 13/13                                                       | +7                                                           | Entrée, sortie, câble, station et Diode                                                           |
| Branche isolée, risque associé et Diode vide    | 0/3 identifiés automatiquement                | 3/3                                                         | +3                                                           | Cas J, K et L dans `audit`                                                                        |
| Diagnostics AE2                                 | Grilles sans données actuelles                | Même abstention, variantes et comparaison CPU en simulation | Gain réel non mesurable                                      | Grilles autorisées et refus, tâches synthétiques                                                  |
| Goulots de production                           | Pas de chaîne chiffrée pour la cible en stock | 4 étapes, 4 contraintes égales, gain isolé nul              | Une extension injustifiée évitée dans le diagnostic          | Cas M                                                                                             |
| Temps de réponse de l’audit chaud               | 14,49 ms                                      | 22,49 ms                                                    | +8,00 ms                                                     | Médianes du tableau                                                                               |
| Taille de l’audit                               | 9 375 o                                       | 7 095 o                                                     | −2 280 o                                                     | JSON compact                                                                                      |
| Contexte des douze résultats                    | 43 030 o                                      | 51 108 o                                                    | +8 078 o                                                     | Somme des médianes par outil                                                                      |
| Appels pour J/K/L                               | 3 sondes, conclusions manuelles restantes     | 1 audit                                                     | Deux sondes évitables sur ce parcours                        | Audit, liste des blocages et électricité                                                          |
| Interventions manuelles pour J/K/L              | 3 rapprochements                              | 0 pour repérer les trois cas                                | −3 rapprochements, vérification physique toujours nécessaire | Continuité, calibre et impact de l’extension                                                      |

Ces critères se recouvrent. L’écart d’appels se rapporte à un parcours défini, sans chronométrage d’un utilisateur ni estimation de la durée d’inférence. Le triplet V1 totalise 21 459 octets médians, l’audit V2 seul 7 095, soit 14 364 octets de moins sur ce parcours. L’audit normal signale une limitation de contenu. Pour détailler les solutions, compléter avec `power` ciblé. Le comptage d’octets ne mesure aucun token ni coût facturé.

## Latences des douze outils

Mac Apple Silicon, Python 3.12.16, SDK MCP 1.30.0. Aller-retour JSON-RPC hors démarrage, modèle, rendu et réseau externe. Froid individuel en alternant les versions, trois processus neufs **par outil et version**, sans purge du cache disque. Chaud en séquence fixe, cinq processus par version, cinq passages après le premier, donc 25 valeurs par outil. Le p95 utilise le rang supérieur et correspond au maximum sur trois valeurs. La charge du poste a varié. Les quelques centièmes d’écart ne sont pas significatifs.

| Outil         | Froid V1 p50 / p95 ms | Froid V2 p50 / p95 ms | Chaud V1 p50 / p95 ms | Chaud V2 p50 / p95 ms | Octets V1 | Octets V2 |
| ------------- | --------------------: | --------------------: | --------------------: | --------------------: | --------: | --------: |
| `game_status` |           2,91 / 3,08 |         19,37 / 63,45 |           1,12 / 1,47 |           4,22 / 4,96 |       916 |      2696 |
| `machines`    |         13,49 / 22,25 |         13,42 / 13,59 |           6,53 / 8,59 |           6,01 / 7,32 |      8003 |      1436 |
| `stock`       |         65,70 / 77,31 |       105,69 / 132,29 |           6,95 / 8,04 |           6,98 / 8,66 |      2420 |      2723 |
| `recipes`     |       951,79 / 953,98 |       937,07 / 968,22 |           6,45 / 8,00 |           7,29 / 8,61 |      4487 |      5024 |
| `power`       |         16,96 / 26,74 |         36,71 / 69,85 |         11,21 / 13,12 |         18,38 / 20,85 |      4081 |      9664 |
| `patterns`    |       866,85 / 978,11 |       881,34 / 943,02 |           5,06 / 6,73 |           5,32 / 6,57 |      1696 |      1851 |
| `multiblocks` |         12,00 / 12,42 |         12,20 / 31,79 |           4,83 / 6,10 |           5,01 / 5,69 |      5484 |      7796 |
| `transport`   |         11,19 / 18,23 |         10,99 / 11,84 |           5,07 / 6,87 |           4,66 / 5,33 |      1859 |      2426 |
| `production`  |      914,43 / 1106,69 |     1022,12 / 1161,66 |         12,43 / 16,02 |         13,34 / 14,32 |      2412 |      6559 |
| `mining`      |         38,94 / 40,90 |       146,46 / 149,20 |         25,16 / 67,31 |         26,78 / 30,77 |       890 |      2252 |
| `audit`       |         32,74 / 33,12 |       145,27 / 222,26 |         14,49 / 16,61 |         22,49 / 25,28 |      9375 |      7095 |
| `history`     |         18,68 / 21,87 |         58,48 / 63,14 |           3,76 / 5,34 |           4,92 / 6,07 |      1407 |      1586 |

Séquence de référence dans l’ordre du tableau. Recherche des blocages, de huit RAM, du 16k ME Storage Component, bilan électrique, grilles et multiblocs sans sélection, trajet objet à une position fixe, Graphite Dust, filons de graphite, audit normal et historique à une position fixe. Les réponses sans résultat de filon, de grille ou de mesure préalable sont incluses. Elles mesurent le refus ou l’absence de preuve. Le banc à froid peut observer un premier échantillon de l’historique à un autre moment.

| Mesure                                                               |                 V1 |                 V2 |
| -------------------------------------------------------------------- | -----------------: | -----------------: |
| Initialisation p50 / p95, 5 processus                                | 473,76 / 600,92 ms | 345,02 / 456,43 ms |
| Découverte p50 / p95, 5 processus                                    |     1,36 / 1,50 ms |     1,43 / 3,74 ms |
| Descriptions, caractères                                             |              1 250 |              1 169 |
| Découverte complète, octets                                          |             19 846 |             19 771 |
| Index seul p50 / p95, 5 constructions                                | 776,38 / 830,80 ms | 782,88 / 986,78 ms |
| CPU utilisateur et système, 5 processus, 360 appels                  |           10,442 s |           10,928 s |
| Pic RSS des enfants, octets                                          |        209 649 664 |        212 402 176 |
| Octets lus via `Path.open().read()` sur les exports, premier circuit |         69 147 063 |         69 147 223 |
| Même mesure au deuxième circuit                                      |              4 128 |              4 128 |
| Première collecte historique indépendante, octets lus                |            356 932 |            599 417 |
| Deux lignes d’historique, octets de contenu écrits                   |             55 170 |            102 685 |
| Taille du fichier SQLite neuf après fermeture, octets                |             69 632 |            118 784 |

La mesure instrumentée des lectures est séparée des chronométrages. Elle porte sur les lectures Python des exports lors de deux circuits de douze requêtes en service direct, historique désactivé puis mesuré à part. Les écritures sont les données effectivement insérées et la taille finale du fichier. Les compteurs de blocs macOS n’ont pas fourni de volume physique exploitable. Les journaux SQLite transitoires, l’amplification des écritures, le cache système et les entrées/sorties du protocole ne sont pas inclus.

## Trois parcours pour un bilan

Sur les mêmes données industrielles, `overview(BaseModel(base))` de Discussion, en mémoire, prend 13,34 / 24,47 ms et renvoie 9 632 octets sur 25 essais. L’audit V1 prend 14,49 / 16,61 ms et l’audit V2 22,49 / 25,28 ms à chaud. Le premier calcul exclut chargement et protocole. Les mesures sur entrées figées précèdent les derniers ajustements du classement des recettes. Les douze sorties structurées ont été comparées à nouveau sur le code final, sans différence sur ces questions. Les trois parcours fournissent un aperçu, seule la V2 rapproche directement les trois diagnostics J/K/L dans cette comparaison. Aucune durée du travail manuel n’a été extrapolée.

Le [banc standard](../../tests/benchmarks/mcp.py) sur 504 machines synthétiques et 400 câbles donne un audit chaud à 20,18 / 26,90 ms sur 50 appels. Le premier appel de recette sur l’instance réelle atteint 974,37 / 1 040,56 ms sur 10 processus, puis 7,98 / 15,85 ms sur 50 appels. Il inclut l’indexation et les vérifications du pack. Les valeurs historiques d’une autre séance ne servent pas de témoin.

**Conclusion.** Privilégier un audit ou une question ciblée. Le lancement automatique des douze lectures coûte plus de contexte et les contrôles supplémentaires ralentissent surtout `power`, `audit` et la première vue de santé. Aucun bénéfice global de vitesse, de FPS ou de consommation de tokens n’est établi. [Qualification](qualification-v2.md) et [limites](limites-connues.md).
