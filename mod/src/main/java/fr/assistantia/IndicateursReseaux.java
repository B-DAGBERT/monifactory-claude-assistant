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

    record Branche(
            BlockEntity cable, int connexions, Direction face, BlockEntity voisin, int sorties) {}

    static void gt(
            BlockEntity bloc,
            Predicate<BlockPos> autorise,
            List<RepereBloc> reperes,
            Map<Branche, Long> avant,
            Map<Branche, Long> apres)
            throws ReflectiveOperationException {
        int connexions = (int) lire(CONNEXIONS, bloc);
        boolean simple = Integer.bitCount(connexions) <= 2;
        var niveau = bloc.getLevel();
        long tick = niveau.getGameTime();
        for (Direction face : Direction.values()) {
            if ((connexions & (1 << face.ordinal())) == 0) continue;
            var pos = bloc.getBlockPos().relative(face);
            if (!autorise.test(pos)) continue;
            var segment = niveau.getBlockEntity(pos);
            boolean voisin = cable(segment);
            int sorties = voisin ? (int) lire(CONNEXIONS, segment) : 0;
            boolean retour = !voisin || (sorties & (1 << face.getOpposite().ordinal())) != 0;
            // Un segment sans dérivation donne son propre débit. À une jonction,
            // seul un voisin sans dérivation peut isoler le débit de cette branche.
            Object porteur = simple || !voisin ? bloc : segment;
            String mesure = "?";
            if (retour && (simple || (voisin && Integer.bitCount(sorties) <= 2))) {
                var branche = new Branche(bloc, connexions, face, segment, sorties);
                long debut = avant.getOrDefault(branche, tick);
                apres.put(branche, debut);
                if (tick - debut >= 20)
                    mesure = IndicateursMachines.amperes((double) lire(AMPERES, porteur));
            }
            reperes.add(
                    RepereBloc.branche(
                            bloc,
                            face,
                            CABLES,
                            mesure
                                    + "/"
                                    + nombre(LIMITE, porteur)
                                    + " A "
                                    + IndicateursMachines.tier(nombre(TENSION, porteur))));
        }
    }

    private IndicateursReseaux() {}
}
