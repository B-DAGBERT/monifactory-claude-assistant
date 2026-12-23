# Vérifier les prévisions de stock

Appeler [`history`](outils.md) avec un ID exact. Ajouter `position` pour isoler un stockage. Le paramètre `seconds` filtre les **dates des contrôles déjà effectués**, sur 60 secondes par défaut et 3 600 au maximum.

```json
{ "mode": "validation", "item": "gtceu:graphite_dust", "seconds": 3600 }
```

Le résumé annonce le délai avant le prochain contrôle si la série continue. Les échéances sont conditionnelles. Un contrôle en attente laisse `observations` vide et le statut général peut rester `UNKNOWN`.

## Quand les résultats seront-ils disponibles ?

Le collecteur du MCP étudie les baisses de stock environ une fois par minute. Si la baisse est régulière, il prépare des contrôles à 15, 30 et 60 minutes. Il retient jusqu’à 64 tendances par passage, sur des relevés limités à 64 stockages physiques de proximité et 32 ID par stockage. Une prévision faite à 14 h 01 devient vérifiable vers 14 h 16, 14 h 31 et 15 h 01.

| `tracking.state`    | Interprétation                                                                                                                                                                   |
| ------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `collecting`        | Le collecteur commence ou recommence une série pour le stock sélectionné.                                                                                                        |
| `pending`           | Au moins un contrôle attend son échéance. `next_due_ms` désigne la plus proche. Pour chaque horizon, `horizons` donne le nombre de contrôles en attente et la première échéance. |
| `interrupted`       | L’intervalle entre deux mesures a dépassé 7,5 s ou la chronologie a été interrompue. Attendre une nouvelle série.                                                                |
| `no_projection`     | La dernière analyse n’a programmé aucune projection sur cette sélection. Le stock peut être stable ou la tendance difficile à établir.                                           |
| `awaiting_capture`  | Le relevé courant et la mémoire du collecteur diffèrent. Attendre le prochain passage.                                                                                           |
| `no_visible_stock`  | Aucun couple stockage et ID admissible dans la vue actuelle.                                                                                                                     |
| `unknown_collector` | Ce processus ne connaît pas les échéances. Un autre client MCP peut détenir la collecte. Les contrôles terminés restent consultables sous les droits actuels.                    |
| `unavailable`       | La source de proximité, les droits ou l’historique nécessaires manquent.                                                                                                         |

`sample_ms` date la mesure du collecteur et `next_attempt_ms` indique la prochaine tentative de **calcul d’une nouvelle prévision**. Les dates absolues sont en millisecondes Unix. Les échéances résident en mémoire. Pour vérifier les trois horizons, garder le même collecteur actif et le stockage visible un peu plus de 61 minutes avec une tendance initiale admissible. La disparition du bloc ou de l’ID annule ses échéances. Une interruption de collecte ou un changement de session annule la série.

## Comment lire les erreurs ?

Chaque ligne compare la prévision à la première observation recevable dans les 7,5 secondes suivant l’échéance. L’erreur vaut le nombre d’objets observé moins le nombre prévu. Un écart positif peut provenir d’un réapprovisionnement ou d’une baisse de consommation.

Avec un ID, `score` détaille chaque horizon effectivement vérifié. `n` compte les comparaisons retenues parmi les 64 dernières trames de vérification de la fenêtre. `mean_error`, `mean_absolute_error` et `max_absolute_error` mesurent le biais moyen et les erreurs absolues moyenne et maximale. Des fenêtres peuvent se recouvrir. Ces comparaisons ne sont donc pas toutes indépendantes.

Un stock prévu à zéro puis mesuré à 500 donne une erreur de +500. Le contrôle entre dans `predicted_empty` et `positive_after_predicted_empty`. Un ID qui disparaît n’établit aucun stock nul et sort des comparaisons. Cette sélection empêche de calculer un taux fiable de pénuries confirmées. La quantité réellement mobilisable après réservations reste inconnue.

Voir [les contrôles simulés sur un tiroir fictif](../../tests/test_mcp_v32_forecast.py) et [les conditions de mesure en jeu](mesures-v3.md).
