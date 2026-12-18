# Monifactory dans Codex

Le serveur MCP local donne accès aux relevés de **ta propre instance** en lecture seule. Il fonctionne depuis Codex Desktop et depuis le moteur Codex de Discussion. Chaque client ouvre son propre processus stdio. Le serveur ne lance ni Minecraft ni l’interface de l’assistant.

## Premier essai

1. Installer l’assistant du dépôt et ouvrir **Installer MCP.command** sur Mac ou **Installer MCP.bat** sous Windows. [Guide détaillé](installation.md).
2. Ouvrir une nouvelle discussion Codex avec le serveur `monifactory` disponible. Dans le jeu, attendre le chargement du mod et des scripts. **Y** peut déclencher le prochain relevé étendu selon sa cadence habituelle.
3. Demander « Utilise Monifactory. Quel bloc est sous mon viseur et de quand date la mesure ? » Pour une machine en attente, enchaîner avec « Vérifie ses entrées et trace son alimentation jusqu’à la source. »
4. Lire l’état et les limites de la réponse. Si le jeu est fermé, la recherche de recettes reste possible avec le dernier catalogue EMI local. Sans preuve de connexion, les observations personnelles ne sont pas attribuées à une partie.

Pour une vue globale, demander `audit` en premier. Passer à `detail=detailed` pour comparer les chaînes en activité, les recettes installées et les premières étapes IV. Vérifier `coverage_scope`, les dates et les limitations avant de chiffrer un gain.

## Guides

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
