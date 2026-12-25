# Pont Forge, KubeJS, Python et isolation des mondes

## Points d’entrée

- [Pont](../../mod/src/main/java/fr/assistantia/Pont.java), [Ecritures](../../mod/src/main/java/fr/assistantia/Ecritures.java) et [IdentiteMonde](../../mod/src/main/java/fr/assistantia/IdentiteMonde.java) portent les échanges Forge et leur contexte.
- [Script client](../../jeu/assistant_ia.js) et [EchangesKubeJS](../../mod/src/main/java/fr/assistantia/EchangesKubeJS.java) exportent les observations. Le [script serveur](../../serveur/assistant_ia_serveur.js) est une source facultative. Depuis sa version 11, il relève à la demande les patterns AE2 des réseaux ME proches (canal `assistant_ia_patterns`, protégé comme `assistant_ia_monde` par l’identité Forge). Depuis sa version 12, il relève à la demande la base complète du joueur (canal `assistant_ia_base`, protégé de la même façon), qui remplace le relevé du réseau du bloc visé (`assistant_ia_reseau`, versions 6 à 11). Le script client 23 relaie ces deux canaux vers le mod, qui écrit `base.json` et `patterns_me.json`. [Base complète](discussion-ia.md#base-complète) · [Vérification des patterns](discussion-ia.md#vérification-des-patterns-ae2)
- [Bridge](../../monifactory_assistant/game/bridge.py), [CommandQueue](../../monifactory_assistant/game/requests.py) et [WorldRouting](../../monifactory_assistant/game/world_scope.py) lisent, publient et valident les demandes.
- [Deconnexion](../../mod/src/main/java/fr/assistantia/Deconnexion.java) oublie à la déconnexion les références à la partie quittée que certains parcours ne remplaçaient qu’à leur prochain usage.

## Règles à préserver

- Vérifier la portée monde, session et dimension avant d’utiliser une demande ou un résultat. Après reconnexion, ignorer les accusés et exports de l’ancienne connexion.
- Réutiliser l’identité de la demande après un retard ou une nouvelle tentative. Un accusé durable empêche de rejouer l’action. Une erreur dans un parcours doit laisser les autres demandes traitables.
- Sur les deux canaux, si l’écriture de la réservation échoue, retenter la demande tant qu’elle reste valide. Si l’écriture de la confirmation échoue après l’appel au gestionnaire, conserver la réservation et signaler un résultat incertain à la reprise.
- Un verrou sur un fichier de demande laisse passer les autres fichiers lisibles. Un verrou sur l’historique commun suspend les deux canaux jusqu’à sa relecture. Le pont restaure alors le dernier accusé de question et traite les demandes encore valides. Une demande expirée ou interrompue reste dans la file jusqu’à l’enregistrement de son statut.
- Discussion joint la portée Forge au clic sur les deux canaux, y compris en mode historique. Le script client 18 joint la portée Forge à `etat.json` au moment du relevé des coordonnées, même si les autres échanges utilisent les fichiers historiques.
- Un lieu mémorisé conserve sa dimension durant le guidage. Dans une autre dimension, le HUD masque la direction et le faisceau. La destination reste active dans la même connexion et l’arrivée se vérifie dans la dimension du lieu. Le parcours complet est exercé dans `tests.test_mod_view`.
- Un relevé manquant ou illisible reste indisponible. Les observations historiques restent dans leur monde. Les migrations personnelles sont des commandes explicites.
- Une reprise d’écriture de `monde_memoire.json` conserve le chemin de la partition d’origine. Elle passe par la mémoire du monde et le contrôleur de jeu. La publication de `coffres_connus.json` utilise la portée active du pont. [Persistance de la mémoire du monde](base.md#règles-à-préserver)
- Si le script client change, vérifier le numéro de script et la compatibilité avec le JAR. Respecter les permissions de stockage du serveur et le fonctionnement client seul.

Le relevé Forge `inventaire_joueur.json` porte le monde, la session et la dimension
dans les deux modes du pont. Python remplace l’inventaire de la trame KubeJS seulement si les
identités correspondent. Une trame ancienne sans identité conserve l’inventaire KubeJS.
`test_world_routing` rejoue la reconnexion avec le même joueur et la même dimension.

## Relevés des indicateurs de blocs

Le client lit les Drawers synchronisés à proximité. Les autres indicateurs proviennent du serveur intégré ou, à distance, du script serveur avec le script client 20. Depuis la version 9 du script serveur, chaque face connectée des câbles AE2 peut porter un repère. La version 10 envoie un repère par bloc de câble GregTech, sur une ligne de huit champs dont le dernier code les faces occupées par les connexions. Le client ignore les repères de câbles GregTech d’un script serveur plus ancien. Depuis la version 13, le script serveur marque les [canaux AE2 libres](reseau-me.md#canaux-sur-les-câbles) avec un `+` ou indique `?` si le trajet est inconnu. Le client ignore les anciens compteurs de consommation AE2 sans signe. Le ticket de présence contient les options demandées. Le relevé distant réutilise le parcours des chunks chargés et ses contrôles d’accès. Le serveur privilégie les repères proches, à distance égale par coordonnées, option et face. Un paquet contient au plus 180 lignes et 20 000 caractères. Le client vérifie le ticket, la dimension, la distance et l’identité du bloc. Un changement de monde ou d’options invalide le relevé. À expiration, les anciens indicateurs disparaissent. Le rendu utilise le dernier relevé reçu.

## Compteurs des autocrafts

Le serveur dédié 19 ajoute `job.crafting_status` dans le canal existant `assistant_ia_patterns`. Le client 24 et `PatternsMe` conservent les lignes avec la portée de connexion. Au retour au menu ou au changement de monde, les anciennes mesures cessent d’être comparables. Vérifier `tests.test_server_patterns`, `tests.test_mcp_v33_history` et le [passage du serveur au lecteur](../mcp/collecte.md#crafting-status-des-serveurs-19-à-21).

## Lecture des pièces GregTech

Dans `EchangesKubeJS.ReleveMonde`, la peinture est un complément local à la
trame marquée du serveur 16 à 21 avec `shared.95`, 16 à 20 avec `shared.94`, ou 16 et 17 avec `shared.92` ou `shared.93`. [PeinturesGregTech](../../mod/src/main/java/fr/assistantia/PeinturesGregTech.java)
consulte uniquement les BlockEntities autorisées déjà chargées. Une nouvelle
trame ou une déconnexion annule le rappel précédent. Vérifier la révocation,
le changement de bloc et la reconnexion avec `tests.test_mcp_ports`, puis
[contrôler le trajet natif](../mcp/collecte.md#peinture-des-bus-et-hatches-gregtech)
en solo et sur une copie multijoueur.

## Relevés automatiques AE2

Avec `shared.95`, le service accepte 64 grilles sur le script 21 et 16 sur le script 20, avec un témoin de sélection validé selon la version. Le solo privilégie le script 20 ou 21 prouvé par un relevé de proximité récent de la même connexion. Les tests de reprise, d’expiration, de révocation et de repli natif figurent dans `tests.test_mcp_v32_solo` et `tests.test_kubejs_exports`. Voir le [contrat des faces](../mcp/autocrafts-v34.md).

[Touches.tick](../../mod/src/main/java/fr/assistantia/Touches.java) appelle [PatternsMe.tick](../../mod/src/main/java/fr/assistantia/PatternsMe.java) même si un menu est ouvert. Avec `shared.93`, une vraie pause du jeu suspend les demandes automatiques. Une réponse publiée dans le monde, la connexion et la dimension courants peut rapprocher le relevé suivant de 60 à 30 s si une grille autorisée signale un CPU occupé. La déconnexion vide la demande en attente et réinitialise la cadence. Le canal KubeJS, les droits et les dates de validité restent inchangés.

Rejouer `tests.test_logout_world_references`, `tests.test_mcp_v32_solo`, `tests.test_server_patterns`, `tests.test_mcp_ports` et `tests.test_mcp_v2`. Sur copie avec l’assistant actif, vérifier deux dates ME successives sans appuyer sur Y, notamment avec un écran hors pause ouvert. Distinguer une grille au repos d’un CPU déjà occupé.

## Tests à lancer

```sh
python -m unittest tests.test_bridge_resilience tests.test_world_routing tests.test_world_identity tests.test_kubejs_exports -v
```

Rejouer une déconnexion et une reconnexion dans une copie pour vérifier le rejet d’un résultat ancien. [Contrat d’isolation](../isolation-mondes.md#identité-et-contexte)

## Diagnostic MCP

La V3 vérifie la session en sortie et les trames de droits même lorsqu’elles manquaient au début. Le [script 16](../mcp/collecte.md) associe des identités locales aux postes et aux tâches accessibles. Après perte de droits, une nouvelle mesure est nécessaire pour rétablir la continuité.

Le client 24 conserve le marquage de connexion du client 23 avec le JAR `shared.90` et déclare les versions chargées. Le script serveur 15 isole les erreurs par joueur et canal. Le MCP distingue les sources périmées, masquées et contradictoires. Rejouer aussi `tests.test_mcp_v2.Telemetry`. [Collecte et tests](../mcp/collecte.md) et [lecture des preuves](../../monifactory_assistant/mcp_server/snapshots.py). Tester aussi `tests.test_mcp_server.ScopeTests`.
