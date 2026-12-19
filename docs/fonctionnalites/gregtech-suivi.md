# GregTech et Suivi des fabrications

## Points d’entrée

- **Envoyer**, dans le menu de la machine, prépare le lot affiché. **Suivi** dans la barre EMI
  permet de déclarer, d’annuler ou de terminer un lot.
- Quand le numéro attendu diffère, **Circuit** permet de demander le réglage de la recette sur
  un onglet natif GregTech compatible. Attendre la confirmation synchronisée, puis cliquer
  séparément sur **Envoyer** pour transférer les ingrédients.
- [EnvoiMachine](../../mod/src/main/java/fr/assistantia/compat/emi/EnvoiMachine.java) pilote
  les entrées natives lues par [GregTechMachines](../../mod/src/main/java/fr/assistantia/compat/emi/GregTechMachines.java).
  [OrigineFabrication](../../mod/src/main/java/fr/assistantia/compat/emi/OrigineFabrication.java)
  rapproche les retraits directs. [SuiviLotsEmi](../../mod/src/main/java/fr/assistantia/compat/emi/SuiviLotsEmi.java)
  tient les réservations et les réceptions par lot.
- [MachinesEmi](../../mod/src/main/java/fr/assistantia/compat/emi/MachinesEmi.java) conserve dans
  `PanneauAffiche` le contexte, la disposition, la page, les opérations, la recette choisie et
  l’état du bouton de la dernière image. Un clic interprète cette image, vérifie le contexte et
  retrouve la même recette dans les opérations recalculées avant la revalidation native.

## Règles à préserver

- Relire le circuit virtuel, les moules, les entrées et les cuves avant l’envoi. Un circuit erroné
  ou illisible bloque l’action. Les fluides se comptent en mB et les contenants sont rendus.
- Appliquer le réglage depuis le clic explicite sur **Circuit** et attendre la valeur confirmée
  par le serveur dans le même menu. Le clic de réglage ne déclenche aucun transfert.
- Confirmer chaque dépôt dans les cases natives ou par la preuve d’un cycle correspondant.
  En cas d’interruption, relire les dépôts confirmés et envoyer seulement le complément.
  Une preuve incomplète laisse **Reprise à vérifier dans la machine**.
- Après un envoi confirmé, la fenêtre de quantité ne s’ouvre que si les poches couvrent
  un supplément et si le total atteint le seuil d’affichage. Pour un surplus déjà alimenté
  par un stockage externe, utiliser **En cours de craft**.
- Une sortie attendue reste une réservation. Le clic, la baisse dans la case de sortie cliquée
  et le gain de la même variante dans les poches ou au curseur prouvent le retrait. Un Échap
  immédiat et une synchronisation du sac en retard laissent la confirmation se terminer en
  arrière-plan. Le même gain ne peut créditer deux lots.
- Le bandeau de la machine n’affiche que les recettes encore utiles à l’arbre EMI. Un résultat
  déjà porté ou une branche abandonnée retire la recette du bandeau. Suivi conserve le lot pour
  permettre de vérifier sa réception.
- Après **Prendre** ou **Tout** dans un coffre ou dans le réseau ME, le suivi associe la quantité transférée si un
  seul lot machine attend cette variante. Pour les autres retraits indirects ou si plusieurs lots
  correspondent, **Réception à confirmer** indique le stock porté. **Terminer** valide le lot
  complet quand toute la sortie est reçue. Production garde ses exigences de provenance.
- Le rapprochement des réceptions tourne à chaque tick pour voir les réceptions manuelles.
  Une liste immuable identique à celle du relevé précédent ne peut pas avoir changé :
  `ReceptionManuelle` et `SuiviLotsEmi` la reconnaissent sans comparer les piles, en gardant
  le tick et l’expiration des gains récents. `CycleArbreEmi` ne recopie l’inventaire que
  lorsqu’`InventaireJoueur` remplace sa liste. Une liste modifiable passe toujours par la
  comparaison complète.

Un liquide disponible dans un fût du tampon relevé déclenche « À prendre dans le coffre tampon ». Le panneau vérifie à nouveau les poches et la machine avant de proposer Envoyer.

## Indicateurs sur les faces

Sur une machine unitaire ou son Controller, **Production des générateurs** affiche la moyenne des ampères acceptés par les destinataires entre deux observations du serveur intégré. Deux compteurs identiques donnent 0 A livrés. Le débit est indisponible au premier relevé, si l’émetteur change ou si son transfert ne passe pas par le conteneur instrumenté. Le script serveur seul ne mesure pas cette émission.

**Entrée max des multiblocs** additionne les ampérages d’entrée des Energy Input Hatches d’un Controller formé, séparément par tension nominale. Deux HV Energy Input Hatches de 2 A donnent 4 A HV.

**Ampérage des câbles GregTech** affiche une valeur au centre de chaque bloc de câble, sur une face sans connexion tournée vers le joueur. GregTech compte, pour chaque bloc, les ampères qui le traversent, en moyenne sur les 20 derniers ticks, comme le Portable Scanner. Une jonction affiche tout ce qui la traverse. La valeur est disponible dès le premier relevé et ne dépend pas des blocs voisins. Le dénominateur et le tier sont ceux du bloc. `tests.test_visual_measurements` (solo) et `tests.test_visual_indicators` (script serveur) vérifient un bloc droit, une machine branchée sur le côté, une jonction, un coude, une extrémité, un câble vertical et un bloc isolé.

Les triangles **Manque d’énergie** (batterie) et **Sortie bloquée** (Chest et flèche) lisent les causes de recette GregTech pour les entrées EU ou les sorties d’items et de fluides. Deux recettes candidates peuvent afficher les deux triangles côte à côte. Les droits du monde, de FTB Chunks et du propriétaire couvrent le Controller et les hatches qui contribuent à chaque mesure. Un état de repos sans échec en cours ne donne aucun symbole. En solo, une mise en Suspend déclenchée par la coupure du Controller garde la batterie tant que la recette manque encore d’énergie. Un Suspend manuel ou antérieur au chargement du monde ne suffit pas à identifier cette cause. [Mesures des machines](../../mod/src/main/java/fr/assistantia/IndicateursMachines.java), [câbles GregTech](../../mod/src/main/java/fr/assistantia/IndicateursReseaux.java).

## Tests à lancer

Depuis la racine du dépôt, dans l’environnement de développement avec JDK 17.

```sh
python -m unittest discover -s tests -p "test_machine_inputs.py"
python -m unittest discover -s tests -p "test_native_production_lots.py"
python -m unittest tests.test_craft_proof_cost
```

`PanneauMachineClicTest`, exécuté par `test_machine_inputs.py`, rejoue le passage d’une image
de la recette A à un panneau préparé pour B. Il vérifie le refus si A a disparu et l’envoi d’A
à la quantité recalculée si elle est encore nécessaire. Il vérifie aussi un besoin de 100
avec 32 fabrications envoyées sans dialogue, et un envoi de 64 avec 5 fabrications supplémentaires
couvertes dans les poches. Les menus du contrat sont simulés.

`test_envoyer_respecte_les_variantes_nbt_des_branches_et_des_cases` vérifie les deux entrées
de machine et les poches avant et après les clics simulés. Une recette exigeant A et B bloque
avec deux A. Une case appartenant à un autre conteneur du menu conserve sa pile de B.

Dans une copie du pack, comparer un retrait direct et un retrait par hopper. Refaire chaque
retrait avec Échap dans le même tick et vérifier le nombre reçu une fois dans Suivi. Voir
[la recette GregTech en jeu](../recette-fabrication.md#gregtech--envoyer-fabriquer-et-récupérer)
et [Suivi et reprise](../emi-transferts.md#suivi-et-reprise).

## Diagnostic MCP

Pour comparer la cadence installée et une extension, `production` calcule le plafond à 20 TPS et refait le contrôle électrique de chaque branche proposée. Une Diode inconnue, une recette absente ou une réserve inaccessible empêchent d’assurer le gain. Vérifier [les départs échelonnés](../mcp/energie.md) sans déclencher Envoyer.

`start_comparison.first_cycle` vérifie les départs et fins de cycles sans relance. Garder séparé le régime continu. Les écarts de tampons ne prouvent aucun envoi.

Les outils `machines`, `power` et `multiblocks` interprètent les états et les mesures de la [collecte](../mcp/collecte.md). Une dernière recette ne prouve aucun lancement actuel. [Calculs et limites](../mcp/energie.md) · `tests.test_mcp_power`.

Les [motifs GT](../../monifactory_assistant/mcp_server/reasons.py) distinguent entrées et sorties. Le [calcul de recharge](../../monifactory_assistant/mcp_server/power_charging.py) vérifie séparément les chemins communs. Contrôler avec `tests.test_mcp_electricity` et `tests.test_mcp_v2.Diagnosis`.
