package fr.assistantia;

import com.google.gson.JsonArray;
import java.lang.reflect.Method;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.IdentityHashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** Découverte native en solo avec un monde témoin n'exposant que getChunkNow. */
public class PatternsGrillesTest {
    // GRILLES

    record BlockPos(int getX, int getY, int getZ) implements Comparable<BlockPos> {
        BlockPos relative(Direction d) {
            return new BlockPos(getX, getY, getZ + (d == Direction.SOUTH ? 1 : -1));
        }

        public int compareTo(BlockPos autre) {
            return Integer.compare(getY, autre.getY);
        }
    }

    enum Direction {
        NORTH,
        SOUTH
    }

    record Reseau(int size) {}

    record Provider(java.util.Set<Direction> getTargets) {
        public java.util.Set<Direction> getTargets() {
            return getTargets;
        }
    }

    record Noeud(Reseau getGrid) {}

    record BlockEntity(Level getLevel, BlockPos getBlockPos, Reseau grille, boolean isRemoved) {
        public Noeud getGridNode(Direction face) {
            assert !isRemoved && getBlockPos.getY() >= 0 : "lecture interdite";
            return new Noeud(grille);
        }
    }

    interface Level {}

    record LevelChunk(Map<BlockPos, BlockEntity> getBlockEntities) {}

    static class ServerLevel implements Level {
        int chunks;
        final LevelChunk centre = new LevelChunk(new LinkedHashMap<>());

        ServerLevel getChunkSource() {
            return this;
        }

        LevelChunk getChunkNow(int x, int z) {
            chunks++;
            assert Math.abs(x + 1) <= 4 && Math.abs(z + 1) <= 4;
            return x == -1 && z == -1 ? centre : null;
        }

        void ajouter(int y, Reseau grille, boolean retire) {
            var p = new BlockPos(-1, y, -1);
            centre.getBlockEntities().put(p, new BlockEntity(this, p, grille, retire));
        }
    }

    record Joueur(BlockPos blockPosition) {}

    record Acces(Joueur joueur) {
        boolean autorise(Lieu lieu, Object bloc) {
            return lieu.pos().getY() >= 0;
        }
    }

    record Api(Method noeud, Method grille, Method taille) {
        Class<?> hote() {
            return Provider.class;
        }

        Class<?> hoteNoeud() {
            return BlockEntity.class;
        }

        Class<?> blocGt() {
            return null;
        }

        Method metaMachineGt() {
            throw new AssertionError();
        }
    }

    public static void main(String[] args) throws Exception {
        var api =
                new Api(
                        BlockEntity.class.getMethod("getGridNode", Direction.class),
                        Noeud.class.getMethod("getGrid"),
                        Reseau.class.getMethod("size"));
        var acces = new Acces(new Joueur(new BlockPos(-1, 5, -1)));
        var niveau = new ServerLevel();
        niveau.ajouter(-1, new Reseau(300), false);
        niveau.ajouter(2, new Reseau(400), true);
        var vide = grillesProches(api, niveau, acces);
        assert vide.refus() && vide.grilles().isEmpty();
        assert niveau.chunks == 81;
        var premiere = new Reseau(11);
        niveau.ajouter(10, premiere, false);
        niveau.ajouter(11, premiere, false);
        niveau.ajouter(12, new Reseau(11), false);
        var deux = grillesProches(api, niveau, acces).grilles();
        assert deux.size() == 2 : "deux accès à la même grille, puis une grille de même taille";
        assert position(deux.get(0).point()).toString().equals("[-1,10,-1]");
        assert deux.get(1).point().getY() == 12;
        for (int i = 13; i < 28; i++) niveau.ajouter(i, new Reseau(i), false);
        niveau.chunks = 0;
        var seize = grillesProches(api, niveau, acces).grilles();
        assert seize.size() == 16 && niveau.chunks == 81;
        assert seize.get(0).taille() == 27 : "conserver une grande grille découverte en dernier";
        assert seize.get(0).point().getY() == 27;
        assert seize.get(15).point().getY() == 10;
        var nord = new Provider(java.util.Set.of(Direction.NORTH));
        var sud = new Provider(java.util.Set.of(Direction.SOUTH));
        var emplacement = new Lieu(niveau, new BlockPos(-1, 10, 0));
        assert groupeAccessible(api, acces, emplacement, nord);
        assert !groupeAccessible(api, acces, emplacement, sud) : "chunk non chargé";
        assert !groupeAccessible(api, acces, new Lieu(niveau, new BlockPos(-1, -1, 0)), nord)
                : "droit";
        assert !groupeAccessible(api, acces, new Lieu(niveau, new BlockPos(-1, 2, 0)), nord)
                : "retiré";
        assert !groupeAccessible(
                api,
                acces,
                emplacement,
                new Provider(java.util.Set.of(Direction.NORTH, Direction.SOUTH)));
        System.out.println("PASS accès ME");
    }
}
