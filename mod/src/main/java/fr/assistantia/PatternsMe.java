package fr.assistantia;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.google.gson.JsonPrimitive;
import it.unimi.dsi.fastutil.objects.Object2LongMap;
import java.lang.reflect.Method;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Collection;
import java.util.Comparator;
import java.util.HashMap;
import java.util.HashSet;
import java.util.IdentityHashMap;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.function.Predicate;
import java.util.regex.Pattern;
import net.minecraft.client.Minecraft;
import net.minecraft.client.resources.language.I18n;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.nbt.Tag;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.ResourceLocation;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.chunk.LevelChunk;
import net.minecraft.world.level.material.Fluid;
import net.minecraft.world.level.material.Fluids;
import net.minecraftforge.fml.ModList;
import net.minecraftforge.fml.loading.FMLPaths;

/**
 * Patterns AE2 des réseaux ME autour du joueur, pour la vérification de l'IA de Discussion. Le
 * script serveur répond sur le canal assistant_ia_patterns. En solo, le mod effectue la lecture sur
 * le serveur intégré si le script 20 ou 21 est absent ou ne répond pas. L'ouverture du menu de
 * l'assistant relance le relevé (au plus toutes les 20 s). La lecture automatique continue dans les
 * menus chaque minute, ou toutes les 30 s pendant un autocraft visible. Les noms affichés
 * s'ajoutent ici avant l'écriture de patterns_me.json, lu seulement par l'assistant. Sans réseau ME
 * proche, rien n'est écrit : l'assistant garde le relevé précédent.
 */
public final class PatternsMe {
    private static final Path FICHIER =
            FMLPaths.GAMEDIR
                    .get()
                    .resolve("kubejs")
                    .resolve("assistant")
                    .resolve("patterns_me.json");
    static final long PERIODE_MS = 60_000;
    static final long SUIVI_MS = 30_000;
    static final long ECART_MIN_MS = 20_000;
    static final int PARTIES_MAX = 40;
    static final int RAYON_CHUNKS = 4;
    // Le secours solo synchrone conserve son budget. Le script 21 répartit la lecture sur les
    // ticks.
    static final int RESEAUX_MAX = 16;
    static final int RESEAUX_SCRIPT_21 = 64;
    static final int RESEAUX_ANCIENS_MAX = 4;
    static final int PROVIDERS_MAX = 400;
    static final int PATTERNS_MAX = 2000;
    static final int CPU_MAX = 16;
    static final int BLOCS_CPU_MAX = 64;
    static final int VARIANTES_MAX = 256;
    static final int VARIANTES_PATTERN_MAX = 512;
    static final int REJETS_PROVIDER_MAX = 32;
    static final int REJETS_MAX = 256;
    static final int REFERENCES_MAX = 16;
    static final long ENTIER_SUR = 9_007_199_254_740_991L;
    static final Pattern IDENTIFIANT = Pattern.compile("[a-z0-9_.-]+:[a-z0-9_-][a-z0-9_./-]*");
    static final int ENTREES_MAX = 32;
    static final int SORTIES_MAX = 8;
    static final int STOCK_MAX = 3000;
    static final int CLES_STOCK_MAX = 200_000;
    static final long STOCK_UTILE = 64;
    static final int TAILLE_MAX = 600_000;
    private static final int NOMS_MAX = 6000;
    private static final int ERREURS_MAX = 8;

    private static CompoundTag enAttente;

    private record AttenteSolo(int n, String monde, String session, String dimension) {}

    private static AttenteSolo attenteSolo;
    private static int numero;
    private static long derniere;
    private static long premiereSolo;
    private static long intervalle = PERIODE_MS;
    private static volatile String erreur = "";

    private PatternsMe() {}

    /** Ouverture du menu : relire les patterns avant une question. */
    public static void demander(Minecraft mc) {
        preparer(mc, ECART_MIN_MS);
    }

    /** Un terminal ouvert ne met pas le serveur en pause. */
    public static void tick(Minecraft mc) {
        if (mc.player == null || mc.level == null || mc.isPaused()) return;
        long maintenant = System.currentTimeMillis();
        if (attenteSolo != null) {
            repliSolo(mc, maintenant);
            return;
        }
        if (maintenant - derniere < intervalle) return;
        // Au premier tick, les chunks et les nœuds AE2 du serveur intégré peuvent manquer.
        // Seul le relevé automatique attend, le menu passe directement par demander().
        if (derniere == 0 && mc.getSingleplayerServer() != null) {
            if (premiereSolo == 0) premiereSolo = maintenant + ECART_MIN_MS;
            if (maintenant < premiereSolo) return;
        }
        preparer(mc, intervalle);
    }

    /** Déconnexion : la partie suivante refait son relevé sans attendre. */
    public static void oublierMonde() {
        enAttente = null;
        attenteSolo = null;
        numero++;
        derniere = 0;
        premiereSolo = 0;
        intervalle = PERIODE_MS;
    }

    private static void preparer(Minecraft mc, long ecart) {
        if (mc.player == null || mc.level == null || !Pont.assistantActif() || attenteSolo != null)
            return;
        String monde = mondeCourant(), session = sessionCourante();
        if (monde.isEmpty() || session.isEmpty()) return;
        long maintenant = System.currentTimeMillis();
        if (maintenant - derniere < ecart) return;
        derniere = maintenant;
        // Sans nouvelle réponse autorisée, ne pas maintenir le suivi rapide.
        intervalle = PERIODE_MS;
        String dimension = dimensionActuelle(mc);
        MinecraftServer serveur = mc.getSingleplayerServer();
        numero++;
        if (serveur != null
                && !EchangesKubeJS.serveurPatterns(monde, session, dimension, maintenant)) {
            lireEnSolo(mc, serveur, dimension);
            return;
        }
        CompoundTag d = new CompoundTag();
        d.putInt("n", numero);
        d.putString("dimension", dimension);
        enAttente = d;
        if (serveur != null) attenteSolo = new AttenteSolo(numero, monde, session, dimension);
    }

    /**
     * Seulement sans réponse du script. Un refus explicite termine la demande comme tout relevé.
     */
    private static void repliSolo(Minecraft mc, long maintenant) {
        MinecraftServer serveur = mc.getSingleplayerServer();
        String dimension = dimensionActuelle(mc);
        if (serveur == null
                || !attenteSolo.monde().equals(mondeCourant())
                || !attenteSolo.session().equals(sessionCourante())
                || !attenteSolo.dimension().equals(dimension)) {
            oublierMonde();
            return;
        }
        if (maintenant - derniere < ECART_MIN_MS) return;
        attenteSolo = null;
        enAttente = null;
        derniere = maintenant;
        if (Pont.assistantActif()) lireEnSolo(mc, serveur, dimension);
    }

    /** Solo : lecture sur le thread du serveur intégré, écriture depuis celui du jeu. */
    private static void lireEnSolo(Minecraft mc, MinecraftServer serveur, String dimension) {
        String monde = mondeCourant(), session = sessionCourante();
        if (monde.isEmpty() || session.isEmpty()) return;
        UUID joueur = mc.player.getUUID();
        int demande = numero;
        serveur.execute(
                () -> {
                    JsonObject trame = null;
                    try {
                        ServerPlayer p = serveur.getPlayerList().getPlayer(joueur);
                        if (p != null) trame = Lecture.lire(p);
                    } catch (ReflectiveOperationException | RuntimeException | LinkageError e) {
                        erreur = "patterns AE2 non relus : " + e;
                    }
                    if (trame == null) return;
                    JsonObject releve = trame;
                    mc.execute(
                            () -> {
                                // La partie a pu changer pendant la lecture.
                                if (demande == numero
                                        && monde.equals(mondeCourant())
                                        && session.equals(sessionCourante())) {
                                    publier(releve, monde, session, dimension);
                                }
                            });
                });
    }

    private static String mondeCourant() {
        return IdentiteMonde.monde();
    }

    private static String sessionCourante() {
        return IdentiteMonde.session();
    }

    /** Lu par le script client à chaque tick : la demande en attente, rendue une seule fois. */
    public static CompoundTag demande() {
        CompoundTag d = enAttente;
        enAttente = null;
        return d;
    }

    /** Erreur du dernier relevé, rendue une seule fois (vide sinon). */
    public static String erreur() {
        String e = erreur;
        if (!e.isEmpty()) erreur = "";
        return e;
    }

    /** Réponse du script serveur, déjà acceptée par le script client pour ce contexte. */
    public static boolean transmettre(
            CompoundTag donnees, int parties, String monde, String session, String dimension) {
        if (donnees == null || parties < 1 || parties > PARTIES_MAX) return false;
        Minecraft mc = Minecraft.getInstance();
        if (!mc.isSameThread()) {
            CompoundTag copie = donnees.copy();
            mc.execute(() -> transmettre(copie, parties, monde, session, dimension));
            return true;
        }
        StringBuilder json = new StringBuilder();
        for (int i = 0; i < parties; i++) {
            String partie = donnees.getString("p" + i);
            if (partie.isEmpty() || partie.length() > TAILLE_MAX - json.length()) return false;
            json.append(partie);
        }
        JsonObject trame;
        try {
            trame = JsonParser.parseString(json.toString()).getAsJsonObject();
        } catch (RuntimeException e) {
            erreur = "patterns AE2 illisibles : " + e.getMessage();
            return false;
        }
        String attendue =
                dimension == null || dimension.isEmpty() ? dimensionActuelle(mc) : dimension;
        if (mc.getSingleplayerServer() != null) {
            if (attenteSolo == null
                    || !attenteSolo.monde().equals(monde)
                    || !attenteSolo.session().equals(session)
                    || !attenteSolo.dimension().equals(attendue)
                    || !(entier(trame.get("version_serveur"), 20)
                            || entier(trame.get("version_serveur"), 21))
                    || !entier(trame.get("n"), attenteSolo.n())) return false;
            attenteSolo = null;
        }
        return publier(trame, monde == null ? "" : monde, session == null ? "" : session, attendue);
    }

    private static String dimensionActuelle(Minecraft mc) {
        return mc.level == null ? "" : mc.level.dimension().location().toString();
    }

    /** Sur le thread du jeu : noms affichés, réception et monde, puis écriture différée. */
    static boolean publier(JsonObject trame, String monde, String session, String dimension) {
        JsonElement valeur = trame.get("dimension");
        if (valeur == null
                || !valeur.isJsonPrimitive()
                || !valeur.getAsString().equals(dimension)
                || !monde.equals(mondeCourant())
                || !session.equals(sessionCourante())
                || !dimension.equals(dimensionActuelle(Minecraft.getInstance()))) return false;
        try {
            nommer(trame);
        } catch (RuntimeException e) {
            // Sans noms affichés, l'IA garde les identifiants.
        }
        trame.addProperty("recu", System.currentTimeMillis());
        trame.remove("monde_actif");
        trame.remove("session_monde");
        trame.remove("dimension_monde");
        if (!monde.isEmpty()) {
            trame.addProperty("monde_actif", monde);
            trame.addProperty("session_monde", session);
            trame.addProperty("dimension_monde", dimension);
        }
        Ecritures.publier(FICHIER, Ecritures.json(trame, false));
        intervalle = autocraftEnCours(trame) ? SUIVI_MS : PERIODE_MS;
        return true;
    }

    private static boolean autocraftEnCours(JsonObject trame) {
        if (trame.has("droits_indisponibles")
                && !new JsonPrimitive(false).equals(trame.get("droits_indisponibles")))
            return false;
        JsonPrimitive oui = new JsonPrimitive(true);
        JsonArray reseaux = tableau(trame, "reseaux");
        boolean v21 = entier(trame.get("version_serveur"), 21);
        int plafond = v21 ? RESEAUX_SCRIPT_21 : RESEAUX_MAX;
        if (reseaux.size() > plafond) return false;
        if (reseaux.size() > RESEAUX_ANCIENS_MAX
                || v21
                || entier(trame.get("version_serveur"), 20)
                || trame.has("grid_scan")) {
            if (trame.has("version_serveur") && !v21 && !entier(trame.get("version_serveur"), 20))
                return false;
            if (!(trame.get("grid_scan") instanceof JsonObject scan)
                    || !entier(scan.get("seen"), reseaux.size())) return false;
            boolean limite = oui.equals(scan.get("limited"));
            if (!limite && !new JsonPrimitive(false).equals(scan.get("limited"))) return false;
            if (limite && (reseaux.size() != plafond || !oui.equals(trame.get("tronque"))))
                return false;
            if (!v21 && !limite && reseaux.size() == plafond) return false;
        }
        for (JsonElement element : reseaux) {
            if (!element.isJsonObject()) continue;
            JsonObject reseau = element.getAsJsonObject();
            if (!oui.equals(reseau.get("node_authorized"))) continue;
            JsonArray cpus = tableau(reseau, "cpus");
            if (cpus.size() > CPU_MAX) continue;
            for (JsonElement cpu : cpus) {
                if (cpu.isJsonObject() && oui.equals(cpu.getAsJsonObject().get("busy")))
                    return true;
            }
        }
        return false;
    }

    private static boolean entier(JsonElement element, int valeur) {
        return element instanceof JsonPrimitive p && p.isNumber() && p.getAsDouble() == valeur;
    }

    /** Noms affichés des objets, fluides et machines du relevé. */
    static void nommer(JsonObject trame) {
        Set<String> fluides = new HashSet<>();
        for (JsonElement f : tableau(trame, "fluides")) fluides.add(texte(f));
        Set<String> ids = new LinkedHashSet<>();
        for (JsonElement element : tableau(trame, "patterns")) {
            if (!element.isJsonObject()) continue;
            JsonObject pattern = element.getAsJsonObject();
            for (JsonElement entree : tableau(pattern, "i")) {
                if (!entree.isJsonArray() || entree.getAsJsonArray().isEmpty()) continue;
                JsonElement variantes = entree.getAsJsonArray().get(0);
                if (!variantes.isJsonArray()) continue;
                for (JsonElement v : variantes.getAsJsonArray()) ids.add(texte(v));
            }
            for (JsonElement sortie : tableau(pattern, "o")) {
                if (sortie.isJsonArray() && !sortie.getAsJsonArray().isEmpty()) {
                    ids.add(texte(sortie.getAsJsonArray().get(0)));
                }
            }
        }
        for (JsonElement element : tableau(trame, "providers")) {
            if (!element.isJsonObject()) continue;
            JsonObject provider = element.getAsJsonObject();
            String machine = texte(provider.get("m")), nom = texte(provider.get("nom"));
            ids.add(machine);
            ids.add(texte(provider.get("b")));
            // Un nom resté en clé de traduction (serveur dédié) se traduit ici.
            if (nom.matches("[a-z0-9_]+(\\.[a-z0-9_]+)+") && I18n.exists(nom)) {
                provider.addProperty("nom", I18n.get(nom));
            } else if (nom.isEmpty() && !machine.isEmpty()) {
                String connu = nom(machine, false);
                if (connu != null) provider.addProperty("nom", connu);
            }
        }
        JsonObject noms = new JsonObject();
        for (String id : ids) {
            if (noms.size() >= NOMS_MAX) break;
            if (id.isEmpty() || noms.has(id)) continue;
            String nom = nom(id, fluides.contains(id));
            if (nom != null && !nom.isEmpty()) noms.addProperty(id, nom);
        }
        trame.add("noms", noms);
    }

    private static String nom(String id, boolean fluide) {
        ResourceLocation cle = ResourceLocation.tryParse(id);
        if (cle == null) return null;
        try {
            if (!fluide) {
                Item objet = BuiltInRegistries.ITEM.get(cle);
                if (objet != null && objet != Items.AIR) {
                    return new ItemStack(objet).getHoverName().getString().strip();
                }
            }
            Fluid f = BuiltInRegistries.FLUID.get(cle);
            if (f != null && f != Fluids.EMPTY) {
                return f.getFluidType().getDescription().getString().strip();
            }
        } catch (RuntimeException e) {
            // Le nom d'un objet de mod qui échoue ne bloque pas le relevé.
        }
        return null;
    }

    private static JsonArray tableau(JsonObject objet, String cle) {
        JsonElement valeur = objet.get(cle);
        return valeur != null && valeur.isJsonArray() ? valeur.getAsJsonArray() : new JsonArray();
    }

    private static String texte(JsonElement valeur) {
        return valeur != null && valeur.isJsonPrimitive() ? valeur.getAsString() : "";
    }

    /**
     * Lecture sur le thread du serveur intégré. AE2, ExtendedAE et GregTech s'atteignent par
     * réflexion, sur leurs interfaces publiques : le mod n'en dépend pas pour compiler.
     */
    static final class Lecture {
        private static volatile Api api;
        private static volatile boolean absent;

        private Lecture() {}

        /** Méthodes publiques d'AE2 (et de GregTech s'il est là), résolues une fois. */
        private record Api(
                Class<?> hoteNoeud,
                Method noeud,
                Method grille,
                Method classes,
                Method machines,
                Method taille,
                Method stockage,
                Method inventaire,
                Class<?> conteneur,
                Method groupe,
                Method icone,
                Method nomGroupe,
                Class<?> fournisseur,
                Method disponibles,
                Class<?> hote,
                Method logique,
                Method entite,
                Method iconeHote,
                Method priorite,
                Method definition,
                Method entrees,
                Method sorties,
                Method possibles,
                Method multiplicateur,
                Method quoi,
                Method combien,
                Method id,
                Method nbt,
                Method sansSecondaire,
                Class<?> objet,
                Class<?> fluide,
                Method tagObjet,
                Method tagFluide,
                Class<?> machineGt,
                Class<?> blocGt,
                Method metaMachineGt,
                Method niveauGt,
                Method positionGt,
                Method proprietaireGt) {

            static Api charger() throws ReflectiveOperationException {
                Class<?> hoteNoeud = Class.forName("appeng.api.networking.IInWorldGridNodeHost");
                Class<?> grille = Class.forName("appeng.api.networking.IGrid");
                Class<?> service = Class.forName("appeng.api.networking.storage.IStorageService");
                Class<?> conteneur =
                        Class.forName("appeng.helpers.patternprovider.PatternContainer");
                Class<?> groupe =
                        Class.forName(
                                "appeng.api.implementations.blockentities.PatternContainerGroup");
                Class<?> fournisseur =
                        Class.forName("appeng.api.networking.crafting.ICraftingProvider");
                Class<?> hote =
                        Class.forName("appeng.helpers.patternprovider.PatternProviderLogicHost");
                Class<?> details = Class.forName("appeng.api.crafting.IPatternDetails");
                Class<?> entree = Class.forName("appeng.api.crafting.IPatternDetails$IInput");
                Class<?> pile = Class.forName("appeng.api.stacks.GenericStack");
                Class<?> cle = Class.forName("appeng.api.stacks.AEKey");
                Class<?> objet = Class.forName("appeng.api.stacks.AEItemKey");
                Class<?> fluide = Class.forName("appeng.api.stacks.AEFluidKey");
                Class<?> machineGt = null, blocGt = null;
                Method metaMachineGt = null;
                Method niveauGt = null, positionGt = null, proprietaireGt = null;
                try {
                    machineGt = Class.forName("com.gregtechceu.gtceu.api.machine.MetaMachine");
                    blocGt = Class.forName("com.gregtechceu.gtceu.api.machine.IMachineBlockEntity");
                    metaMachineGt = blocGt.getMethod("getMetaMachine");
                    niveauGt = machineGt.getMethod("getLevel");
                    positionGt = machineGt.getMethod("getPos");
                    proprietaireGt =
                            Class.forName("com.gregtechceu.gtceu.common.machine.owner.MachineOwner")
                                    .getMethod("canOpenOwnerMachine", Player.class, machineGt);
                } catch (ReflectiveOperationException | LinkageError sansGregTech) {
                    if (ModList.get().isLoaded("gtceu")) throw sansGregTech;
                    machineGt = null;
                }
                return new Api(
                        hoteNoeud,
                        hoteNoeud.getMethod("getGridNode", Direction.class),
                        Class.forName("appeng.api.networking.IGridNode").getMethod("getGrid"),
                        grille.getMethod("getMachineClasses"),
                        grille.getMethod("getMachines", Class.class),
                        grille.getMethod("size"),
                        grille.getMethod("getStorageService"),
                        service.getMethod("getCachedInventory"),
                        conteneur,
                        conteneur.getMethod("getTerminalGroup"),
                        groupe.getMethod("icon"),
                        groupe.getMethod("name"),
                        fournisseur,
                        fournisseur.getMethod("getAvailablePatterns"),
                        hote,
                        hote.getMethod("getLogic"),
                        hote.getMethod("getBlockEntity"),
                        hote.getMethod("getTerminalIcon"),
                        hote.getMethod("getPriority"),
                        details.getMethod("getDefinition"),
                        details.getMethod("getInputs"),
                        details.getMethod("getOutputs"),
                        entree.getMethod("getPossibleInputs"),
                        entree.getMethod("getMultiplier"),
                        pile.getMethod("what"),
                        pile.getMethod("amount"),
                        cle.getMethod("getId"),
                        objet.getMethod("getTag"),
                        cle.getMethod("dropSecondary"),
                        objet,
                        fluide,
                        objet.getMethod("hasTag"),
                        fluide.getMethod("hasTag"),
                        machineGt,
                        blocGt,
                        metaMachineGt,
                        niveauGt,
                        positionGt,
                        proprietaireGt);
            }
        }

        private record Lieu(Level niveau, BlockPos pos) {}

        private record Grille(Object reseau, int taille, BlockPos point) {}

        private record Recherche(List<Grille> grilles, boolean refus) {}

        private static JsonArray position(BlockPos bloc) {
            JsonArray p = new JsonArray();
            p.add(bloc.getX());
            p.add(bloc.getY());
            p.add(bloc.getZ());
            return p;
        }

        /** Réseaux ME proches, providers, patterns et stock ; null sans réseau ME autour. */
        static JsonObject lire(ServerPlayer joueur) throws ReflectiveOperationException {
            Api a = api();
            if (a == null) return null;
            ServerLevel niveau = joueur.serverLevel();
            var acces = new Acces(a, joueur, DroitsIndicateurs.pour(joueur));
            Recherche recherche = grillesProches(a, niveau, acces);
            List<Grille> grilles = recherche.grilles();
            if (grilles.isEmpty() && !recherche.refus()) return null;
            JsonObject trame = new JsonObject();
            trame.addProperty("v", 1);
            trame.addProperty("dimension", niveau.dimension().location().toString());
            if (grilles.isEmpty()) {
                // Invalider l'ancien relevé si tous les points d'accès ont été refusés.
                trame.addProperty("t", System.currentTimeMillis());
                trame.addProperty("droits_indisponibles", true);
                trame.add("reseaux", new JsonArray());
                return trame;
            }
            JsonArray reseaux = new JsonArray();
            Catalogue catalogue = new Catalogue(a);
            catalogue.tronque = grilles.size() == RESEAUX_MAX;
            JsonObject scan = new JsonObject();
            scan.addProperty("seen", grilles.size());
            scan.addProperty("limited", catalogue.tronque);
            trame.add("grid_scan", scan);
            trame.addProperty("ports_partial", true);
            Set<String> erreurs = new LinkedHashSet<>();
            int masques = 0, candidats = 0;
            for (int g = 0; g < grilles.size(); g++) {
                Grille point = grilles.get(g);
                Object grille = point.reseau();
                catalogue.stocks.add(stock(catalogue, grille));
                int avant = catalogue.providers.size();
                for (Object provider : providers(a, grille, PROVIDERS_MAX - candidats)) {
                    if (candidats >= PROVIDERS_MAX) {
                        catalogue.tronque = true;
                        break;
                    }
                    candidats++;
                    try {
                        Lieu lieu = lieu(a, provider);
                        if (lieu == null
                                || !acces.autorise(lieu, provider)
                                || !matriceVisible(provider, lieu, grille)) {
                            masques++;
                            continue;
                        }
                        List<?> liste = patternsDe(a, provider);
                        catalogue.ajouter(
                                decrireProvider(a, provider, lieu, g, liste.size(), acces), liste);
                    } catch (ReflectiveOperationException | RuntimeException | LinkageError e) {
                        if (erreurs.size() < ERREURS_MAX) erreurs.add("provider");
                        catalogue.tronque = true;
                    }
                }
                JsonObject reseau = new JsonObject();
                reseau.add("p", position(point.point()));
                reseau.addProperty("node_authorized", true);
                reseau.addProperty("noeuds", point.taille());
                reseau.addProperty("providers", catalogue.providers.size() - avant);
                reseau.addProperty("cpus_partial", false);
                lireCpu(a, grille, acces, reseau);
                reseaux.add(reseau);
            }
            trame.addProperty("t", System.currentTimeMillis());
            trame.add("joueur", position(joueur.blockPosition()));
            trame.add("reseaux", reseaux);
            trame.addProperty("masques", masques);
            JsonArray erreursJson = new JsonArray();
            erreurs.forEach(erreursJson::add);
            trame.add("erreurs", erreursJson);
            return catalogue.ajuster(trame);
        }

        /** Motif borné, sans sérialiser la clé, son NBT ou une exception de mod. */
        private static final class Rejet extends Exception {
            final String code;
            final int variantes;

            Rejet(String code) {
                this(code, 0);
            }

            Rejet(String code, int variantes) {
                super(code, null, false, false);
                this.code = code;
                this.variantes = variantes;
            }
        }

        private static boolean identifiant(String id) {
            return id != null && id.length() <= 192 && IDENTIFIANT.matcher(id).matches();
        }

        /**
         * hasTag ne couvre pas les capacités Forge. Comparer aussi la clé sans identité secondaire.
         */
        private static String anomalie(Api a, Object cle, boolean entree)
                throws ReflectiveOperationException {
            boolean fluide = a.fluide().isInstance(cle);
            if (!fluide && !a.objet().isInstance(cle)) return "invalid_key";
            if ((boolean) (fluide ? a.tagFluide() : a.tagObjet()).invoke(cle))
                return entree ? "tagged_input" : "tagged_output";
            return cle.equals(a.sansSecondaire().invoke(cle)) ? null : "secondary_key";
        }

        private static long quantite(long n) throws Rejet {
            if (n <= 0 || n > ENTIER_SUR) throw new Rejet("invalid_amount");
            return n;
        }

        private static String identifiantPile(
                Api a,
                Object pile,
                boolean entree,
                Map<String, Boolean> unites,
                Map<String, Boolean> utilises)
                throws ReflectiveOperationException, Rejet {
            if (pile == null) throw new Rejet("invalid_pattern");
            Object cle = a.quoi().invoke(pile);
            String raison = anomalie(a, cle, entree);
            if (raison != null) throw new Rejet(raison);
            String id = id(a, cle);
            if (!identifiant(id)) throw new Rejet("invalid_key");
            boolean fluide = a.fluide().isInstance(cle);
            if (utilises.getOrDefault(id, fluide) != fluide
                    || unites.getOrDefault(id, fluide) != fluide) throw new Rejet("mixed_options");
            unites.put(id, fluide);
            return id;
        }

        private static JsonArray entree(
                Api a,
                Object[] possibles,
                long multiplicateur,
                Stock stock,
                Map<String, Boolean> unites,
                Map<String, Boolean> utilises)
                throws ReflectiveOperationException, Rejet {
            JsonArray variantes = new JsonArray();
            Set<String> vues = new HashSet<>();
            Long total = stock.disponible ? 0L : null;
            long montant = 0;
            boolean fluide = false;
            for (Object possible : possibles) {
                String id = identifiantPile(a, possible, true, unites, utilises);
                long n = quantite((long) a.combien().invoke(possible));
                if (montant != 0 && (montant != n || fluide != unites.get(id)))
                    throw new Rejet("mixed_options");
                montant = n;
                fluide = unites.get(id);
                if (!vues.add(id)) continue;
                variantes.add(id);
                if (total != null) {
                    Long present = stock.quantite(id, fluide);
                    if (present == null || present > ENTIER_SUR - total) total = null;
                    else total += present;
                }
            }
            if (montant > ENTIER_SUR / multiplicateur) throw new Rejet("invalid_amount");
            JsonArray ligne = new JsonArray();
            ligne.add(variantes);
            ligne.add(montant * multiplicateur);
            ligne.add(total);
            return ligne;
        }

        /** Validation atomique. Aucune variante rejetée ne peut influencer la priorité de stock. */
        private static void pattern(
                Api a,
                Object details,
                JsonObject p,
                Stock stock,
                Map<String, Boolean> unites,
                Map<String, Boolean> utilises)
                throws ReflectiveOperationException, Rejet {
            if (details == null) throw new Rejet("invalid_pattern");
            Object definition = a.definition().invoke(details);
            if (definition != null) {
                String type = id(a, definition);
                if (!identifiant(type)) throw new Rejet("invalid_pattern");
                p.addProperty("d", type);
                if (a.nbt().invoke(definition) instanceof CompoundTag nbt
                        && nbt.contains("recipe", Tag.TAG_STRING)) {
                    String recette = nbt.getString("recipe");
                    if (identifiant(recette)) p.addProperty("r", recette);
                }
            }
            Object[] entrees = (Object[]) a.entrees().invoke(details);
            if (entrees == null || entrees.length == 0 || entrees.length > ENTREES_MAX)
                throw new Rejet("input_count");
            Object[] sorties = (Object[]) a.sorties().invoke(details);
            if (sorties == null || sorties.length == 0 || sorties.length > SORTIES_MAX)
                throw new Rejet("output_count");
            JsonArray lignes = new JsonArray();
            int variantes = 0;
            for (Object entree : entrees) {
                if (entree == null) throw new Rejet("invalid_pattern");
                Object[] possibles = (Object[]) a.possibles().invoke(entree);
                if (possibles == null || possibles.length == 0) throw new Rejet("invalid_key");
                if (possibles.length > VARIANTES_MAX)
                    throw new Rejet("variant_limit", possibles.length);
                variantes += possibles.length;
                if (variantes > VARIANTES_PATTERN_MAX) throw new Rejet("variant_budget", variantes);
                long multiplicateur = quantite((long) a.multiplicateur().invoke(entree));
                lignes.add(entree(a, possibles, multiplicateur, stock, unites, utilises));
            }
            JsonArray produits = new JsonArray();
            for (Object sortie : sorties) {
                String id = identifiantPile(a, sortie, false, unites, utilises);
                JsonArray ligne = new JsonArray();
                ligne.add(id);
                ligne.add(quantite((long) a.combien().invoke(sortie)));
                produits.add(ligne);
            }
            p.add("i", lignes);
            p.add("o", produits);
        }

        /** Un compteur incomplet pourrait cacher une deuxième clé de même identifiant. */
        private static Stock stock(Catalogue catalogue, Object grille) {
            Api a = catalogue.api;
            try {
                Object service = a.stockage().invoke(grille);
                Object compteur = service == null ? null : a.inventaire().invoke(service);
                if (compteur instanceof Iterable<?> entrees) {
                    Stock stock = new Stock();
                    for (Object o : entrees) {
                        // Le serveur intégré lit les seize grilles sur le même tick.
                        if (++catalogue.clesLues > CLES_STOCK_MAX
                                || !(o instanceof Object2LongMap.Entry<?> e)) return new Stock();
                        if (e.getLongValue() == 0) continue;
                        Object cle = e.getKey();
                        String id = id(a, cle);
                        if (!identifiant(id)) return new Stock();
                        long n = e.getLongValue();
                        if (n < 0
                                || n > ENTIER_SUR
                                || anomalie(a, cle, true) != null
                                || stock.total.containsKey(id)) {
                            stock.ambigus.add(id);
                            stock.total.remove(id);
                        } else if (!stock.ambigus.contains(id)) {
                            stock.total.put(id, n);
                            if (a.fluide().isInstance(cle)) stock.fluides.add(id);
                        }
                    }
                    stock.disponible = true;
                    return stock;
                }
            } catch (ReflectiveOperationException | RuntimeException | LinkageError e) {
                // Sans compteur fiable, conserver les recettes et laisser le stock inconnu.
            }
            return new Stock();
        }

        private static final class Stock {
            final Map<String, Long> total = new HashMap<>();
            final Set<String> fluides = new HashSet<>(), ambigus = new HashSet<>();
            boolean disponible;

            Long quantite(String id, boolean fluide) {
                if (!disponible
                        || ambigus.contains(id)
                        || total.containsKey(id) && fluide != fluides.contains(id)) return null;
                return total.getOrDefault(id, 0L);
            }

            /** Objets des patterns d'abord, puis les plus gros stocks (64 et plus). */
            boolean publier(JsonObject reseau, Map<String, Boolean> utilises, boolean grosStocks) {
                JsonObject resultat = new JsonObject();
                JsonArray ambigusUtiles = new JsonArray();
                int nbAmbigus = ambigus.size();
                boolean partiel = !disponible;
                for (var usage : utilises.entrySet()) {
                    String id = usage.getKey();
                    Long n = quantite(id, usage.getValue());
                    if (n == null) {
                        if (!ambigus.contains(id) && disponible) nbAmbigus++;
                        if (disponible && ambigusUtiles.size() < 64) ambigusUtiles.add(id);
                    } else if (n > 0) {
                        if (resultat.size() >= STOCK_MAX) partiel = true;
                        else resultat.addProperty(id, n);
                    }
                }
                if (grosStocks) {
                    List<Map.Entry<String, Long>> gros = new ArrayList<>();
                    for (var e : total.entrySet()) {
                        if (e.getValue() >= STOCK_UTILE && !utilises.containsKey(e.getKey()))
                            gros.add(e);
                    }
                    gros.sort((x, y) -> Long.compare(y.getValue(), x.getValue()));
                    for (var e : gros) {
                        if (resultat.size() >= STOCK_MAX) {
                            partiel = true;
                            break;
                        }
                        resultat.addProperty(e.getKey(), e.getValue());
                    }
                }
                JsonArray unites = new JsonArray();
                for (String id : resultat.keySet()) if (fluides.contains(id)) unites.add(id);
                reseau.add("stock", resultat);
                reseau.add("stock_fluides", unites);
                reseau.add("stock_ambigu", ambigusUtiles);
                reseau.addProperty("stock_ambigu_total", nbAmbigus);
                return partiel || nbAmbigus > 0;
            }
        }

        /**
         * Un pattern par grille, une référence par provider. Les doublons restent comptables même
         * en cas de retrait ultérieur pour respecter la taille de la trame.
         */
        private record PatternLu(JsonObject json, Set<String> ids, List<Occurrences> occurrences) {}

        private static final class Occurrences {
            final JsonObject provider;
            final List<Integer> indices = new ArrayList<>();
            int nombre;

            Occurrences(JsonObject provider) {
                this.provider = provider;
            }

            void ajouter(int i) {
                if (nombre++ > 0) incrementer(provider, "doublons", 1);
                if (indices.size() < REJETS_PROVIDER_MAX) indices.add(i);
            }
        }

        private static void incrementer(JsonObject provider, String cle, int delta) {
            provider.addProperty(cle, provider.get(cle).getAsInt() + delta);
        }

        private static final class Catalogue {
            final Api api;
            final JsonArray providers = new JsonArray();
            final List<Stock> stocks = new ArrayList<>();
            final List<PatternLu> patterns = new ArrayList<>();
            final Map<String, PatternLu> signatures = new HashMap<>();
            final Map<String, Boolean> utilises = new LinkedHashMap<>();
            int rejets, omis, taille, clesLues;
            boolean tronque, stockPartiel;

            Catalogue(Api api) {
                this.api = api;
            }

            void ajouter(JsonObject provider, List<?> details) {
                int index = providers.size();
                int g = provider.get("g").getAsInt();
                provider.addProperty("omis", 0);
                provider.addProperty("doublons", 0);
                provider.add("rejets", new JsonArray());
                providers.add(provider);
                for (int i = 0; i < details.size(); i++) {
                    JsonObject json = new JsonObject();
                    try {
                        ajouter(details.get(i), json, g, index, provider, i);
                    } catch (Rejet e) {
                        omettre(provider, 1);
                        motif(provider, i, e.code, e.variantes, json);
                    } catch (ReflectiveOperationException | RuntimeException | LinkageError e) {
                        omettre(provider, 1);
                        motif(provider, i, "read_error", 0, json);
                    }
                }
            }

            private void ajouter(
                    Object details, JsonObject json, int g, int index, JsonObject provider, int i)
                    throws ReflectiveOperationException, Rejet {
                Map<String, Boolean> unites = new LinkedHashMap<>();
                pattern(api, details, json, stocks.get(g), unites, utilises);
                String signature = g + "|" + json;
                PatternLu lu = signatures.get(signature);
                if (lu == null) {
                    if (patterns.size() >= PATTERNS_MAX) throw new Rejet("pattern_limit");
                    if (taille + signature.length() > TAILLE_MAX) throw new Rejet("payload_limit");
                    taille += signature.length();
                    json.add("pv", new JsonArray());
                    lu = new PatternLu(json, unites.keySet(), new ArrayList<>());
                    patterns.add(lu);
                    signatures.put(signature, lu);
                    utilises.putAll(unites);
                    for (JsonElement ligne : json.getAsJsonArray("i")) {
                        if (ligne.getAsJsonArray().get(2).isJsonNull()) stockPartiel = true;
                    }
                }
                List<Occurrences> references = lu.occurrences();
                Occurrences derniere =
                        references.isEmpty() ? null : references.get(references.size() - 1);
                if (derniere == null || derniere.provider != provider) {
                    if (references.size() >= REFERENCES_MAX) throw new Rejet("provider_limit");
                    derniere = new Occurrences(provider);
                    references.add(derniere);
                    lu.json().getAsJsonArray("pv").add(index);
                }
                derniere.ajouter(i);
            }

            private void omettre(JsonObject provider, int nombre) {
                tronque = true;
                omis += nombre;
                incrementer(provider, "omis", nombre);
            }

            private void motif(
                    JsonObject provider, int i, String code, int variantes, JsonObject json) {
                JsonArray liste = provider.getAsJsonArray("rejets");
                if (liste.size() >= REJETS_PROVIDER_MAX || rejets >= REJETS_MAX) return;
                JsonObject motif = new JsonObject();
                motif.addProperty("i", i);
                motif.addProperty("code", code);
                if (json.has("r")) motif.add("r", json.get("r"));
                if (variantes > 0) motif.addProperty("variants", variantes);
                liste.add(motif);
                rejets++;
            }

            private void reduire(int excedent) {
                // Conserver les lignes entières et une marge pour les motifs ajoutés.
                int reste = excedent + 2048;
                while (!patterns.isEmpty() && reste > 0) {
                    PatternLu retire = patterns.remove(patterns.size() - 1);
                    reste -= retire.json().toString().length();
                    for (Occurrences reference : retire.occurrences()) {
                        omettre(reference.provider, reference.nombre);
                        incrementer(reference.provider, "doublons", 1 - reference.nombre);
                        for (int i : reference.indices)
                            motif(reference.provider, i, "payload_limit", 0, retire.json());
                    }
                }
                Set<String> gardes = new HashSet<>();
                for (PatternLu lu : patterns) gardes.addAll(lu.ids());
                utilises.keySet().retainAll(gardes);
            }

            JsonObject ajuster(JsonObject trame) {
                JsonArray reseaux = trame.getAsJsonArray("reseaux");
                trame.addProperty("pattern_format", 2);
                trame.add("providers", providers);
                boolean grosStocks = true;
                while (true) {
                    for (int g = 0; g < reseaux.size(); g++) {
                        stockPartiel |=
                                stocks.get(g)
                                        .publier(
                                                reseaux.get(g).getAsJsonObject(),
                                                utilises,
                                                grosStocks);
                    }
                    JsonArray fluides = new JsonArray(), liste = new JsonArray();
                    utilises.forEach(
                            (id, fluide) -> {
                                if (fluide) fluides.add(id);
                            });
                    patterns.forEach(lu -> liste.add(lu.json()));
                    trame.add("fluides", fluides);
                    trame.add("patterns", liste);
                    trame.addProperty("patterns_omis", omis);
                    trame.addProperty("tronque", tronque);
                    trame.addProperty("stock_partiel", stockPartiel || tronque);
                    int excedent = trame.toString().length() - TAILLE_MAX;
                    if (excedent <= 0) return trame;
                    stockPartiel = true;
                    if (grosStocks) grosStocks = false;
                    else if (!patterns.isEmpty()) reduire(excedent);
                    else {
                        // Des métadonnées surdimensionnées ne doivent pas réactiver l'ancien
                        // relevé.
                        trame.addProperty("droits_indisponibles", true);
                        trame.addProperty("tronque", true);
                        trame.add("providers", new JsonArray());
                        trame.add("reseaux", new JsonArray());
                        return trame;
                    }
                }
            }
        }

        private static Api api() {
            if (absent) return null;
            Api a = api;
            if (a != null) return a;
            try {
                a = Api.charger();
            } catch (ReflectiveOperationException | LinkageError sansAe2) {
                absent = true;
                return null;
            }
            api = a;
            return a;
        }

        // Même règle que sur le dédié. Un bloc sans nœud générique peut exposer le
        // même réseau sur plusieurs faces. Ne jamais en choisir un parmi plusieurs.
        private static Object grilleExposee(Method noeud, Method grille, Object bloc)
                throws ReflectiveOperationException {
            Object direct = noeud.invoke(bloc, new Object[] {null});
            if (direct != null) return grille.invoke(direct);
            Object unique = null;
            for (Direction face : Direction.values()) {
                Object candidat = noeud.invoke(bloc, face);
                if (candidat == null) continue;
                Object courante = grille.invoke(candidat);
                if (courante == null || (unique != null && unique != courante)) return null;
                unique = courante;
            }
            return unique;
        }

        /**
         * Réseaux ME dont un bloc est dans les chunks chargés autour du joueur, les plus grands.
         */
        private static Recherche grillesProches(Api a, ServerLevel niveau, Acces acces)
                throws ReflectiveOperationException {
            BlockPos centre = acces.joueur().blockPosition();
            Map<Object, Grille> vues = new IdentityHashMap<>();
            boolean refus = false;
            int cx = centre.getX() >> 4, cz = centre.getZ() >> 4;
            var ordre =
                    Comparator.comparingInt(Grille::taille).reversed().thenComparing(Grille::point);
            for (int r = 0; r <= RAYON_CHUNKS; r++) {
                for (int dx = -r; dx <= r; dx++) {
                    for (int dz = -r; dz <= r; dz++) {
                        if (Math.max(Math.abs(dx), Math.abs(dz)) != r) continue;
                        LevelChunk chunk = niveau.getChunkSource().getChunkNow(cx + dx, cz + dz);
                        if (chunk == null) continue;
                        for (BlockEntity be : List.copyOf(chunk.getBlockEntities().values())) {
                            if (!a.hoteNoeud().isInstance(be)) continue;
                            Object grille;
                            try {
                                if (be.getLevel() != niveau || be.isRemoved()) continue;
                                Object bloc = be;
                                if (a.blocGt() != null && a.blocGt().isInstance(be)) {
                                    bloc = a.metaMachineGt().invoke(be);
                                    if (bloc == null) continue;
                                }
                                if (!acces.autorise(new Lieu(niveau, be.getBlockPos()), bloc)) {
                                    refus = true;
                                    continue;
                                }
                                grille = grilleExposee(a.noeud(), a.grille(), be);
                            } catch (ReflectiveOperationException | RuntimeException e) {
                                continue;
                            }
                            if (grille == null || vues.containsKey(grille)) continue;
                            int taille = (Integer) a.taille().invoke(grille);
                            // Un réseau principal peut être repéré après plusieurs sous-réseaux.
                            if (vues.size() == RESEAUX_MAX) {
                                Grille derniere = vues.values().stream().max(ordre).orElseThrow();
                                if (taille <= derniere.taille()) continue;
                                vues.remove(derniere.reseau());
                            }
                            vues.put(grille, new Grille(grille, taille, be.getBlockPos()));
                        }
                    }
                }
            }
            List<Grille> grilles = new ArrayList<>(vues.values());
            grilles.sort(ordre);
            return new Recherche(grilles, refus);
        }

        /**
         * L'interface ICraftingCPU n'expose aucune position. Exiger un cluster AE2 dont tous les
         * blocs sont chargés, accessibles et dans la dimension du joueur. Ne jamais lire le nom,
         * les liens, l'auteur ou le NBT de la tâche.
         */
        private static void lireCpu(Api a, Object grille, Acces acces, JsonObject reseau) {
            try {
                var service =
                        Class.forName("appeng.api.networking.IGrid")
                                .getMethod("getCraftingService")
                                .invoke(grille);
                var cpus =
                        (Collection<?>)
                                Class.forName("appeng.api.networking.crafting.ICraftingService")
                                        .getMethod("getCpus")
                                        .invoke(service);
                var type = Class.forName("appeng.me.cluster.implementations.CraftingCPUCluster");
                var resultats = new JsonArray();
                reseau.add("cpus", resultats);
                int lus = 0;
                for (Object cpu : cpus) {
                    if (++lus > CPU_MAX) {
                        reseau.addProperty("cpus_partial", true);
                        return;
                    }
                    var entree = lireCluster(a, acces, type, cpu);
                    if (entree == null) reseau.addProperty("cpus_partial", true);
                    else resultats.add(entree);
                }
            } catch (ReflectiveOperationException | RuntimeException | LinkageError e) {
                reseau.addProperty("cpus_partial", true);
            }
        }

        private static JsonObject lireCluster(Api a, Acces acces, Class<?> type, Object cpu)
                throws ReflectiveOperationException {
            if (!type.isInstance(cpu) || (boolean) type.getMethod("isDestroyed").invoke(cpu))
                return null;
            var blocs = (java.util.Iterator<?>) type.getMethod("getBlockEntities").invoke(cpu);
            int lus = 0;
            while (blocs.hasNext()) {
                if (++lus > BLOCS_CPU_MAX
                        || !(blocs.next() instanceof BlockEntity be)
                        || be.isRemoved()
                        || !acces.autorise(new Lieu(be.getLevel(), be.getBlockPos()), be))
                    return null;
            }
            if (lus == 0) return null;
            var min = (BlockPos) type.getMethod("getBoundsMin").invoke(cpu);
            var resultat = new JsonObject();
            resultat.add("p", position(min));
            resultat.addProperty("sample_ms", System.currentTimeMillis());
            resultat.addProperty("busy", (boolean) type.getMethod("isBusy").invoke(cpu));
            resultat.addProperty("active", (boolean) type.getMethod("isActive").invoke(cpu));
            resultat.addProperty("bytes", (long) type.getMethod("getAvailableStorage").invoke(cpu));
            resultat.addProperty(
                    "coprocessors", (int) type.getMethod("getCoProcessors").invoke(cpu));
            Object tache = type.getMethod("getJobStatus").invoke(cpu);
            if (tache != null) {
                Class<?> statut = tache.getClass();
                Object pile = statut.getMethod("crafting").invoke(tache);
                Object cle = a.quoi().invoke(pile);
                if (anomalie(a, cle, false) != null) return null;
                String produit = id(a, cle);
                if (!identifiant(produit)) return null;
                var job = new JsonObject();
                job.addProperty("id", produit);
                job.addProperty("amount", (long) a.combien().invoke(pile));
                job.addProperty("total", (long) statut.getMethod("totalItems").invoke(tache));
                job.addProperty("progress", (long) statut.getMethod("progress").invoke(tache));
                job.addProperty(
                        "elapsed_ms",
                        (long) statut.getMethod("elapsedTimeNanos").invoke(tache) / 1_000_000L);
                resultat.add("job", job);
            }
            return resultat;
        }

        /** Pattern Providers (AE2, ExtendedAE, parts comprises) et ME Pattern Buffers. */
        private static List<Object> providers(Api a, Object grille, int restants)
                throws ReflectiveOperationException {
            List<Object> resultat = new ArrayList<>();
            for (Object classe : (Iterable<?>) a.classes().invoke(grille)) {
                if (!(classe instanceof Class<?> type) || !a.conteneur().isAssignableFrom(type)) {
                    continue;
                }
                for (Object provider : (Collection<?>) a.machines().invoke(grille, type)) {
                    resultat.add(provider);
                    // Un seul témoin de dépassement, sans lire son contenu.
                    if (resultat.size() > restants) return resultat;
                }
            }
            return resultat;
        }

        private static List<?> patternsDe(Api a, Object provider)
                throws ReflectiveOperationException {
            Object liste = null;
            if (a.fournisseur().isInstance(provider)) {
                liste = a.disponibles().invoke(provider);
            } else if (a.hote().isInstance(provider)) {
                Object logique = a.logique().invoke(provider);
                if (logique != null) liste = a.disponibles().invoke(logique);
            }
            // Copie tolérante : une case vide ne doit pas faire perdre les autres patterns.
            return liste instanceof List<?> l ? new ArrayList<>(l) : List.of();
        }

        private static boolean coeurMatrice(Object provider) {
            return provider.getClass()
                    .getName()
                    .equals(
                            "com.glodblock.github.extendedae.common.tileentities.matrix.TileAssemblerMatrixPattern");
        }

        /**
         * Comme sur le dédié, contrôler le cœur lui-même après les droits, jamais tout le cluster.
         */
        private static boolean matriceVisible(Object provider, Lieu lieu, Object grille)
                throws ReflectiveOperationException {
            if (!coeurMatrice(provider)) return true;
            if (!(lieu.niveau() instanceof ServerLevel niveau)) return false;
            BlockPos p = lieu.pos();
            LevelChunk chunk = niveau.getChunkSource().getChunkNow(p.getX() >> 4, p.getZ() >> 4);
            return chunk != null
                    && chunk.getBlockEntities().get(p) == provider
                    && BuiltInRegistries.BLOCK
                            .getKey(chunk.getBlockState(p).getBlock())
                            .toString()
                            .equals("expatternprovider:assembler_matrix_pattern")
                    && provider.getClass().getMethod("getGrid").invoke(provider) == grille
                    && (boolean)
                            provider.getClass().getMethod("isVisibleInTerminal").invoke(provider);
        }

        private static Lieu lieu(Api a, Object provider) throws ReflectiveOperationException {
            if (coeurMatrice(provider)
                    && provider instanceof BlockEntity coeur
                    && !coeur.isRemoved()
                    && coeur.getLevel() != null) {
                return new Lieu(coeur.getLevel(), coeur.getBlockPos());
            }
            if (a.hote().isInstance(provider)
                    && a.entite().invoke(provider) instanceof BlockEntity be
                    && !be.isRemoved()
                    && be.getLevel() != null) {
                return new Lieu(be.getLevel(), be.getBlockPos());
            }
            if (a.machineGt() != null
                    && a.machineGt().isInstance(provider)
                    && a.niveauGt().invoke(provider) instanceof Level niveau
                    && a.positionGt().invoke(provider) instanceof BlockPos pos) {
                return new Lieu(niveau, pos);
            }
            return null;
        }

        /**
         * Le groupe AE2 peut lire le voisin. N'appeler cette API qu'après ses propres contrôles.
         */
        private static boolean groupeAccessible(Api a, Acces acces, Lieu lieu, Object provider) {
            try {
                if (!a.hote().isInstance(provider)) return true;
                if (!(lieu.niveau() instanceof ServerLevel niveau)) return false;
                Object cibles = a.hote().getMethod("getTargets").invoke(provider);
                if (!(cibles instanceof java.util.Set<?> faces)
                        || faces.size() != 1
                        || !(faces.iterator().next() instanceof Direction face)) return false;
                BlockPos pos = lieu.pos().relative(face);
                Lieu cible = new Lieu(niveau, pos);
                if (!acces.autorise(cible, null)) return false;
                LevelChunk chunk =
                        niveau.getChunkSource().getChunkNow(pos.getX() >> 4, pos.getZ() >> 4);
                if (chunk == null) return false;
                BlockEntity be = chunk.getBlockEntities().get(pos);
                if (be == null || be.isRemoved() || be.getLevel() != niveau) return false;
                Object bloc =
                        a.blocGt() != null && a.blocGt().isInstance(be)
                                ? a.metaMachineGt().invoke(be)
                                : be;
                return bloc != null && acces.autorise(cible, bloc);
            } catch (ReflectiveOperationException | RuntimeException | LinkageError e) {
                return false;
            }
        }

        private static JsonObject decrireProvider(
                Api a, Object provider, Lieu lieu, int grille, int nombre, Acces acces)
                throws ReflectiveOperationException {
            JsonObject e = new JsonObject();
            e.add("p", position(lieu.pos()));
            e.addProperty("g", grille);
            String bloc = null;
            if (a.hote().isInstance(provider)) {
                Object icone = a.iconeHote().invoke(provider);
                if (icone != null) bloc = id(a, icone);
                e.addProperty("prio", (Integer) a.priorite().invoke(provider));
                try {
                    Class<?> part = Class.forName("appeng.parts.AEBasePart");
                    if (part.isInstance(provider)
                            && part.getMethod("getSide").invoke(provider) instanceof Direction face)
                        e.addProperty("face", face.getSerializedName());
                } catch (ReflectiveOperationException | LinkageError ignored) {
                    // Pas de face supposée quand l'API de cette version ne l'expose pas.
                }
            }
            if (bloc == null) {
                bloc =
                        BuiltInRegistries.BLOCK
                                .getKey(lieu.niveau().getBlockState(lieu.pos()).getBlock())
                                .toString();
            }
            e.addProperty("b", bloc);
            Object groupe =
                    groupeAccessible(a, acces, lieu, provider) ? a.groupe().invoke(provider) : null;
            if (groupe != null) {
                Object icone = a.icone().invoke(groupe);
                if (icone != null) e.addProperty("m", id(a, icone));
                if (a.nomGroupe().invoke(groupe) instanceof Component nom) {
                    String texte = nom.getString();
                    if (texte.length() <= 128) e.addProperty("nom", texte);
                }
            }
            e.addProperty("n", nombre);
            return e;
        }

        private static String id(Api a, Object cle) throws ReflectiveOperationException {
            Object id = a.id().invoke(cle);
            return id == null ? null : id.toString();
        }

        /**
         * Mêmes droits que pour ouvrir le bloc : protection du monde, propriétaire GregTech et
         * claims FTB Chunks. Un provider d'une autre dimension reste masqué.
         */
        private record Acces(Api a, ServerPlayer joueur, Predicate<BlockPos> droits) {
            boolean autorise(Lieu lieu, Object bloc) {
                if (lieu.niveau() != joueur.level() || !droits.test(lieu.pos())) return false;
                try {
                    return a.machineGt() == null
                            || !a.machineGt().isInstance(bloc)
                            || (boolean) a.proprietaireGt().invoke(null, joueur, bloc);
                } catch (ReflectiveOperationException | RuntimeException | LinkageError e) {
                    return false;
                }
            }
        }
    }
}
