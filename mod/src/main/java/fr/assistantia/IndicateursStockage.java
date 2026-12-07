package fr.assistantia;

import static fr.assistantia.ApiIndicateurs.*;
import java.lang.reflect.Method;
import java.util.function.Predicate;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraftforge.items.IItemHandler;

final class IndicateursStockage {
    private static final String STOCK = "net.p3pp3rf1y.sophisticatedstorage.block.";
    private static final Class<?> CHEST = type(STOCK + "ChestBlockEntity"),
            BARREL = type(STOCK + "BarrelBlockEntity"),
            CASES = type("net.p3pp3rf1y.sophisticatedcore.inventory.InventoryHandler");
    private static final Method PRINCIPAL = methode(CHEST, "getMainPos"),
            PARTENAIRE =
                    methode(type(STOCK + "ChestBlock"), "getConnectedDirection", BlockState.class),
            WRAPPER = methode(type(STOCK + "StorageBlockEntity"), "getStorageWrapper"),
            INVENTAIRE = methode(type(STOCK + "StorageWrapper"), "getInventoryHandler"),
            LIMITE = methode(CASES, "getStackLimit", int.class, ItemStack.class),
            INFINI = methode(CASES, "isInfinite", int.class),
            ACCESSIBLE = methode(CASES, "isSlotAccessible", int.class),
            FACE_COFR = methode(type(STOCK + "ChestBlock"), "getFacing", BlockState.class),
            FACE_BARIL = methode(type(STOCK + "BarrelBlock"), "getFacing", BlockState.class);

    static boolean accepte(BlockEntity bloc) {
        return est(bloc, CHEST) || est(bloc, BARREL);
    }

    static Direction facePleine(BlockEntity bloc, Predicate<BlockPos> autorise)
            throws ReflectiveOperationException {
        var etat = bloc.getBlockState();
        boolean coffre = est(bloc, CHEST);
        Direction face = (Direction) lire(coffre ? FACE_COFR : FACE_BARIL, etat.getBlock(), etat);
        if (coffre
                && etat.getValue(
                                net.minecraft.world.level.block.state.properties
                                        .BlockStateProperties.CHEST_TYPE)
                        != net.minecraft.world.level.block.state.properties.ChestType.SINGLE) {
            var voisin = bloc.getBlockPos().relative((Direction) lire(PARTENAIRE, null, etat));
            var level = bloc.getLevel();
            if (level == null || !autorise.test(voisin)) return null;
            var autre = level.getBlockEntity(voisin);
            BlockPos principal = (BlockPos) lire(PRINCIPAL, bloc);
            if (!est(autre, CHEST) || !principal.equals(lire(PRINCIPAL, autre))) return null;
            if (principal.equals(voisin)) bloc = autre;
            else if (!principal.equals(bloc.getBlockPos())) return null;
        }
        var inventaire = (IItemHandler) lire(INVENTAIRE, lire(WRAPPER, bloc));
        int physiques = 0;
        for (int i = 0; i < inventaire.getSlots(); i++) {
            if (!(boolean) lire(ACCESSIBLE, inventaire, i)) continue;
            if ((boolean) lire(INFINI, inventaire, i)) return null;
            physiques++;
            var pile = inventaire.getStackInSlot(i);
            if (pile.isEmpty()) return null;
            int limite = (int) lire(LIMITE, inventaire, i, pile);
            if (limite <= 0 || pile.getCount() < limite) return null;
        }
        return physiques > 0 ? face : null;
    }

    private IndicateursStockage() {}
}
