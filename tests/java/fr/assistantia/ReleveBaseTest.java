package fr.assistantia;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import net.minecraft.client.Minecraft;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.core.BlockPos;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.material.Fluid;
import net.minecraft.world.phys.BlockHitResult;

/**
 * Relevé complet de la base : pages rassemblées dans l'ordre, ids à nommer, noms et infobulles du
 * jeu gardés d'un relevé à l'autre, bloc regardé de la demande, dimension et portée du monde.
 */
public final class ReleveBaseTest {
    private static final Minecraft MC = Minecraft.getInstance();
    private static final Path FICHIER =
            Path.of(System.getProperty("test.game"), "kubejs", "assistant", "base.json");
    private static final String DIM = "minecraft:overworld";
    private static final String W = "m1_" + "a".repeat(64), S = "1".repeat(32);

    public static void main(String[] args) throws Exception {
        pages();
        taches();
        releves();
        System.out.println("ReleveBase OK");
    }

    private static void pages() {
        ReleveBase.Pages pages = new ReleveBase.Pages();
        String[] a = {"{\"a\":", "1,"}, b = {"\"b\":2}"};
        assert pages.ajouter("1|5", 1, 2, b, 0) == null : "page 1 alone";
        assert pages.ajouter("1|5", 1, 2, b, 10) == null : "duplicate page counted once";
        String[] tout = pages.ajouter("1|5", 0, 2, a, 20);
        assert tout != null && String.join("", tout).equals("{\"a\":1,\"b\":2}") : "page order";
        assert pages.ajouter("1|5", 0, 1, a, 30) != null : "single page survey";
        // Un autre relevé recommence : les pages du précédent sont oubliées.
        assert pages.ajouter("2|6", 0, 2, a, 0) == null;
        assert pages.ajouter("3|6", 1, 2, b, 1) == null : "another survey";
        assert pages.ajouter("2|6", 1, 2, b, 2) == null : "pages of survey 2 forgotten";
        assert pages.ajouter("2|6", 0, 2, a, 3) != null;
        // Une page en attente depuis plus de 60 s est oubliée.
        assert pages.ajouter("4|7", 0, 2, a, 0) == null;
        assert pages.ajouter("4|7", 1, 2, b, ReleveBase.OUBLI_PAGES_MS + 1) == null : "expired";
        assert pages.ajouter("4|7", 0, 2, a, ReleveBase.OUBLI_PAGES_MS + 2) != null;
        pages.ajouter("5|7", 0, 2, a, 0);
        pages.oublierSiAncien(ReleveBase.OUBLI_PAGES_MS + 1);
        assert pages.ajouter("5|7", 1, 2, b, ReleveBase.OUBLI_PAGES_MS + 2) == null : "tick expiry";
        // Un nombre de pages différent pour la même clé recommence aussi.
        assert pages.ajouter("6|7", 0, 3, a, 0) == null;
        assert pages.ajouter("6|7", 1, 2, b, 1) == null : "page count changed";
        assert pages.ajouter("6|7", 0, 2, a, 2) != null;
    }

    private static void taches() {
        JsonObject trame =
                JsonParser.parseString(
                                """
                {"machines":[
                  {"b":"gtceu:lv_input_bus","ctrl":[[1,0,0]],"ei":[["minecraft:iron_ingot",3]]},
                  {"b":"gtceu:large_chemical_reactor",
                   "cv":[{"f":"north","i":"gtceu:lv_conveyor_module","filtre":"gtceu:item_filter"}],
                   "rc":{"ii":[["gtceu:copper_dust",1],["gtceu:programmed_circuit",1,0]],
                         "if":[["gtceu:oxygen",1000]],"oi":[["gtceu:copper_oxide_dust",1,0.5]],
                         "of":[["gtceu:hydrogen",500]]},
                   "fi":[["",0,16000],["gtceu:oxygen",8000,16000]],
                   "fo":[["gtceu:hydrogen",100,16000]]},
                  "x",
                  {"b":"gtceu:steel_drum","fl":[["minecraft:water",4000,16000]],
                   "o":[["minecraft:stone",2]]}],
                 "types_tuyaux":[{"b":"gtceu:tin_small_item_pipe","k":"i"},"y"],
                 "covers_tuyaux":[{"p":[2,0,0],"cv":[{"i":"gtceu:lv_pump"}]}],
                 "me":[{"b":"ae2:cable_bus","parts":[["north","ae2:interface"],["south"]]},
                       {"b":"ae2:drive"}],
                 "types_autres":["functionalstorage:oak_1",""],
                 "tuyaux":{"pas":"une liste"}}
                """)
                        .getAsJsonObject();
        List<String> attendues =
                List.of(
                        "o|gtceu:lv_input_bus",
                        "o|minecraft:iron_ingot",
                        "o|gtceu:large_chemical_reactor",
                        "o|gtceu:lv_conveyor_module",
                        "o|gtceu:item_filter",
                        "o|gtceu:copper_dust",
                        "o|gtceu:programmed_circuit",
                        "o|gtceu:copper_oxide_dust",
                        "o|gtceu:steel_drum",
                        "o|minecraft:stone",
                        "o|gtceu:tin_small_item_pipe",
                        "o|gtceu:lv_pump",
                        "o|ae2:cable_bus",
                        "o|ae2:interface",
                        "o|ae2:drive",
                        "o|functionalstorage:oak_1",
                        "f|gtceu:oxygen",
                        "f|gtceu:hydrogen",
                        "f|minecraft:water",
                        // Contrôleurs et machines simples d'abord, pièces ensuite.
                        "b|gtceu:large_chemical_reactor",
                        "b|gtceu:steel_drum",
                        "b|gtceu:lv_input_bus");
        List<String> taches = ReleveBase.taches(trame);
        assert taches.equals(attendues) : taches;
        assert ReleveBase.taches(new JsonObject()).isEmpty() : "empty survey";
    }

    private static void releves() throws Exception {
        Files.createDirectories(FICHIER.getParent());
        LocalPlayer joueur = new LocalPlayer();
        MC.player = joueur;
        MC.level = new Minecraft.Niveau(DIM);
        MC.connection = new Object();
        MC.hitResult = new BlockHitResult(new BlockPos(1, 64, 2));
        assert java.util.Arrays.equals(ReleveBase.viseeActuelle(), new int[] {1, 64, 2, 2});
        MC.screen = new Object();
        assert ReleveBase.viseeActuelle() == null;
        MC.screen = null;
        BuiltInRegistries.ITEM.put(
                "gtceu:large_chemical_reactor",
                new Item(
                        "Large Chemical Reactor",
                        "§aVoltage IN: §f32 EU/t",
                        "",
                        "l2",
                        "l3",
                        "l4",
                        "l5",
                        "l6",
                        "l7",
                        "l8",
                        "l9"));
        BuiltInRegistries.ITEM.put("minecraft:iron_ingot", new Item("§fIron Ingot"));
        BuiltInRegistries.ITEM.put(
                "gtceu:lv_input_bus", new Item("LV Input Bus", "Item Input for Multiblocks"));
        BuiltInRegistries.ITEM.put("gtceu:tin_small_item_pipe", new Item("Small Tin Item Pipe"));
        BuiltInRegistries.ITEM.put("ae2:interface", new Item("ME Interface"));
        BuiltInRegistries.ITEM.put("minecraft:chest", new Item("Chest"));
        // Un id de fluide qui est aussi un objet garde le nom du fluide.
        BuiltInRegistries.ITEM.put("gtceu:oxygen", new Item("Oxygen Cell"));
        BuiltInRegistries.FLUID.put("gtceu:oxygen", new Fluid("Oxygen"));
        // Bloc sans objet : nom du bloc.
        BuiltInRegistries.BLOCK.put("ae2:cable_bus", new Block("ME Cable Bus"));

        // Arrivée en jeu : aucun relevé avant 20 s, sauf à l'ouverture du menu.
        ReleveBase.tick(MC);
        assert ReleveBase.demande() == null : "no periodic survey right after arrival";
        ReleveBase.demander(MC);
        CompoundTag demande = ReleveBase.demande();
        assert demande != null
                        && demande.getInt("n") == 1
                        && demande.getString("dimension").equals(DIM)
                        && !demande.contains("x")
                : "request: number and dimension only";
        assert ReleveBase.demande() == null : "request handed once";
        ReleveBase.demander(MC);
        assert ReleveBase.demande() == null : "menu reopened within 20 s";

        // Pages dans le désordre, lues sur le fil de lecture puis nommées au tick.
        envoyer(7, 1, trame(DIM, 1), "", "", "");
        JsonObject base = attendre(null, 5000);
        assert base != null : "base.json written";
        // Objet, fluide avant l'objet du même id, bloc sans objet ; ids inconnus omis.
        JsonObject noms = base.getAsJsonObject("noms");
        JsonObject nomsAttendus =
                JsonParser.parseString(
                                """
                {"gtceu:large_chemical_reactor":"Large Chemical Reactor",
                 "minecraft:iron_ingot":"Iron Ingot","gtceu:lv_input_bus":"LV Input Bus",
                 "gtceu:tin_small_item_pipe":"Small Tin Item Pipe","ae2:cable_bus":"ME Cable Bus",
                 "ae2:interface":"ME Interface","minecraft:chest":"Chest","gtceu:oxygen":"Oxygen"}
                """)
                        .getAsJsonObject();
        assert noms.equals(nomsAttendus) : noms;
        JsonObject bulles = base.getAsJsonObject("infobulles");
        assert new ArrayList<>(bulles.keySet())
                        .equals(List.of("gtceu:large_chemical_reactor", "gtceu:lv_input_bus"))
                : bulles;
        assert bulles.get("gtceu:large_chemical_reactor")
                        .equals(
                                tableau(
                                        "Voltage IN: 32 EU/t",
                                        "l2",
                                        "l3",
                                        "l4",
                                        "l5",
                                        "l6",
                                        "l7",
                                        "l8"))
                : "8 lines without the name, blank lines or formatting codes";
        assert base.get("cible").equals(tableau(1, 64, 2)) : "target of request 1";
        assert base.get("recu").getAsLong() > 0 && !base.has("monde_actif");
        assert base.get("dimension").getAsString().equals(DIM)
                        && base.get("n").getAsInt() == 1
                        && base.getAsJsonArray("machines").size() == 2
                        && base.getAsJsonArray("types_autres").size() == 1
                        && base.get("masques").getAsInt() == 2
                : "survey content kept";
        assert ReleveBase.erreur().isEmpty();

        // Relevé suivant : noms et infobulles déjà connus, aucun nouvel appel au jeu ; une
        // demande sans bloc regardé n'écrit pas de cible.
        int nomsLus = ItemStack.noms, bullesLues = ItemStack.bulles;
        int lectures = BuiltInRegistries.lectures;
        String avant = Files.readString(FICHIER);
        envoyer(8, 99, trame(DIM, 2), "", "", "");
        base = attendre(avant, 5000);
        assert base != null && base.get("n").getAsInt() == 2 : "second survey written";
        assert ItemStack.noms == nomsLus
                        && ItemStack.bulles == bullesLues
                        && BuiltInRegistries.lectures == lectures
                : "names and tooltips cached";
        assert base.getAsJsonObject("noms").size() == 8 && !base.has("cible");

        // La suite tourne sans fil de lecture : chaque relevé est complet au retour.
        ReleveBase.lecteur = Runnable::run;

        // Une autre langue relit les noms.
        MC.options.languageCode = "en_us";
        avant = Files.readString(FICHIER);
        envoyer(9, 99, trame(DIM, 3), "", "", "");
        base = attendre(avant, 2000);
        assert base != null && ItemStack.noms > nomsLus : "names read again in a new language";

        // Relevé d'une autre dimension, JSON illisible, en-têtes invalides : rien d'écrit.
        avant = Files.readString(FICHIER);
        envoyer(10, 99, trame("minecraft:the_nether", 4), "", "", "");
        assert attendre(avant, 200) == null && ReleveBase.erreur().isEmpty() : "other dimension";
        assert ReleveBase.transmettre(page(11, 99, 0, 1, "{oops"), 1, "", "", "");
        assert attendre(avant, 200) == null : "malformed survey never written";
        String erreur = ReleveBase.erreur();
        assert erreur.contains("illisible") && ReleveBase.erreur().isEmpty() : erreur;
        assert !ReleveBase.transmettre(page(12, 99, 0, 9, "{}"), 1, "", "", "") : "9 pages";
        assert ReleveBase.erreur().contains("refus") : "invalid header reported";
        assert !ReleveBase.transmettre(page(12, 99, 2, 2, "{}"), 1, "", "", "") : "page 2 of 2";
        assert !ReleveBase.transmettre(page(12, 99, 0, 0, "{}"), 1, "", "", "") : "0 pages";
        assert ReleveBase.erreur().contains("refus");
        CompoundTag trente = page(13, 99, 0, 1, new String[31]);
        assert !ReleveBase.transmettre(trente, 31, "", "", "")
                        && !ReleveBase.transmettre(trente, 0, "", "", "")
                        && !ReleveBase.transmettre(null, 1, "", "", "")
                        && ReleveBase.erreur().isEmpty()
                : "part count bounds";
        assert attendre(avant, 100) == null;

        // Partie changée entre la dernière page et l'écriture : rien d'écrit.
        envoyer(14, 99, trame(DIM, 5), "", "", "");
        MC.level = new Minecraft.Niveau("minecraft:the_nether");
        assert attendre(avant, 100) == null : "dimension changed before writing";
        MC.level = new Minecraft.Niveau(DIM);
        envoyer(15, 99, trame(DIM, 6), "", "", "");
        MC.player = null;
        ReleveBase.tick(MC);
        MC.player = joueur;
        assert attendre(avant, 100) == null : "player gone before writing";
        envoyer(16, 1, trame(DIM, 7), "", "", "");
        MC.connection = new Object();
        assert attendre(avant, 100) == null : "connection changed before writing";
        ReleveBase.demander(MC);
        demande = ReleveBase.demande();
        assert demande != null && demande.getInt("n") == 2 : "menu request on the new connection";
        MC.hitResult = null;
        envoyer(17, 1, trame(DIM, 8), "", "", "");
        base = attendre(avant, 2000);
        assert base != null && base.get("n").getAsInt() == 8 && !base.has("cible")
                : "targets of the previous connection forgotten";

        // Monde isolé : portée de la connexion écrite ; une autre session n'écrit rien.
        IdentiteMonde.isole = true;
        IdentiteMonde.mondeActif = W;
        IdentiteMonde.sessionActive = S;
        avant = Files.readString(FICHIER);
        envoyer(18, 99, trame(DIM, 9), W, S, DIM);
        base = attendre(avant, 2000);
        assert base != null
                        && base.get("monde_actif").getAsString().equals(W)
                        && base.get("session_monde").getAsString().equals(S)
                        && base.get("dimension_monde").getAsString().equals(DIM)
                : "scope written";
        avant = Files.readString(FICHIER);
        envoyer(19, 99, trame(DIM, 10), W, "2".repeat(32), DIM);
        assert attendre(avant, 100) == null : "page of another session never written";
        IdentiteMonde.isole = false;
        envoyer(20, 99, trame(DIM, 10), W, S, DIM);
        base = attendre(avant, 2000);
        assert base != null && base.get("session_monde").getAsString().equals(S)
                : "scope also written in legacy mode";
        avant = Files.readString(FICHIER);
        IdentiteMonde.mondeActif = "";
        IdentiteMonde.sessionActive = "";

        // Hors du thread du jeu, chaque page y est renvoyée avant d'être rassemblée.
        MC.memeThread = false;
        envoyer(20, 99, trame(DIM, 11), "", "", "");
        MC.memeThread = true;
        assert attendre(avant, 100) == null && MC.taches.size() == 3 : "pages queued";
        MC.taches.forEach(Runnable::run);
        MC.taches.clear();
        base = attendre(avant, 2000);
        assert base != null && base.get("n").getAsInt() == 11 : "queued pages assembled";

        // 150 infobulles au plus, des machines les plus proches.
        StringBuilder machines = new StringBuilder();
        for (int i = 0; i < 160; i++) {
            BuiltInRegistries.ITEM.put("gtceu:m" + i, new Item("M" + i, "ligne " + i));
            machines.append(i == 0 ? "" : ",").append("{\"b\":\"gtceu:m").append(i).append("\"}");
        }
        avant = Files.readString(FICHIER);
        envoyer(
                21,
                99,
                "{\"dimension\":\"" + DIM + "\",\"machines\":[" + machines + "]}",
                "",
                "",
                "");
        base = attendre(avant, 5000);
        bulles = base.getAsJsonObject("infobulles");
        assert bulles.size() == ReleveBase.INFOBULLES_MAX
                        && bulles.has("gtceu:m149")
                        && !bulles.has("gtceu:m150")
                        && base.getAsJsonObject("noms").size() == 160
                : "150 tooltips at most";

        // Infobulles lentes : le travail se répartit sur plusieurs ticks.
        for (int i = 0; i < 3; i++) {
            Item lent = new Item("Lent " + i, "ligne");
            lent.lentMs = 3;
            BuiltInRegistries.ITEM.put("gtceu:lent" + i, lent);
        }
        avant = Files.readString(FICHIER);
        envoyer(
                22,
                99,
                "{\"dimension\":\""
                        + DIM
                        + "\",\"machines\":[{\"b\":\"gtceu:lent0\"},{\"b\":\"gtceu:lent1\"},"
                        + "{\"b\":\"gtceu:lent2\"}]}",
                "",
                "",
                "");
        ReleveBase.tick(MC);
        assert Ecritures.attendre(1000) && Files.readString(FICHIER).equals(avant)
                : "2 ms per tick at most";
        base = attendre(avant, 2000);
        assert base != null && base.getAsJsonObject("infobulles").size() == 3 : "finished later";

        // Une infobulle de mod qui échoue ne bloque ni les autres ni l'écriture.
        Item casse = new Item("Casse", "ligne");
        casse.casse = true;
        BuiltInRegistries.ITEM.put("gtceu:casse", casse);
        avant = Files.readString(FICHIER);
        envoyer(
                23,
                99,
                "{\"dimension\":\""
                        + DIM
                        + "\",\"machines\":[{\"b\":\"gtceu:casse\"},{\"b\":\"gtceu:m0\"}]}",
                "",
                "",
                "");
        base = attendre(avant, 2000);
        assert base != null
                        && !base.getAsJsonObject("infobulles").has("gtceu:casse")
                        && base.getAsJsonObject("infobulles").has("gtceu:m0")
                        && base.getAsJsonObject("noms").has("gtceu:casse")
                : "broken tooltip skipped";
        assert ReleveBase.erreur().isEmpty();
    }

    /** Un relevé du serveur ; machine et pièce, recette, pipes, AE2 et autres blocs. */
    private static String trame(String dimension, int n) {
        return """
                {"v":1,"n":%d,"t":1797024889463,"dimension":"%s","joueur":[241,75,152],
                 "zone":"claims","chunks":[[14,9]],"non_charges":[],"incomplets":[],
                 "tronque":false,"masques":2,
                 "machines":[
                  {"p":[1,64,2],"b":"gtceu:large_chemical_reactor","t":2,"f":1,
                   "rc":{"id":"gtceu:x","du":40,"eu":120,
                         "ii":[["minecraft:iron_ingot",2],["gtceu:inconnu",1,0],["Pas Un Id",1]],
                         "if":[["gtceu:oxygen",1000]]}},
                  {"p":[2,64,2],"b":"gtceu:lv_input_bus","ctrl":[[1,64,2]],
                   "ei":[["minecraft:iron_ingot",3]]}],
                 "tuyaux":[[3,64,2,0,12]],
                 "types_tuyaux":[{"b":"gtceu:tin_small_item_pipe","k":"i","r":0.25,"pr":4096}],
                 "covers_tuyaux":[],
                 "me":[{"p":[4,64,2],"b":"ae2:cable_bus","parts":[["north","ae2:interface"]]}],
                 "autres":[[5,64,2,0]],"types_autres":["minecraft:chest"],"erreurs":[]}
                """
                .formatted(n, dimension);
    }

    private static CompoundTag page(int releve, int demande, int page, int pages, String... p) {
        CompoundTag tag = new CompoundTag();
        tag.putInt("releve", releve);
        tag.putInt("demande", demande);
        tag.putInt("page", page);
        tag.putInt("pages", pages);
        tag.putInt("n", p.length);
        for (int i = 0; i < p.length; i++) {
            if (p[i] != null) tag.putString("p" + i, p[i]);
        }
        return tag;
    }

    /** Le relevé en 3 pages de 2 morceaux, envoyées de la dernière à la première. */
    private static void envoyer(
            int releve, int demande, String json, String monde, String session, String dim) {
        int pages = 3, morceaux = 2, taille = (json.length() + 5) / 6;
        for (int p = pages - 1; p >= 0; p--) {
            String[] parties = new String[morceaux];
            for (int m = 0; m < morceaux; m++) {
                int debut = Math.min(json.length(), (p * morceaux + m) * taille);
                parties[m] = json.substring(debut, Math.min(json.length(), debut + taille));
            }
            CompoundTag tag = page(releve, demande, p, pages, parties);
            assert ReleveBase.transmettre(tag, morceaux, monde, session, dim) : "page accepted";
        }
    }

    /** Ticks jusqu'à une nouvelle écriture de base.json ; null si rien n'est écrit à temps. */
    private static JsonObject attendre(String avant, long ms) throws Exception {
        long fin = System.currentTimeMillis() + ms;
        do {
            ReleveBase.tick(MC);
            Ecritures.attendre(1000);
            String lu = Files.exists(FICHIER) ? Files.readString(FICHIER) : null;
            if (lu != null && !lu.equals(avant)) {
                return JsonParser.parseString(lu).getAsJsonObject();
            }
            Thread.sleep(2);
        } while (System.currentTimeMillis() < fin);
        return null;
    }

    private static JsonArray tableau(Object... valeurs) {
        JsonArray tableau = new JsonArray();
        for (Object valeur : valeurs) {
            if (valeur instanceof Number n) tableau.add(n);
            else tableau.add(String.valueOf(valeur));
        }
        return tableau;
    }
}
