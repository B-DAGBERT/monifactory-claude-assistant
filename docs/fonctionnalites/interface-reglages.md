# Interface, navigation et réglages

## Points d’entrée

- [EcranAssistant](../../mod/src/main/java/fr/assistantia/EcranAssistant.java) assemble les onglets. [EtatReglages](../../mod/src/main/java/fr/assistantia/EtatReglages.java) suit les réglages en cours. [Theme](../../mod/src/main/java/fr/assistantia/Theme.java), [BarreDefilement](../../mod/src/main/java/fr/assistantia/BarreDefilement.java) et [PanneauAssistant](../../mod/src/main/java/fr/assistantia/PanneauAssistant.java) partagent les conventions d’affichage.
- [EcranConfigurationIA](../../mod/src/main/java/fr/assistantia/EcranConfigurationIA.java) et [EcranChoixModele](../../mod/src/main/java/fr/assistantia/EcranChoixModele.java) utilisent le [catalogue de modèles](../../monifactory_assistant/providers/catalog.py) et les [préférences IA](../../monifactory_assistant/providers/settings.py).
- [Contrôleur d’interface](../../monifactory_assistant/application/interface.py) et [vues du mod](../../monifactory_assistant/ui/views.py) relient les actions et les états Python aux écrans Forge.
- [EcranDiagnostic](../../mod/src/main/java/fr/assistantia/EcranDiagnostic.java) affiche les relevés locaux. Pour les moules, le presse-papiers reprend le relevé affiché.

## Règles à préserver

- Garder **Réglages** à droite, montrer l’état courant d’une bascule et laisser assez de place aux listes à petite résolution. Réutiliser les widgets communs.
- Échap revient au bon écran. Défilement, clic et relâchement restent dans le panneau qui les possède. Un clic lié à une ligne périmée ne déclenche pas l’action de la nouvelle ligne.
- Les réglages IA s’enregistrent contre la révision affichée. Conserver les autres clés et les préférences du fournisseur, y compris lors d’une reprise depuis la sauvegarde.
- **Drawers pleins** est activé par défaut. Un choix local de désactivation prime sur ce défaut lors du chargement.
- **Vol au changement de dimension** est activé par défaut. Une désactivation enregistrée reste prioritaire. [VolParDimension](../../mod/src/main/java/fr/assistantia/VolParDimension.java) conserve la préférence côté client et envoie deux commandes `/fly` espacées de 10 ticks après le chargement de la nouvelle dimension, sur la même connexion. Une déconnexion ou la désactivation annule les envois restants.

Quand `assistant.local.json` est illisible, le panneau peut modifier la configuration récupérée depuis son `.bak`. Il vérifie les deux fichiers avant d’appliquer la modification. Une édition externe impose de recharger les réglages. Pour les préférences de jeu, seule une version dictionnaire de `reglages.json` peut remplacer la copie de secours. Les tests `tests.test_ai_settings` et `tests.test_ai_action_guard` rejouent ces récupérations.

Le panneau de recette se place sous la fiche Jade lorsque leurs rectangles se croisent dans l’image du jeu. En visant le ciel, il reprend sa place sous le compteur de FPS.

**Réglages → Indicateurs visuels…** ouvre une liste défilante avec quatre rubriques. **Stockage** contient les deux croix de remplissage. **Énergie** contient la production livrée et l’entrée maximale des multiblocs. **Réseaux** contient les [canaux AE2 encore libres](reseau-me.md#canaux-sur-les-câbles) et l’ampérage des câbles GregTech. **Alertes** contient le manque d’énergie et la sortie bloquée. Les huit boutons sont indépendants. Le choix existant pour **Drawers pleins** conserve son fichier et sa valeur. Les sept nouveaux indicateurs sont désactivés à la première ouverture. Retour ou Échap ramène à Réglages.

Dans Réglages, **Bulle** fait défiler 5 s, 10 s, 20 s, 30 s et **Ne pas afficher**. Le défaut est 10 s. Le texte en cours reste visible jusqu’à la fin de la réponse si la bulle est activée. La durée concerne la réponse terminée et démarre une seule fois au premier affichage en jeu, dans la fenêtre de disponibilité de la réponse. Discussion conserve son historique.

## Tests à lancer

```sh
python -m unittest tests.test_hud_panel tests.test_dashboard_layout tests.test_ai_settings_menu tests.test_ai_settings -v
```

En jeu, vérifier à petite résolution les menus imbriqués, Échap, les doubles clics et les zones partagées avec EMI. [Réglages en jeu](../utilisation.md#réglages)

Pour le vol, changer de dimension avec l’option désactivée puis activée et compter les commandes reçues. Reconnecter avec l’option active et vérifier qu’aucune commande n’est envoyée à l’arrivée. Le test `tests.test_dashboard_layout` couvre aussi l’attente du chargement et l’annulation des envois en cours.
