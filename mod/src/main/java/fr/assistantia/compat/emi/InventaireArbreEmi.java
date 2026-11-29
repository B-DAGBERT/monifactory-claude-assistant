package fr.assistantia.compat.emi;

import dev.emi.emi.api.recipe.EmiPlayerInventory;
import dev.emi.emi.api.stack.EmiStack;
import fr.assistantia.CoffreTampon;
import fr.assistantia.CoffresConnus;
import fr.assistantia.InventaireJoueur;
import fr.assistantia.PlanRetrait;
import fr.assistantia.PlanMachines;
import fr.assistantia.SacsFabrication;
import java.util.*;
import net.minecraft.client.Minecraft;
import net.minecraft.world.inventory.CraftingContainer;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.material.Fluid;
import net.minecraftforge.fluids.FluidUtil;
import net.minecraftforge.event.TickEvent;
import net.minecraftforge.eventbus.api.SubscribeEvent;

/**
 * Stock de calcul de l'arbre uniquement. Les remplisseurs et transferts gardent leurs vraies cases.
 */
public final class InventaireArbreEmi {
    private record Sources(
            InstantaneArbreEmi arbre,
            Object niveau,
            Object connexion,
            long inventaire,
            long tampon,
            long coffres,
            long moulesMe,
            long lots,
            List<PlanRetrait.Stock<ItemStack>> reseau,
            List<PlanRetrait.Stock<EmiStack>> fluidesMe,
            List<PlanRetrait.Stock<ItemStack>> credits,
            List<PlanRetrait.Stock<EmiStack>> outils) {}

    private static Sources precedent;
    private static List<ItemStack> grillePrecedente = List.of();
    private static Object ecran;
    private static int ticks;
    private static boolean erreurSignalee;
    private static final PlisFabricationEmi PLIS = new PlisFabricationEmi();
    private static final Map<EmiPlayerInventory, EmiPlayerInventory> ORIGINES = new WeakHashMap<>();

    public static void invalider() {
        precedent = null;
        ticks = 9;
    }

    public static EmiPlayerInventory completer(EmiPlayerInventory natif) {
        return completer(natif, null);
    }

    private static EmiPlayerInventory completer(
            EmiPlayerInventory natif, InstantaneArbreEmi arbre) {
        // Le mixin des favoris peut repasser sur une vue déjà enrichie : repartir de sa source.
        natif = ORIGINES.getOrDefault(natif, natif);
        var mc = Minecraft.getInstance();
        if (mc.player == null || !InventaireJoueur.fabricationDisponible()) return natif;
        var stock =
                StockFabricationEmi.courant(
                        stocksPersonnels(), TerminalMe.stock(), TerminalMe.stockFluides());
        var resultat = new EmiPlayerInventory(List.of());
        resultat.inventory.clear();
        ajouter(resultat, stock.personnel());
        var reservations = stock.virtuels();
        boolean avecSacs = SacsFabrication.actif();
        if (avecSacs
                && InventaireJoueur.sacsFabrication().isEmpty()
                && stock.reseau().isEmpty()
                && stock.tampon().isEmpty()
                && reservations.isEmpty()
                && resultat.inventory.values().stream()
                        .noneMatch(pile -> pile.getKey() instanceof Fluid))
            return separerVariantes(natif, resultat);
        // Un handler natif peut inclure des cases du sac ouvert sans indiquer leur origine.
        if (avecSacs)
            for (var pile : natif.inventory.values())
                if (pile.getKey() instanceof Fluid) {
                    var copie = ComparaisonEmi.pourInventaire(pile);
                    resultat.inventory.merge(
                            copie, copie, (a, b) -> a.getAmount() >= b.getAmount() ? a : b);
                }
        ajouter(resultat, stock.tampon());
        ajouter(resultat, stock.reseau());
        ajouter(resultat, reservations);
        if (arbre != null) reserverContenants(resultat, arbre, stock.couverture());
        ORIGINES.put(resultat, natif);
        return resultat;
    }

    /** Le bilan de l'arbre peut couvrir un moule qu'il faut encore aller chercher. */
    public static EmiPlayerInventory completerArbre(EmiPlayerInventory natif) {
        var arbre = CoffresArbreEmi.arbreActif();
        if (arbre == null || !InventaireJoueur.fabricationDisponible()) return completer(natif);
        try {
            var vue = InstantaneArbreEmi.lire(arbre);
            var stock = completer(natif, vue);
            var moules = MoulesDisponibles.pourPlan(vue);
            if (moules.isEmpty()) return stock;
            var resultat = new EmiPlayerInventory(List.of());
            resultat.inventory.clear();
            resultat.inventory.putAll(stock.inventory);
            for (var moule : moules) {
                var pile = moule.objet().copy().setAmount(moule.quantite());
                resultat.inventory.merge(
                        pile, pile, (a, b) -> a.getAmount() >= b.getAmount() ? a : b);
            }
            return resultat;
        } catch (ReflectiveOperationException | RuntimeException e) {
            return completer(natif);
        }
    }

    private static void reserverContenants(
            EmiPlayerInventory inventaire,
            InstantaneArbreEmi arbre,
            List<PlanRetrait.Stock<EmiStack>> stocks) {
        if (arbre.fluides().isEmpty() || arbre.variantes().isEmpty()) return;
        var liquides = new IdentityHashMap<PlanRetrait.Contenant, EmiStack>();
        var objets = new IdentityHashMap<PlanRetrait.Contenant, EmiStack>();
        for (var stock : stocks)
            if (stock.liquide()) liquides.put(stock.contenant(), stock.objet());
            else if (stock.contenant() != null) objets.put(stock.contenant(), stock.objet());
        if (liquides.isEmpty()) return;
        var utilisations = PlanMachines.utilisations(arbre.machines(), arbre.lots(), stocks);
        for (int i = 0; i < stocks.size(); i++) {
            var stock = stocks.get(i);
            if (stock.contenant() == null || utilisations[i] == 0) continue;
            int unitaire = stock.contenant().volumeUnitaire();
            var autre =
                    stock.liquide()
                            ? objets.get(stock.contenant())
                            : liquides.get(stock.contenant());
            var cle = ComparaisonEmi.pourInventaire(autre);
            long retire =
                    stock.liquide()
                            ? (utilisations[i] + unitaire - 1L) / unitaire
                            : (long) utilisations[i] * unitaire;
            inventaire.inventory.computeIfPresent(
                    cle,
                    (k, pile) ->
                            pile.getAmount() <= retire
                                    ? null
                                    : pile.copy().setAmount(pile.getAmount() - retire));
        }
    }

    /** Un handler EMI peut agréger A et B sous le seul NBT de la première pile. */
    private static EmiPlayerInventory separerVariantes(
            EmiPlayerInventory natif, EmiPlayerInventory physiques) {
        if (physiques.inventory.values().stream().noneMatch(p -> p.getNbt() != null)) return natif;
        var variantes = new HashMap<Object, List<EmiStack>>();
        for (var pile : physiques.inventory.values())
            variantes.computeIfAbsent(pile.getKey(), k -> new ArrayList<>()).add(pile);
        variantes.values().removeIf(piles -> piles.size() < 2);
        if (variantes.isEmpty()) return natif;

        var uniques = new HashMap<Object, EmiStack>();
        for (var pile : natif.inventory.values()) {
            var cle = pile.getKey();
            if (variantes.containsKey(cle) && uniques.putIfAbsent(cle, pile) != null)
                variantes.remove(cle);
        }
        EmiPlayerInventory corrige = null;
        for (var groupe : variantes.entrySet()) {
            var pile = uniques.get(groupe.getKey());
            var exactes = groupe.getValue();
            // Le handler peut exposer moins de cases que le joueur. Un surplus déjà fusionné
            // n'indique pas son NBT : seules les quantités physiques sont alors répartissables.
            if (pile == null
                    || !physiques.inventory.containsKey(pile)
                    || pile.getAmount() < exactes.stream().mapToLong(EmiStack::getAmount).sum())
                continue;
            if (corrige == null) {
                corrige = new EmiPlayerInventory(List.of());
                corrige.inventory.clear();
                corrige.inventory.putAll(natif.inventory);
            }
            corrige.inventory.remove(pile);
            for (var exacte : exactes) corrige.inventory.put(exacte, exacte);
        }
        if (corrige == null) return natif;
        ORIGINES.put(corrige, natif);
        return corrige;
    }

    static EmiPlayerInventory personnel() {
        return composer(InventaireJoueur.pilesFabrication(), grilles());
    }

    static List<PlanRetrait.Stock<EmiStack>> stocksPersonnels() {
        return stocksPersonnels(grilles());
    }

    private static List<PlanRetrait.Stock<EmiStack>> stocksPersonnels(List<ItemStack> grille) {
        var resultat = StockPersonnelEmi.convertir(InventaireJoueur.pilesFabrication());
        for (var pile : grille) StockPersonnelEmi.ajouter(resultat, pile, true);
        return resultat;
    }

    private static List<ItemStack> grilles() {
        var grilles = new ArrayList<ItemStack>();
        Set<CraftingContainer> vues = Collections.newSetFromMap(new IdentityHashMap<>());
        for (var slot : Minecraft.getInstance().player.containerMenu.slots)
            if (slot.container instanceof CraftingContainer grille && vues.add(grille))
                for (int i = 0; i < grille.getContainerSize(); i++) grilles.add(grille.getItem(i));
        return grilles;
    }

    static List<PlanRetrait.Stock<EmiStack>> physiques(EmiPlayerInventory personnels) {
        return personnels.inventory.values().stream()
                .map(
                        s ->
                                new PlanRetrait.Stock<>(
                                        s, (int) Math.min(1_000_000L, s.getAmount()), true))
                .toList();
    }

    public static EmiPlayerInventory composer(List<ItemStack> personnels, List<ItemStack> grilles) {
        var resultat = new EmiPlayerInventory(List.of());
        // Le constructeur peut ajouter le curseur : il figure déjà dans la vue personnelle.
        resultat.inventory.clear();
        for (var source : List.of(personnels, grilles))
            for (var item : source) {
                if (item.isEmpty()) continue;
                ajouter(resultat, EmiStack.of(item.copy()));
                // Forge simule la vidange d'une copie d'un seul contenant.
                FluidUtil.getFluidContained(item)
                        .ifPresent(
                                fluide ->
                                        ajouter(
                                                resultat,
                                                EmiStack.of(
                                                        fluide.getFluid(),
                                                        fluide.getTag(),
                                                        (long) fluide.getAmount()
                                                                * item.getCount())));
            }
        return resultat;
    }

    private static void ajouter(EmiPlayerInventory stock, EmiStack pile) {
        var cle = ComparaisonEmi.pourInventaire(pile);
        stock.inventory.merge(
                cle, cle, (a, b) -> a.copy().setAmount(a.getAmount() + b.getAmount()));
    }

    private static void ajouter(
            EmiPlayerInventory inventaire, List<PlanRetrait.Stock<EmiStack>> stocks) {
        for (var stock : stocks)
            if (stock.quantite() > 0)
                ajouter(inventaire, stock.objet().copy().setAmount(stock.quantite()));
    }

    private static boolean memeGrille(List<ItemStack> grille) {
        if (grille.size() != grillePrecedente.size()) return false;
        for (int i = 0; i < grille.size(); i++)
            if (!ItemStack.matches(grille.get(i), grillePrecedente.get(i))) return false;
        return true;
    }

    @SubscribeEvent
    public static void tick(TickEvent.ClientTickEvent event) {
        if (event.phase != TickEvent.Phase.END || ++ticks % 10 != 0) return;
        var mc = Minecraft.getInstance();
        Object arbre = CoffresArbreEmi.arbreActif();
        try {
            if (mc.player == null || mc.level == null || arbre == null) {
                PLIS.actualiser(null, List.of(), List.of());
                precedent = null;
                grillePrecedente = List.of();
                ecran = null;
                return;
            }
            if (!InventaireJoueur.fabricationDisponible()) return;
            var instantane = InstantaneArbreEmi.lire(arbre);
            var reseau = TerminalMe.stock();
            var fluidesMe = TerminalMe.stockFluides();
            var sources =
                    new Sources(
                            instantane,
                            mc.level,
                            mc.getConnection(),
                            InventaireJoueur.revisionFabrication(),
                            CoffreTampon.revision(),
                            CoffresConnus.revisionProches(),
                            MoulesDisponibles.revisionReseau(),
                            MachinesEmi.revisionLotsProduction(),
                            reseau,
                            fluidesMe,
                            CycleArbreEmi.credits(),
                            MachinesEmi.outilsInstalles());
            var grille = grilles();
            boolean modifie = !sources.equals(precedent) || !memeGrille(grille);
            boolean plisChanges;
            if (modifie) {
                var stock =
                        StockFabricationEmi.courant(stocksPersonnels(grille), reseau, fluidesMe);
                var aRecuperer = new ArrayList<>(stock.virtuels());
                aRecuperer.addAll(MoulesDisponibles.pourPlan(instantane));
                plisChanges = PLIS.actualiser(arbre, stock.physiques(), aRecuperer);
                grillePrecedente = grille.stream().map(ItemStack::copy).toList();
            } else {
                plisChanges = PLIS.surveiller();
            }
            if (!modifie && !plisChanges && ecran == mc.screen) return;
            // EMI n'invalide pas toujours sa liste lorsque seul le contenu du sac a changé.
            Class.forName("dev.emi.emi.runtime.EmiFavorites")
                    .getMethod("updateSynthetic", EmiPlayerInventory.class)
                    .invoke(null, completer(EmiPlayerInventory.of(mc.player)));
            var type = Class.forName("dev.emi.emi.config.SidebarType");
            Class.forName("dev.emi.emi.screen.EmiScreenManager")
                    .getMethod("repopulatePanels", type)
                    .invoke(null, type.getField("CRAFTABLES").get(null));
            if (mc.screen != null
                    && mc.screen.getClass().getName().equals("dev.emi.emi.screen.BoMScreen"))
                mc.screen.getClass().getMethod("recalculateTree").invoke(mc.screen);
            precedent = sources;
            ecran = mc.screen;
        } catch (ReflectiveOperationException | RuntimeException e) {
            if (!erreurSignalee) {
                com.mojang.logging.LogUtils.getLogger()
                        .warn(
                                "Assistant : inventaire et fabrications dans l'arbre EMI indisponibles",
                                e);
                erreurSignalee = true;
            }
        }
    }
}
