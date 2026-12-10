package fr.assistantia;

import static fr.assistantia.ApiIndicateurs.*;
import static fr.assistantia.ReglagesVisuels.Option.*;
import java.lang.reflect.Method;
import java.util.*;
import java.util.function.Predicate;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.world.level.block.entity.BlockEntity;

final class IndicateursReseaux {
    private static final Class<?> BUS = type("appeng.blockentity.networking.CableBusBlockEntity"),
            CABLE_AE = type("appeng.parts.networking.CablePart"),
            NOEUD = type("appeng.api.networking.IGridNode"),
            LIEN = type("appeng.api.networking.IGridConnection"),
            CABLE_GT = type("com.gregtechceu.gtceu.common.blockentity.CableBlockEntity");
    private static final Method PART = methode(BUS, "getPart", Direction.class),
            GRID = methode(CABLE_AE, "getGridNode"),
            PRET = methode(NOEUD, "hasGridBooted"),
            LIENS = methode(NOEUD, "getInWorldConnections"),
            MAX = methode(NOEUD, "getMaxChannels"),
            AUTRE = methode(LIEN, "getOtherSide", NOEUD),
            OBJET = methode(NOEUD, "getOwner"),
            UTILISES = methode(LIEN, "getUsedChannels"),
            CONNEXIONS = methode(CABLE_GT, "getConnections"),
            AMPERES = methode(CABLE_GT, "getAverageAmperage"),
            LIMITE = methode(CABLE_GT, "getMaxAmperage"),
            TENSION = methode(CABLE_GT, "getMaxVoltage");

    static boolean bus(BlockEntity b) {
        return est(b, BUS);
    }

    static boolean cable(BlockEntity b) {
        return est(b, CABLE_GT);
    }

    static void ae(BlockEntity bloc, Predicate<BlockPos> autorise, List<RepereBloc> reperes)
            throws ReflectiveOperationException {
        Object part = lire(PART, bloc, (Object) null);
        if (!est(part, CABLE_AE)) return;
        Object noeud = lire(GRID, part);
        if (noeud == null || !Boolean.TRUE.equals(lire(PRET, noeud))) return;
        var liens = (Map<?, ?>) lire(LIENS, noeud);
        long local = nombre(MAX, noeud);
        for (var e : liens.entrySet()) {
            if (!autorise.test(bloc.getBlockPos().relative((Direction) e.getKey()))) continue;
            Object autre = lire(AUTRE, e.getValue(), noeud);
            long limite =
                    est(lire(OBJET, autre), CABLE_AE) ? Math.min(local, nombre(MAX, autre)) : local;
            if (limite <= 0) continue;
            reperes.add(
                    RepereBloc.branche(
                            bloc,
                            (Direction) e.getKey(),
                            AE2,
                            nombre(UTILISES, e.getValue())
                                    + "/"
                                    + (limite == Integer.MAX_VALUE ? "∞" : limite)));
        }
    }

    /**
     * Un repère par bloc de câble GregTech, au centre du bloc. GregTech compte, bloc par bloc, les
     * ampères de chaque transfert qui traverse le bloc et en fait la moyenne sur les 20 derniers
     * ticks, comme le Portable Scanner. Chaque bloc affiche donc sa propre charge, et une jonction
     * tout ce qui la traverse.
     */
    static void gt(BlockEntity bloc, List<RepereBloc> reperes) throws ReflectiveOperationException {
        int connexions = (int) lire(CONNEXIONS, bloc);
        reperes.add(
                RepereBloc.cable(
                        bloc,
                        axe(connexions),
                        connexions,
                        IndicateursMachines.amperes((double) lire(AMPERES, bloc))
                                + "/"
                                + nombre(LIMITE, bloc)
                                + " A "
                                + IndicateursMachines.tier(nombre(TENSION, bloc))));
    }

    /** Axe du câble dans le bloc : une connexion traversante d’abord, sinon la première. */
    static Direction axe(int connexions) {
        Direction choisi = null;
        for (var d : Direction.values()) {
            if ((connexions & 1 << d.ordinal()) == 0) continue;
            boolean traverse = (connexions & 1 << d.getOpposite().ordinal()) != 0;
            if (choisi == null
                    || traverse && (connexions & 1 << choisi.getOpposite().ordinal()) == 0)
                choisi = d;
        }
        return choisi == null ? Direction.UP : choisi;
    }

    private IndicateursReseaux() {}
}
