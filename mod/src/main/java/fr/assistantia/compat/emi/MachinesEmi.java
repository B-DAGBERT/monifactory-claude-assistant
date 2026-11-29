package fr.assistantia.compat.emi;

import dev.emi.emi.api.EmiApi;
import dev.emi.emi.api.recipe.EmiRecipe;
import dev.emi.emi.api.stack.EmiIngredient;
import dev.emi.emi.api.stack.EmiStack;
import fr.assistantia.DispositionCoffre;
import fr.assistantia.CoffresConnus;
import fr.assistantia.CoffreTampon;
import fr.assistantia.InventaireJoueur;
import fr.assistantia.Lignes;
import fr.assistantia.PanneauAssistant;
import fr.assistantia.PlanMachines;
import fr.assistantia.OrdreMachines;
import fr.assistantia.LotFabrication;
import fr.assistantia.PlanRetrait;
import fr.assistantia.DispositionCoffre.Disposition;
import fr.assistantia.DispositionCoffre.Zone;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.client.gui.screens.inventory.AbstractContainerScreen;
import net.minecraft.client.renderer.LevelRenderer;
import net.minecraft.core.BlockPos;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.chunk.ChunkStatus;
import net.minecraft.world.phys.AABB;
import net.minecraftforge.client.event.RenderLevelStageEvent;
import net.minecraftforge.client.event.ScreenEvent;
import net.minecraftforge.event.TickEvent;
import net.minecraftforge.eventbus.api.EventPriority;
import net.minecraftforge.eventbus.api.SubscribeEvent;

/** Étapes machine du véritable arbre EMI : affichage rouge et dépôt explicite. */
public final class MachinesEmi {
    private static Object arbre, connexion;
    private static String dimension = "";
    private static InstantaneArbreEmi instantane;
    private static int ticks;
    private static List<PlanMachines.Operation<EmiRecipe>> operations = List.of(),
            locales = List.of();
    private static List<BlockPos> machines = List.of();

    /** Les machines ne brillent qu'avec le repérage actif ({@link CoffresArbreEmi#scanActif}). */
    private static boolean surlignage;

    private static AbstractContainerScreen<?> ecran;
    private static Disposition disposition;
    private static int choix, page;
    private static boolean choixExplicite;

    private record ContextePanneau(Object arbre, long revision, long lots, String navigation) {}

    /** Données de la dernière image utilisées par les clics sur le thread client. */
    private record PanneauAffiche(
            ContextePanneau contexte,
            Disposition disposition,
            List<PlanMachines.Operation<EmiRecipe>> operations,
            int page,
            EmiRecipe recette,
            boolean circuit,
            boolean actionActive) {}

    private static ContextePanneau contextePlan;
    private static PanneauAffiche panneauAffiche;
    private static java.util.Map<EmiRecipe, OrdreMachines.Ligne<EmiRecipe>> prioritesLocales =
            java.util.Map.of();
    private static String problemeOrdre = "";
    private static EnvoiMachine.Plan plan;
    private static ReglageCircuitMachine.Commande commandeCircuit;
    private static String statutCircuit = "";
    private static final long INTERVALLE_PANNEAU = 500_000_000L;
    private static long actualise, revisionStockPanneau;

    private record InventaireEmi(List<ItemStack> piles, List<PlanRetrait.Stock<EmiStack>> stock) {}

    private static InventaireEmi inventaireCalcul, inventaireReceptions, inventairePoches;
    private static final SuiviLotsEmi lots =
            new SuiviLotsEmi(
                    MachinesEmi::inventairePhysique,
                    MachinesEmi::lotsModifies,
                    MachinesEmi::porteeProduction,
                    fr.assistantia.InventaireJoueur::disponible,
                    MachinesEmi::inventairePorte);

    /** Besoins du panneau et du suivi, après prise en compte des tampons relevés. */
    private static List<PlanMachines.Operation<EmiRecipe>> toutes = List.of();

    /**
     * Opérations encore nécessaires quand les coffres connus fournissent aussi : surbrillance des
     * machines et plan de l'onglet Recette. Un résultat déjà rangé dans un coffre ne fait plus
     * briller les machines qui le fabriqueraient. Le panneau d'une machine garde {@link #toutes}.
     */
    private static List<PlanMachines.Operation<EmiRecipe>> utiles = List.of(),
            operationsUtiles = List.of();

    /** Recettes dont l'arbre a encore besoin avant de compter les sorties attendues. */
    private static java.util.Set<EmiRecipe> suivisNecessaires = java.util.Set.of();

    private record RevisionCouverture(
            long inventaire,
            long lots,
            long coffres,
            long tampons,
            long moulesMe,
            List<PlanRetrait.Stock<ItemStack>> credits,
            List<PlanRetrait.Stock<EmiStack>> outils) {}

    private static RevisionCouverture calculPrecedent;
    private static StockFabricationEmi stockDiagnostic;
    private static List<PlanRetrait.Stock<EmiStack>> coffresDiagnostic = List.of();
    private static List<Map.Entry<String, String>> lignesDiagnostic;
    private static boolean memoireDiagnosticPrete;

    private record EntreesConnues(Object machine, List<PlanRetrait.Stock<EmiStack>> objets) {}

    private record PosteVisite(Object machine, EmiRecipe recette, InstantaneArbreEmi arbre) {}

    private static final Map<BlockPos, PosteVisite> affectations = new java.util.LinkedHashMap<>();

    static Map<BlockPos, EmiRecipe> postesVisites(InstantaneArbreEmi courant) {
        var mc = Minecraft.getInstance();
        var postes = new java.util.HashMap<BlockPos, EmiRecipe>();
        affectations
                .entrySet()
                .removeIf(
                        e ->
                                e.getValue().arbre() != courant
                                        || !mc.level.hasChunkAt(e.getKey())
                                        || GregTechMachines.machine(
                                                        mc.level.getBlockEntity(e.getKey()))
                                                != e.getValue().machine());
        affectations.forEach((pos, poste) -> postes.put(pos, poste.recette()));
        return Map.copyOf(postes);
    }

    private static void retenirPoste(GregTechMachines.Interface ui, EmiRecipe recette) {
        if (affectations.size() >= 64 && !affectations.containsKey(ui.position()))
            affectations.remove(affectations.keySet().iterator().next());
        affectations.put(
                ui.position().immutable(), new PosteVisite(ui.machine(), recette, instantane));
    }

    private static final java.util.Map<BlockPos, EntreesConnues> entreesConnues =
            new java.util.LinkedHashMap<>();
    private static long entreesVersion, outilsVersion = -1;
    private static List<PlanMachines.Operation<EmiRecipe>> operationsOutils;
    private static List<PlanRetrait.Stock<EmiStack>> outilsConnus = List.of();
    private static boolean dernierTermine;
    private static final java.util.Map<Object, java.util.Map<EmiRecipe, Boolean>> compatibilites =
            new java.util.WeakHashMap<>();
    private static boolean erreurSignalee, erreurInterfaceSignalee;
    static final String RECEPTION_A_CONFIRMER = "Réception à confirmer";

    public record Ligne(
            int lot,
            EmiRecipe recette,
            int fois,
            String etat,
            boolean annulable,
            String detail,
            int groupe) {
        public Ligne(
                int lot,
                EmiRecipe recette,
                int fois,
                String etat,
                boolean annulable,
                String detail) {
            this(lot, recette, fois, etat, annulable, detail, lot > 0 ? 2 : 3);
        }

        boolean terminee() {
            return lot > 0 && LotFabrication.Etat.TERMINE.texte.equals(etat);
        }
    }

    public static String problemeOrdre() {
        return problemeOrdre;
    }

    // Onglet Recette : lectures seules du suivi, sans recalcul ni effet sur les lots.

    static Object arbreSuivi() {
        return arbre;
    }

    record PlanSuivi(
            Object arbre,
            InstantaneArbreEmi instantane,
            List<PlanMachines.Operation<EmiRecipe>> utiles) {}

    /** Lecture sur le thread client. Conserve l'identité de la liste du calcul retenu. */
    static PlanSuivi planSuivi() {
        return new PlanSuivi(arbre, instantane, utiles);
    }

    /** Lit le calcul déjà retenu. L'explication détaillée est calculée à la demande et en cache. */
    public static List<Map.Entry<String, String>> diagnosticMoules() {
        var actuel = actif();
        if (actuel == null) return List.of();
        var mc = Minecraft.getInstance();
        if (actuel != arbre
                || mc.level == null
                || connexion != mc.getConnection()
                || !dimension.equals(mc.level.dimension().location().toString())
                || EnvoiMachine.occupe()
                || !InventaireJoueur.fabricationDisponible()
                || calculPrecedent == null
                || stockDiagnostic == null
                || calculPrecedent.inventaire() != InventaireJoueur.revisionFabrication()
                || calculPrecedent.tampons() != CoffreTampon.revision()
                || calculPrecedent.coffres() != CoffresConnus.revisionProches()
                || calculPrecedent.lots() != lots.revision())
            return List.of(Map.entry("Moules EMI", "En attente d’un calcul de stock à jour."));
        try {
            if (InstantaneArbreEmi.lire(actuel) != instantane)
                return List.of(Map.entry("Moules EMI", "En attente du nouvel arbre EMI."));
            boolean memoirePrete = CoffresConnus.etat().pret();
            if (lignesDiagnostic == null || memoirePrete != memoireDiagnosticPrete) {
                lignesDiagnostic =
                        DiagnosticMoules.lire(
                                instantane,
                                stockDiagnostic,
                                coffresDiagnostic,
                                CoffresConnus.proches(),
                                memoirePrete,
                                InventaireJoueur.sacsFabrication(),
                                fr.assistantia.SacsFabrication.actif());
                memoireDiagnosticPrete = memoirePrete;
            }
            return lignesDiagnostic;
        } catch (ReflectiveOperationException | RuntimeException error) {
            return List.of(Map.entry("Moules EMI", "Détail indisponible pour cet arbre."));
        }
    }

    /**
     * Ce que les coffres connus contiennent des objets de l'arbre, à récupérer : jamais dans les
     * poches, mais plus à fabriquer. Les variantes NBT ne sont pas distinguées par la mémoire des
     * coffres : la variante de l'arbre est reprise telle quelle.
     *
     * @param dejaComptes ce que le plan compte déjà et qui peut se trouver dans un coffre : sorties
     *     attendues des lots (souvent dans le coffre de sortie de la machine) et objets crédités
     *     sortis des poches. Retiré des coffres pour ne jamais compter deux fois ; dans le doute,
     *     le plan garde une fabrication de trop plutôt qu'une de moins.
     */
    static List<PlanRetrait.Stock<EmiStack>> stockCoffres(
            InstantaneArbreEmi vue, List<PlanRetrait.Stock<EmiStack>> dejaComptes) {
        // Coffres à portée seulement : même dimension, pas trop loin, jamais un coffre à butin.
        var proches = fr.assistantia.CoffresConnus.proches();
        if (proches.isEmpty() || vue == null) return List.of();
        var deja = new java.util.HashMap<String, Long>();
        for (var s : dejaComptes)
            if (!s.objet().getItemStack().isEmpty())
                deja.merge(s.objet().getId().toString(), (long) s.quantite(), Long::sum);
        var vus = new java.util.HashSet<String>();
        List<PlanRetrait.Stock<EmiStack>> stock = new ArrayList<>();
        for (var variante : vue.variantes()) {
            String id = variante.getId().toString();
            if (MoulesDisponibles.estMoule(id)) continue;
            if (!vus.add(id)) continue;
            long n = proches.getOrDefault(id, 0L) - deja.getOrDefault(id, 0L);
            if (n <= 0) continue;
            stock.add(
                    new PlanRetrait.Stock<>(variante.copy(), (int) Math.min(1_000_000L, n), false));
        }
        return stock;
    }

    static List<LotMachine> lotsSuivis() {
        return lots.actifs();
    }

    static List<BlockPos> machinesSurlignees() {
        return machines;
    }

    /**
     * Onglet Recette : après une vraie modification de l'arbre (choix appliqué, résolution EMI),
     * relire l'arbre tout de suite plutôt qu'au prochain relevé de dix ticks.
     */
    static void relireArbre() {
        actualiserArbre();
    }

    private static EmiRecipe recetteSac;
    private static Object arbreSac;
    private static long revisionSac;

    public static long revisionSac() {
        return revisionSac;
    }

    /** Durée pendant laquelle un produit choisi dans le panneau d'une machine guide le backpack. */
    static final long CHOIX_SAC_MS = 120_000;

    private static long choixSac;

    public static void choisirSac(EmiRecipe recette) {
        revisionSac++;
        recetteSac = recette;
        arbreSac = actif();
        choixSac = System.currentTimeMillis();
    }

    /**
     * Cases du backpack à sortir pour une fabrication : le produit choisi à l'instant dans le
     * panneau d'une machine, sinon l'étape en cours (★) de l'onglet Recette et du panneau en jeu,
     * sinon la première étape restante. Avant, c'était toujours la première ligne du suivi, qui
     * n'était pas forcément l'étape en cours : ses outils n'étaient alors pas surlignés.
     */
    public static java.util.Map<Integer, Integer> besoinsSac(List<ItemStack> sac) {
        if (actif() == null) return java.util.Map.of();
        var lignes = lignes();
        var candidats = lignes.stream().filter(l -> l.lot() < 0 && l.fois() > 0).toList();
        EmiRecipe recette = null;
        if (arbreSac == actif()
                && System.currentTimeMillis() - choixSac < CHOIX_SAC_MS
                && candidats.stream().anyMatch(l -> l.recette() == recetteSac))
            recette = recetteSac;
        if (recette == null) {
            var enCours = AnalyseRecette.recetteEnCours();
            if (enCours != null && candidats.stream().anyMatch(l -> l.recette() == enCours))
                recette = enCours;
        }
        if (recette == null)
            recette = candidats.stream().findFirst().map(Ligne::recette).orElse(null);
        return OrdonnancementEmi.besoinsSac(recette, sac);
    }

    /** Identité de navigation, y compris lorsque le service Production n'est pas disponible. */
    public static String contexteSelection() {
        return fr.assistantia.Pont.cleContexte();
    }

    private static ProjectionLotsEmi.Portee porteeProduction() {
        var mc = Minecraft.getInstance();
        if (!mc.isSameThread()
                || mc.player == null
                || mc.level == null
                || actif() == null
                || actif() != arbre
                || mc.getConnection() != connexion
                || !dimension.equals(mc.level.dimension().location().toString())) return null;
        var production = fr.assistantia.Pont.partie("ecran").get("production_v2");
        if (production == null || !production.isJsonObject()) return null;
        var contexte = production.getAsJsonObject().get("contexte");
        if (contexte == null || !contexte.isJsonObject()) return null;
        long quantite;
        try {
            quantite = arbre.getClass().getField("batches").getLong(arbre);
        } catch (ReflectiveOperationException | RuntimeException error) {
            return null;
        }
        return new ProjectionLotsEmi.Portee(
                arbre,
                connexion,
                EmiApi.getRecipeManager(),
                fr.assistantia.IdentiteMonde.monde(),
                fr.assistantia.IdentiteMonde.session(),
                dimension,
                InstantaneArbreEmi.revisionStructureProduction(),
                quantite);
    }

    /** Instantané du propriétaire, sans transfert ni actualisation forcée des réceptions. */
    public static com.google.gson.JsonObject lotsProduction(
            com.google.gson.JsonObject contexte, com.google.gson.JsonObject catalogue) {
        if (!Minecraft.getInstance().isSameThread())
            throw new IllegalStateException("Projection des lots hors thread client");
        var vue = fr.assistantia.Pont.partie("ecran");
        var production = vue.get("production_v2");
        var actuel =
                production != null && production.isJsonObject()
                        ? production.getAsJsonObject().get("contexte")
                        : null;
        boolean courant = actuel != null && actuel.isJsonObject() && contexte != null;
        if (courant)
            for (String cle : List.of("monde_actif", "session_monde", "dimension_monde"))
                courant &=
                        contexte.has(cle)
                                && actuel.getAsJsonObject().has(cle)
                                && java.util.Objects.equals(
                                        contexte.get(cle), actuel.getAsJsonObject().get(cle));
        boolean synchronise =
                courant
                        && fr.assistantia.InventaireJoueur.disponible()
                        && !EnvoiMachine.occupe()
                        && !fr.assistantia.RetraitCoffre.occupe()
                        && !OrigineFabrication.receptionEnAttente();
        return ProjectionLotsEmi.lire(
                lots, porteeProduction(), inventairePhysique(), synchronise, contexte, catalogue);
    }

    /**
     * Ajout, extension, réception, annulation ou vidage ; les étiquettes seules n'y figurent pas.
     */
    public static long revisionLotsProduction() {
        return lots.revision();
    }

    public static void termine() {
        dernierTermine = true;
    }

    public static boolean dernierTermine() {
        return dernierTermine;
    }

    public static void recevoir(OrigineFabrication.Provenances receptions) {
        lots.recevoir(receptions);
    }

    static SuiviLotsEmi.ReceptionCollecte receptionCollecte(
            AbstractContainerScreen<?> screen, List<ItemStack> objets) {
        var mc = Minecraft.getInstance();
        var niveau = mc.level;
        var joueur = mc.player;
        var lien = mc.getConnection();
        var courant = actif();
        if (joueur == null || niveau == null || courant == null || courant != arbre)
            return (pile, quantite, depot) -> {};
        long revision = InstantaneArbreEmi.revisionStructureProduction();
        var reception = lots.preparerCollecte(objets);
        return (pile, quantite, depot) -> {
            if (mc.player == joueur
                    && mc.level == niveau
                    && mc.getConnection() == lien
                    && (joueur.containerMenu == screen.getMenu()
                            || joueur.containerMenu == joueur.inventoryMenu)
                    && actif() == courant
                    && revision == InstantaneArbreEmi.revisionStructureProduction())
                reception.accepter(pile, quantite, depot);
        };
    }

    public static void clicSortieFluide(Object widget) {
        lots.clicSortieFluide(widget);
    }

    private static void lotsModifies() {
        InventaireArbreEmi.invalider();
        actualise = 0;
    }

    public static void annulerLot(int id) {
        if (!EnvoiMachine.occupe() && lots.annuler(id)) actualiserArbre();
    }

    static boolean terminerLot(int id) {
        var mc = Minecraft.getInstance();
        Object actuel = actif();
        if (EnvoiMachine.occupe()
                || mc.player == null
                || mc.level == null
                || actuel == null
                || actuel != arbre
                || connexion != mc.getConnection()
                || !dimension.equals(mc.level.dimension().location().toString())
                || !lots.terminer(id, arbre)) return false;
        actualiserArbre();
        return true;
    }

    static boolean retirerLotDuSuivi(int id) {
        actualiserArbre();
        return actif() != null && instantane != null && lots.retirerDuSuivi(id);
    }

    public static void recalculer() {
        if (EnvoiMachine.occupe()) return;
        calculPrecedent = null;
        compatibilites.clear();
        actualise = 0;
        actualiserArbre();
    }

    public static List<Ligne> lignes() {
        actualiserArbre();
        if (actif() == null || instantane == null) return List.of();
        List<Ligne> lignes = new ArrayList<>();
        var operationsVisibles =
                toutes.stream()
                        .filter(
                                o ->
                                        o.recette().getId() == null
                                                || !o.recette()
                                                        .getId()
                                                        .getNamespace()
                                                        .equals("assistantia"))
                        .toList();
        try {
            var ordre = OrdonnancementEmi.calculer(instantane, operationsVisibles, menuCourant());
            for (var recommandation : ordre.lignes()) {
                var operation = recommandation.operation();
                String detail =
                        operation.recette().getCategory().getName().getString()
                                + " · "
                                + (recommandation.foisPretes() > 0
                                        ? "1 fabrication recommandée sur " + operation.fois()
                                        : recommandation.raison());
                lignes.add(
                        new Ligne(
                                -1,
                                operation.recette(),
                                operation.fois(),
                                etat(recommandation),
                                false,
                                detail,
                                recommandation.groupe().ordinal()));
            }
        } catch (RuntimeException error) {
            problemeOrdre = "Ordre indisponible · vérifie l’arbre EMI.";
            if (!erreurSignalee) {
                com.mojang.logging.LogUtils.getLogger()
                        .warn("Assistant : ordre EMI indisponible", error);
                erreurSignalee = true;
            }
            for (var operation : operationsVisibles)
                lignes.add(
                        new Ligne(
                                -1,
                                operation.recette(),
                                operation.fois(),
                                "Stock inconnu",
                                false,
                                problemeOrdre,
                                3));
        }
        var aConfirmer = lots.aConfirmer();
        for (var lot : lots.actifs())
            if (lots.visibleDansSuivi(lot)) {
                int porte = aConfirmer.getOrDefault(lot.id(), 0);
                var suivi = lot.suivi();
                String detail = suivi.totalRecu() + "/" + suivi.total() + " récupérés";
                if (suivi.termineManuellement()) detail = "Marqué terminé manuellement";
                else if (porte > 0) detail += " · " + porte + " sur toi";
                lignes.add(
                        new Ligne(
                                lot.id(),
                                lot.recette(),
                                lot.fois(),
                                porte > 0 ? RECEPTION_A_CONFIRMER : suivi.etat().texte,
                                suivi.annulable(),
                                detail + " · " + lot.lieu(),
                                2));
            }
        lignes.sort(java.util.Comparator.comparingInt(Ligne::groupe));
        return List.copyOf(lignes);
    }

    private static AbstractContainerScreen<?> menuCourant() {
        var mc = Minecraft.getInstance();
        return ecran != null && mc.player != null && mc.player.containerMenu == ecran.getMenu()
                ? ecran
                : null;
    }

    /** Libellés courts (voir PanneauMachineEmi.ETATS) ; la raison complète reste au survol. */
    private static String etat(OrdreMachines.Ligne<EmiRecipe> ligne) {
        if (ligne.cycle()) return "Cycle détecté";
        if (ligne.mode() == OrdreMachines.Mode.PRET) return "Prêt";
        if (ligne.conflit()) return "Stock partagé";
        String raison = ligne.raison();
        if (raison.startsWith("Circuit")) return "Circuit à régler";
        if (raison.startsWith("Machine")) return "Machine à vérifier";
        if (raison.startsWith("Poste")) return "Poste à vérifier";
        if (raison.startsWith("Réglage du circuit")) return "Circuit inconnu";
        if (raison.startsWith("Fluide ou capacité")) return "Fluide à vérifier";
        if (raison.startsWith("Déjà en machine")) return "Déjà en machine";
        if (ligne.mode() == OrdreMachines.Mode.PREPARER)
            return raison.isEmpty() ? "À préparer" : raison;
        if (ligne.mode() == OrdreMachines.Mode.INCONNU) return "Stock inconnu";
        return raison.isEmpty() ? "Étape suivante" : raison;
    }

    public static int declarables(EmiRecipe recette) {
        if (actif() == null
                || EnvoiMachine.occupe()
                || !fr.assistantia.InventaireJoueur.synchronise()
                || recette.getOutputs().stream()
                        .noneMatch(s -> !s.getItemStack().isEmpty() && s.getChance() >= 1))
            return 0;
        return toutes.stream()
                .filter(o -> o.recette() == recette)
                .mapToInt(PlanMachines.Operation::fois)
                .sum();
    }

    public static boolean completerLot(int id, EmiRecipe recette, int supplement) {
        actualiserArbre();
        if (supplement <= 0 || supplement > declarables(recette)) return false;
        if (!lots.completer(id, recette, supplement)) return false;
        actualiserArbre();
        return true;
    }

    public static Object arbreDeclaration() {
        return actif();
    }

    public static boolean declarer(EmiRecipe recette, int fois) {
        actualiserArbre();
        int max = declarables(recette);
        if (fois < 1 || fois > max) return false;
        if (lots.ajouter(recette, fois, null) == 0) return false;
        actualiserArbre();
        return true;
    }

    /** Stock de calcul temporaire pour EMI ; jamais ajouté à l'inventaire réel ni aux preuves. */
    public static List<PlanRetrait.Stock<EmiStack>> reservationsArbre() {
        var mc = Minecraft.getInstance();
        if (actif() == null
                || actif() != arbre
                || mc.level == null
                || connexion != mc.getConnection()
                || !dimension.equals(mc.level.dimension().location().toString())) return List.of();
        return lots.actifs().stream()
                .flatMap(l -> l.suivi().restants().stream())
                .map(s -> new PlanRetrait.Stock<>(s.objet().copy(), s.quantite(), true))
                .toList();
    }

    /** Seules les sorties de la cible sélectionnée retardent la fin automatique d'EMI. */
    public static boolean sortieFinaleAttendue() {
        var reservations = reservationsArbre();
        if (reservations.isEmpty()) return false;
        try {
            var cible = ArbreRecette.etatRacine(arbre).cle();
            return cible.getEmiStacks().stream()
                    .anyMatch(
                            s ->
                                    reservations.stream()
                                            .anyMatch(r -> ComparaisonEmi.meme(s, r.objet())));
        } catch (ReflectiveOperationException | RuntimeException e) {
            return false;
        }
    }

    /** Avancement du craft courant, sans doublon avec les poches ni les cibles finales. */
    public static List<PlanRetrait.Stock<EmiStack>> creditsAcquis(
            List<PlanRetrait.Stock<EmiStack>> physiques,
            List<PlanRetrait.Stock<EmiStack>> dejaCredites) {
        var mc = Minecraft.getInstance();
        if (actif() == null
                || actif() != arbre
                || mc.level == null
                || connexion != mc.getConnection()
                || !dimension.equals(mc.level.dimension().location().toString())) return List.of();
        return fr.assistantia.ReceptionLots.credits(
                lots.avancement(arbre), physiques, dejaCredites, ComparaisonEmi::meme);
    }

    /** Acquis hors des poches partagés avec le scan, sans les remettre dans les lots attendus. */
    public static List<PlanRetrait.Stock<ItemStack>> creditsObjets() {
        var finaux = CycleArbreEmi.credits();
        var deja =
                finaux.stream()
                        .map(
                                c ->
                                        new PlanRetrait.Stock<>(
                                                EmiStack.of(c.objet()), c.quantite(), true))
                        .toList();
        var resultat = new ArrayList<>(finaux);
        for (var credit : creditsAcquis(inventaire(), deja)) {
            var item = credit.objet().getItemStack();
            if (!item.isEmpty())
                resultat.add(new PlanRetrait.Stock<>(item, credit.quantite(), true));
        }
        return List.copyOf(resultat);
    }

    private static void retenirEntrees(GregTechMachines.Interface ui) {
        var objets =
                ui.entrees().stream()
                        .filter(net.minecraft.world.inventory.Slot::isActive)
                        .map(s -> s.getItem().copy())
                        .filter(s -> !s.isEmpty())
                        .map(
                                s ->
                                        new PlanRetrait.Stock<>(
                                                ComparaisonEmi.pourInventaire(EmiStack.of(s)),
                                                s.getCount(),
                                                true))
                        .toList();
        var precedent =
                entreesConnues.put(
                        ui.position().immutable(), new EntreesConnues(ui.machine(), objets));
        if (precedent == null
                || !precedent.objets().equals(objets)
                || precedent.machine() != ui.machine()) {
            if (entreesConnues.size() > 64)
                entreesConnues.remove(entreesConnues.keySet().iterator().next());
            entreesVersion++;
            calculPrecedent = null;
            InventaireArbreEmi.invalider();
            actualiserArbre();
        }
    }

    private static List<PlanRetrait.Stock<EmiStack>> outilsMachines() {
        var mc = Minecraft.getInstance();
        if (actif() == null
                || mc.level == null
                || connexion != mc.getConnection()
                || !dimension.equals(mc.level.dimension().location().toString())) return List.of();
        if (entreesConnues
                .entrySet()
                .removeIf(
                        e ->
                                !mc.level.hasChunkAt(e.getKey())
                                        || GregTechMachines.machine(
                                                        mc.level.getBlockEntity(e.getKey()))
                                                != e.getValue().machine())) entreesVersion++;
        long cleInstalles = fr.assistantia.CoffresConnus.revisionProches();
        if (outilsVersion == entreesVersion
                && operationsOutils == toutes
                && cleInstalles == cleOutilsInstalles) return outilsConnus;
        var resultat = new ArrayList<PlanRetrait.Stock<EmiStack>>();
        for (var entree : entreesConnues.values())
            for (var objet : entree.objets())
                if (toutes.stream()
                        .anyMatch(
                                op ->
                                        compatible(entree.machine(), op.recette())
                                                && outilDe(op.recette(), objet.objet())))
                    resultat.add(objet);
        // Presses déjà dans un inscriber d'AE2 (relevé du serveur) : en place, comme un moule vu
        // dans une machine GregTech, jamais à aller chercher ni à fabriquer.
        for (var e : fr.assistantia.CoffresConnus.enMachines().entrySet()) {
            var item = fr.assistantia.Pont.objet(e.getKey());
            if (item.isEmpty()) continue;
            var pile = EmiStack.of(item);
            if (toutes.stream().anyMatch(op -> outilDe(op.recette(), pile)))
                resultat.add(
                        new PlanRetrait.Stock<>(
                                pile, (int) Math.min(1_000_000L, e.getValue()), true));
        }
        outilsConnus = List.copyOf(resultat);
        outilsVersion = entreesVersion;
        operationsOutils = toutes;
        cleOutilsInstalles = cleInstalles;
        return outilsConnus;
    }

    private static long cleOutilsInstalles = -1;

    /** L'objet est un ingrédient non consommé de la recette (moule, presse, lentille…). */
    private static boolean outilDe(EmiRecipe recette, EmiStack objet) {
        var ingredients = new ArrayList<>(recette.getInputs());
        ingredients.addAll(recette.getCatalysts());
        for (int i = 0; i < ingredients.size(); i++) {
            var ingredient = ingredients.get(i);
            boolean reutilisable = i >= recette.getInputs().size() || ingredient.getChance() == 0;
            if (reutilisable
                    && !ComparaisonEmi.circuitVirtuel(recette, ingredient, true)
                    && ingredient.getEmiStacks().stream()
                            .anyMatch(v -> ComparaisonEmi.meme(objet, v))) return true;
        }
        return false;
    }

    /** Outils installés en machine (GregTech vues, inscribers relevés), pour l'ordre du plan. */
    static List<PlanRetrait.Stock<EmiStack>> outilsInstalles() {
        return outilsMachines();
    }

    public static List<PlanRetrait.Stock<EmiStack>> completerOutils(
            List<PlanRetrait.Stock<EmiStack>> deja) {
        return fr.assistantia.ReceptionLots.credits(
                outilsMachines(), deja, List.of(), ComparaisonEmi::meme);
    }

    public static java.util.Map<String, Integer> outilsObjets() {
        var outils = new java.util.HashMap<String, Integer>();
        for (var s : outilsMachines())
            outils.merge(s.objet().getId().toString(), s.quantite(), Integer::sum);
        return java.util.Map.copyOf(outils);
    }

    public static Map<String, Integer> outilsCollecte() {
        return quantitesCollecte(outilsMachines());
    }

    public static Map<String, Integer> reservationsCollecte() {
        return quantitesCollecte(reservationsArbre());
    }

    private static Map<String, Integer> quantitesCollecte(
            List<PlanRetrait.Stock<EmiStack>> stocks) {
        if (stocks.isEmpty()) return Map.of();
        var quantites = new java.util.HashMap<String, Integer>();
        for (var stock : stocks) {
            String cle = fr.assistantia.RechercheEmi.objetCollecte(stock.objet().getItemStack());
            if (!cle.isEmpty())
                quantites.merge(
                        cle, stock.quantite(), (a, b) -> (int) Math.min(1_000_000L, (long) a + b));
        }
        return Map.copyOf(quantites);
    }

    /** Réservations temporaires, distinctes de l'avancement réel et des acquisitions du scan. */
    public static java.util.Map<String, Integer> reservationsObjets() {
        var mc = Minecraft.getInstance();
        if (actif() == null
                || mc.level == null
                || connexion != mc.getConnection()
                || !dimension.equals(mc.level.dimension().location().toString()))
            return java.util.Map.of();
        java.util.Map<String, Integer> result = new java.util.HashMap<>();
        for (var lot : lots.actifs())
            for (var s : lot.suivi().restants()) {
                var item = s.objet().getItemStack();
                if (!item.isEmpty())
                    result.merge(
                            s.objet().getId().toString(),
                            s.quantite(),
                            (a, b) -> (int) Math.min(1_000_000L, (long) a + b));
            }
        return java.util.Map.copyOf(result);
    }

    static boolean estGT(EmiRecipe recette) {
        return recette.getClass()
                .getName()
                .equals("com.gregtechceu.gtceu.integration.emi.recipe.GTEmiRecipe");
    }

    private static boolean compatible(Object machine, EmiRecipe recipe) {
        return compatibilites
                .computeIfAbsent(machine, k -> new java.util.HashMap<>())
                .computeIfAbsent(recipe, r -> GregTechMachines.compatible(machine, r));
    }

    private static Object actif() {
        return CoffresArbreEmi.arbreActif();
    }

    private static List<PlanRetrait.Stock<EmiStack>> inventaire() {
        if (!fr.assistantia.InventaireJoueur.fabricationDisponible()) {
            inventaireCalcul = null;
            return List.of();
        }
        inventaireCalcul = convertirInventaire(fr.assistantia.InventaireJoueur.pilesFabrication());
        return inventaireCalcul.stock();
    }

    private static List<PlanRetrait.Stock<EmiStack>> inventairePhysique() {
        if (!fr.assistantia.InventaireJoueur.disponible()) {
            inventaireReceptions = null;
            return List.of();
        }
        inventaireReceptions = convertirInventaire(fr.assistantia.InventaireJoueur.piles());
        return inventaireReceptions.stock();
    }

    private static List<PlanRetrait.Stock<EmiStack>> inventairePorte() {
        inventairePoches = convertirInventaire(fr.assistantia.InventaireJoueur.pilesPortees());
        return inventairePoches.stock();
    }

    private static InventaireEmi convertirInventaire(List<ItemStack> piles) {
        // InventaireJoueur garde la même vue immuable tant que les piles restent identiques.
        if (inventaireCalcul != null && inventaireCalcul.piles() == piles) return inventaireCalcul;
        if (inventaireReceptions != null && inventaireReceptions.piles() == piles)
            return inventaireReceptions;
        if (inventairePoches != null && inventairePoches.piles() == piles) return inventairePoches;
        return new InventaireEmi(piles, List.copyOf(StockPersonnelEmi.convertir(piles)));
    }

    private static int compte(List<PlanRetrait.Stock<EmiStack>> stock, EmiStack objet) {
        return stock.stream()
                .filter(s -> s.objet().isEqual(objet))
                .mapToInt(PlanRetrait.Stock::quantite)
                .sum();
    }

    private static void envoyee(
            EmiRecipe recipe, int n, int demande, BlockPos position, Screen parent) {
        int id = lots.ajouter(recipe, n, position);
        actualiserArbre();
        if (id == 0 || demande <= n || !DeclarerFabricationEcran.demandeQuantite(recipe, demande))
            return;
        int surplus =
                OrdonnancementEmi.surplusDansLesPoches(
                        recipe, Math.min(demande - n, declarables(recipe)));
        if (surplus > 0 && DeclarerFabricationEcran.demandeQuantite(recipe, n + surplus))
            Minecraft.getInstance()
                    .setScreen(new DeclarerFabricationEcran(parent, recipe, n, n + surplus, id));
    }

    private static void actualiserArbre() {
        var mc = Minecraft.getInstance();
        Object current = actif();
        String dim = mc.level == null ? "" : mc.level.dimension().location().toString();
        boolean contexteChange = connexion != mc.getConnection() || !dim.equals(dimension);
        if (current != arbre || contexteChange) {
            affectations.clear();
            recetteSac = null;
            arbreSac = null;
            OrdonnancementEmi.invalider();
            EnvoiMachine.arreter();
            if (current == null || contexteChange) lots.vider();
            if (contexteChange) {
                entreesConnues.clear();
                entreesVersion++;
                outilsConnus = List.of();
                operationsOutils = null;
            }
            lots.oublierInterface();
            toutes = utiles = operationsUtiles = List.of();
            suivisNecessaires = java.util.Set.of();
            calculPrecedent = null;
            stockDiagnostic = null;
            coffresDiagnostic = List.of();
            lignesDiagnostic = null;
            problemeOrdre = "";
            choixExplicite = false;
            panneauAffiche = null;
            contextePlan = null;
            actualise = 0;
            prioritesLocales = java.util.Map.of();
            compatibilites.clear();
            if (current != null || connexion != mc.getConnection()) dernierTermine = false;
            operations = locales = List.of();
            machines = List.of();
            disposition = null;
            instantane = null;
            arbre = current;
            connexion = mc.getConnection();
            dimension = dim;
            choix = page = 0;
        }
        if (arbre == null
                || mc.player == null
                || mc.level == null
                || EnvoiMachine.occupe()
                || !fr.assistantia.InventaireJoueur.fabricationDisponible()) return;
        try {
            var vue = InstantaneArbreEmi.lire(arbre);
            if (instantane != vue) {
                compatibilites.clear();
                calculPrecedent = null;
                instantane = vue;
            }
            var cle =
                    new RevisionCouverture(
                            fr.assistantia.InventaireJoueur.revisionFabrication(),
                            lots.revision(),
                            fr.assistantia.CoffresConnus.revisionProches(),
                            fr.assistantia.CoffreTampon.revision(),
                            MoulesDisponibles.revisionReseau(),
                            CycleArbreEmi.credits(),
                            outilsMachines());
            if (cle.equals(calculPrecedent)) return;
            var couverture = StockFabricationEmi.pourMachines(inventaire());
            var plan = couverture.avecMoules(MoulesDisponibles.pourPlan(vue));
            var stock = plan.couverture();
            toutes = plan.operations(vue.machines(), vue.lots());
            operations = toutes.stream().filter(o -> estGT(o.recette())).toList();
            suivisNecessaires =
                    couverture.attendus().isEmpty()
                            ? java.util.Set.of()
                            : plan
                                    .operationsSansSortiesAttendues(vue.machines(), vue.lots())
                                    .stream()
                                    .map(PlanMachines.Operation::recette)
                                    .collect(java.util.stream.Collectors.toUnmodifiableSet());
            var horsPoches = new ArrayList<>(couverture.credits());
            horsPoches.addAll(couverture.attendus());
            var coffres = stockCoffres(vue, horsPoches);
            if (coffres.isEmpty()) utiles = toutes;
            else {
                stock.addAll(coffres);
                utiles = PlanMachines.calculer(vue.machines(), vue.lots(), stock);
            }
            operationsUtiles = utiles.stream().filter(o -> estGT(o.recette())).toList();
            calculPrecedent = cle;
            stockDiagnostic = couverture;
            coffresDiagnostic = List.copyOf(coffres);
            lignesDiagnostic = null;
            problemeOrdre = "";
        } catch (ReflectiveOperationException | RuntimeException e) {
            operations = toutes = utiles = operationsUtiles = List.of();
            suivisNecessaires = java.util.Set.of();
            calculPrecedent = null;
            problemeOrdre = "Arbre EMI invalide ou cyclique · choisis une autre branche.";
            if (!erreurSignalee) {
                com.mojang.logging.LogUtils.getLogger()
                        .warn("Assistant : étapes machines EMI indisponibles", e);
                erreurSignalee = true;
            }
        }
    }

    @SubscribeEvent
    public static void tick(TickEvent.ClientTickEvent event) {
        if (event.phase != TickEvent.Phase.END) return;
        var mc = Minecraft.getInstance();
        var finCircuit = ReglageCircuitMachine.actualiser();
        if (finCircuit != null) {
            statutCircuit = finCircuit;
            actualise = 0;
        }
        Object courant = actif();
        boolean panneau =
                affiche(mc.screen)
                        && !EnvoiMachine.occupe()
                        && (actualise == 0
                                || courant != arbre
                                || revisionStockPanneau != InventaireJoueur.revisionFabrication()
                                || contextePlan != null
                                        && contextePlan.revision()
                                                != InstantaneArbreEmi.revisionStructureProduction()
                                || System.nanoTime() - actualise >= INTERVALLE_PANNEAU);
        boolean revoirArbre = ++ticks % 10 == 0;
        if (courant != arbre || revoirArbre && !panneau) actualiserArbre();
        lots.actualiser();
        if (panneau) actualiserInterface();
        AnalyseRecette.tick(); // onglet Recette : calcul incrémental borné, jamais pendant le rendu
        if (ticks % 100 == 0) compatibilites.clear();
        // Contours rouges et rangs seulement pendant le repérage : effacés dès son arrêt, relevés
        // dès son activation, puis toutes les deux secondes.
        boolean demarrage = !surlignage;
        surlignage = CoffresArbreEmi.scanActif();
        if (!surlignage) {
            machines = List.of();
            return;
        }
        if (ticks % 40 != 0 && !demarrage) return;
        // Seules les machines encore utiles brillent : rien quand les coffres ont déjà le résultat.
        var utilesGT = operationsUtiles;
        if (arbre == null || mc.level == null || mc.player == null || utilesGT.isEmpty()) {
            machines = List.of();
            return;
        }
        List<BlockPos> trouvées = new ArrayList<>();
        BlockPos joueur = mc.player.blockPosition();
        for (int x = (joueur.getX() >> 4) - 3; x <= (joueur.getX() >> 4) + 3; x++)
            for (int z = (joueur.getZ() >> 4) - 3; z <= (joueur.getZ() >> 4) + 3; z++) {
                var chunk = mc.level.getChunkSource().getChunk(x, z, ChunkStatus.FULL, false);
                if (chunk == null) continue;
                for (var be : chunk.getBlockEntities().values()) {
                    if (be.getBlockPos().distSqr(joueur) > 48 * 48) continue;
                    Object machine = GregTechMachines.machine(be);
                    if (machine != null
                            && utilesGT.stream().anyMatch(o -> compatible(machine, o.recette())))
                        trouvées.add(be.getBlockPos().immutable());
                }
            }
        machines = List.copyOf(trouvées);
    }

    @SubscribeEvent
    public static void monde(RenderLevelStageEvent event) {
        if (event.getStage() != RenderLevelStageEvent.Stage.AFTER_TRANSLUCENT_BLOCKS
                || !surlignage
                || machines.isEmpty()
                || actif() == null) return;
        var mc = Minecraft.getInstance();
        if (mc.level == null) return;
        var buffers = mc.renderBuffers().bufferSource();
        var lignes = buffers.getBuffer(Lignes.TRAVERSANTES);
        var camera = event.getCamera().getPosition();
        for (var pos : machines)
            if (mc.level.hasChunkAt(pos) && !mc.level.getBlockState(pos).isAir())
                LevelRenderer.renderLineBox(
                        event.getPoseStack(),
                        lignes,
                        new AABB(pos).inflate(.006).move(-camera.x, -camera.y, -camera.z),
                        1f,
                        .12f,
                        .12f,
                        .95f);
        // Rangs déjà calculés pendant le tick, tracés avec les mêmes lignes que les contours.
        ReperesRecette.dessiner(event, lignes);
        buffers.endBatch(Lignes.TRAVERSANTES);
    }

    @SubscribeEvent
    public static void init(ScreenEvent.Init.Post event) {
        if (!(event.getScreen() instanceof AbstractContainerScreen<?> s)
                || !GregTechMachines.estMachine(s.getMenu())) return;
        // Une recette EMI garde la machine en arrière-plan. Restaurer sa sélection au retour
        // comme lors d'un redimensionnement, au lieu de revenir au premier produit.
        boolean retour = ecran == s;
        if (!retour) {
            locales = List.of();
            choixExplicite = false;
            panneauAffiche = null;
            choix = page = 0;
            EnvoiMachine.effacerStatut();
            statutCircuit = "";
        }
        ecran = s;
        disposition = null;
        plan = null;
        commandeCircuit = null;
        contextePlan = null;
        actualise = 0;
    }

    /** Déconnexion : l'écran de machine, son plan et sa commande de circuit sont oubliés. */
    public static void oublierMonde() {
        ecran = null;
        plan = null;
        commandeCircuit = null;
    }

    private static boolean affiche(Screen s) {
        var player = Minecraft.getInstance().player;
        return s == ecran
                && ecran != null
                && player != null
                && player.containerMenu == ecran.getMenu();
    }

    private static PlanMachines.Operation<EmiRecipe> selection() {
        return locales.isEmpty() ? null : locales.get(Math.min(choix, locales.size() - 1));
    }

    private static void actualiserInterface() {
        if (ecran == null || EnvoiMachine.occupe()) return;
        contextePlan = null;
        commandeCircuit = null;
        actualiserArbre();
        actualise = System.nanoTime();
        revisionStockPanneau = InventaireJoueur.revisionFabrication();
        try {
            var ui = GregTechMachines.ouvrir(ecran.getMenu());
            if (ui == null) {
                disposition = null;
                return;
            }
            retenirEntrees(ui);
            if (instantane == null) return;
            var precedent = selection();
            List<PlanMachines.Operation<EmiRecipe>> visibles =
                    new ArrayList<>(
                            operations.stream()
                                    .filter(
                                            o ->
                                                    GregTechMachines.compatible(
                                                            ui.machine(), o.recette()))
                                    .toList());
            var ordre = OrdonnancementEmi.calculer(instantane, visibles, ecran);
            var priorites =
                    new java.util.LinkedHashMap<EmiRecipe, OrdreMachines.Ligne<EmiRecipe>>();
            for (var ligne : ordre.lignes()) priorites.put(ligne.operation().recette(), ligne);
            prioritesLocales = java.util.Map.copyOf(priorites);
            visibles = new ArrayList<>();
            for (var ligne : ordre.lignes())
                if (ligne.groupe().ordinal() < 2) visibles.add(ligne.operation());
            for (var lot : lots.actifs())
                if (lot.ici(ui.position())
                        && lot.suivi().annulable()
                        && suivisNecessaires.contains(lot.recette())
                        && priorites.keySet().stream().noneMatch(r -> r == lot.recette())
                        && visibles.stream().noneMatch(o -> o.recette() == lot.recette()))
                    visibles.add(new PlanMachines.Operation<>(lot.recette(), 0));
            for (var ligne : ordre.lignes())
                if (ligne.groupe().ordinal() >= 2) visibles.add(ligne.operation());
            locales = List.copyOf(visibles);
            choix = 0;
            boolean conserve = false;
            if (choixExplicite && precedent != null)
                for (int i = 0; i < locales.size(); i++)
                    if (locales.get(i).recette() == precedent.recette()) {
                        choix = i;
                        conserve = true;
                        break;
                    }
            if (!conserve) choixExplicite = false;
            var selected = selection();
            if (selected == null) {
                disposition = null;
                plan = null;
                return;
            }
            retenirPoste(ui, selected.recette());
            plan =
                    selected.fois() == 0
                            ? null
                            : EnvoiMachine.preparer(ecran, selected.recette(), selected.fois());
            if (circuitARegler(selected.recette()))
                commandeCircuit =
                        ReglageCircuitMachine.preparer(ecran.getMenu(), ui, selected.recette());
            disposition = PanneauMachineEmi.disposer(ecran, locales.size());
            page = Math.min(page, (locales.size() - 1) / disposition.parPage());
            if (choixExplicite
                    && (choix < page * disposition.parPage()
                            || choix >= (page + 1) * disposition.parPage()))
                page = choix / disposition.parPage();
            contextePlan =
                    new ContextePanneau(
                            arbre,
                            InstantaneArbreEmi.revisionStructureProduction(),
                            instantane.lots(),
                            contexteSelection());
        } catch (ReflectiveOperationException | RuntimeException e) {
            // Un panneau indisponible ne doit jamais interrompre le rendu du jeu entier.
            disposition = null;
            plan = null;
            locales = List.of();
            if (!erreurInterfaceSignalee) {
                com.mojang.logging.LogUtils.getLogger()
                        .warn("Assistant : panneau machine indisponible", e);
                erreurInterfaceSignalee = true;
            }
        }
    }

    private static boolean planAffichable(Screen screen) {
        return affiche(screen)
                && disposition != null
                && contextePlan != null
                && contextePlan.arbre() == actif()
                && contextePlan.revision() == InstantaneArbreEmi.revisionStructureProduction();
    }

    public static Zone zoneEmi(Screen screen) {
        return planAffichable(screen) ? disposition.cadre() : null;
    }

    @SubscribeEvent
    public static void rendu(ScreenEvent.Render.Post event) {
        var selected = selection();
        if (!planAffichable(event.getScreen()) || selected == null) {
            panneauAffiche = null;
            return;
        }
        boolean reglage = ReglageCircuitMachine.enCours();
        boolean occupe = reglage || EnvoiMachine.occupe();
        boolean circuit = reglage || circuitARegler(selected.recette());
        boolean synchronise = InventaireJoueur.synchronise();
        boolean actionActive =
                !occupe
                        && (circuit
                                ? commandeCircuit != null
                                : synchronise && plan != null && plan.possible());
        var panneau =
                new PanneauAffiche(
                        contextePlan,
                        disposition,
                        locales,
                        page,
                        selected.recette(),
                        circuit,
                        actionActive);
        panneauAffiche = panneau;
        String statut = EnvoiMachine.statut();
        if (reglage) statut = "Réglage du circuit…";
        else if (statut.isEmpty()) statut = statutCircuit.isEmpty() ? problemeOrdre : statutCircuit;
        PanneauMachineEmi.afficher(
                event,
                new PanneauMachineEmi.Vue(
                        panneau.disposition(),
                        panneau.operations(),
                        choix,
                        panneau.page(),
                        plan,
                        etatSelection(),
                        selected.fois() == 0 ? quantiteSelection() : "",
                        statut,
                        occupe,
                        panneau.circuit(),
                        panneau.actionActive(),
                        declarables(selected.recette()) > 0,
                        synchronise,
                        prioritesLocales));
    }

    private static String quantiteSelection() {
        var op = selection();
        int recu = 0, total = 0;
        for (var lot : lots.actifs())
            if (op != null && lot.recette() == op.recette() && lot.suivi().annulable()) {
                recu += lot.suivi().totalRecu();
                total += lot.suivi().total();
            }
        return recu + "/" + total;
    }

    private static boolean circuitARegler(EmiRecipe recette) {
        var selection = selection();
        return selection != null
                && selection.recette() == recette
                && plan != null
                && plan.probleme().startsWith("Circuit machine");
    }

    private static String etatSelection() {
        var op = selection();
        if (op == null) return "À collecter";
        if (op.fois() > 0) {
            if (circuitARegler(op.recette())) return "Circuit à régler";
            var priorite = prioritesLocales.get(op.recette());
            if (priorite != null) {
                if (priorite.conflit() && plan != null && plan.possible()) return "Autre priorité";
                return etat(priorite);
            }
            return "Stock inconnu";
        }
        return lots.actifs().stream()
                .filter(l -> l.recette() == op.recette() && l.suivi().annulable())
                .map(l -> l.suivi().etat().texte)
                .findFirst()
                .orElse("Terminé");
    }

    private static boolean surPanneau(Screen screen, PanneauAffiche panneau, double x, double y) {
        return affiche(screen)
                && disposition != null
                && panneau != null
                && panneau.disposition().cadre().contient(x, y);
    }

    @SubscribeEvent(priority = EventPriority.HIGHEST)
    public static void clic(ScreenEvent.MouseButtonPressed.Pre event) {
        var panneau = panneauAffiche;
        if (!surPanneau(event.getScreen(), panneau, event.getMouseX(), event.getMouseY())) return;
        // Ni la machine ni EMI ne prennent ce clic, ni son relâchement, même hors du panneau.
        fr.assistantia.RelachementSouris.consommer(event);
        int bouton = event.getButton();
        if (bouton != 0 && bouton != 1 || EnvoiMachine.occupe() || ReglageCircuitMachine.enCours())
            return;
        var d = panneau.disposition();
        double x = event.getMouseX(), y = event.getMouseY();
        EmiRecipe produit = null;
        for (int rang = 0; rang < d.parPage(); rang++) {
            int i = panneau.page() * d.parPage() + rang;
            if (i < panneau.operations().size() && d.icone(rang).contient(x, y)) {
                produit = panneau.operations().get(i).recette();
                break;
            }
        }
        if (bouton == 1) {
            // Clic droit sur un produit : sa recette dans EMI ; Échap revient avec ce choix.
            if (produit != null && selectionnerAffichee(panneau.contexte(), produit)) {
                actualise = 0;
                PanneauAssistant.son();
                dev.emi.emi.api.EmiApi.displayRecipe(produit);
            }
            return;
        }
        if (d.prendre().contient(x, y)) {
            if (!panneau.actionActive()) return;
            if (!panneau.circuit() && !InventaireJoueur.synchronise()) return;
            if (!selectionnerAffichee(panneau.contexte(), panneau.recette())) return;
            var op = selection();
            if (panneau.circuit()) {
                if (op != null && circuitARegler(op.recette())) reglerCircuit(op.recette());
                return;
            }
            var envoi = plan;
            if (op != null && envoi != null && envoi.possible()) {
                statutCircuit = "";
                PanneauAssistant.son();
                try {
                    var ui = GregTechMachines.ouvrir(ecran.getMenu());
                    if (ui != null)
                        EnvoiMachine.lancer(
                                ecran,
                                envoi,
                                () ->
                                        envoyee(
                                                op.recette(),
                                                envoi.fois(),
                                                op.fois(),
                                                ui.position(),
                                                ecran),
                                cycles -> lots.ajouter(op.recette(), cycles, ui.position()));
                } catch (ReflectiveOperationException ex) {
                    actualise = 0;
                }
            }
        } else if (d.tout().contient(x, y)) {
            if (!selectionnerAffichee(panneau.contexte(), panneau.recette())) return;
            var op = selection();
            if (op != null && op.fois() > 0 && declarables(op.recette()) > 0) {
                PanneauAssistant.son();
                DeclarerFabricationEcran.ouvrir(ecran, op.recette());
            }
        } else if (d.pages() && d.precedent().contient(x, y))
            page = Math.max(0, panneau.page() - 1);
        else if (d.pages() && d.suivant().contient(x, y))
            page = Math.min((panneau.operations().size() - 1) / d.parPage(), panneau.page() + 1);
        else if (produit != null && selectionnerAffichee(panneau.contexte(), produit)) {
            // Clic gauche : la recette d'Envoyer et d'En cours change, sans quitter la machine.
            actualise = 0;
            PanneauAssistant.son();
        }
    }

    private static void reglerCircuit(EmiRecipe recette) {
        try {
            var menu = ecran.getMenu();
            var commande =
                    ReglageCircuitMachine.preparer(menu, GregTechMachines.ouvrir(menu), recette);
            if (commande == null) return;
            ReglageCircuitMachine.lancer(ecran, commande);
            statutCircuit = "";
            PanneauAssistant.son();
        } catch (ReflectiveOperationException | RuntimeException error) {
            statutCircuit = "Réglage du circuit indisponible. Utilise la configuration GregTech.";
        }
        actualise = 0;
    }

    /** Le clic désigne la recette rendue, même si les priorités ont changé entre deux ticks. */
    private static boolean selectionnerAffichee(ContextePanneau contexte, EmiRecipe recette) {
        var mc = Minecraft.getInstance();
        if (recette == null
                || contexte.arbre() != actif()
                || contexte.revision() != InstantaneArbreEmi.revisionStructureProduction()
                || !quantiteAfficheeValide(contexte)
                || !contexte.navigation().equals(contexteSelection())
                || mc.player == null
                || ecran == null
                || mc.player.containerMenu != ecran.getMenu()) {
            problemeOrdre = "Contexte modifié · attends le nouvel affichage.";
            return false;
        }
        actualiserInterface();
        for (int i = 0; i < locales.size(); i++)
            if (locales.get(i).recette() == recette) {
                choix = i;
                choixExplicite = true;
                choisirSac(recette);
                var operation = locales.get(i);
                plan =
                        operation.fois() > 0
                                ? EnvoiMachine.preparer(ecran, recette, operation.fois())
                                : null;
                return true;
            }
        problemeOrdre = "Recette modifiée · attends le nouvel affichage.";
        return false;
    }

    private static boolean quantiteAfficheeValide(ContextePanneau contexte) {
        try {
            var affiche = contexte.arbre();
            return affiche.getClass().getField("batches").getLong(affiche) == contexte.lots();
        } catch (ReflectiveOperationException | RuntimeException error) {
            return false;
        }
    }

    // Pas d'annulation du relâchement selon sa position : RelachementSouris retient celui des clics
    // pris par le panneau, et un glisser commencé dans la machine (widget GT) doit s'y terminer.

    @SubscribeEvent(priority = EventPriority.HIGHEST)
    public static void molette(ScreenEvent.MouseScrolled.Pre event) {
        if (!surPanneau(event.getScreen(), panneauAffiche, event.getMouseX(), event.getMouseY()))
            return;
        event.setCanceled(true);
        if (!EnvoiMachine.occupe() && !ReglageCircuitMachine.enCours())
            page =
                    Math.max(
                            0,
                            Math.min(
                                    (locales.size() - 1) / disposition.parPage(),
                                    page + (event.getScrollDelta() > 0 ? -1 : 1)));
    }
}
