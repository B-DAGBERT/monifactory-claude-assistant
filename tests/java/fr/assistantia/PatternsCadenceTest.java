package fr.assistantia;

import com.google.gson.*;
import java.util.regex.*;

/** Horloge simulée, vraie cadence, file KubeJS et publication de PatternsMe. */
public class PatternsCadenceTest {
    static long clock = 1_000_000;
    static int lecturesSolo;
    static String session = "session";
    static final Minecraft mc = new Minecraft();
    static final Object FICHIER = new Object();

    static class MinecraftServer {}

    static class Minecraft {
        Object level = new Object(), player = new Object(), screen = new Object();
        boolean paused;
        MinecraftServer serveur;

        void execute(Runnable r) {
            r.run();
        }

        boolean isSameThread() {
            return true;
        }

        boolean isPaused() {
            return paused;
        }

        static Minecraft getInstance() {
            return mc;
        }

        MinecraftServer getSingleplayerServer() {
            return serveur;
        }
    }

    static class CompoundTag {
        int n;
        String p0 = "";

        void putInt(String k, int v) {
            if (k.equals("n")) n = v;
        }

        void putString(String k, String v) {}

        String getString(String k) {
            return k.equals("p0") ? p0 : "";
        }

        CompoundTag copy() {
            return this;
        }
    }

    static class EchangesKubeJS {
        static boolean v20;

        static boolean serveurPatterns(String monde, String session, String dimension, long t) {
            return v20;
        }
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
        assert s == m.serveur && d.equals("dim");
        lecturesSolo++;
    }

    static String dimensionActuelle(Minecraft m) {
        return "dim";
    }

    static String mondeCourant() {
        return "monde";
    }

    static String sessionCourante() {
        return session;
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

    static JsonObject grilles(int nombre, String actif) {
        var trame = trame("{node_authorized:true,cpus:[]},".repeat(nombre - 1) + actif);
        trame.addProperty("version_serveur", 20.0);
        trame.addProperty("tronque", nombre == 16);
        var scan = new JsonObject();
        scan.addProperty("seen", (double) nombre);
        scan.addProperty("limited", nombre == 16);
        trame.add("grid_scan", scan);
        for (int i = 0; i < nombre; i++) {
            var p = new JsonArray();
            p.add(i);
            p.add(64);
            p.add(0);
            trame.getAsJsonArray("reseaux").get(i).getAsJsonObject().add("p", p);
        }
        return trame;
    }

    static boolean reponse(JsonObject t, int numero) {
        t.addProperty("n", (double) numero);
        var d = new CompoundTag();
        d.p0 = t.toString();
        return transmettre(d, 1, "monde", session, "dim");
    }

    static void reseauxEtendus(String actif) {
        for (int n : new int[] {5, 15, 16}) {
            JsonObject trame = grilles(n, actif);
            assert publier(trame, "monde", session, "dim");
            attendre(29_999, false);
            attendre(1, true);
            trame.remove("version_serveur");
            assert autocraftEnCours(trame); // lecture solo native
            trame.addProperty("version_serveur", 19);
            assert !autocraftEnCours(trame);
            trame.addProperty("version_serveur", 20);
            trame.getAsJsonObject("grid_scan").addProperty("limited", n != 16);
            assert !autocraftEnCours(trame);
            trame.getAsJsonObject("grid_scan").addProperty("limited", n == 16);
            trame.getAsJsonObject("grid_scan").addProperty("seen", n - 1);
            assert !autocraftEnCours(trame);
            trame.remove("grid_scan");
            assert !autocraftEnCours(trame);
        }
        assert !autocraftEnCours(grilles(17, actif));
        for (int n : new int[] {16, 17, 63, 64, 65}) {
            var large = grilles(n, actif);
            large.addProperty("version_serveur", 21);
            large.getAsJsonObject("grid_scan").addProperty("limited", false);
            assert autocraftEnCours(large) == (n <= 64);
            large.getAsJsonObject("grid_scan").addProperty("limited", true);
            large.addProperty("tronque", true);
            assert autocraftEnCours(large) == (n == 64);
            large.addProperty("tronque", false);
            assert !autocraftEnCours(large);
        }
        var incomplete = grilles(16, actif);
        incomplete.addProperty("tronque", false);
        assert !autocraftEnCours(incomplete);
        assert !autocraftEnCours(grilles(16, "{node_authorized:false,cpus:[{busy:true}]}"));
        var t = grilles(16, actif);
        t.addProperty("droits_indisponibles", true);
        assert !autocraftEnCours(t);
        var d = new CompoundTag();
        d.p0 = trame(actif).toString() + " ".repeat(TAILLE_MAX);
        assert !transmettre(d, 1, "monde", session, "dim");
        d.p0 = trame(actif).toString();
        assert !transmettre(d, 2, "monde", session, "dim");
    }

    static void serveurIntegre(String actif) {
        oublierMonde();
        mc.serveur = new MinecraftServer();
        demander(mc);
        assert lecturesSolo == 1 && demande() == null;
        EchangesKubeJS.v20 = true;
        clock += 20_000;
        demander(mc);
        int n = demande().n;
        assert !reponse(grilles(16, actif), n - 1);
        JsonObject ancien = grilles(4, actif);
        ancien.addProperty("version_serveur", 19);
        assert !reponse(ancien, n);
        assert reponse(grilles(16, actif), n);
        assert !reponse(grilles(16, actif), n) : "double réponse";
        attendre(29_999, false);
        clock++;
        tick(mc);
        n = demande().n;
        assert lecturesSolo == 1;
        var refus = trame("");
        refus.addProperty("droits_indisponibles", true);
        refus.addProperty("version_serveur", 20);
        assert reponse(refus, n);
        attendre(20_000, false);
        assert lecturesSolo == 1 : "un refus doit rester un refus";
        clock += 40_000;
        tick(mc);
        n = demande().n;
        attendre(19_999, false);
        assert lecturesSolo == 1;
        attendre(1, false);
        assert lecturesSolo == 2 : "absence de réponse du script";
        assert !reponse(grilles(16, actif), n) : "réponse tardive";
        attendre(59_999, false);
        attendre(1, true);
        session = "suivante";
        attendre(20_000, false);
        assert lecturesSolo == 2 : "ancien monde";
        demander(mc);
        assert demande() != null;
        oublierMonde();
        attendre(20_000, false);
        assert lecturesSolo == 2;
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
        reseauxEtendus(actif);
        serveurIntegre(actif);
        System.out.println("PASS cadence ME");
    }
}
