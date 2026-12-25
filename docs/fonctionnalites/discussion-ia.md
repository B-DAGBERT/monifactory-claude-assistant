# Discussion, voix et moteurs IA

## Points d’entrée

- [OngletDiscussion](../../mod/src/main/java/fr/assistantia/OngletDiscussion.java) et [EtatDiscussion](../../mod/src/main/java/fr/assistantia/EtatDiscussion.java) gèrent les messages, le brouillon et le défilement en jeu.
- [Contrôleur de conversation](../../monifactory_assistant/application/conversation.py) reçoit les questions, les fiches d’objets et les événements vocaux. [Audio](../../monifactory_assistant/audio.py) gère la capture, la transcription et la lecture.
- [Construction du contexte](../../monifactory_assistant/application/question_context.py) assemble le texte des observations à partir de lecteurs explicites fournis par le contrôleur.
- [Index des recettes](../../monifactory_assistant/game/recipes.py) relie les noms cités aux objets du pack et joint leurs recettes à la question. Le [contrôleur de jeu](../../monifactory_assistant/application/game.py) le recharge après chaque export.
- [Arbre de fabrication](../../monifactory_assistant/game/craft_tree.py) descend l’arbre complet d’un objet cité dans une question de fabrication ou de faisabilité. [Base complète](../../monifactory_assistant/game/base.py) modélise la base relevée par le script serveur : machines, recettes à plein régime, lignes, bilan matière et chaînes de production. Le [préprompt](../../monifactory_assistant/prompts.py) en fait des sources prioritaires.
- [Mémoire de l’IA](../../monifactory_assistant/application/ai_memory.py) garde les notes de l’IA et les derniers échanges de chaque monde.
- [Vérification des patterns](../../monifactory_assistant/game/patterns.py) compare les patterns AE2 relevés par [PatternsMe](../../mod/src/main/java/fr/assistantia/PatternsMe.java) aux recettes faisables à la progression du joueur. [Relevé des patterns](../../monifactory_assistant/game/pattern_survey.py) garde le dernier relevé de chaque monde.
- [Session](../../monifactory_assistant/providers/session.py) délègue à [Codex](../../monifactory_assistant/providers/codex.py) ou [Claude](../../monifactory_assistant/providers/claude.py) et décide du renouvellement de leur session. [Session enregistrée](../../monifactory_assistant/providers/saved_session.py) tient l’identifiant, sa portée, la génération manuelle, le nombre de questions et l’heure de la dernière question dans `session.json` ou `session_claude.json`. [Discussion en lecture seule](../../monifactory_assistant/ui/discussion.py) sert le suivi local.

## Règles à préserver

- Texte et voix partagent l’état d’admission de Discussion. Un double clic ou un événement répété ne lance pas deux tours.
- Le clic **Parler** ouvre Discussion. La transcription et la réponse appartiennent à la bonne demande. Une réponse tardive reste attachée à son contexte d’origine.
- Le menu vide le champ quand `question_recue` accepte son numéro et garde le brouillon sur un refus. L’accusé d’une question n’est publié qu’une fois son admission décidée, dans un nouvel objet. La vue écrite pendant le démarrage du tour garde l’accusé précédent. `test_admission_never_publishes_a_provisional_refusal_of_the_question` le vérifie.
- Dans le champ de Discussion, ↑ et ↓ parcourent les 50 dernières questions saisies ou transcrites. Après la plus récente, ↓ remet le brouillon initial. `questions_recentes` est conservé dans la vue locale et restauré au redémarrage pour le même moteur. Rappeler une question n’envoie aucune demande.
- Le mod pilote la conversation. Le panneau local la suit en lecture seule. Le choix de fournisseur, les préférences et les sessions restent propres à l’installation.
- Pour un chargement bloqué, vérifier l’accusé de la demande, l’état affiché et le journal du fournisseur. Garder distincts un envoi accepté et une réponse reçue.
- Le journal note `Temps : premier mot X s, fin Y s`. Le premier mot correspond au premier aperçu non vide affiché, la fin à la remise de la réponse.

## Session du fournisseur

À la création et à la reprise d’une discussion, comme pour les fiches éphémères, le [transport Codex](../../monifactory_assistant/providers/codex_transport.py) conserve les serveurs MCP, applications et plugins autorisés par la configuration Codex du joueur. Il respecte les exclusions et les restrictions propres à chaque outil. Si le serveur `global-memory` est configuré, la lecture et les écritures autorisées dans GAM passent par ce serveur. La mémoire du monde reste distincte.

Les commandes locales restent en lecture seule. Les outils MCP peuvent agir sur leurs services en dehors de ce bac à sable. Le jeu refuse les demandes de confirmation interactive et ne valide rien à la place du joueur. Les actions en jeu passent toujours par le contrôle des actions JSON. Les tests de `tests.test_transport` vérifient ces réglages au démarrage et à la reprise.

Chaque question joint environ 40 Ko de contexte du monde, dont la liste complète de la base. Comme l’assistant d’origine, une session garde au plus 10 questions. Avant une question, la façade [Session](../../monifactory_assistant/providers/session.py) ouvre une session neuve quand la session enregistrée :

- compte déjà 10 questions ;
- a reçu sa dernière question il y a plus de 4 h ;
- vient d’un ancien fichier sans compteur.

Le compteur et l’heure de la dernière question survivent au redémarrage de l’assistant. La règle est commune à Claude et Codex.

La reprise d’un fil exige aussi la même portée vérifiée (monde, connexion et dimension) et la même génération manuelle. La portée est fixée avant l’envoi et enregistrée avec l’identifiant dès son adoption, y compris si le tour échoue ensuite. Au redémarrage de l’assistant, seul le fichier principal peut autoriser une reprise. Une copie `.bak` peut contenir un fil déjà abandonné. Chaque question sans portée vérifiable démarre un fil neuf.

Sans isolation des mondes (mode historique, sans `isolation_mondes.json`), le pont n’a pas de portée. Le fil et le rappel suivent alors l’identité Forge qui autorise les actions : celle jointe au clic, ou celle lue à l’admission pour une question locale. Une réponse livrée après un changement de cette identité reste visible, mais n’entre pas dans le rappel. `test_legacy_mode_keeps_the_thread_and_recall_of_the_forge_identity` et `test_legacy_mode_keeps_the_claude_session_between_questions` couvrent ce mode.

Le renouvellement n’envoie rien. La question en cours part une seule fois, précédée d’au plus six échanges livrés dans la même portée vérifiée (monde, connexion et dimension) et la même génération de conversation. Ce rappel est étiqueté « Échanges précédents ». Il conserve le texte des réponses sans leurs actions et borne chaque texte à environ 1 500 caractères. Une question restée sans réponse n’y figure pas et n’est jamais renvoyée. Si la première question de la session neuve échoue, la suivante porte encore le rappel admissible.

La provenance du rappel reste en mémoire. Les messages restaurés depuis la vue, les échanges sans portée vérifiée et les réponses livrées après un changement de contexte peuvent rester visibles dans Discussion. Le rappel exclut ces messages.

Chaque échange admis au rappel est aussi écrit dans `discussion_memoire.json` (12 derniers, avec l’identifiant du monde). Quand le rappel en mémoire est vide (redémarrage de l’assistant, reconnexion, changement de dimension), les six derniers échanges du même monde viennent de ce fichier, avec la même étiquette. Une question sans monde vérifié n’en reçoit aucun. **Nouvelle conversation** vide ce fichier.

**Nouvelle conversation** change immédiatement la génération et tente d’effacer l’identifiant du fichier principal. Une adoption tardive dans l’ancienne génération ne peut plus le réinscrire. Une réponse déjà en cours peut arriver et rester visible avec la mention « Réponse de la conversation précédente ». Ses actions sont écartées. Le fournisseur termine la remise à zéro avant d’accepter le premier tour de la nouvelle génération. Au démarrage, Codex réclame le fil enregistré seulement si la portée courante est vérifiée et si le fil reste réutilisable.

Si l’écriture d’invalidation échoue, le worker réessaie. Si l’assistant s’arrête avant qu’une écriture réussisse, l’ancien identifiant peut rester dans le fichier principal et être repris au redémarrage dans la même portée vérifiée.

Une fiche Codex utilise un fil éphémère. Si elle expire après son envoi, le transport interrompt son tour et désabonne ce fil. Une Discussion en cours sur le même processus peut terminer sa réponse. Si le processus lui-même s’arrête, les deux appels signalent l’interruption. Le test `tests.test_transport` exerce ces deux cas sur un processus local simulé.

## Lecture du contexte d’une question

Le contrôleur enregistre la portée à l’admission. Le worker attend la transcription éventuelle, valide cette portée et lit les observations à mesure qu’il compose les sections. La sélection locale par nom ou identifiant d’objet s’appuie sur l’index des recettes. La branche EMI sélectionnée intervient dans la discussion via le résultat courant de Production, lorsqu’il est demandé.

Les lectures successives peuvent provenir de relevés distincts. Le pont et le service Production gardent leurs validations de portée et de preuve avant l’envoi et à la livraison. Pour une question envoyée depuis Minecraft, le clic porte le monde, la connexion et la dimension Forge, y compris en mode historique. L’assistant refuse une demande dont la portée ne correspond plus à l’identité courante lorsqu’il la dépile. Une ancienne demande historique sans portée conserve la Discussion texte et ne peut déclencher d’action en jeu. Les questions posées dans la fenêtre locale prennent leur portée à l’admission.

Un changement ou une perte d’identité pendant l’attente écarte les actions de la réponse. Si elle est déjà en file, son texte reste visible dans l’historique. Pour mémoriser un lieu, le contrôleur relit `etat.json` au moment de l’action, vérifie que ses coordonnées appartiennent à la même portée Forge et confirme que cette portée est toujours active avant d’écrire.

Pour une explication Production, le worker atteste la preuve avant l’envoi, puis à la fin de la réponse avec `delivery_verdict`. L’attente de la boîte et celle de la réponse du mod sont chacune bornées à 2 s pour cette dernière attestation. Un refus natif révoque le résultat encore lié. Si un autre consommateur tient la boîte et empêche l’attestation, le calcul reste disponible et Tk refuse la réponse.

Une fois l’événement sorti de la file, Tk vérifie la liaison et lit une seule fois l’acquittement natif (4 Kio au plus). Cette lecture s’applique aussi aux aperçus, après l’attestation qui précède l’envoi. Elle exige le catalogue, la portée, l’identifiant et l’empreinte de la capture. Un client Forge qui annonce `preuve_revocable` retire son acquittement dès que le tick constate que le validateur natif refuse la capture. Une réponse dont le reçu a disparu, a été remplacé par celui d’une autre capture ou est illisible est écartée avant l’historique et la voix. Un ancien JAR sans cette garantie entraîne le même refus. Tk n’écrit aucune demande et n’attend aucun acquittement. Le contrôle porte sur le dernier état publié par le client.

Les files de synthèse et de lecture conservent la preuve des réponses vocales Production. Le lecteur revérifie le résultat et l’acquittement local juste avant `sounddevice.play` ou le lancement de la voix de secours macOS ou Windows. Une nouvelle conversation manuelle rend ses anciennes réponses Production inadmissibles à la lecture. Si la preuve n’est plus courante, la réponse déjà livrée reste dans l’historique et le lecteur passe au message suivant. Une révocation après cette dernière lecture locale peut laisser démarrer ou continuer le son. Les réponses ordinaires gardent leur lecture progressive et ne consultent aucun acquittement Production.

`inventaire_details.txt`, lu seulement par l’IA, n’est relevé que pendant que l’assistant tourne (`Pont.assistantActif()`). Sans lui, rien n’est calculé. À son retour, le fichier est réécrit même inchangé. Seules les piles nouvelles ou modifiées (objet, quantité, usure, NBT) recalculent leur ligne, et le texte reste identique octet pour octet. Le fil d’écriture le remplace, puis écrit en mode isolé son marqueur `inventaire_details_contexte.json` une fois le texte écrit. [Stats](../../mod/src/main/java/fr/assistantia/Stats.java) · [Pont](../../mod/src/main/java/fr/assistantia/Pont.java)

## Arbre complet

Une question de fabrication ou de faisabilité (faire, fabriquer, crafter, possible, bloque, manque…) qui cite un objet reçoit son arbre complet, deux objets au plus.

- Le coût de chaque objet atteignable est calculé sur le catalogue du tour, comme un plus court chemin dans un graphe ET/OU. Une recette compte une étape, plus 8 pour une machine jamais vue et 1 000 pour une tension pas encore atteinte. S’y ajoute le coût de ses ingrédients.
- Un stock observé d’au moins 64 coûte zéro. Une matière sans recette coûte 3. Un objet produit seulement par recyclage est traité comme introuvable.
- Les boucles (poudre ↔ petite poudre, lingot ↔ fluide) coûtent toujours plus que le chemin direct.
- La tension atteinte est celle des machines électriques observées. Un multibloc sans tier dans son id suit cette tension.
- Le texte liste chaque étage avec la machine présente ou à obtenir, les matières à réunir et les blocages : tension, machine, source introuvable, boucle.

`test_craft_tree` couvre le blocage lointain, les boucles, le recyclage, les tags et les outils. Sur le catalogue réel du pack, un arbre se calcule en 1 à 2 s.

## Base complète

L’IA connaît toute la base du joueur, pas seulement les machines autour de lui.

- **Relevé :** [ReleveBase](../../mod/src/main/java/fr/assistantia/ReleveBase.java) prépare une demande à l’ouverture du menu (au plus toutes les 20 s) et toutes les 3 min pendant que l’assistant tourne. Le script client l’envoie sur le canal `assistant_ia_base`. Le [script serveur](../../serveur/assistant_ia_serveur.js) version 12 relève les chunks revendiqués par l’équipe FTB du joueur dans sa dimension, plus 5 × 5 chunks autour de lui (13 × 13 sans FTB Chunks), avec les droits du relevé ordinaire et 4 ms de serveur par tick au plus. Un relevé dure 60 s au plus : les chunks qu’il n’a pas eu le temps de lire passent en premier au relevé suivant du joueur.
- **Contenu :** chaque machine GregTech avec son tier, ses pièces de multibloc, ses hatchs d’énergie, ses bobines, sa sortie automatique, ses covers, son circuit et sa dernière recette exécutée (après overclock et parallèles), les pipes et leurs connexions, les blocs AE2 et les autres blocs à inventaire. L’état du moment (statut, tampons, énergie) est joint à part.
- **Écriture :** le mod assemble les pages, ajoute les noms affichés et les infobulles, puis écrit `base.json`, vérifié par portée comme les autres relevés. L’assistant garde le dernier relevé de chaque dimension dans `base_memoire.json`. Un chunk non chargé ou pas encore relu garde ses machines du relevé précédent, avec leur date.
- **Calcul :** le débit à plein régime d’une machine vaut quantité par cycle × 20 / durée. Les lignes regroupent les machines reliées par pipes, sorties automatiques et covers ; un stockage relie, le réseau ME ne relie pas. Une chaîne remonte les producteurs d’un produit et de ses entrées. Chaque produit est partagé entre toutes ses machines qui le fabriquent et l’utilisent ; un point fixe donne le taux de chaque machine et le facteur limitant, cause première en dernier.
- **Dans la question :**
  - « Ta base » : la liste complète par type de machine, chaque multibloc avec son installation, les lignes et les manques de la base à plein régime (18 000 caractères au plus ; les multiblocs identiques sont regroupés).
  - « Chaîne de X à plein régime » pour chaque produit de la base cité par son nom du jeu, trois au plus.
  - Le bloc regardé à l’ouverture du menu, et sa ligne en détail si la question le désigne (« ça », « cette ligne »…).
  - L’état des machines seulement pour une question de diagnostic (arrêté, bloqué, marche, état, vide, plein, maintenant…) ou « contexte complet ».
  - `base.txt`, réécrit à chaque nouveau relevé dans le dossier du monde : une ligne par machine, le bilan matière, les lignes, les chaînes des produits finis et les infobulles. L’IA y cherche avec Grep avant d’affirmer qu’une machine manque.
- **Sans relevé :** la mémoire du monde et les machines ouvertes sont listées en entier par type, sans recettes.

Les filons ne sont joints qu’aux questions de minerai, de fabrication ou au contexte complet. Le journal des événements ne l’est qu’aux diagnostics et au contexte complet.

`test_base` couvre les débits, les chaînes, les lignes, la mémoire du monde et la liste de secours. `test_server_base` exécute le relevé serveur sous Node. Le script serveur version 12 doit être déployé sur le serveur, avec l’accord du joueur, pour activer le relevé.

## Mémoire de l’IA

L’IA garde des notes durables dans `memoire_ia.json`, par monde en mode isolé : 60 notes de 300 caractères au plus. Elles sont jointes à chaque question sous « Ta mémoire », numérotées.

- `{"type": "retenir", "texte": …}` ajoute une note. Une note déjà connue (même texte normalisé) n’est pas doublée ; une note trop longue est raccourcie. Discussion affiche « Retenu : … ».
- `{"type": "oublier", "numero": n}` retire la note n de la liste montrée avec la question. Le numéro est résolu en texte avant l’exécution du lot. Discussion affiche « Oublié : … ».
- Un numéro inconnu ou une note vide refusent tout le lot, comme toute action invalide. Les autres mémoires (lieux, coffres, filons, réglages) restent hors de portée de la discussion.

`test_model_keeps_and_drops_only_its_own_notes` couvre ces actions.

## Vérification des patterns AE2

Une question qui parle de patterns (« vérifie mes patterns », « mon pattern de steel plate est-il bon ? ») reçoit la vérification calculée par l’assistant.

- **Relevé :** [PatternsMe](../../mod/src/main/java/fr/assistantia/PatternsMe.java) lit les Pattern Providers (AE2 et ExtendedAE, blocs et parts) et les ME Pattern Buffers des réseaux ME dont un bloc est à moins de 4 chunks du joueur. Il garde les 4 plus grands réseaux, 400 providers et 2 000 patterns au plus.
  - En solo, le mod lit sur le serveur intégré.
  - Sur un serveur dédié, le script client envoie la demande sur le canal `assistant_ia_patterns`. Le [script serveur](../../serveur/assistant_ia_serveur.js) version 11 répond, avec 4 ms de serveur par tick au plus.
  - Avec `shared.93`, `shared.94` ou `shared.95`, le mod demande automatiquement un relevé chaque minute, même dans un menu, tant que le jeu tourne et que l’assistant est actif. Un Crafting CPU occupé sur une grille autorisée avance la prochaine demande à 30 s. Ouvrir le menu de l’assistant reste facultatif et respecte un intervalle minimal de 20 s.
  - Droits : protection du monde, claims FTB Chunks et propriétaire GregTech. Un provider refusé ou situé dans une autre dimension est seulement compté.
- **Contenu :** le type de chaque pattern, la recette encodée d’un pattern de craft, ses entrées et ses sorties. Chaque entrée garde 6 objets acceptés au plus, sa quantité par craft et le stock ME de tous les objets acceptés. Un pattern encodé dans plusieurs providers est gardé une fois, avec ses providers. Le stock ME garde les objets des patterns et les stocks d’au moins 64.
- **Écriture :** le mod ajoute les noms affichés, puis écrit `patterns_me.json`, vérifié par portée comme les autres relevés. Sans réseau ME autour du joueur, rien n’est écrit. L’assistant garde le dernier relevé de chaque monde dans `patterns_me_memoire.json`. Ce relevé sert encore loin de la base, dans une autre dimension ou dans une nouvelle session.
- **Analyse :** chaque pattern est rattaché à sa recette du catalogue : identifiant de recette d’abord, puis entrées, sorties et machine du provider. Les autres recettes du même objet sont comparées, chacune avec sa chaîne suivie jusqu’aux stocks du joueur (64 et plus en ME ou sur lui), par ses patterns d’abord.
  - Seules les recettes faisables à la progression sont proposées : tension atteinte, machine présente ou fabricable, chaîne sans blocage.
  - Raisons chiffrées : entrées moins chères (matériaux GregTech comptés en lingots), maillons sans pattern ni stock évités, chaîne plus courte, machine plus rapide (overclock), voie actuelle bloquée.
  - Les contreparties sont listées : autre consommation, lenteur, maillons à automatiser, machines à obtenir.
  - S’y ajoutent les doublons, les outils et moules à garder dans le réseau, et les moules ou circuits qu’un pattern processing pousse à chaque craft.
- **Dans la question :** 400 patterns comparés au plus, 40 lignes par rubrique et 10 000 caractères en tout. Un objet cité est vérifié avec sa chaîne de patterns, 80 au plus sur 8 niveaux. Son arbre complet n’est alors pas joint en plus.

`test_patterns` couvre la comparaison, la progression, la chaîne et les entrées illisibles. `test_server_patterns` exécute le relevé serveur sous Node. Sur le catalogue réel du pack, la vérification de 200 patterns prend 1 à 1,5 s. Le script serveur version 11 doit être déployé sur le serveur, avec l’accord du joueur, pour le relevé distant.

## Recettes jointes à une question

L’index joint les recettes de trois objets cités au plus. Il traite d’abord les identifiants explicites dans leur ordre d’apparition, puis les noms longs. Il essaie l’identifiant entier avant de retirer les points finaux un par un, jusqu’au premier identifiant connu. Cette règle s’applique aussi à la sélection du contexte. Un nom d’objet exact garde la priorité sur le matériau. Par exemple, « glass » désigne `minecraft:glass` et « chromium » désigne le lingot, puis la poudre s’il reste une place. Quand le lingot manque, l’index choisit la poudre ou, à défaut, la gemme. Le fluide homonyme `gtceu:chromium` est choisi sur citation explicite. Les recettes de recyclage passent après les autres.

Python valide le manifeste `recettes_info.json`, le nombre de recettes et la génération des parties annoncées. L’index garde la liste exacte des parties validées. Il produit un fichier temporaire de recherche avec leurs lignes et le relevé des catégories de machines utilisé lors du même chargement. Si un nouveau manifeste est en cours de validation ou incomplet, le dernier index publié reste utilisable. Le nettoyage historique de l’ancien catalogue sans groupe intervient après publication d’un groupe a ou b. Avec un manifeste version 1 ou 2, les parties sans groupe restent utilisées.

Une question ou une fiche garde le même index jusqu’au retour du moteur. Les extraits, la sélection locale du contexte et le chemin temporaire correspondent à cet index, même si KubeJS republie le groupe initial. Le contexte indique le groupe et la génération retenus pour le tour. Les instructions de Claude et de Codex désignent ce fichier comme seule source locale de recettes pour le tour et traitent l’absence de référence comme une indisponibilité du catalogue. Leurs outils conservent leurs droits de lecture généraux sur le dossier du jeu.

Une capture vocale au clavier prend l’identité Forge à l’appui. Elle la vérifie au relâchement
et avant l’envoi après transcription. Une capture commencée hors monde peut être envoyée hors
monde. `test_question_lifecycle` rejoue ces transitions dans les deux modes du pont.
Le contrôle de parité de `App.add_history` compare le code historique après retrait du seul bloc
de rappel des 50 questions, couvert par `test_discussion_menu`.

La durée de la réponse sous la minimap se règle dans **Réglages → Bulle**. **Ne pas afficher** masque aussi le texte en cours de génération dans le jeu. La réponse reste consultable dans Discussion. [Choix de durée](interface-reglages.md).

## Tests à lancer

```sh
python -m unittest tests.test_discussion_menu tests.test_discussion_viewer tests.test_discussion_session tests.test_transport -v
python -m unittest tests.test_question_context tests.test_question_lifecycle tests.test_production_conversation tests.test_production_service -v
python -m unittest tests.test_recipe_loading tests.test_upstream_parity tests.test_craft_tree tests.test_base tests.test_server_base -v
python -m unittest tests.test_patterns tests.test_server_patterns -v
python -m unittest tests.test_providers tests.test_integration tests.test_ai_settings tests.test_ai_action_guard -v
python -m unittest tests.test_stats_publication tests.test_bridge_world_scope -v
```

En jeu, essayer une question texte, un doublon de clic et le retour depuis une fenêtre ouverte par Discussion. Un parcours automatisé avec CLI simulé n’atteste pas un échange réel. [Usage en jeu](../utilisation.md#discussion-dans-minecraft)

Dans `test_question_lifecycle`, `tests.test_question_lifecycle` rejoue « Retiens ma mine » sur les deux canaux de demande et dans les deux modes, avec une bascule avant dépilage ou après admission. Il vérifie le contenu du fichier des lieux et le nombre d’écritures lorsque Forge et KubeJS publient à des moments différents.

`test_production_service` exerce les deux files audio avec des barrières de test et des sorties sonores simulées. Le test `test_revoked_production_voice_and_provider_recall_across_worlds` retire le reçu pendant la synthèse dans A, passe dans B et démarre une nouvelle conversation. Il contrôle les phrases jouées et les prompts reçus par un CLI Claude simulé, y compris le rappel après renouvellement dans B.

Dans une copie du pack, rejouer une explication vocale Production avec la capture valide puis révoquée pendant l’attente, avec la voix neuronale et le secours natif de la plateforme.

## Diagnostic MCP

Avec le lecteur V3, demander `audit` pour le premier contrôle puis cibler l’outil nécessaire. Les sources normales de Discussion restent disponibles si le MCP est absent ou si la réponse est partielle. Vérifier le contrat d’un nouveau processus avec [doctor](../mcp/installation.md).

La version 3.1 propose un projet IV ciblé et le suivi des pénuries. Un client existant peut conserver son schéma. Vérifier [les modes de history et audit](../mcp/outils.md) sur un nouveau client.

Le [serveur local](../mcp/README.md) est facultatif. [Codex](../../monifactory_assistant/providers/codex.py) privilégie ses outils en lecture seule pour les questions de partie. Le contexte automatique et les autres permissions restent inchangés. Vérifier la découverte et un appel réel par `python -m monifactory_assistant.commands.mcp doctor`.
