package fr.assistantia;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import java.lang.reflect.Method;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Pattern;

/**
 * Adapteurs publics AE2 et compteurs synthétiques. Le test insère les méthodes du collecteur solo.
 */
public final class PatternsSoloTest {
    // COLLECTEUR_SOLO

    interface Cle {
        String id();

        boolean hasTag();

        default Cle dropSecondary() {
            return this;
        }
    }

    record Objet(String id, boolean hasTag, boolean caps, CompoundTag nbt) implements Cle {
        Objet(String id) {
            this(id, false, false, null);
        }

        public Cle dropSecondary() {
            return new Objet(id);
        }
    }

    record Fluide(String id, boolean hasTag) implements Cle {}

    record CompoundTag(String recette) {
        boolean contains(String cle, int type) {
            assert cle.equals("recipe") && type == Tag.TAG_STRING;
            return recette != null;
        }

        String getString(String cle) {
            assert cle.equals("recipe");
            return recette;
        }
    }

    interface Tag {
        int TAG_STRING = 8;
    }

    record Pile(Cle quoi, long combien) {}

    record Entree(Pile[] possibles, long multiplicateur) {}

    record Details(Entree[] entrees, Pile[] sorties, Objet definition) {}

    interface Object2LongMap {
        record Entry<T>(T getKey, long getLongValue) {}
    }

    record Grille(List<?> inventaire) {
        public Grille stockage() {
            return this;
        }
    }

    record Api(
            Method stockage,
            Method inventaire,
            Method entrees,
            Method sorties,
            Method definition,
            Method possibles,
            Method multiplicateur,
            Method quoi,
            Method combien,
            Method id,
            Method sansSecondaire,
            Method tagObjet,
            Method tagFluide,
            Method nbt,
            Class<?> objet,
            Class<?> fluide) {}

    static Api api() throws ReflectiveOperationException {
        return new Api(
                Grille.class.getMethod("stockage"),
                Grille.class.getMethod("inventaire"),
                Details.class.getMethod("entrees"),
                Details.class.getMethod("sorties"),
                Details.class.getMethod("definition"),
                Entree.class.getMethod("possibles"),
                Entree.class.getMethod("multiplicateur"),
                Pile.class.getMethod("quoi"),
                Pile.class.getMethod("combien"),
                Cle.class.getMethod("id"),
                Cle.class.getMethod("dropSecondary"),
                Objet.class.getMethod("hasTag"),
                Fluide.class.getMethod("hasTag"),
                Objet.class.getMethod("nbt"),
                Objet.class,
                Fluide.class);
    }

    static Pile objet(String id) {
        return new Pile(new Objet("test:" + id), 1);
    }

    static final Pile PRODUIT = objet("sortie");
    static final Objet DEFINITION =
            new Objet("ae2:crafting_pattern", true, false, new CompoundTag("test:recette"));
    static final Pile MARQUE = new Pile(new Objet("test:prive", true, false, null), 1);
    static final Pile CAPS = new Pile(new Objet("test:capacite", false, true, null), 1);
    static final Pile EAU = new Pile(new Fluide("test:eau", false), 1);

    static Entree entree(Pile... options) {
        return new Entree(options, 1);
    }

    static Details details(Entree... entrees) {
        return new Details(entrees, new Pile[] {PRODUIT}, DEFINITION);
    }

    static Entree variantes(int n) {
        Pile[] options = new Pile[n];
        Arrays.setAll(options, i -> objet("v" + i));
        return entree(options);
    }

    static Catalogue catalogue(List<?> stock) throws Exception {
        Catalogue c = new Catalogue(api());
        c.stocks.add(stock(c, new Grille(stock)));
        return c;
    }

    static JsonObject provider(Catalogue c, int g, List<?> details) {
        JsonObject p = new JsonObject();
        p.addProperty("n", details.size());
        p.addProperty("g", g);
        c.ajouter(p, details);
        return p;
    }

    static JsonObject lire(Catalogue c) {
        JsonObject trame = new JsonObject();
        JsonArray reseaux = new JsonArray();
        for (Stock s : c.stocks) reseaux.add(new JsonObject());
        trame.add("reseaux", reseaux);
        return c.ajuster(trame);
    }

    static JsonObject objet(JsonObject trame, String cle, int i) {
        return trame.getAsJsonArray(cle).get(i).getAsJsonObject();
    }

    static JsonArray ligne(JsonObject trame, int index) {
        return objet(trame, "patterns", index).getAsJsonArray("i").get(0).getAsJsonArray();
    }

    static void comptes(JsonObject trame) {
        int omissions = 0;
        JsonArray providers = trame.getAsJsonArray("providers");
        int[] refs = new int[providers.size()];
        for (JsonElement p : trame.getAsJsonArray("patterns")) {
            for (JsonElement index : p.getAsJsonObject().getAsJsonArray("pv"))
                refs[index.getAsInt()]++;
        }
        for (int i = 0; i < providers.size(); i++) {
            JsonObject p = providers.get(i).getAsJsonObject();
            int omis = p.get("omis").getAsInt();
            omissions += omis;
            assert p.get("n").getAsInt() == refs[i] + omis + p.get("doublons").getAsInt() : p;
        }
        assert omissions == trame.get("patterns_omis").getAsInt();
        if (omissions > 0)
            assert trame.get("tronque").getAsBoolean() && trame.get("stock_partiel").getAsBoolean();
    }

    static void variantesEtGrilles() throws Exception {
        Catalogue c = catalogue(List.of(new Object2LongMap.Entry<>(objet("v6").quoi(), 13L)));
        c.stocks.add(
                stock(c, new Grille(List.of(new Object2LongMap.Entry<>(objet("v6").quoi(), 30L)))));
        Details bon = details(variantes(7));
        Entree limite = variantes(256);
        Details complet = details(limite, limite);
        Details doublon = details(new Entree(new Pile[] {objet("v6"), objet("v6")}, 2));
        JsonObject p = provider(c, 0, List.of(bon, complet, bon, doublon));
        provider(c, 0, List.of(bon));
        provider(c, 1, List.of(bon));
        JsonObject t = lire(c);
        comptes(t);
        assert t.get("pattern_format").getAsInt() == 2 && !t.has("version_serveur");
        assert !t.get("tronque").getAsBoolean() && !t.get("stock_partiel").getAsBoolean();
        assert p.get("doublons").getAsInt() == 1;
        assert t.getAsJsonArray("patterns").size() == 4;
        assert objet(t, "patterns", 0).get("pv").toString().equals("[0,1]");
        assert objet(t, "patterns", 0).get("r").getAsString().equals("test:recette");
        assert ligne(t, 0).get(0).getAsJsonArray().size() == 7
                && ligne(t, 0).get(2).getAsInt() == 13;
        assert ligne(t, 1).get(0).getAsJsonArray().size() == 256;
        assert ligne(t, 2).get(0).getAsJsonArray().size() == 1;
        assert ligne(t, 2).get(1).getAsInt() == 2 && ligne(t, 2).get(2).getAsInt() == 13;
        assert ligne(t, 3).get(2).getAsInt() == 30;
        System.out.println("PASS grilles");
    }

    static void rejetComplet() throws Exception {
        Catalogue c = catalogue(List.of(new Object2LongMap.Entry<>(MARQUE.quoi(), 13L)));
        Entree sept = variantes(7);
        sept.possibles()[6] = MARQUE;
        Entree base = entree(objet("v"));
        Entree large = variantes(256);
        Details valide = details(base);
        List<?> cas =
                Arrays.asList(
                        details(sept),
                        new Details(
                                new Entree[] {entree(EAU)},
                                new Pile[] {PRODUIT, MARQUE},
                                DEFINITION),
                        details(entree(CAPS)),
                        details(variantes(257)),
                        details(large, large, base),
                        details(new Entree[33]),
                        details(),
                        new Details(new Entree[] {base}, new Pile[9], DEFINITION),
                        new Details(new Entree[] {base}, new Pile[0], DEFINITION),
                        details(entree(new Pile(null, 1))),
                        details(entree(new Pile(PRODUIT.quoi(), -1))),
                        details(new Entree(new Pile[] {PRODUIT}, 0)),
                        details(new Entree(new Pile[] {new Pile(PRODUIT.quoi(), ENTIER_SUR)}, 2)),
                        new Details(
                                new Entree[] {base},
                                new Pile[] {new Pile(PRODUIT.quoi(), Long.MAX_VALUE)},
                                DEFINITION),
                        details(entree(objet("v"), new Pile(objet("v").quoi(), 2))),
                        details(entree(objet("v"), EAU)),
                        details(entree(new Pile(new Fluide("test:prive", true), 1))),
                        null,
                        details(entree()),
                        new Object(),
                        new Details(
                                new Entree[] {entree(objet("/prive"))},
                                new Pile[] {PRODUIT},
                                new Objet(
                                        "test:type", true, false, new CompoundTag("test:/prive"))),
                        new Details(
                                new Entree[] {entree(objet("a".repeat(188)))},
                                new Pile[] {PRODUIT},
                                new Objet(
                                        "test:type",
                                        true,
                                        false,
                                        new CompoundTag("test:" + "a".repeat(188)))),
                        valide);
        JsonObject p = provider(c, 0, cas);
        JsonObject t = lire(c);
        comptes(t);
        String[] codes = {
            "tagged_input",
            "tagged_output",
            "secondary_key",
            "variant_limit",
            "variant_budget",
            "input_count",
            "input_count",
            "output_count",
            "output_count",
            "invalid_key",
            "invalid_amount",
            "invalid_amount",
            "invalid_amount",
            "invalid_amount",
            "mixed_options",
            "mixed_options",
            "tagged_input",
            "invalid_pattern",
            "invalid_key",
            "read_error",
            "invalid_key",
            "invalid_key"
        };
        assert p.get("omis").getAsInt() == codes.length && t.getAsJsonArray("patterns").size() == 1;
        assert t.getAsJsonArray("fluides").isEmpty();
        assert !t.toString().contains("prive") && !t.toString().contains("capacite");
        for (int i = 0; i < codes.length; i++) {
            JsonObject r = objet(p, "rejets", i);
            assert r.get("i").getAsInt() == i && r.get("code").getAsString().equals(codes[i]) : r;
            assert Set.of("i", "code", "variants", "r").containsAll(r.keySet());
            if (r.has("r")) assert r.get("r").getAsString().equals("test:recette");
        }
        assert objet(p, "rejets", 0).get("r").getAsString().equals("test:recette");
        assert objet(p, "rejets", 3).get("variants").getAsInt() == 257;
        assert objet(p, "rejets", 4).get("variants").getAsInt() == 513;
        System.out.println("PASS rejets");
    }

    static void stocks() throws Exception {
        Catalogue c =
                catalogue(
                        List.of(
                                new Object2LongMap.Entry<>(objet("prive").quoi(), 11L),
                                new Object2LongMap.Entry<>(MARQUE.quoi(), 25L),
                                new Object2LongMap.Entry<>(CAPS.quoi(), 26L),
                                new Object2LongMap.Entry<>(objet("commun").quoi(), 25L),
                                new Object2LongMap.Entry<>(new Fluide("test:commun", false), 27L),
                                new Object2LongMap.Entry<>(new Fluide("test:melange", false), 300L),
                                new Object2LongMap.Entry<>(EAU.quoi(), 999L),
                                new Object2LongMap.Entry<>(objet("gros").quoi(), ENTIER_SUR),
                                new Object2LongMap.Entry<>(objet("petit").quoi(), 1L)));
        provider(
                c,
                0,
                List.of(
                        details(entree(objet("prive"))), details(entree(objet("capacite"))),
                        details(entree(objet("commun"))), details(entree(objet("melange"))),
                        details(entree(objet("gros"), objet("petit"))), details(entree(EAU))));
        JsonObject t = lire(c);
        comptes(t);
        assert t.get("stock_partiel").getAsBoolean() && !t.get("tronque").getAsBoolean();
        JsonObject grille = objet(t, "reseaux", 0);
        assert grille.get("stock_ambigu_total").getAsInt() == 4;
        assert grille.getAsJsonObject("stock")
                .keySet()
                .equals(Set.of("test:eau", "test:gros", "test:petit"));
        assert grille.getAsJsonArray("stock_fluides").get(0).getAsString().equals("test:eau");
        for (int i = 0; i < 5; i++) assert ligne(t, i).get(2).isJsonNull();
        assert ligne(t, 5).get(2).getAsInt() == 999;
        Catalogue indisponible =
                catalogue(List.of(new Object2LongMap.Entry<>(EAU.quoi(), 99L), new Object()));
        provider(indisponible, 0, List.of(details(entree(EAU))));
        JsonObject sansStock = lire(indisponible);
        assert sansStock.get("stock_partiel").getAsBoolean();
        assert ligne(sansStock, 0).get(2).isJsonNull();
        assert objet(sansStock, "reseaux", 0).getAsJsonObject("stock").size() == 0;
        Catalogue borne = catalogue(List.of());
        borne.clesLues = CLES_STOCK_MAX - 1;
        var uneCle = new Object2LongMap.Entry<>(EAU.quoi(), 99L);
        Stock dernier = stock(borne, new Grille(List.of(uneCle)));
        assert dernier.quantite("test:eau", true) == 99L;
        Stock trop = stock(borne, new Grille(List.of(uneCle)));
        assert trop.quantite("test:eau", true) == null;
        borne.clesLues = CLES_STOCK_MAX - 1;
        Stock partiel = stock(borne, new Grille(List.of(uneCle, uneCle)));
        assert partiel.quantite("test:eau", true) == null;
        System.out.println("PASS stock");
    }

    static void limites() throws Exception {
        Catalogue c = catalogue(List.of());
        Details bon = details(variantes(1));
        for (int i = 0; i < 17; i++) provider(c, 0, List.of(bon));
        for (int i = 0; i < 9; i++) provider(c, 0, Collections.nCopies(40, null));
        JsonObject t = lire(c);
        comptes(t);
        assert t.get("patterns_omis").getAsInt() == 361;
        assert objet(t, "patterns", 0).getAsJsonArray("pv").size() == 16;
        assert objet(objet(t, "providers", 16), "rejets", 0)
                .get("code")
                .getAsString()
                .equals("provider_limit");
        int total = 0;
        for (JsonElement p : t.getAsJsonArray("providers")) {
            int n = p.getAsJsonObject().getAsJsonArray("rejets").size();
            assert n <= 32;
            total += n;
        }
        assert total == 256;
        Catalogue plein = catalogue(List.of());
        List<Details> liste = new ArrayList<>();
        for (int i = 0; i <= 2000; i++) liste.add(details(entree(objet("v" + i))));
        JsonObject p = provider(plein, 0, liste);
        JsonObject pleinLu = lire(plein);
        comptes(pleinLu);
        assert pleinLu.getAsJsonArray("patterns").size() == 2000;
        assert objet(p, "rejets", 0).get("code").getAsString().equals("pattern_limit");
        System.out.println("PASS limites");
    }

    static void taille() throws Exception {
        Catalogue c = catalogue(List.of());
        Details bon = details(variantes(1));
        List<Details> liste = new ArrayList<>(List.of(bon));
        for (int i = 0; i < 7; i++) {
            Pile[] options = new Pile[256];
            String prefixe = "test:" + "f".repeat(165) + i + "_";
            Arrays.setAll(options, j -> new Pile(new Fluide(prefixe + j, false), 1));
            liste.add(details(entree(options)));
        }
        Details retire = liste.get(7);
        liste.add(retire);
        JsonObject p = provider(c, 0, liste);
        JsonObject q = provider(c, 0, Collections.nCopies(40, retire));
        // Les patterns tiennent seuls, les identifiants de fluides font dépasser la taille totale.
        JsonObject t = lire(c);
        comptes(t);
        assert t.toString().length() <= TAILLE_MAX;
        assert t.getAsJsonArray("fluides").size() == 6 * 256;
        assert p.get("doublons").getAsInt() == 0 && q.get("doublons").getAsInt() == 0;
        assert q.get("omis").getAsInt() == 40 && q.getAsJsonArray("rejets").size() == 32;
        assert t.get("patterns_omis").getAsInt() == 42;
        assert objet(p, "rejets", 0).get("code").getAsString().equals("payload_limit");
        System.out.println("PASS taille");
    }

    enum Direction {
        DOWN,
        UP,
        NORTH,
        SOUTH,
        WEST,
        EAST
    }

    record Noeud(Object grille) {}

    record Hote(Noeud direct, Noeud ouest, Noeud est) {
        public Noeud noeud(Direction face) {
            if (face == null) return direct;
            return face == Direction.WEST ? ouest : face == Direction.EAST ? est : null;
        }
    }

    static void faces() throws Exception {
        Method noeud = Hote.class.getMethod("noeud", Direction.class);
        Method grille = Noeud.class.getMethod("grille");
        Noeud a = new Noeud(new Object()), b = new Noeud(new Object());
        assert grilleExposee(noeud, grille, new Hote(null, null, null)) == null;
        assert grilleExposee(noeud, grille, new Hote(a, null, null)) == a.grille();
        assert grilleExposee(noeud, grille, new Hote(null, a, new Noeud(a.grille()))) == a.grille();
        assert grilleExposee(noeud, grille, new Hote(null, a, b)) == null;
        assert grilleExposee(noeud, grille, new Hote(null, a, new Noeud(null))) == null;
    }

    public static void main(String[] args) throws Exception {
        faces();
        variantesEtGrilles();
        rejetComplet();
        stocks();
        limites();
        taille();
    }
}
