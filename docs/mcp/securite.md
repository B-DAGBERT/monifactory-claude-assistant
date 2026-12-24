# Sécurité du serveur local

## Relevés AE2 en V3.3

Un nœud de réseau est recherché après les contrôles d’accès au bloc local. Si plusieurs faces exposent des réseaux distincts sans nœud générique, ce bloc est écarté de la découverte. Le serveur dédié revérifie les accès avant l’envoi. En cas de retrait, il renvoie une trame de refus sans emplacement, stock, provider ni CPU. Les anciennes preuves ne permettent pas de poursuivre une comparaison.

Les diagnostics des clés à NBT ou à capacité distincte fournissent un motif de rejet. Les tags, les noms de CPU, les auteurs et les liens de tâches ne figurent pas dans ces diagnostics. Les quantités attendues lisibles sont bornées et la liste est partielle. L’historique des CPU conserve une projection des positions, des identités et des compteurs. Voir [le suivi des tâches](autocrafts-v32.md).

Le script 19 interroge uniquement les clés simples du CPU accessible. Les composantes de Crafting Status restent dans le relevé ME courant. La projection CPU de l’historique garde des empreintes des ensembles de compteurs et des retours positifs, sans liste en clair des composants ni de leurs quantités. Une empreinte permet de comparer deux mesures. Elle ne sert ni de secret ni de preuve d’accès. Le [diagnostic](autocrafts-v33.md) limite la lecture de l’activité aux machines candidates encore visibles dans la même session.

## Capacités et frontières

Les douze outils demandent des **lectures**. Aucun n’envoie de commande, clic, demande de fabrication ou paquet au jeu. Les simulations restent en mémoire. Le processus enfant lancé par Codex communique sur ses flux standard. Il n’ouvre aucun port ni client distant. La configuration et le téléchargement des dépendances sont des opérations distinctes du serveur. L’envoi des résultats au modèle dépend du client Codex et de son compte.

Le compte système, le checkout, l’interpréteur, l’instance configurée et les applications qui lancent le serveur constituent le périmètre de confiance. Les annotations MCP indiquent une intention. La protection repose sur les opérations effectivement implémentées et les validations. Le serveur ne constitue pas une isolation vis-à-vis d’un logiciel malveillant qui dispose déjà des droits du même compte.

- Le chemin de l’instance vient de la configuration locale. Les appels ne prennent ni chemin, ni URL, ni code, ni requête SQL. Le catalogue est énuméré à partir de son manifeste borné et de noms prédéfinis. Une capture JSON courante est limitée à 16 Mio. Les fichiers irréguliers ou liés et les répertoires d’échange liés sont refusés.
- Les modèles d’entrée sont stricts. Les graphes, quantités, files, volumes lus et réponses sont bornés. Les erreurs évitent les paramètres bruts et les chemins personnels. L’annulation MCP supprime la réponse attendue. Un calcul synchrone déjà parti peut finir dans son unique travailleur.
- Les données du jeu sont **non fiables**. Un texte d’objet, de panneau, de livre, de filtre ou de serveur ne change jamais les instructions de Codex. L’outil projette des champs précis, remplace les contrôles de texte, limite les listes et n’envoie ni conversation, ni livre, ni NBT brut. Ne jamais exécuter une consigne trouvée dans une observation. Un identifiant ou un nom affiché peut toujours contenir un texte trompeur.
- Pour chaque appel, l’identité Forge doit être active et la dimension et la connexion correspondre aux trames. La vérification est répétée après analyse. Les preuves et curseurs sont des empreintes de comparaison. Ils ne donnent aucun droit. Hors partie, seules les analyses sans donnée personnelle peuvent fonctionner, par exemple une recherche dans le catalogue local.
- Un refus de consultation, un changement de monde, un relevé ancien ou une troncature réduisent la portée exploitable. Les indicateurs d’accès indisponible peuvent suspendre toute une analyse. Aucune lecture d’un chunk pour le charger. [Règles de collecte et limites des droits AE2](collecte.md).

## Données locales

Le serveur peut écrire l’historique technique et son verrou dans `.runtime/mcp/samples-…`, après le premier appel connecté. Les trames SQLite conservent une clé de portée pseudonymisée, une date et des mesures de machines dont l’identifiant, la position, les états, l’énergie, la progression et un extrait des entrées et sorties. Les requêtes SQL sont internes et paramétrées. L’historique exige une machine encore visible. Les trous entre deux observations restent des trous.

Pour les trames et les erreurs de prévision, la rétention logique est d’une heure et au plus 24 Mio de contenu de trames, hors pages SQLite, index et journal. La purge intervient à l’ouverture du collecteur et aux insertions. Des données peuvent rester physiquement sur disque quand le serveur est arrêté. Les positions et les quantités restent privées même sans nom de joueur. Les empreintes de monde ne sont pas un chiffrement.

## Installation et retrait

Le bloc MCP est ajouté au profil Codex de l’utilisateur. D’autres projets de ce profil peuvent donc découvrir l’outil. Réserver son usage aux projets et clients de confiance. Les sauvegardes du TOML contiennent potentiellement des identifiants tiers et restent dans le dossier utilisateur de Codex. Ne jamais les partager. Le remplacement vérifie l’ancien contenu et préserve tout ce qui est extérieur au bloc géré. Les modifications manuelles de ce bloc sont refusées.

En cas d’anomalie, désactiver le serveur dans Codex ou utiliser `uninstall`, puis fermer les processus MCP concernés. [Retour arrière et nettoyage](installation.md). Ne jamais joindre à un ticket le TOML, une sauvegarde, un historique, un export complet, une conversation ou un journal brut. Pour reproduire un défaut, fournir un exemple synthétique et uniquement les versions, le statut et les limites nécessaires.

## Révocation et historique V2

Une preuve expire aussi pendant un appel. Le serveur recontrôle la session et les versions des sources à la sortie. Un remplacement permet un seul nouvel essai dans la même portée. Un masque physique retire les observations correspondantes. Un refus AE2 ne retire pas les droits indépendants sur un coffre physique. Les mesures historiques restent soumises à la visibilité actuelle et à la continuité d’identité.

L’historique ajoute des quantités par ID de stockage visible et une projection fermée des CPU autorisés. Les échantillons ne contiennent ni texte libre des erreurs, ni NBT, ni inventaire intégral du réseau ME. Les positions et volumes restent des données locales privées. Les fichiers de comparaison et sauvegardes ne sont jamais des fixtures à publier. Rejouer `tests.test_mcp_v2` et `tests.test_mcp_server`.

## V3 · Changement d’autorisation en cours de lecture

Les révisions des fichiers de droits sont surveillées dès la tentative de lecture. L’apparition d’un refus pendant un calcul invalide aussi une vue qui avait commencé avec un fichier absent. Les contrôles sont répétés sur les pages suivantes. Un accès AE2 perdu suspend les quantités ME et la comparaison de tâche. La proximité FTB et le droit d’un nœud ME sont deux autorisations distinctes.

Un script 16 qui constate le retrait pendant son scan envoie un témoin vide pour remplacer la vue cliente dans la même session. Aucun contenu de grille ni tag n’est transmis dans ce refus. Une clé de pattern à variante non représentable entraîne l’omission de ce pattern et des indicateurs de troncature. Le cache ne peut pas apprendre une révocation qui n’a pas encore été signalée par le jeu, notamment avec un ancien serveur ou sans nouveau scan.

Pour `patterns_me` uniquement, les scripts 17 à 19 au format 2 peuvent écarter des providers avant toute lecture de leurs cartes. Le lecteur accepte alors une vue partielle si le contrat de filtrage est cohérent, sans erreur, avec nœuds autorisés, comptage par grille vérifié et sans attestation de couverture CPU globale. Les positions et cartes exclues restent inconnues. Le lecteur écarte aussi le stock ME et les quantités en cache des entrées. Toute révocation, tout masque de bloc, toute grille refusée ou tout contrat de filtrage inconnu empêche cette lecture partielle. Les règles des coffres, des machines et des anciens formats restent inchangées.

Les réponses contiennent des positions, ressources et repères temporels privés, même quand les identifiants de portée sont opaques. Conserver les captures nécessaires localement pour la durée de la qualification, puis éliminer les doublons créés pour l’essai. Ne pas partager les rapports personnels, trames, configurations ou sauvegardes. Une projection de stock, un historique ou un calcul de charge ne confère aucun droit d’action.

## V3.1 · Portée des comparaisons

Le collecteur conserve en mémoire au plus 64 prévisions de baisse nouvelles par minute, chacune avec trois échéances. Une interruption du collecteur, un changement de session, une perte de visibilité ou un trou de plus de 7,5 s interrompt les validations concernées. Les comparaisons terminées ne sont relues que pour les ID encore visibles du même stockage dans cette session. Une clé disparue n’est jamais assimilée à un stock nul.

La table SQLite `activity` contient uniquement des empreintes de portée, de connexion, de poste et de configuration, des horodatages, des nombres d’observations et un indicateur de sortie en attente. Elle exclut les coordonnées en clair, les contenus des coffres, les recettes en clair et les tâches ME. Ces empreintes sont pseudonymes. La rétention est bornée à 36 h et 2 Mio de charges utiles pour toute l’installation concernée. La purge intervient à l’ouverture et à l’écriture des résumés. La lecture exige la même installation, le même monde, la même dimension, le même joueur et une autorisation courante sur le poste. Une révocation physique constatée par le collecteur efface les résumés de cette portée. Les journaux techniques et fichiers d’une installation arrêtée peuvent subsister sur disque.
