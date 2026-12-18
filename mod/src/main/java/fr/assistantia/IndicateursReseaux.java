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
            CONTROLEUR = type("appeng.blockentity.networking.ControllerBlockEntity"),
            CHEMIN = type("appeng.me.pathfinding.IPathItem"),
            ROUTAGE = type("appeng.api.networking.pathing.IPathingService"),
            LIEN = type("appeng.api.networking.IGridConnection"),
            CABLE_GT = type("com.gregtechceu.gtceu.common.blockentity.CableBlockEntity");
    private static final Method PART = methode(BUS, "getPart", Direction.class),
            GRID = methode(CABLE_AE, "getGridNode"),
            PRET = methode(NOEUD, "hasGridBooted"),
            LIENS = methode(NOEUD, "getInWorldConnections"),
            MAX = methode(NOEUD, "getMaxChannels"),
            AUTRE = methode(LIEN, "getOtherSide", NOEUD),
            OBJET = methode(NOEUD, "getOwner"),
            UTILISES = methode(NOEUD, "getUsedChannels"),
            RESEAU = methode(NOEUD, "getGrid"),
            SERVICE = methode(type("appeng.api.networking.IGrid"), "getPathingService"),
            ETAT = methode(ROUTAGE, "getControllerState"),
            MODE = methode(ROUTAGE, "getChannelMode"),
            PLAFOND =
                    methode(
                            type("appeng.api.networking.pathing.ChannelMode"),
                            "getAdHocNetworkChannels"),
            ERREUR = methode(type("appeng.me.service.PathingService"), "getAdHocNetworkError"),
            ROUTE = methode(CHEMIN, "getControllerRoute"),
            DIRECTION = methode(LIEN, "getDirection", NOEUD),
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

    static void ae(
            BlockEntity bloc,
            Predicate<BlockPos> autorise,
            List<RepereBloc> reperes,
            Map<Object, Long> canaux)
            throws ReflectiveOperationException {
        Object part = lire(PART, bloc, (Object) null);
        if (!est(part, CABLE_AE)) return;
        Object noeud = lire(GRID, part);
        if (noeud == null || !Boolean.TRUE.equals(lire(PRET, noeud))) return;
        var liens = (Map<?, ?>) lire(LIENS, noeud);
        if (liens.isEmpty()) return;
        long local = nombre(MAX, noeud);
        long libres = libresAe(noeud, bloc.getBlockPos(), autorise, canaux);
        for (var e : liens.entrySet()) {
            if (!autorise.test(bloc.getBlockPos().relative((Direction) e.getKey()))) continue;
            Object autre = lire(AUTRE, e.getValue(), noeud);
            long limite =
                    est(lire(OBJET, autre), CABLE_AE) ? Math.min(local, nombre(MAX, autre)) : local;
            if (limite <= 0) continue;
            long reste = libres;
            if (est(lire(OBJET, autre), CABLE_AE) && limite < local)
                reste = Math.min(reste, Math.max(0, limite - nombre(UTILISES, autre)));
            String texte =
                    reste < 0
                            ? "?"
                            : limite == Integer.MAX_VALUE ? "+∞" : "+" + reste + "/" + limite;
            reperes.add(RepereBloc.branche(bloc, (Direction) e.getKey(), AE2, texte));
        }
    }

    /** Le compteur du nœud inclut les autres branches. Le contrôleur, lui, a un budget par face. */
    private static long libresAe(
            Object noeud, BlockPos pos, Predicate<BlockPos> autorise, Map<Object, Long> canaux)
            throws ReflectiveOperationException {
        if (canaux.containsKey(noeud)) return canaux.get(noeud);
        Object service = lire(SERVICE, lire(RESEAU, noeud));
        String etat = ((Enum<?>) lire(ETAT, service)).name();
        if (etat.equals("NO_CONTROLLER")) {
            if (lire(ERREUR, service) != null) return 0;
            long max = Math.min(nombre(MAX, noeud), nombre(PLAFOND, lire(MODE, service)));
            return Math.max(0, max - nombre(UTILISES, noeud));
        }
        if (!etat.equals("CONTROLLER_ONLINE")) return -1;
        if (nombre(MAX, noeud) == Integer.MAX_VALUE) return Integer.MAX_VALUE;

        // Cache limité au relevé du joueur. -1 marque aussi un cycle ou une route non vérifiable.
        List<Object> chemin = new ArrayList<>();
        long libres = -1;
        while (chemin.size() < 512) {
            Long connu = canaux.putIfAbsent(noeud, -1L);
            if (connu != null) {
                libres = connu;
                break;
            }
            chemin.add(noeud);
            Object lien = lire(ROUTE, noeud);
            if (lien == null || !(lire(DIRECTION, lien, noeud) instanceof Direction direction))
                break;
            pos = pos.relative(direction);
            if (!autorise.test(pos)) break;
            Object amont = lire(ROUTE, lien);
            if (amont == null || amont == noeud) break;
            if (est(lire(OBJET, amont), CONTROLEUR)) {
                libres = Integer.MAX_VALUE;
                break;
            }
            noeud = amont;
        }
        for (int i = chemin.size() - 1; i >= 0 && libres >= 0; i--) {
            Object segment = chemin.get(i);
            libres =
                    Math.min(libres, Math.max(0, nombre(MAX, segment) - nombre(UTILISES, segment)));
            canaux.put(segment, libres);
        }
        return libres;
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
