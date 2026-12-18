package fr.assistantia;

import static fr.assistantia.ReglagesVisuels.Option.*;
import com.mojang.blaze3d.vertex.BufferBuilder;
import com.mojang.logging.LogUtils;
import fr.assistantia.compat.storage.CapaciteDrawers;
import java.util.*;
import java.util.function.Consumer;
import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.renderer.MultiBufferSource;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraftforge.client.event.RenderLevelStageEvent;
import net.minecraftforge.event.TickEvent;
import net.minecraftforge.eventbus.api.SubscribeEvent;

public final class IndicateursBlocs {
    private static final int RAYON = 32;
    private static final MultiBufferSource.BufferSource TAMPON =
            MultiBufferSource.immediate(new BufferBuilder(2048));
    private static ClientLevel monde;
    private static int delai;
    private static List<RepereBloc> drawers = List.of(), natifs = List.of();
    private static Set<ReglagesVisuels.Option> choix = Set.of();
    private static Object demande;
    private static long reception;
    private static final Set<Class<?>> erreurs = new HashSet<>();

    private static String ticketDistant = "";

    /** Le script joint ce ticket au prochain signal de présence du joueur. */
    public static String demandeDistante() {
        return Minecraft.getInstance().level == monde ? ticketDistant : "";
    }

    /**
     * Le script a déjà contrôlé l'origine du paquet. Une dimension ou un réglage remplacé invalide
     * son ticket.
     */
    public static void receptionDistante(String ticket, String dimension, String json) {
        var mc = Minecraft.getInstance();
        if (ticket.isEmpty()
                || !ticket.equals(demandeDistante())
                || mc.getSingleplayerServer() != null
                || monde == null
                || mc.player == null
                || !monde.dimension().location().toString().equals(dimension)
                || json.length() > 20000) return;
        List<RepereBloc> liste = new ArrayList<>();
        try {
            var lignes = com.google.gson.JsonParser.parseString(json).getAsJsonArray();
            if (lignes.size() > 180) return;
            for (var ligne : lignes) {
                var champs = ligne.getAsJsonArray();
                // Un câble GregTech ajoute ses faces connectées, où le texte n’est pas posé.
                if (champs.size() != 7 && champs.size() != 8) continue;
                var pos =
                        new BlockPos(
                                champs.get(0).getAsInt(),
                                champs.get(1).getAsInt(),
                                champs.get(2).getAsInt());
                if (pos.distSqr(mc.player.blockPosition()) > RAYON * RAYON
                        || !monde.hasChunkAt(pos)) continue;
                var be = monde.getBlockEntity(pos);
                if (be == null
                        || !champs.get(3)
                                .getAsString()
                                .equals(
                                        net.minecraftforge.registries.ForgeRegistries.BLOCKS
                                                .getKey(be.getBlockState().getBlock())
                                                .toString())) continue;
                var option = ReglagesVisuels.Option.valueOf(champs.get(4).getAsString());
                var face = Direction.byName(champs.get(5).getAsString());
                String texte = champs.get(6).getAsString();
                if (face == null
                        || !choix.contains(option)
                        || option == DRAWERS
                        || texte.length() > 180
                        || (option == CABLES) != (champs.size() == 8)) continue;
                // Les anciens scripts envoient la consommation sans signe.
                if (option == AE2 && !texte.startsWith("+") && !texte.equals("?")) continue;
                if (option == CABLES) {
                    liste.add(RepereBloc.cable(be, face, champs.get(7).getAsInt() & 63, texte));
                    continue;
                }
                liste.add(
                        option == AE2
                                ? RepereBloc.branche(be, face, option, texte)
                                : RepereBloc.face(
                                        be,
                                        face,
                                        option,
                                        texte,
                                        switch (option) {
                                            case BATTERIE, SORTIE -> .26;
                                            case ENTREE -> -.18;
                                            case COFFRES -> -.12;
                                            default -> 0;
                                        }));
            }
        } catch (RuntimeException invalide) {
            return;
        }
        natifs = List.copyOf(liste);
        reception = monde.getGameTime();
    }

    private static void proches(Level niveau, BlockPos centre, Consumer<BlockEntity> lecture) {
        for (int x = (centre.getX() - RAYON) >> 4; x <= (centre.getX() + RAYON) >> 4; x++)
            for (int z = (centre.getZ() - RAYON) >> 4; z <= (centre.getZ() + RAYON) >> 4; z++) {
                var chunk = niveau.getChunkSource().getChunkNow(x, z);
                if (chunk == null) continue;
                for (var b : chunk.getBlockEntities().values())
                    if (!b.isRemoved() && b.getBlockPos().distSqr(centre) <= RAYON * RAYON)
                        lecture.accept(b);
            }
    }

    @SubscribeEvent
    public static void tick(TickEvent.ClientTickEvent e) {
        if (e.phase != TickEvent.Phase.END) return;
        var mc = Minecraft.getInstance();
        if (monde != mc.level) {
            monde = mc.level;
            historiqueCourant = new Historique();
            choix = Set.of();
            ticketDistant = "";
            natifs = drawers = List.of();
            demande = null;
            delai = 0;
        }
        if (monde == null || mc.player == null) return;
        var options = EnumSet.noneOf(ReglagesVisuels.Option.class);
        for (var o : ReglagesVisuels.Option.values()) if (o.active()) options.add(o);
        if (!options.equals(choix)) {
            choix = options;
            historiqueCourant = new Historique();
            String selection =
                    options.stream()
                            .filter(o -> o != DRAWERS)
                            .map(Enum::name)
                            .collect(java.util.stream.Collectors.joining(","));
            ticketDistant =
                    mc.getSingleplayerServer() == null && !selection.isEmpty()
                            ? UUID.randomUUID() + ":" + selection
                            : "";
            natifs = drawers = List.of();
            delai = 0;
            demande = null;
        }
        if (options.isEmpty() || delai-- > 0) return;
        delai = 9;
        var centre = mc.player.blockPosition();
        if (options.contains(DRAWERS) && CapaciteDrawers.disponible()) {
            List<RepereBloc> liste = new ArrayList<>();
            proches(
                    monde,
                    centre,
                    b -> {
                        var etat = CapaciteDrawers.etat(b);
                        if (etat == CapaciteDrawers.Etat.NON_PLEIN) return;
                        var state = b.getBlockState();
                        var orientation =
                                state.getBlock().getStateDefinition().getProperty("subfacing");
                        if (!(orientation
                                instanceof
                                net.minecraft.world.level.block.state.properties.DirectionProperty
                                direction)) return;
                        var face = state.getValue(direction);
                        liste.add(
                                RepereBloc.face(
                                        b,
                                        face,
                                        DRAWERS,
                                        etat == CapaciteDrawers.Etat.PLEIN_VOID ? "void" : "",
                                        .26));
                    });
            drawers = List.copyOf(liste);
        }
        var serveur = mc.getSingleplayerServer();
        if (serveur == null || options.equals(Set.of(DRAWERS)) || demande != null) return;
        var origine = monde;
        var dimension = monde.dimension();
        var joueur = mc.player.getUUID();
        var ticket = new Object();
        var historique = historiqueCourant;
        demande = ticket;
        serveur.execute(
                () -> {
                    var niveau = serveur.getLevel(dimension);
                    var p = serveur.getPlayerList().getPlayer(joueur);
                    List<RepereBloc> liste = new ArrayList<>();
                    try {
                        if (niveau != null && p != null && p.level() == niveau)
                            serveur(niveau, p, options, liste, historique);
                    } finally {
                        mc.execute(
                                () -> {
                                    if (demande != ticket) return;
                                    demande = null;
                                    if (mc.level != origine) return;
                                    natifs = List.copyOf(liste);
                                    reception = origine.getGameTime();
                                });
                    }
                });
    }

    // Le client remplace cette référence à chaque changement de portée. Seul le serveur
    // manipule les compteurs de l’objet capturé pour sa demande.
    private static Historique historiqueCourant = new Historique();

    private static class Historique {
        Map<Object, IndicateursMachines.Compte> emetteurs = Map.of();
        long tick;
    }

    private static void serveur(
            ServerLevel niveau,
            net.minecraft.server.level.ServerPlayer joueur,
            Set<ReglagesVisuels.Option> options,
            List<RepereBloc> liste,
            Historique historique) {
        if (niveau.getGameTime() - historique.tick > 30) historique.emetteurs = Map.of();
        historique.tick = niveau.getGameTime();
        Map<Object, IndicateursMachines.Compte> emetteurs = new IdentityHashMap<>();
        var autorise = DroitsIndicateurs.pour(joueur);
        Map<Object, Long> canaux = new IdentityHashMap<>();
        boolean machines =
                options.contains(ENTREE)
                        || options.contains(PRODUCTION)
                        || options.contains(BATTERIE)
                        || options.contains(SORTIE);
        proches(
                niveau,
                joueur.blockPosition(),
                b -> {
                    try {
                        if (!autorise.test(b.getBlockPos())) return;
                        if (machines && IndicateursMachines.accepte(b))
                            IndicateursMachines.relever(
                                    b,
                                    joueur,
                                    autorise,
                                    options,
                                    liste,
                                    historique.emetteurs,
                                    emetteurs);
                        else if (options.contains(COFFRES) && IndicateursStockage.accepte(b)) {
                            Direction face = IndicateursStockage.facePleine(b, autorise);
                            if (face != null)
                                liste.add(RepereBloc.face(b, face, COFFRES, "", -.12));
                        } else if (options.contains(AE2) && IndicateursReseaux.bus(b))
                            IndicateursReseaux.ae(b, autorise, liste, canaux);
                        else if (options.contains(CABLES) && IndicateursReseaux.cable(b))
                            IndicateursReseaux.gt(b, liste);
                    } catch (ReflectiveOperationException | RuntimeException indisponible) {
                        if (erreurs.add(b.getClass()))
                            LogUtils.getLogger()
                                    .warn(
                                            "Indicateur indisponible pour {}",
                                            b.getType(),
                                            indisponible);
                    }
                });
        historique.emetteurs = emetteurs;
    }

    @SubscribeEvent
    public static void rendu(RenderLevelStageEvent e) {
        if (e.getStage() != RenderLevelStageEvent.Stage.AFTER_BLOCK_ENTITIES
                || monde == null
                || Minecraft.getInstance().level != monde) return;
        dessiner(e, drawers);
        if (monde.getGameTime() - reception <= (ticketDistant.isEmpty() ? 30 : 85))
            dessiner(e, natifs);
        TAMPON.endBatch();
    }

    private static void dessiner(RenderLevelStageEvent e, List<RepereBloc> liste) {
        for (var r : liste)
            if (r.option().active()
                    && r.centre().distanceToSqr(e.getCamera().getPosition()) <= RAYON * RAYON
                    && monde.hasChunkAt(r.bloc())
                    && monde.getBlockState(r.bloc()) == r.etat())
                r.dessiner(e.getPoseStack(), e.getCamera(), TAMPON);
    }

    private IndicateursBlocs() {}
}
