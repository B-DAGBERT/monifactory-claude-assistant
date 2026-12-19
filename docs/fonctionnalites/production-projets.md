# Production et anciens projets

## Points d’entrée

- **Y → Base → Production…** lit le plan ou le diagnostic de l’arbre EMI choisi. Pour inclure un coffre, ouvrir son menu natif avant de demander le calcul.
- [EcranProduction.java](../../mod/src/main/java/fr/assistantia/EcranProduction.java), [StockProduction.java](../../mod/src/main/java/fr/assistantia/StockProduction.java) et [CatalogueProduction.java](../../mod/src/main/java/fr/assistantia/CatalogueProduction.java) capturent et attestent les sources. [service.py](../../monifactory_assistant/production/service.py) vérifie la demande et orchestre le calcul local.
- [report_lines.py](../../monifactory_assistant/production/report_lines.py) met en forme les allocations physiques, les manques et les attentes du plan calculé. Le résumé de Discussion reprend les libellés d’allocation.
- Les anciens onglets **Objectif** et **Projet**, la touche F7 et les actions de pause ou reprise ont été retirés. [interface.py](../../monifactory_assistant/application/interface.py) refuse explicitement les demandes d’un ancien mod.

## Règles à préserver

- Production reste en lecture seule. Un clic explicite lance un calcul local déterministe dans le contexte courant, avec la preuve de capture et du catalogue EMI. Les transferts et fabrications relèvent des commandes de jeu dédiées.
- Une preuve doit appartenir au bon monde, à la bonne connexion, à la bonne dimension et à l’arbre EMI actif. Un changement invalide les résultats. Une ancienne réponse encore lisible sur disque ne suffit pas.
- Un coffre pris en compte dans un calcul doit être attesté au même instant que les poches. Un clic ou une modification des cases révoque la preuve. Un relevé historique ou une capture incomplète laisse la quantité inconnue.
- À chaque acquisition, `acquisition.py` lit les trames courantes `etat.json` et `monde.json` avec leur portée. Le direct de `monde.json` exige une réception locale datant de moins de 15 s. En mode isolé, Production relit aussi `stockage.json` et `monde_memoire.json` dans les dossiers du monde. Ces observations peuvent dater de la dernière sauvegarde réussie ou d’une ancienne visite. Leur provenance historique est conservée même si le fichier est récent. `coffres_connus.json` sert à l’onglet Recette. [Acquisition](../../monifactory_assistant/production/acquisition.py), [preuves et âge](../../monifactory_assistant/production/knowledge.py), [fraîcheur des observations](base.md#fraîcheur-des-observations)
- Discussion fait attester la preuve dans le worker de la question. Le client retire l’acquittement publié dès qu’un tick constate que la capture est périmée, même si le catalogue est toujours prêt. Tk vérifie la liaison du résultat et relit l’acquittement avant de livrer le texte. Un verdict absent, faute d’accès à la boîte d’attestation, ne révoque pas le calcul. [Discussion et moteurs IA](discussion-ia.md#lecture-du-contexte-dune-question)
- Les quantités observées, réservations, lots attendus et réceptions ont chacun leur provenance. Une réception manuelle ou non attribuée ne devient pas une preuve native de Production.
- Quand une recette consomme sa propre cible et en rend une quantité garantie supérieure, le plan réserve l’amorce du premier lot et réutilise les sorties des lots précédents. Pour dupliquer le modèle d’amélioration en Netherite, un modèle, sept diamants et un netherrack permettent d’obtenir deux modèles. Une amorce manquante ou un cycle sans gain laisse le plan partiel.
- Conserver les sauvegardes historiques des projets et objectifs. Les anciens champs de projet peuvent survivre dans le protocole de compatibilité, sans réactiver ces actions.

## Tests à lancer

Lancer ces tests depuis la racine du dépôt avec Python et le JDK 17.

```sh
python -m unittest tests.test_production_menu tests.test_production_service tests.test_production_conversation
python -m unittest tests.test_production_stock_matrix
python -m unittest tests.test_native_production_catalog
python -m unittest discover -s tests -p 'test_native_production_lots.py'
```

Dans une copie du pack, calculer depuis un coffre ouvert, déplacer un objet puis vérifier l’invalidation. Rejouer avec un changement de branche EMI et une reconnexion. [Preuves natives et cas à rejouer](../qualification-v2-native-stock-lots.md), [isolation par monde](../isolation-mondes.md).

## Diagnostic MCP

Le [dimensionnement V3](../mcp/outils.md) calcule des cycles entiers et un seul panier de postes via `production.planner.plan`. Les ressources affectées ne sont jamais réservées en jeu. Les calculs restent extérieurs aux projets en pause, sans reprise ni modification d’objectif.

En 3.1, comparer les achats limités, les amorces des boucles simples et les paniers IV indépendamment. Les [tests de recyclage](../../tests/test_mcp_v3_recycling.py) vérifient les limites du calcul.

L’outil `production` emploie le planificateur et CraftTree pour une simulation sans réservation. [Calcul et limites](../mcp/recettes.md) · [Chaînes](../../monifactory_assistant/mcp_server/chains.py) · `tests.test_mcp_recipes`.

La [comparaison des cadences](../../monifactory_assistant/mcp_server/throughput.py) regroupe les postes actifs et les intrants communs. La simulation de capacité ne crée aucune réservation. Rejouer `tests.test_mcp_v2.InstalledLines` et `tests.test_mcp_stock_v2`.
