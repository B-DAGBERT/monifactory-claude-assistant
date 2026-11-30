package fr.assistantia.compat.emi;

import dev.emi.emi.api.EmiApi;
import dev.emi.emi.api.recipe.EmiRecipe;
import dev.emi.emi.api.recipe.EmiRecipeCategory;
import dev.emi.emi.api.stack.EmiIngredient;
import dev.emi.emi.api.stack.EmiStack;
import dev.emi.emi.api.widget.WidgetHolder;
import fr.assistantia.Emi;
import fr.assistantia.PlanMachines;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import net.minecraft.client.gui.screens.inventory.AbstractContainerScreen;
import net.minecraft.resources.ResourceLocation;
import net.minecraft.world.item.ItemStack;

/** Projection des manques du terminal. Une proposition n'entre dans aucun relevé de stock. */
final class FabricationMe {
    private static final ResourceLocation FUSED_QUARTZ =
            ResourceLocation.tryParse("kubejs:alloy_smelter/fused_quartz");
    private static final ResourceLocation MOULE_BLOC =
            ResourceLocation.tryParse("gtceu:block_casting_mold");
    private static final Class<?> ENCODAGE = terminalEncodage();

    record Proposition(Object cle, ItemStack pile, Long serial, int quantite, EmiRecipe recette) {
        boolean peutCommander() {
            return serial != null;
        }
    }

    private final Map<EmiStack, Object> cles;
    private final Map<Object, Long> patterns;
    private final Map<Object, Proposition> commandes = new LinkedHashMap<>();
    private final Map<Object, Integer> outils = new LinkedHashMap<>();
    private final Map<Object, Proposition> sansPattern = new LinkedHashMap<>();

    FabricationMe(Map<EmiStack, Object> cles, Map<Object, Long> patterns) {
        this.cles = cles;
        this.patterns = patterns;
    }

    /** Appelé en ordre de profondeur, après allocation des stocks à chaque niveau. */
    boolean proposer(PlanMachines.Noeud<EmiStack, EmiRecipe> noeud, int manque) {
        for (var variante : noeud.variantes()) {
            var cle = cles.get(variante);
            var serial = cle == null ? null : patterns.get(cle);
            if (serial == null) continue;
            int nouveau = manque;
            if (noeud.reutilisable()) {
                int deja = outils.getOrDefault(cle, 0);
                nouveau = Math.max(0, manque - deja);
                outils.put(cle, Math.max(deja, manque));
            }
            commandes.merge(
                    cle,
                    new Proposition(cle, variante.getItemStack(), serial, nouveau, null),
                    (a, b) ->
                            new Proposition(
                                    cle,
                                    a.pile(),
                                    serial,
                                    Math.min(1_000_000, a.quantite() + b.quantite()),
                                    null));
            return true;
        }
        var recette = noeud.recette();
        if (recette == null) return false;
        for (var variante : noeud.variantes()) {
            var cle = cles.get(variante);
            if (cle == null
                    || recette.getOutputs().stream()
                            .noneMatch(sortie -> InstantaneArbreEmi.memeVariante(sortie, variante)))
                continue;
            sansPattern.putIfAbsent(
                    cle, new Proposition(cle, variante.getItemStack(), null, 0, recette));
            break;
        }
        return false;
    }

    boolean peutDeleguer(PlanMachines.Noeud<EmiStack, EmiRecipe> noeud, int manque) {
        if (patterns.isEmpty()) return false;
        return noeud.variantes().stream()
                .map(cles::get)
                .anyMatch(cle -> cle != null && patterns.containsKey(cle));
    }

    List<Proposition> propositions() {
        var resultat = new ArrayList<>(commandes.values());
        resultat.addAll(sansPattern.values());
        return List.copyOf(resultat);
    }

    private static Class<?> terminalEncodage() {
        try {
            return Class.forName("appeng.menu.me.items.PatternEncodingTermMenu");
        } catch (ClassNotFoundException | LinkageError absent) {
            return null;
        }
    }

    static boolean encodage(AbstractContainerScreen<?> screen) {
        return ENCODAGE != null && ENCODAGE.isInstance(screen.getMenu());
    }

    static boolean fusedQuartz(EmiRecipe recette) {
        return FUSED_QUARTZ.equals(recette.getId());
    }

    static boolean ouvrirRecette(AbstractContainerScreen<?> screen, EmiRecipe recette) {
        if (encodage(screen))
            return Emi.remplir(
                    fusedQuartz(recette) ? new QuartzSansMoule(recette) : recette, screen, 1);
        EmiApi.displayRecipe(recette);
        return true;
    }

    /** AE2 encode les entrées de processing. Le moule reste dans le bus du Multi Smelter. */
    private record QuartzSansMoule(EmiRecipe recette) implements EmiRecipe {
        @Override
        public EmiRecipeCategory getCategory() {
            return recette.getCategory();
        }

        @Override
        public ResourceLocation getId() {
            return recette.getId();
        }

        @Override
        public List<EmiStack> getOutputs() {
            return recette.getOutputs();
        }

        @Override
        public int getDisplayWidth() {
            return recette.getDisplayWidth();
        }

        @Override
        public int getDisplayHeight() {
            return recette.getDisplayHeight();
        }

        @Override
        public void addWidgets(WidgetHolder widgets) {
            recette.addWidgets(widgets);
        }

        @Override
        public List<EmiIngredient> getInputs() {
            return recette.getInputs().stream()
                    .filter(
                            i ->
                                    !i.getEmiStacks().stream()
                                            .allMatch(s -> MOULE_BLOC.equals(s.getId())))
                    .toList();
        }
    }
}
