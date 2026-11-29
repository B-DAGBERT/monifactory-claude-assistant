package fr.assistantia.compat.emi;

import dev.emi.emi.api.stack.EmiStack;
import fr.assistantia.PlanRetrait;
import java.util.ArrayList;
import java.util.List;
import net.minecraft.world.item.ItemStack;
import net.minecraftforge.fluids.FluidUtil;

/** Projection des piles fournies en stock EMI personnel. */
final class StockPersonnelEmi {
    private StockPersonnelEmi() {}

    static List<PlanRetrait.Stock<EmiStack>> convertir(List<ItemStack> piles) {
        List<PlanRetrait.Stock<EmiStack>> stock = new ArrayList<>();
        for (ItemStack pile : piles) ajouter(stock, pile, true);
        return stock;
    }

    static void ajouter(List<PlanRetrait.Stock<EmiStack>> stock, ItemStack pile, boolean porte) {
        if (pile.isEmpty()) return;
        ItemStack un = pile.copy();
        un.setCount(1);
        var fluide = FluidUtil.getFluidContained(un).orElse(null);
        var contenant =
                fluide == null || fluide.isEmpty()
                        ? null
                        : new PlanRetrait.Contenant(fluide.getAmount());
        stock.add(
                new PlanRetrait.Stock<>(
                        EmiStack.of(pile), pile.getCount(), porte, contenant, false));
        if (contenant != null)
            stock.add(
                    new PlanRetrait.Stock<>(
                            EmiStack.of(fluide.getFluid(), fluide.getTag(), fluide.getAmount()),
                            (int)
                                    Math.min(
                                            Integer.MAX_VALUE,
                                            (long) fluide.getAmount() * pile.getCount()),
                            porte,
                            contenant,
                            true));
    }
}
