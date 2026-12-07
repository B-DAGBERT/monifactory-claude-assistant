package fr.assistantia;

import static fr.assistantia.ApiIndicateurs.*;
import static fr.assistantia.ReglagesVisuels.Option.*;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.*;
import java.util.function.Predicate;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.network.chat.Component;
import net.minecraft.network.chat.contents.TranslatableContents;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.block.entity.BlockEntity;

final class IndicateursMachines {
    private static Class<?> gt(String suffixe) {
        return type("com.gregtechceu.gtceu." + suffixe);
    }

    private static final Class<?> BLOC = gt("api.machine.IMachineBlockEntity"),
            MACHINE = gt("api.machine.MetaMachine"),
            RECETTES = gt("api.machine.feature.IRecipeLogicMachine"),
            LOGIQUE = gt("api.machine.trait.RecipeLogic"),
            CONTROLLER = gt("api.machine.feature.multiblock.IMultiController"),
            HATCH = gt("common.machine.multiblock.part.EnergyHatchPartMachine"),
            GENERATEUR = gt("api.machine.SimpleGeneratorMachine"),
            ENERGIE = gt("api.capability.IEnergyContainer"),
            CAPACITE = gt("api.machine.multiblock.PartAbility");
    private static final Method META = methode(BLOC, "getMetaMachine"),
            DEFINITION = methode(MACHINE, "getDefinition"),
            BLOC_DEFINITION = methode(gt("api.machine.MachineDefinition"), "getBlock"),
            APPLICABLE =
                    methode(CAPACITE, "isApplicable", net.minecraft.world.level.block.Block.class),
            POSITION = methode(MACHINE, "getPos"),
            FACE = methode(MACHINE, "getFrontFacing"),
            AUTORISE =
                    methode(
                            gt("common.machine.owner.MachineOwner"),
                            "canOpenOwnerMachine",
                            Player.class,
                            MACHINE),
            FORME = methode(CONTROLLER, "isFormed"),
            PARTIES = methode(CONTROLLER, "getParts"),
            TENSION_IN = methode(ENERGIE, "getInputVoltage"),
            IN = methode(ENERGIE, "getInputAmperage"),
            TENSION_OUT = methode(ENERGIE, "getOutputVoltage"),
            LOG = methode(RECETTES, "getRecipeLogic"),
            STATUT = methode(LOGIQUE, "getStatus"),
            ATTENTE = methode(LOGIQUE, "getWaitingReason"),
            ECHECS = methode(LOGIQUE, "getFailureReasonMap"),
            RECETTE = methode(LOGIQUE, "getLastRecipe"),
            COPIE = methode(gt("api.recipe.GTRecipe"), "copy"),
            TEST_TICK =
                    methode(
                            gt("api.recipe.RecipeHelper"),
                            "matchTickRecipe",
                            gt("api.capability.recipe.IRecipeCapabilityHolder"),
                            gt("api.recipe.GTRecipe")),
            RAISON = methode(gt("api.recipe.ActionResult"), "reason"),
            TYPE_RECETTE = methode(RECETTES, "getRecipeType"),
            MAX_OUT =
                    methode(
                            gt("api.recipe.GTRecipeType"),
                            "getMaxOutputs",
                            gt("api.capability.recipe.RecipeCapability"));
    private static final Field
            STOCK_UNITAIRE = champ(gt("api.machine.TieredEnergyMachine"), "energyContainer"),
            STOCK_HATCH = champ(HATCH, "energyContainer");

    private static Field champ(Class<?> c, String nom) {
        try {
            return c == null ? null : c.getField(nom);
        } catch (ReflectiveOperationException e) {
            return null;
        }
    }

    private static Object constante(Class<?> c, String nom) {
        var f = champ(c, nom);
        try {
            return f == null ? null : f.get(null);
        } catch (ReflectiveOperationException e) {
            return null;
        }
    }

    private static final Object HATCH_ENTREE = constante(CAPACITE, "INPUT_ENERGY"),
            HATCH_SORTIE = constante(CAPACITE, "OUTPUT_ENERGY");
    private static final Object EU =
            constante(gt("api.capability.recipe.EURecipeCapability"), "CAP");
    private static final long[] VOLTAGES = (long[]) constante(gt("api.GTValues"), "V");
    private static final String[] TIERS = (String[]) constante(gt("api.GTValues"), "VN");

    record Compte(Object controller, long tension, long total, long tick) {}

    static String tier(long tension) {
        if (VOLTAGES != null && TIERS != null)
            for (int i = 0; i < Math.min(VOLTAGES.length, TIERS.length); i++)
                if (tension == VOLTAGES[i]) return TIERS[i];
        return "?";
    }

    static String amperes(double mesure) {
        if (mesure > 0 && mesure < 0.01) return "<0,01";
        return java.math.BigDecimal.valueOf(mesure)
                .setScale(2, java.math.RoundingMode.HALF_UP)
                .stripTrailingZeros()
                .toPlainString()
                .replace('.', ',');
    }

    static boolean accepte(BlockEntity b) {
        return est(b, BLOC);
    }

    private static boolean proprietaireAutorise(Player joueur, Object machine) {
        try {
            return Boolean.TRUE.equals(lire(AUTORISE, null, joueur, machine));
        } catch (ReflectiveOperationException | RuntimeException | LinkageError indisponible) {
            return false;
        }
    }

    static void relever(
            BlockEntity b,
            Player joueur,
            Predicate<BlockPos> autorise,
            Set<ReglagesVisuels.Option> options,
            List<RepereBloc> reperes,
            Map<Object, Compte> precedent,
            Map<Object, Compte> suivant)
            throws ReflectiveOperationException {
        Object machine = lire(META, b);
        if (!est(machine, RECETTES) || !proprietaireAutorise(joueur, machine)) return;
        boolean multi = est(machine, CONTROLLER);
        if (multi && !Boolean.TRUE.equals(lire(FORME, machine))) return;
        Direction face = (Direction) lire(FACE, machine);
        if (options.contains(BATTERIE) || options.contains(SORTIE)) {
            for (var alerte : alertes(machine, lire(LOG, machine)))
                if (options.contains(alerte))
                    reperes.add(RepereBloc.face(b, face, alerte, "", 0.26));
        }
        boolean production =
                options.contains(PRODUCTION)
                        && (est(machine, GENERATEUR)
                                || multi
                                        && EU != null
                                        && (int) lire(MAX_OUT, lire(TYPE_RECETTE, machine), EU)
                                                > 0);
        if (!production && !(multi && options.contains(ENTREE))) return;
        Map<Long, Long> entree = new TreeMap<>();
        Map<Long, Double> debits = new TreeMap<>();
        long tick = b.getLevel().getGameTime();
        boolean entreeAutorisee = options.contains(ENTREE);
        if (multi) {
            var hatches = new ArrayList<Object>();
            for (Object partie : (List<?>) lire(PARTIES, machine)) {
                if (!est(partie, HATCH)) continue;
                if (autorise.test((BlockPos) lire(POSITION, partie))
                        && proprietaireAutorise(joueur, partie)) {
                    hatches.add(partie);
                    continue;
                }
                // Les capacités enregistrées décrivent le type de pièce, sans lire son stock.
                var bloc = lire(BLOC_DEFINITION, lire(DEFINITION, partie));
                boolean en = Boolean.TRUE.equals(lire(APPLICABLE, HATCH_ENTREE, bloc));
                boolean sort = Boolean.TRUE.equals(lire(APPLICABLE, HATCH_SORTIE, bloc));
                if (en || !sort) entreeAutorisee = false;
                if (sort || !en) production = false;
            }
            if (!production && !entreeAutorisee) return;
            for (var partie : hatches) {
                Object stock = STOCK_HATCH.get(partie);
                if (entreeAutorisee) {
                    long tension = nombre(TENSION_IN, stock), amperage = nombre(IN, stock);
                    if (tension > 0 && amperage > 0) entree.merge(tension, amperage, Long::sum);
                }
                if (production) debit(machine, stock, tick, precedent, suivant, debits);
            }
        } else if (production)
            debit(machine, STOCK_UNITAIRE.get(machine), tick, precedent, suivant, debits);
        if (entreeAutorisee && !entree.isEmpty()) {
            var lignes = new ArrayList<String>();
            entree.forEach((v, a) -> lignes.add(a + " A " + tier(v)));
            reperes.add(
                    RepereBloc.face(
                            b, face, ENTREE, "Entrée max · " + String.join("\n", lignes), -0.18));
        }
        if (production) {
            var lignes = new ArrayList<String>();
            debits.forEach(
                    (v, a) ->
                            lignes.add(
                                    Double.isNaN(a)
                                            ? "Indisponible · " + tier(v)
                                            : amperes(a) + " A " + tier(v)));
            reperes.add(
                    RepereBloc.face(
                            b,
                            face,
                            PRODUCTION,
                            "Production · "
                                    + (lignes.isEmpty()
                                            ? "Indisponible"
                                            : String.join("\n", lignes)),
                            0));
        }
    }

    private static void debit(
            Object machine,
            Object stock,
            long tick,
            Map<Object, Compte> avant,
            Map<Object, Compte> apres,
            Map<Long, Double> debits)
            throws ReflectiveOperationException {
        long tension = nombre(TENSION_OUT, stock);
        if (tension <= 0) return;
        double debit = Double.NaN;
        if (stock instanceof MesuresGregTech.Emission e) {
            long total = e.assistantia$amperesLivres();
            var ancien = avant.get(stock);
            if (ancien != null
                    && ancien.controller == machine
                    && ancien.tension == tension
                    && tick > ancien.tick
                    && tick - ancien.tick <= 40
                    && total >= ancien.total)
                debit = (double) (total - ancien.total) / (tick - ancien.tick);
            apres.put(stock, new Compte(machine, tension, total, tick));
        }
        debits.merge(tension, debit, Double::sum);
    }

    private static Set<ReglagesVisuels.Option> alertes(Object machine, Object logique)
            throws ReflectiveOperationException {
        String statut = ((Enum<?>) lire(STATUT, logique)).name();
        var alertes = EnumSet.noneOf(ReglagesVisuels.Option.class);
        if (statut.equals("WAITING")) {
            var cause = cause((Component) lire(ATTENTE, logique));
            if (cause != null) alertes.add(cause);
        }
        if (statut.equals("SUSPEND")
                && logique instanceof MesuresGregTech.Suspension s
                && s.assistantia$coupure()) {
            Object recette = lire(RECETTE, logique);
            if (recette != null
                    && cause(
                                    (Component)
                                            lire(
                                                    RAISON,
                                                    lire(
                                                            TEST_TICK,
                                                            null,
                                                            machine,
                                                            lire(COPIE, recette))))
                            == BATTERIE) alertes.add(BATTERIE);
        }
        if (statut.equals("IDLE")) {
            for (Object raison : ((Map<?, ?>) lire(ECHECS, logique)).values()) {
                var cause = cause((Component) raison);
                if (cause != null) alertes.add(cause);
            }
        }
        return alertes;
    }

    static ReglagesVisuels.Option cause(Component raison) {
        if (raison == null || !(raison.getContents() instanceof TranslatableContents t))
            return null;
        for (var detail : raison.getSiblings())
            if (detail.getContents() instanceof TranslatableContents cap) {
                if (t.getKey().equals("gtceu.recipe_logic.insufficient_in")
                        && cap.getKey().equals("recipe.capability.eu.name")) return BATTERIE;
                if (t.getKey().equals("gtceu.recipe_logic.insufficient_out")
                        && (cap.getKey().equals("recipe.capability.item.name")
                                || cap.getKey().equals("recipe.capability.fluid.name")))
                    return SORTIE;
            }
        return null;
    }

    private IndicateursMachines() {}
}
