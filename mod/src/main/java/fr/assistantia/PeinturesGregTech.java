package fr.assistantia;

import static fr.assistantia.ApiIndicateurs.*;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import java.lang.reflect.Method;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.regex.Pattern;
import net.minecraft.client.Minecraft;
import net.minecraft.core.BlockPos;
import net.minecraft.world.level.ChunkPos;
import net.minecraftforge.registries.ForgeRegistries;

/** Complément local de la trame autorisée. Aucune exploration des blocs voisins. */
final class PeinturesGregTech {
    private static final Pattern PORT =
            Pattern.compile("gtceu:[a-z0-9]+_(input|output)_(bus|hatch(_[49]x)?)");
    private static final String GT = "com.gregtechceu.gtceu.";
    private static final Method
            META = methode(type(GT + "api.machine.IMachineBlockEntity"), "getMetaMachine"),
            PEINTURE = methode(type(GT + "api.machine.MetaMachine"), "getPaintingColor"),
            DISTINCT =
                    methode(
                            type(GT + "api.machine.feature.multiblock.IDistinctPart"),
                            "isDistinct");

    record Cible(int index, BlockPos position, String bloc) {}

    private static long entier(JsonElement element) {
        if (!element.getAsJsonPrimitive().isNumber()) throw new IllegalArgumentException();
        double n = element.getAsDouble();
        if (n != Math.rint(n) || Math.abs(n) > 9_007_199_254_740_991L)
            throw new IllegalArgumentException();
        return (long) n;
    }

    private static int coord(JsonArray ligne, int index) {
        return Math.toIntExact(entier(ligne.get(index)));
    }

    /** Sur le rédacteur, après contrôle de la marque Forge et de la dimension du paquet. */
    static List<Cible> cibles(JsonObject trame, long reception) {
        try {
            long version = entier(trame.get("v"));
            long age = reception - entier(trame.get("t"));
            if (age < -1500
                    || age >= 15000
                    || version < 16
                    || version > 20
                    || !new com.google.gson.JsonPrimitive(false)
                            .equals(trame.get("droits_indisponibles"))
                    || trame.getAsJsonArray("blocs_masques").size() != 0) return List.of();
            var zone = trame.getAsJsonArray("zone");
            var chunks = trame.getAsJsonArray("chunks_complets");
            var blocs = trame.getAsJsonArray("blocs");
            if (zone.size() != 4 || chunks.size() > 25 || blocs.size() > 18000) return List.of();
            int x = coord(zone, 0), z = coord(zone, 1);
            if (coord(zone, 2) != x + 4L || coord(zone, 3) != z + 4L) return List.of();
            var complets = new HashSet<ChunkPos>();
            for (var element : chunks) {
                var c = element.getAsJsonArray();
                if (c.size() != 2) return List.of();
                var chunk = new ChunkPos(coord(c, 0), coord(c, 1));
                if (chunk.x < x
                        || chunk.x > x + 4L
                        || chunk.z < z
                        || chunk.z > z + 4L
                        || !complets.add(chunk)) return List.of();
            }
            var positions = new HashSet<BlockPos>();
            var identites = new HashSet<Long>();
            var resultat = new ArrayList<Cible>();
            for (int i = 0; i < blocs.size(); i++) {
                var bloc = blocs.get(i).getAsJsonObject();
                var p = bloc.getAsJsonArray("p");
                if (p.size() != 3) return List.of();
                var pos = new BlockPos(coord(p, 0), coord(p, 1), coord(p, 2));
                if (!positions.add(pos)) return List.of();
                if (!bloc.has("m")) continue;
                var machine = bloc.getAsJsonObject("m");
                if (!machine.has("machine_epoch")) continue;
                long id = entier(machine.get("machine_epoch"));
                if (id <= 0 || !identites.add(id)) return List.of();
                String nom = bloc.get("b").getAsString();
                if (resultat.size() < 128
                        && complets.contains(new ChunkPos(pos))
                        && PORT.matcher(nom).matches()) resultat.add(new Cible(i, pos, nom));
            }
            return resultat;
        } catch (RuntimeException invalide) {
            return List.of();
        }
    }

    /** Sur le fil client. Les lignes ne valent que pour les indices de cette trame. */
    static void relever(JsonObject trame, List<Cible> cibles, String dimension, long reception) {
        var mc = Minecraft.getInstance();
        var niveau = mc.level;
        long date = System.currentTimeMillis();
        if (!mc.isSameThread()
                || niveau == null
                || mc.player == null
                || !dimension.equals(niveau.dimension().location().toString())
                || date < reception
                || date - reception > 1500) return;
        var centre = mc.player.chunkPosition();
        var lignes = new JsonArray();
        for (var cible : cibles) {
            var pos = cible.position();
            if (Math.abs((pos.getX() >> 4) - centre.x) > 2
                    || Math.abs((pos.getZ() >> 4) - centre.z) > 2) continue;
            try {
                var chunk = niveau.getChunkSource().getChunkNow(pos.getX() >> 4, pos.getZ() >> 4);
                if (chunk == null) continue;
                var be = chunk.getBlockEntities().get(pos);
                if (be == null
                        || be.isRemoved()
                        || be.getLevel() != niveau
                        || !pos.equals(be.getBlockPos())
                        || !cible.bloc()
                                .equals(
                                        ForgeRegistries.BLOCKS
                                                .getKey(be.getBlockState().getBlock())
                                                .toString())) continue;
                Object mm = lire(META, be);
                if (mm == null) continue;
                var ligne = new JsonObject();
                ligne.addProperty("i", cible.index());
                lignes.add(ligne);
                try {
                    if (lire(PEINTURE, mm) instanceof Integer rgb && rgb >= -1 && rgb <= 0xffffff)
                        ligne.addProperty("rgb", rgb);
                } catch (ReflectiveOperationException | RuntimeException | LinkageError absent) {
                    // L'absence de mesure ne vaut jamais UNDYED. Distinct reste indépendant.
                }
                if (cible.bloc().endsWith("_input_bus") && lire(DISTINCT, mm) instanceof Boolean ds)
                    ligne.addProperty("ds", ds ? 1 : 0);
            } catch (ReflectiveOperationException | RuntimeException | LinkageError absent) {
                // Une intégration facultative indisponible ne doit pas bloquer le relevé.
            }
        }
        var mesures = new JsonObject();
        mesures.addProperty("t", date);
        mesures.add("lignes", lignes);
        trame.add("peintures", mesures);
    }

    private PeinturesGregTech() {}
}
