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
import java.util.HashMap;
import java.util.HashSet;
import java.util.IdentityHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.function.Predicate;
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
 * Patterns AE2 des réseaux ME autour du joueur, pour la vérification de l'IA de Discussion. En
 * solo, le mod les lit sur le serveur intégré ; sur un serveur dédié, le script serveur à jour
 * répond à la demande que le script client envoie sur le canal assistant_ia_patterns. L'ouverture
 * du menu de l'assistant relance le relevé (au plus toutes les 20 s), le jeu toutes les 5 min. Les
 * noms affichés s'ajoutent ici avant l'écriture de patterns_me.json, lu seulement par l'assistant.
 * Sans réseau ME proche, rien n'est écrit : l'assistant garde le relevé précédent.
 */
public final class PatternsMe {
    private static final Path FICHIER =
            FMLPaths.GAMEDIR
                    .get()
                    .resolve("kubejs")
                    .resolve("assistant")
                    .resolve("patterns_me.json");
    static final long PERIODE_MS = 300_000;
    static final long ECART_MIN_MS = 20_000;
    static final int PARTIES_MAX = 40;
    static final int RAYON_CHUNKS = 4;
    static final int RESEAUX_VUS_MAX = 16;
    static final int RESEAUX_MAX = 4;
    static final int PROVIDERS_MAX = 400;
    static final int PATTERNS_MAX = 2000;
    static final int CPU_MAX = 16;
    static final int BLOCS_CPU_MAX = 64;
    static final int VARIANTES_MAX = 6;
    static final int ENTREES_MAX = 32;
    static final int SORTIES_MAX = 8;
    static final int STOCK_MAX = 3000;
    static final long STOCK_UTILE = 64;
    static final int TAILLE_MAX = 600_000;
    private static final int NOMS_MAX = 6000;
    private static final int ERREURS_MAX = 8;

    private static CompoundTag enAttente;
    private static int numero;
    private static long derniere;
    private static long premiereSolo;
    private static volatile String erreur = "";

    private PatternsMe() {}

    /** Ouverture du menu : relire les patterns avant une question. */
    public static void demander(Minecraft mc) {
        preparer(mc, ECART_MIN_MS);
    }

    /** En jeu, écran fermé : un relevé toutes les 5 min. */
    public static void tick(Minecraft mc) {
        if (mc.screen != null || mc.player == null || mc.level == null) return;
        long maintenant = System.currentTimeMillis();
        if (maintenant - derniere < PERIODE_MS) return;
        // Au premier tick, les chunks et les nœuds AE2 du serveur intégré peuvent manquer.
        // Seul le relevé automatique attend, le menu passe directement par demander().
        if (derniere == 0 && mc.getSingleplayerServer() != null) {
            if (premiereSolo == 0) premiereSolo = maintenant + ECART_MIN_MS;
            if (maintenant < premiereSolo) return;
        }
        preparer(mc, PERIODE_MS);
    }

    /** Déconnexion : la partie suivante refait son relevé sans attendre. */
    public static void oublierMonde() {
        enAttente = null;
        derniere = 0;
        premiereSolo = 0;
    }

    private static void preparer(Minecraft mc, long ecart) {
        if (mc.player == null || mc.level == null || !Pont.assistantActif()) return;
        if (mondeCourant().isEmpty() || sessionCourante().isEmpty()) return;
        long maintenant = System.currentTimeMillis();
        if (maintenant - derniere < ecart) return;
        derniere = maintenant;
        String dimension = dimensionActuelle(mc);
        MinecraftServer serveur = mc.getSingleplayerServer();
        if (serveur != null) {
            lireEnSolo(mc, serveur, dimension);
            return;
        }
        CompoundTag d = new CompoundTag();
        d.putInt("n", ++numero);
        d.putString("dimension", dimension);
        enAttente = d;
    }

    /** Solo : lecture sur le thread du serveur intégré, écriture depuis celui du jeu. */
    private static void lireEnSolo(Minecraft mc, MinecraftServer serveur, String dimension) {
        String monde = mondeCourant(), session = sessionCourante();
        if (monde.isEmpty() || session.isEmpty()) return;
        UUID joueur = mc.player.getUUID();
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
                                if (monde.equals(mondeCourant())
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
        for (int i = 0; i < parties; i++) json.append(donnees.getString("p" + i));
        JsonObject trame;
        try {
            trame = JsonParser.parseString(json.toString()).getAsJsonObject();
        } catch (RuntimeException e) {
            erreur = "patterns AE2 illisibles : " + e.getMessage();
            return false;
        }
        String attendue =
                dimension == null || dimension.isEmpty() ? dimensionActuelle(mc) : dimension;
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
        return true;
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
                Class<?> fluide,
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
                        Class.forName("appeng.api.stacks.AEItemKey").getMethod("getTag"),
                        Class.forName("appeng.api.stacks.AEFluidKey"),
                        machineGt,
                        blocGt,
                        metaMachineGt,
                        niveauGt,
                        positionGt,
                        proprietaireGt);
            }
        }

        private record Lieu(Level niveau, BlockPos pos) {}

        /** Réseaux ME proches, providers, patterns et stock ; null sans réseau ME autour. */
        static JsonObject lire(ServerPlayer joueur) throws ReflectiveOperationException {
            Api a = api();
            if (a == null) return null;
            ServerLevel niveau = joueur.serverLevel();
            var acces = new Acces(a, joueur, DroitsIndicateurs.pour(joueur));
            List<Object> grilles = grillesProches(a, niveau, acces);
            if (grilles.isEmpty()) return null;
            JsonArray reseaux = new JsonArray(), providers = new JsonArray();
            List<JsonObject> patterns = new ArrayList<>();
            Map<String, Integer> signatures = new HashMap<>();
            Set<String> fluides = new LinkedHashSet<>(), utilises = new LinkedHashSet<>();
            List<Map<String, Long>> stocks = new ArrayList<>();
            Set<String> erreurs = new LinkedHashSet<>();
            boolean tronque = false;
            int masques = 0;
            for (int g = 0; g < grilles.size(); g++) {
                Object grille = grilles.get(g);
                Map<String, Long> stock = stock(a, grille);
                stocks.add(stock);
                int avant = providers.size();
                for (Object provider : providers(a, grille)) {
                    if (providers.size() >= PROVIDERS_MAX) {
                        tronque = true;
                        break;
                    }
                    try {
                        Lieu lieu = lieu(a, provider);
                        if (lieu == null || !acces.autorise(lieu, provider)) {
                            masques++;
                            continue;
                        }
                        List<?> liste = patternsDe(a, provider);
                        int index = providers.size();
                        providers.add(decrireProvider(a, provider, lieu, g, liste.size()));
                        for (Object details : liste) {
                            if (details == null) continue;
                            StringBuilder signature = new StringBuilder();
                            JsonObject pattern =
                                    pattern(a, details, stock, fluides, utilises, signature);
                            if (pattern == null) continue;
                            Integer deja = signatures.get(signature.toString());
                            if (deja == null) {
                                if (patterns.size() >= PATTERNS_MAX) {
                                    tronque = true;
                                    continue;
                                }
                                deja = patterns.size();
                                signatures.put(signature.toString(), deja);
                                pattern.add("pv", new JsonArray());
                                patterns.add(pattern);
                            }
                            JsonArray pv = patterns.get(deja).getAsJsonArray("pv");
                            JsonPrimitive ici = new JsonPrimitive(index);
                            if (pv.size() < 16 && !pv.contains(ici)) pv.add(ici);
                        }
                    } catch (ReflectiveOperationException | RuntimeException e) {
                        if (erreurs.size() < ERREURS_MAX) erreurs.add("provider : " + e);
                    }
                }
                JsonObject reseau = new JsonObject();
                reseau.addProperty("node_authorized", true);
                reseau.addProperty("noeuds", (Integer) a.taille().invoke(grille));
                reseau.addProperty("providers", providers.size() - avant);
                lireCpu(a, grille, acces, reseau);
                reseaux.add(reseau);
            }
            JsonObject trame = new JsonObject();
            trame.addProperty("v", 1);
            trame.addProperty("t", System.currentTimeMillis());
            trame.addProperty("dimension", niveau.dimension().location().toString());
            BlockPos ici = joueur.blockPosition();
            JsonArray position = new JsonArray();
            position.add(ici.getX());
            position.add(ici.getY());
            position.add(ici.getZ());
            trame.add("joueur", position);
            trame.add("reseaux", reseaux);
            trame.add("providers", providers);
            JsonArray liste = new JsonArray();
            fluides.forEach(liste::add);
            trame.add("fluides", liste);
            trame.addProperty("masques", masques);
            JsonArray erreursJson = new JsonArray();
            erreurs.forEach(erreursJson::add);
            trame.add("erreurs", erreursJson);
            return ajuster(trame, patterns, stocks, utilises, tronque);
        }

        /** Stock utile, puis patterns coupés de moitié tant que le relevé est trop gros. */
        private static JsonObject ajuster(
                JsonObject trame,
                List<JsonObject> patterns,
                List<Map<String, Long>> stocks,
                Set<String> utilises,
                boolean tronque) {
            JsonArray reseaux = trame.getAsJsonArray("reseaux");
            List<JsonObject> gardes = patterns;
            for (int essai = 0; essai < 8; essai++) {
                for (int g = 0; g < reseaux.size(); g++) {
                    reseaux.get(g)
                            .getAsJsonObject()
                            .add("stock", stockUtile(stocks.get(g), utilises, essai == 0));
                }
                JsonArray liste = new JsonArray();
                gardes.forEach(liste::add);
                trame.add("patterns", liste);
                trame.addProperty("tronque", tronque);
                if (trame.toString().length() <= TAILLE_MAX) break;
                if (essai > 0) {
                    gardes = gardes.subList(0, gardes.size() / 2);
                    tronque = true;
                }
            }
            return trame;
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

        /**
         * Réseaux ME dont un bloc est dans les chunks chargés autour du joueur, les plus grands.
         */
        private static List<Object> grillesProches(Api a, ServerLevel niveau, Acces acces)
                throws ReflectiveOperationException {
            BlockPos centre = acces.joueur().blockPosition();
            Map<Object, Integer> tailles = new IdentityHashMap<>();
            int cx = centre.getX() >> 4, cz = centre.getZ() >> 4;
            for (int r = 0; r <= RAYON_CHUNKS && tailles.size() < RESEAUX_VUS_MAX; r++) {
                for (int dx = -r; dx <= r; dx++) {
                    for (int dz = -r; dz <= r; dz++) {
                        if (Math.max(Math.abs(dx), Math.abs(dz)) != r) continue;
                        LevelChunk chunk = niveau.getChunkSource().getChunkNow(cx + dx, cz + dz);
                        if (chunk == null) continue;
                        for (BlockEntity be : List.copyOf(chunk.getBlockEntities().values())) {
                            if (tailles.size() >= RESEAUX_VUS_MAX) break;
                            if (!a.hoteNoeud().isInstance(be)) continue;
                            Object grille;
                            try {
                                if (be.getLevel() != niveau || be.isRemoved()) continue;
                                Object bloc = be;
                                if (a.blocGt() != null && a.blocGt().isInstance(be)) {
                                    bloc = a.metaMachineGt().invoke(be);
                                    if (bloc == null) continue;
                                }
                                if (!acces.autorise(new Lieu(niveau, be.getBlockPos()), bloc))
                                    continue;
                                Object noeud = a.noeud().invoke(be, new Object[] {null});
                                grille = noeud == null ? null : a.grille().invoke(noeud);
                            } catch (ReflectiveOperationException | RuntimeException e) {
                                continue;
                            }
                            if (grille == null || tailles.containsKey(grille)) continue;
                            tailles.put(grille, (Integer) a.taille().invoke(grille));
                        }
                    }
                }
            }
            List<Object> grilles = new ArrayList<>(tailles.keySet());
            grilles.sort((x, y) -> Integer.compare(tailles.get(y), tailles.get(x)));
            return grilles.subList(0, Math.min(RESEAUX_MAX, grilles.size()));
        }

        /** Stock du réseau par identifiant, toutes données NBT confondues (mB pour un fluide). */
        private static Map<String, Long> stock(Api a, Object grille)
                throws ReflectiveOperationException {
            Map<String, Long> stock = new HashMap<>();
            Object service = a.stockage().invoke(grille);
            Object compteur = service == null ? null : a.inventaire().invoke(service);
            if (!(compteur instanceof Iterable<?> entrees)) return stock;
            int lues = 0;
            for (Object o : entrees) {
                if (++lues > 200_000) break;
                if (!(o instanceof Object2LongMap.Entry<?> e) || e.getLongValue() <= 0) continue;
                String id = id(a, e.getKey());
                if (id != null) stock.merge(id, e.getLongValue(), Long::sum);
            }
            return stock;
        }

        /** Objets des patterns d'abord, puis les plus gros stocks (64 et plus). */
        private static JsonObject stockUtile(
                Map<String, Long> stock, Set<String> utilises, boolean grosStocks) {
            JsonObject resultat = new JsonObject();
            for (String id : utilises) {
                if (resultat.size() >= STOCK_MAX) return resultat;
                Long n = stock.get(id);
                if (n != null && n > 0) resultat.addProperty(id, n);
            }
            if (!grosStocks) return resultat;
            List<Map.Entry<String, Long>> gros = new ArrayList<>();
            for (Map.Entry<String, Long> e : stock.entrySet()) {
                if (e.getValue() >= STOCK_UTILE && !utilises.contains(e.getKey())) gros.add(e);
            }
            gros.sort((x, y) -> Long.compare(y.getValue(), x.getValue()));
            for (Map.Entry<String, Long> e : gros) {
                if (resultat.size() >= STOCK_MAX) break;
                resultat.addProperty(e.getKey(), e.getValue());
            }
            return resultat;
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
            var position = new JsonArray();
            position.add(min.getX());
            position.add(min.getY());
            position.add(min.getZ());
            var resultat = new JsonObject();
            resultat.add("p", position);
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
                var job = new JsonObject();
                job.addProperty("id", id(a, a.quoi().invoke(pile)));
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
        private static List<Object> providers(Api a, Object grille)
                throws ReflectiveOperationException {
            List<Object> resultat = new ArrayList<>();
            for (Object classe : (Iterable<?>) a.classes().invoke(grille)) {
                if (!(classe instanceof Class<?> type) || !a.conteneur().isAssignableFrom(type)) {
                    continue;
                }
                resultat.addAll((Collection<?>) a.machines().invoke(grille, type));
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

        private static Lieu lieu(Api a, Object provider) throws ReflectiveOperationException {
            if (a.hote().isInstance(provider)
                    && a.entite().invoke(provider) instanceof BlockEntity be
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

        private static JsonObject decrireProvider(
                Api a, Object provider, Lieu lieu, int grille, int nombre)
                throws ReflectiveOperationException {
            JsonObject e = new JsonObject();
            JsonArray p = new JsonArray();
            p.add(lieu.pos().getX());
            p.add(lieu.pos().getY());
            p.add(lieu.pos().getZ());
            e.add("p", p);
            e.addProperty("g", grille);
            String bloc = null;
            if (a.hote().isInstance(provider)) {
                Object icone = a.iconeHote().invoke(provider);
                if (icone != null) bloc = id(a, icone);
                e.addProperty("prio", (Integer) a.priorite().invoke(provider));
            }
            if (bloc == null) {
                bloc =
                        BuiltInRegistries.BLOCK
                                .getKey(lieu.niveau().getBlockState(lieu.pos()).getBlock())
                                .toString();
            }
            e.addProperty("b", bloc);
            Object groupe = a.groupe().invoke(provider);
            if (groupe != null) {
                Object icone = a.icone().invoke(groupe);
                if (icone != null) e.addProperty("m", id(a, icone));
                if (a.nomGroupe().invoke(groupe) instanceof Component nom) {
                    e.addProperty("nom", nom.getString());
                }
            }
            e.addProperty("n", nombre);
            return e;
        }

        /** Un pattern : type, recette encodée, entrées (variantes, quantité, stock ME), sorties. */
        private static JsonObject pattern(
                Api a,
                Object details,
                Map<String, Long> stock,
                Set<String> fluides,
                Set<String> utilises,
                StringBuilder signature)
                throws ReflectiveOperationException {
            JsonObject p = new JsonObject();
            Object definition = a.definition().invoke(details);
            String type = definition == null ? "" : id(a, definition);
            if (type != null && !type.isEmpty()) p.addProperty("d", type);
            if (definition != null
                    && a.nbt().invoke(definition) instanceof CompoundTag nbt
                    && nbt.contains("recipe", Tag.TAG_STRING)) {
                p.addProperty("r", nbt.getString("recipe"));
            }
            JsonArray entrees = new JsonArray();
            for (Object entree : (Object[]) a.entrees().invoke(details)) {
                if (entrees.size() >= ENTREES_MAX) break;
                Object[] possibles = (Object[]) a.possibles().invoke(entree);
                if (possibles == null || possibles.length == 0 || possibles[0] == null) continue;
                JsonArray variantes = new JsonArray();
                Set<String> vues = new HashSet<>();
                long enStock = 0;
                for (Object possible : possibles) {
                    Object cle = possible == null ? null : a.quoi().invoke(possible);
                    String id = cle == null ? null : id(a, cle);
                    if (id == null || !vues.add(id)) continue;
                    enStock += stock.getOrDefault(id, 0L);
                    if (variantes.size() >= VARIANTES_MAX) continue;
                    variantes.add(id);
                    utilises.add(id);
                    if (a.fluide().isInstance(cle)) fluides.add(id);
                }
                if (variantes.isEmpty()) continue;
                long quantite =
                        (Long) a.combien().invoke(possibles[0])
                                * (Long) a.multiplicateur().invoke(entree);
                JsonArray ligne = new JsonArray();
                ligne.add(variantes);
                ligne.add(quantite);
                ligne.add(enStock);
                entrees.add(ligne);
                signature.append(variantes).append('x').append(quantite).append(';');
            }
            JsonArray sorties = new JsonArray();
            for (Object sortie : (Object[]) a.sorties().invoke(details)) {
                if (sorties.size() >= SORTIES_MAX) break;
                Object cle = sortie == null ? null : a.quoi().invoke(sortie);
                String id = cle == null ? null : id(a, cle);
                if (id == null) continue;
                JsonArray ligne = new JsonArray();
                ligne.add(id);
                ligne.add((Long) a.combien().invoke(sortie));
                sorties.add(ligne);
                utilises.add(id);
                if (a.fluide().isInstance(cle)) fluides.add(id);
            }
            if (sorties.isEmpty()) return null;
            p.add("i", entrees);
            p.add("o", sorties);
            signature
                    .insert(0, type + "|" + (p.has("r") ? p.get("r").getAsString() : "") + "|")
                    .append("=>")
                    .append(sorties);
            return p;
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
