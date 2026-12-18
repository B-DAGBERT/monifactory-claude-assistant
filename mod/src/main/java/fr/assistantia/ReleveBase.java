package fr.assistantia;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.Executor;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicReference;
import java.util.regex.Pattern;
import net.minecraft.client.Minecraft;
import net.minecraft.core.BlockPos;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.ResourceLocation;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.minecraft.world.item.TooltipFlag;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.material.Fluid;
import net.minecraft.world.level.material.Fluids;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.HitResult;
import net.minecraftforge.fluids.FluidStack;
import net.minecraftforge.fml.loading.FMLPaths;

/**
 * Relevé complet de la base pour l'IA de Discussion : machines GregTech (recette, tier, pièces,
 * bobines, covers, tampons), pipes et câbles, blocs AE2 et autres blocs à entité des chunks de la
 * base. Le script serveur le relève à la demande (canal assistant_ia_base) et répond en pages, que
 * le script client rend ici une à une. Les pages se rassemblent sur le thread du jeu, le JSON se
 * lit sur un fil à part, puis les noms affichés, les infobulles des machines et le bloc regardé
 * s'ajoutent sur le thread du jeu (2 ms par tick au plus, noms gardés d'un relevé à l'autre) avant
 * l'écriture de base.json sur le fil d'écriture. L'ouverture du menu relance le relevé au plus
 * toutes les 20 s, le jeu toutes les 3 min tant que l'assistant tourne.
 */
public final class ReleveBase {
    private static final Path FICHIER =
            FMLPaths.GAMEDIR.get().resolve("kubejs").resolve("assistant").resolve("base.json");
    static final long PERIODE_MS = 180_000;
    static final long ECART_MIN_MS = 20_000;
    static final long ARRIVEE_MS = 20_000;
    static final long OUBLI_PAGES_MS = 60_000;
    static final int PAGES_MAX = 8;
    static final int PARTIES_MAX = 30;
    static final int NOMS_MAX = 20_000;
    static final int INFOBULLES_MAX = 150;
    static final int LIGNES_MAX = 8;
    static final long BUDGET_NS = 2_000_000;
    private static final int CIBLES_MAX = 16;
    private static final int CACHE_MAX = 50_000;
    private static final double PORTEE = 24;
    private static final Pattern CODES = Pattern.compile("(?i)§[0-9a-fk-or]");
    private static final String[] OBJETS_MACHINE = {"ei", "eo", "o"};
    private static final String[] FLUIDES_MACHINE = {"fi", "fo", "fl"};

    // Thread du jeu seulement : demandes, pages en attente, relevé à nommer et noms connus.
    private static CompoundTag enAttente;
    private static int numero;
    private static long derniere;
    private static Object connexion;
    private static long generation;
    private static Travail travail;
    private static String langue = "";
    private static final Pages PAGES = new Pages();
    private static final Map<Integer, int[]> CIBLES = new LinkedHashMap<>();
    private static final Map<String, String> NOMS = new HashMap<>();
    private static final Map<String, List<String>> BULLES = new HashMap<>();

    // Relevé lu par le fil de lecture, repris au tick suivant ; erreur rendue au script.
    private static final AtomicReference<Travail> LU = new AtomicReference<>();
    private static volatile String erreur = "";

    /** Lecture du JSON hors du thread du jeu ; un test peut la rendre synchrone. */
    static Executor lecteur =
            Executors.newSingleThreadExecutor(
                    tache -> {
                        Thread fil = new Thread(tache, "assistantia-releve-base");
                        fil.setDaemon(true);
                        fil.setPriority(Thread.MIN_PRIORITY);
                        return fil;
                    });

    private ReleveBase() {}

    /** Ouverture du menu : relever la base avant la question, avec le bloc regardé. */
    public static void demander(Minecraft mc) {
        preparer(mc, ECART_MIN_MS, true);
    }

    /**
     * À chaque tick : reprend le relevé lu, le nomme dans la limite de 2 ms puis l'écrit ; prépare
     * un relevé toutes les 3 min tant que l'assistant tourne.
     */
    public static void tick(Minecraft mc) {
        try {
            suivreConnexion(mc);
            long maintenant = System.currentTimeMillis();
            PAGES.oublierSiAncien(maintenant);
            Travail lu = LU.getAndSet(null);
            if (lu != null && lu.generation == generation) travail = lu;
            if (mc.player == null || mc.level == null) {
                travail = null;
                return;
            }
            if (travail != null && nommer(mc, travail)) {
                Travail fini = travail;
                travail = null;
                publier(mc, fini);
            }
            if (maintenant - derniere >= PERIODE_MS) preparer(mc, PERIODE_MS, false);
        } catch (RuntimeException e) {
            travail = null;
            erreur = "relevé de la base non écrit : " + e;
        }
    }

    /**
     * Nouvelle connexion : rien de la partie précédente ne passe, et le premier relevé se fait 20 s
     * après l'arrivée (le temps que les chunks se chargent) ; le menu peut le demander avant.
     */
    private static void suivreConnexion(Minecraft mc) {
        Object lien = mc.getConnection();
        if (lien == connexion) return;
        connexion = lien;
        generation++;
        enAttente = null;
        travail = null;
        CIBLES.clear();
        PAGES.vider();
        derniere = System.currentTimeMillis() - PERIODE_MS + ARRIVEE_MS;
    }

    private static void preparer(Minecraft mc, long ecart, boolean viser) {
        if (mc.player == null || mc.level == null || !Pont.assistantActif()) return;
        long maintenant = System.currentTimeMillis();
        if (maintenant - derniere < ecart) return;
        CompoundTag d = new CompoundTag();
        d.putInt("n", ++numero);
        d.putString("dimension", dimensionActuelle(mc));
        // Le bloc regardé s'écrit avec le relevé qui sert cette demande.
        BlockPos cible = viser ? cible(mc) : null;
        if (cible != null) {
            CIBLES.put(numero, new int[] {cible.getX(), cible.getY(), cible.getZ()});
            if (CIBLES.size() > CIBLES_MAX) CIBLES.remove(CIBLES.keySet().iterator().next());
        }
        enAttente = d;
        derniere = maintenant;
    }

    /** Visée de Minecraft pour etat.json. Un MISS ne déclenche aucun rayon supplémentaire. */
    public static int[] viseeActuelle() {
        Minecraft mc = Minecraft.getInstance();
        if (mc.level == null
                || mc.player == null
                || mc.screen != null
                || !(mc.hitResult instanceof BlockHitResult bloc)
                || bloc.getType() != HitResult.Type.BLOCK) return null;
        var pos = bloc.getBlockPos();
        return new int[] {pos.getX(), pos.getY(), pos.getZ(), bloc.getDirection().ordinal()};
    }

    /** Le bloc regardé : à portée de main, sinon jusqu'à 24 blocs dans la ligne de visée. */
    static BlockPos cible(Minecraft mc) {
        if (mc.hitResult instanceof BlockHitResult bloc && bloc.getType() == HitResult.Type.BLOCK) {
            return bloc.getBlockPos();
        }
        if (mc.player == null) return null;
        HitResult loin = mc.player.pick(PORTEE, 1.0f, false);
        return loin instanceof BlockHitResult bloc && bloc.getType() == HitResult.Type.BLOCK
                ? bloc.getBlockPos()
                : null;
    }

    /** Lu par le script client à chaque tick : la demande en attente, rendue une seule fois. */
    public static CompoundTag demande() {
        CompoundTag d = enAttente;
        enAttente = null;
        return d;
    }

    /** Erreur du dernier relevé (illisible, page invalide), rendue une seule fois (vide sinon). */
    public static String erreur() {
        String e = erreur;
        if (!e.isEmpty()) erreur = "";
        return e;
    }

    /**
     * Une page de la réponse du serveur, déjà acceptée par le script pour ce contexte. Les pages se
     * rassemblent sur le thread du jeu ; le relevé complet se lit sur le fil de lecture.
     */
    public static boolean transmettre(
            CompoundTag donnees, int parties, String monde, String session, String dimension) {
        if (donnees == null || parties < 1 || parties > PARTIES_MAX) return false;
        try {
            int page = donnees.getInt("page"), pages = donnees.getInt("pages");
            if (pages < 1 || pages > PAGES_MAX || page < 0 || page >= pages) {
                erreur = "page " + page + " sur " + pages + " du relevé de la base refusée";
                return false;
            }
            String[] morceaux = new String[parties];
            for (int i = 0; i < parties; i++) morceaux[i] = donnees.getString("p" + i);
            int releve = donnees.getInt("releve"), demande = donnees.getInt("demande");
            String m = texte(monde), s = texte(session), dim = texte(dimension);
            Minecraft mc = Minecraft.getInstance();
            if (!mc.isSameThread()) {
                mc.execute(() -> recevoir(mc, releve, demande, page, pages, morceaux, m, s, dim));
                return true;
            }
            return recevoir(mc, releve, demande, page, pages, morceaux, m, s, dim);
        } catch (RuntimeException e) {
            erreur = "page du relevé de la base non lue : " + e;
            return false;
        }
    }

    private static boolean recevoir(
            Minecraft mc,
            int releve,
            int demande,
            int page,
            int pages,
            String[] morceaux,
            String monde,
            String session,
            String dimension) {
        try {
            String attendue = dimension.isEmpty() ? dimensionActuelle(mc) : dimension;
            String cle = releve + "|" + demande + "|" + monde + "|" + session + "|" + attendue;
            String[] tout = PAGES.ajouter(cle, page, pages, morceaux, System.currentTimeMillis());
            if (tout == null) return true;
            long connexionLue = generation;
            lecteur.execute(() -> lire(tout, demande, monde, session, attendue, connexionLue));
            return true;
        } catch (RuntimeException e) {
            erreur = "relevé de la base non lu : " + e;
            return false;
        }
    }

    /**
     * Sur le fil de lecture : JSON du relevé, contrôle de la dimension, puis ce qu'il faut nommer.
     */
    static void lire(
            String[] morceaux,
            int demande,
            String monde,
            String session,
            String dimension,
            long connexionLue) {
        try {
            JsonObject trame;
            try {
                trame = JsonParser.parseString(joindre(morceaux)).getAsJsonObject();
            } catch (RuntimeException | StackOverflowError e) {
                erreur = "relevé de la base illisible : " + e.getMessage();
                return;
            }
            // Un relevé d'une autre dimension (changement en cours) n'est jamais écrit.
            JsonElement valeur = trame.get("dimension");
            if (dimension.isEmpty()
                    || valeur == null
                    || !valeur.isJsonPrimitive()
                    || !valeur.getAsString().equals(dimension)) return;
            LU.set(new Travail(trame, demande, monde, session, dimension, connexionLue));
        } catch (RuntimeException e) {
            erreur = "relevé de la base non lu : " + e;
        }
    }

    private static String joindre(String[] morceaux) {
        int taille = 0;
        for (String morceau : morceaux) taille += morceau.length();
        StringBuilder json = new StringBuilder(taille);
        for (String morceau : morceaux) json.append(morceau);
        return json.toString();
    }

    /**
     * Noms affichés puis infobulles, par le cache d'abord, jusqu'à 2 ms par appel ; vrai une fois
     * tout le relevé nommé.
     */
    private static boolean nommer(Minecraft mc, Travail t) {
        String code = String.valueOf(mc.options.languageCode);
        if (!code.equals(langue) || NOMS.size() > CACHE_MAX || BULLES.size() > CACHE_MAX) {
            // Une autre langue change tous les noms affichés.
            langue = code;
            NOMS.clear();
            BULLES.clear();
        }
        long limite = System.nanoTime() + BUDGET_NS;
        while (t.suivant < t.taches.size()) {
            String tache = t.taches.get(t.suivant++);
            String id = tache.substring(2);
            if (tache.charAt(0) == 'b') {
                if (t.infobulles.size() < INFOBULLES_MAX) {
                    List<String> lignes = BULLES.computeIfAbsent(id, cle -> infobulle(mc, cle));
                    if (!lignes.isEmpty()) t.infobulles.add(id, tableau(lignes));
                }
            } else if (t.noms.size() < NOMS_MAX && !t.noms.has(id)) {
                String nom = NOMS.computeIfAbsent(tache, cle -> nom(id, cle.charAt(0) == 'f'));
                if (!nom.isEmpty()) t.noms.addProperty(id, nom);
            }
            if (System.nanoTime() >= limite) break;
        }
        return t.suivant >= t.taches.size();
    }

    /** Sur le thread du jeu : bloc regardé, réception et monde, puis écriture différée. */
    private static void publier(Minecraft mc, Travail t) {
        // La partie ou la dimension a pu changer depuis la dernière page.
        if (!t.monde.equals(mondeCourant())
                || !t.session.equals(sessionCourante())
                || !t.dimension.equals(dimensionActuelle(mc))) return;
        JsonObject trame = t.trame;
        trame.add("noms", t.noms);
        trame.add("infobulles", t.infobulles);
        trame.remove("cible");
        int[] cible = CIBLES.get(t.demande);
        if (cible != null) {
            JsonArray position = new JsonArray();
            for (int c : cible) position.add(c);
            trame.add("cible", position);
        }
        trame.addProperty("recu", System.currentTimeMillis());
        trame.remove("monde_actif");
        trame.remove("session_monde");
        trame.remove("dimension_monde");
        if (!t.monde.isEmpty()) {
            trame.addProperty("monde_actif", t.monde);
            trame.addProperty("session_monde", t.session);
            trame.addProperty("dimension_monde", t.dimension);
        }
        Ecritures.publier(FICHIER, Ecritures.json(trame, false));
    }

    private static String mondeCourant() {
        return IdentiteMonde.monde();
    }

    private static String sessionCourante() {
        return IdentiteMonde.session();
    }

    private static String dimensionActuelle(Minecraft mc) {
        return mc.level == null ? "" : mc.level.dimension().location().toString();
    }

    /** Nom affiché : objet, fluide, sinon bloc ; vide si l'id n'est rien de connu. */
    private static String nom(String id, boolean fluide) {
        ResourceLocation cle = ResourceLocation.tryParse(id);
        if (cle == null) return "";
        try {
            String nom = fluide ? nomFluide(cle) : nomObjet(cle);
            if (nom.isEmpty()) nom = fluide ? nomObjet(cle) : nomFluide(cle);
            if (nom.isEmpty()) {
                Block bloc = BuiltInRegistries.BLOCK.get(cle);
                if (bloc != null && bloc != Blocks.AIR) nom = propre(bloc.getName().getString());
            }
            return nom;
        } catch (Throwable e) {
            // Le nom d'un objet de mod qui échoue ne bloque pas le relevé.
            return "";
        }
    }

    private static String nomObjet(ResourceLocation cle) {
        Item objet = BuiltInRegistries.ITEM.get(cle);
        return objet == null || objet == Items.AIR
                ? ""
                : propre(new ItemStack(objet).getHoverName().getString());
    }

    private static String nomFluide(ResourceLocation cle) {
        Fluid fluide = BuiltInRegistries.FLUID.get(cle);
        return fluide == null || fluide == Fluids.EMPTY
                ? ""
                : propre(new FluidStack(fluide, 1000).getDisplayName().getString());
    }

    /** Lignes de l'infobulle d'une machine sans son nom (8 au plus), vide sans infobulle. */
    private static List<String> infobulle(Minecraft mc, String id) {
        ResourceLocation cle = ResourceLocation.tryParse(id);
        Item objet = cle == null ? null : BuiltInRegistries.ITEM.get(cle);
        if (objet == null || objet == Items.AIR) return List.of();
        try {
            List<Component> bulle =
                    new ItemStack(objet).getTooltipLines(mc.player, TooltipFlag.NORMAL);
            List<String> lignes = new ArrayList<>();
            for (int i = 1; i < bulle.size() && lignes.size() < LIGNES_MAX; i++) {
                String ligne = propre(bulle.get(i).getString());
                if (!ligne.isEmpty()) lignes.add(ligne);
            }
            return Collections.unmodifiableList(lignes);
        } catch (Throwable e) {
            // Une infobulle de mod qui échoue ne bloque pas le relevé.
            return List.of();
        }
    }

    /** Texte affiché sans codes de mise en forme (§a, §l...). */
    private static String propre(String texte) {
        return texte == null ? "" : CODES.matcher(texte).replaceAll("").strip();
    }

    private static JsonArray tableau(List<String> lignes) {
        JsonArray tableau = new JsonArray();
        lignes.forEach(tableau::add);
        return tableau;
    }

    /**
     * Ce qu'il faut nommer dans un relevé, dans l'ordre : objets et blocs ("o|id"), fluides
     * ("f|id"), puis machines GregTech pour les infobulles ("b|id"), contrôleurs et machines
     * simples avant les pièces, chacun des plus proches aux plus lointains.
     */
    static List<String> taches(JsonObject trame) {
        Set<String> objets = new LinkedHashSet<>(), fluides = new LinkedHashSet<>();
        Set<String> machines = new LinkedHashSet<>(), pieces = new LinkedHashSet<>();
        for (JsonElement element : liste(trame, "machines")) {
            if (!element.isJsonObject()) continue;
            JsonObject machine = element.getAsJsonObject();
            String bloc = texte(machine.get("b"));
            ajouter(objets, bloc);
            ajouter(machine.has("ctrl") ? pieces : machines, bloc);
            covers(machine, objets);
            for (String cle : OBJETS_MACHINE) premiers(machine, cle, objets);
            for (String cle : FLUIDES_MACHINE) premiers(machine, cle, fluides);
            JsonElement recette = machine.get("rc");
            if (recette != null && recette.isJsonObject()) {
                JsonObject rc = recette.getAsJsonObject();
                premiers(rc, "ii", objets);
                premiers(rc, "oi", objets);
                premiers(rc, "if", fluides);
                premiers(rc, "of", fluides);
            }
        }
        for (JsonElement type : liste(trame, "types_tuyaux")) {
            if (type.isJsonObject()) ajouter(objets, texte(type.getAsJsonObject().get("b")));
        }
        for (JsonElement tuyau : liste(trame, "covers_tuyaux")) {
            if (tuyau.isJsonObject()) covers(tuyau.getAsJsonObject(), objets);
        }
        for (JsonElement element : liste(trame, "me")) {
            if (!element.isJsonObject()) continue;
            ajouter(objets, texte(element.getAsJsonObject().get("b")));
            for (JsonElement part : liste(element.getAsJsonObject(), "parts")) {
                if (part.isJsonArray() && part.getAsJsonArray().size() > 1) {
                    ajouter(objets, texte(part.getAsJsonArray().get(1)));
                }
            }
        }
        for (JsonElement type : liste(trame, "types_autres")) ajouter(objets, texte(type));
        pieces.removeAll(machines);
        List<String> taches = new ArrayList<>();
        objets.forEach(id -> taches.add("o|" + id));
        fluides.forEach(id -> taches.add("f|" + id));
        machines.forEach(id -> taches.add("b|" + id));
        pieces.forEach(id -> taches.add("b|" + id));
        return taches;
    }

    private static void covers(JsonObject porteur, Set<String> objets) {
        for (JsonElement cover : liste(porteur, "cv")) {
            if (!cover.isJsonObject()) continue;
            ajouter(objets, texte(cover.getAsJsonObject().get("i")));
            ajouter(objets, texte(cover.getAsJsonObject().get("filtre")));
        }
    }

    /** Premier élément (l'id) de chaque ligne d'une liste [[id, n...], ...]. */
    private static void premiers(JsonObject objet, String cle, Set<String> ids) {
        for (JsonElement ligne : liste(objet, cle)) {
            if (ligne.isJsonArray() && !ligne.getAsJsonArray().isEmpty()) {
                ajouter(ids, texte(ligne.getAsJsonArray().get(0)));
            }
        }
    }

    private static void ajouter(Set<String> ids, String id) {
        if (!id.isEmpty() && ids.size() < NOMS_MAX) ids.add(id);
    }

    private static JsonArray liste(JsonObject objet, String cle) {
        JsonElement valeur = objet.get(cle);
        return valeur != null && valeur.isJsonArray() ? valeur.getAsJsonArray() : new JsonArray();
    }

    private static String texte(JsonElement valeur) {
        return valeur != null && valeur.isJsonPrimitive() ? valeur.getAsString() : "";
    }

    private static String texte(String valeur) {
        return valeur == null ? "" : valeur;
    }

    /** Relevé lu, nommé par tranches sur le thread du jeu avant son écriture. */
    static final class Travail {
        final JsonObject trame;
        final List<String> taches;
        final int demande;
        final String monde, session, dimension;
        final long generation;
        final JsonObject noms = new JsonObject(), infobulles = new JsonObject();
        int suivant;

        Travail(
                JsonObject trame,
                int demande,
                String monde,
                String session,
                String dimension,
                long generation) {
            this.trame = trame;
            this.taches = taches(trame);
            this.demande = demande;
            this.monde = monde;
            this.session = session;
            this.dimension = dimension;
            this.generation = generation;
        }
    }

    /**
     * Pages d'un même relevé (même numéro, même demande, même contexte), rassemblées dans l'ordre
     * des pages ; oubliées après 60 s ou quand un autre relevé commence. L'en-tête est déjà
     * contrôlé : 1 à 8 pages, page entre 0 et pages - 1.
     */
    static final class Pages {
        private String cle;
        private long debut;
        private String[][] recues;
        private int nombre;

        /** Tous les morceaux du relevé, page après page, à la dernière page reçue ; null avant. */
        String[] ajouter(String cle, int page, int pages, String[] morceaux, long maintenant) {
            oublierSiAncien(maintenant);
            if (!cle.equals(this.cle) || recues.length != pages) {
                this.cle = cle;
                debut = maintenant;
                recues = new String[pages][];
                nombre = 0;
            }
            if (recues[page] == null) nombre++;
            recues[page] = morceaux;
            if (nombre < pages) return null;
            List<String> tout = new ArrayList<>();
            for (String[] recue : recues) Collections.addAll(tout, recue);
            vider();
            return tout.toArray(new String[0]);
        }

        void oublierSiAncien(long maintenant) {
            if (cle != null && maintenant - debut > OUBLI_PAGES_MS) vider();
        }

        void vider() {
            cle = null;
            recues = null;
            nombre = 0;
        }
    }
}
