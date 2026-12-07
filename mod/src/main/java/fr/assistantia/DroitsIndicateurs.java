package fr.assistantia;

import static fr.assistantia.ApiIndicateurs.*;
import java.util.function.Predicate;
import net.minecraft.core.BlockPos;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.level.Level;
import net.minecraftforge.fml.ModList;

/** Droits du relevé KubeJS, évalués sur le thread du serveur pour le joueur du scan. */
final class DroitsIndicateurs {
    static Predicate<BlockPos> pour(ServerPlayer joueur) {
        try {
            Predicate<BlockPos> ftb =
                    ModList.get().isLoaded("ftbchunks") ? chunks(joueur) : pos -> true;
            return pos -> {
                try {
                    return joueur.level().hasChunkAt(pos)
                            && joueur.level().mayInteract(joueur, pos)
                            && ftb.test(pos);
                } catch (RuntimeException | LinkageError indisponible) {
                    return false;
                }
            };
        } catch (ReflectiveOperationException | RuntimeException | LinkageError indisponible) {
            return pos -> false;
        }
    }

    private static Predicate<BlockPos> chunks(ServerPlayer joueur)
            throws ReflectiveOperationException {
        String base = "dev.ftb.mods.ftbchunks.";
        var api = lire(methode(type(base + "api.FTBChunksAPI"), "api"), null);
        var contrat = type(base + "api.FTBChunksAPI$API");
        if (!Boolean.TRUE.equals(lire(methode(contrat, "isManagerLoaded"), api)))
            return pos -> false;
        var manager = lire(methode(contrat, "getManager"), api);
        if (manager == null) return pos -> false;
        var config = Class.forName(base + "FTBChunksWorldConfig");
        var desactive = config.getField("DISABLE_PROTECTION").get(null);
        if ((boolean) lire(methode(desactive.getClass(), "get"), desactive)) return pos -> true;
        boolean sauvageProtege =
                (boolean) lire(methode(config, "noWilderness", ServerPlayer.class), null, joueur);
        var protection = Class.forName(base + "api.Protection");
        var interaction = protection.getField("INTERACT_BLOCK").get(null);
        var position = Class.forName("dev.ftb.mods.ftblibrary.math.ChunkDimPos");
        var chunk = position.getConstructor(Level.class, BlockPos.class);
        var gestion = type(base + "api.ClaimedChunkManager");
        var revendication = methode(gestion, "getChunk", position);
        var interdit =
                methode(
                        gestion,
                        "shouldPreventInteraction",
                        Entity.class,
                        InteractionHand.class,
                        BlockPos.class,
                        protection,
                        Entity.class);
        return pos -> {
            try {
                if (sauvageProtege
                        && lire(revendication, manager, chunk.newInstance(joueur.level(), pos))
                                == null) return false;
                return Boolean.FALSE.equals(
                        lire(
                                interdit,
                                manager,
                                joueur,
                                InteractionHand.MAIN_HAND,
                                pos,
                                interaction,
                                null));
            } catch (ReflectiveOperationException indisponible) {
                return false;
            }
        };
    }

    private DroitsIndicateurs() {}
}
