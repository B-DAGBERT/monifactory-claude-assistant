package fr.assistantia;

import com.google.gson.*;
import java.util.regex.*;

/** Horloge simulée, vraie cadence, file KubeJS et publication de PatternsMe. */
public class PatternsCadenceTest {
    static long clock = 1_000_000;
    static final Minecraft mc = new Minecraft();
    static final Object FICHIER = new Object();

    static class MinecraftServer {}

    static class Minecraft {
        Object level = new Object(), player = new Object(), screen = new Object();
        boolean paused;

        boolean isPaused() {
            return paused;
        }

        static Minecraft getInstance() {
            return mc;
        }

        MinecraftServer getSingleplayerServer() {
            return null;
        }
    }

    static class CompoundTag {
        void putInt(String k, int v) {}

        void putString(String k, String v) {}
    }

    static class Pont {
        static boolean actif = true;

        static boolean assistantActif() {
            return actif;
        }
    }

    static class Ecritures {
        static String json(JsonObject o, boolean pretty) {
            return o.toString();
        }

        static void publier(Object path, String data) {}
    }

    static void lireEnSolo(Minecraft m, MinecraftServer s, String d) {
        throw new AssertionError();
    }

    static String dimensionActuelle(Minecraft m) {
        return "dim";
    }

    static String mondeCourant() {
        return "monde";
    }

    static String sessionCourante() {
        return "session";
    }

    static void nommer(JsonObject o) {}

    // CADENCE

    static void attendre(long ms, boolean demandeAttendue) {
        clock += ms;
        tick(mc);
        assert (demande() != null) == demandeAttendue : "échéance ME à " + clock;
        assert demande() == null : "demande rendue deux fois";
    }

    static JsonObject trame(String grille) {
        return JsonParser.parseString("{dimension:'dim',reseaux:[" + grille + "]}")
                .getAsJsonObject();
    }

    public static void main(String[] args) {
        String actif = "{node_authorized:true,cpus:[{busy:false},{busy:true}]}";
        attendre(0, true); // Même avec un menu ouvert.
        attendre(59_999, false);
        attendre(1, true);
        assert publier(trame("{}, " + actif), "monde", "session", "dim");
        attendre(29_999, false);
        attendre(1, true);
        assert publier(trame(actif), "monde", "session", "dim");
        attendre(30_000, true);
        assert publier(
                trame("{node_authorized:true,cpus:[{busy:false}]}"), "monde", "session", "dim");
        attendre(30_000, false);
        attendre(30_000, true);

        assert !publier(trame(actif), "monde", "ancienne", "dim");
        assert !publier(trame(actif), "monde", "session", "autre");
        attendre(30_000, false);
        attendre(30_000, true);
        for (String grille :
                new String[] {
                    "{node_authorized:false,cpus:[{busy:true}]}",
                    "{node_authorized:true,cpus:[null,{busy:'true'}]}",
                    "null",
                    "{}"
                }) {
            assert publier(trame(grille), "monde", "session", "dim");
            attendre(30_000, false);
            attendre(30_000, true);
        }
        JsonObject refus = trame(actif);
        refus.addProperty("droits_indisponibles", true);
        assert publier(refus, "monde", "session", "dim");
        attendre(30_000, false);
        attendre(30_000, true);
        assert publier(trame(actif), "monde", "session", "dim");
        attendre(30_000, true);
        attendre(30_000, false); // Réponse perdue, retour au rythme normal.
        mc.paused = true;
        attendre(30_000, false);
        mc.paused = false;
        Pont.actif = false;
        attendre(2_000, false);
        Pont.actif = true;
        attendre(0, true);
        assert publier(trame(actif), "monde", "session", "dim");
        oublierMonde();
        attendre(0, true);
        attendre(30_000, false);
        mc.screen = null;
        demander(mc);
        assert demande() != null;
        clock += 19_999;
        demander(mc);
        assert demande() == null;
        clock++;
        demander(mc);
        assert demande() != null;
        attendre(0, false);
        System.out.println("PASS cadence ME");
    }
}
