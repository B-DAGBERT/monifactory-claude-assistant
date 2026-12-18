package fr.assistantia;

import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import java.io.IOException;
import java.lang.ref.WeakReference;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Locale;
import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.resolver.ServerAddress;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.network.Connection;
import net.minecraft.world.level.storage.LevelResource;
import net.minecraftforge.api.distmarker.Dist;
import net.minecraftforge.client.event.ClientPlayerNetworkEvent;
import net.minecraftforge.event.TickEvent;
import net.minecraftforge.eventbus.api.SubscribeEvent;
import net.minecraftforge.fml.common.Mod;
import net.minecraftforge.fml.loading.FMLPaths;
import net.minecraftforge.network.NetworkEvent;

/** API statique du client KubeJS ; aucune adresse ni identité de compte n'est exportée. */
@Mod.EventBusSubscriber(modid = "assistantia", value = Dist.CLIENT)
public final class IdentiteMonde {
    private enum Mode {
        HISTORIQUE,
        ISOLE,
        BLOQUE
    }

    /**
     * Le contexte Architectury Forge conserve la connexion d'origine, contrairement à getPlayer().
     */
    public interface OrigineForge {
        NetworkEvent.Context assistantia$contexte();
    }

    private static final Path DOSSIER = FMLPaths.GAMEDIR.get().resolve("kubejs/assistant");
    private static final Path MARKER = DOSSIER.resolve("isolation_mondes.json");
    private static final Path EXPORT = DOSSIER.resolve("identite_monde.json");
    private static final SessionMonde ETAT = new SessionMonde();
    private static Mode mode = Mode.HISTORIQUE;
    private static long prochaineLecture = Long.MIN_VALUE, prochaineEcriture = Long.MIN_VALUE;
    // Dernière identité publiée : comparée chaque tick sans construire de texte.
    private static String vueMonde, vueSession, vueDimension;
    private static Mode vueMode;
    private static Object dimensionLue;
    private static String dimensionTexte = "", soloSource = "";
    // Référence faible : un serveur intégré arrêté (mondes, chunks) ne reste jamais en mémoire.
    private static final WeakReference<Object> AUCUN = new WeakReference<>(null);
    private static WeakReference<Object> soloLu = AUCUN;
    private static Connection adresseConnexion;
    private static String adresseTexte = "", adresseNormalisee = "";

    private IdentiteMonde() {}

    public static synchronized String monde() {
        actualiser();
        return disponible() ? ETAT.monde() : "";
    }

    public static synchronized String session() {
        actualiser();
        return disponible() ? ETAT.session() : "";
    }

    public static synchronized boolean isolation() {
        lireActivation();
        return mode != Mode.HISTORIQUE;
    }

    private static Connection connexion() {
        var lien = Minecraft.getInstance().getConnection();
        return lien == null ? null : lien.getConnection();
    }

    private static boolean disponible() {
        var mc = Minecraft.getInstance();
        return mode != Mode.BLOQUE && mc.level != null && mc.player != null;
    }

    private static void actualiser() {
        lireActivation();
        var mc = Minecraft.getInstance();
        Connection connexion = connexion();
        String type = "", source = "";
        var solo = connexion == null ? null : mc.getSingleplayerServer();
        if (solo == null) {
            soloLu = AUCUN;
            soloSource = "";
        }
        if (connexion != null) {
            if (solo != null) {
                type = "solo";
                // Le dossier d'un serveur intégré ne change pas pendant sa vie : calculé une fois.
                if (solo != soloLu.get()) {
                    soloSource =
                            solo.getWorldPath(LevelResource.ROOT)
                                    .toAbsolutePath()
                                    .normalize()
                                    .toString();
                    soloLu = new WeakReference<>(solo);
                }
                source = soloSource;
            } else {
                var serveur = mc.getCurrentServer();
                if (serveur != null) {
                    source = normaliserAdresse(connexion, serveur.ip);
                    if (!source.isEmpty()) type = "serveur";
                }
            }
        }
        ETAT.actualiser(connexion, type, source);
    }

    private static String normaliserAdresse(Connection connexion, String texte) {
        if (texte == null || texte.isEmpty()) return "";
        if (connexion == adresseConnexion && texte.equals(adresseTexte)) return adresseNormalisee;
        adresseConnexion = connexion;
        adresseTexte = texte;
        adresseNormalisee = "";
        if (ServerAddress.isValidAddress(texte)) {
            var adresse = ServerAddress.parseString(texte);
            String host = adresse.getHost().toLowerCase(Locale.ROOT);
            while (host.endsWith(".")) host = host.substring(0, host.length() - 1);
            if (!host.isEmpty()) adresseNormalisee = host + ":" + adresse.getPort();
        }
        return adresseNormalisee;
    }

    public static synchronized void recevoirGregTech(Connection origine, String identifiant) {
        actualiser();
        if (origine == connexion()) ETAT.recevoir(origine, identifiant);
        exporter();
    }

    /** Preuve posée par Forge, contrôlée de nouveau lors du traitement de la réponse KubeJS. */
    public static synchronized boolean releveCourant(CompoundTag donnees) {
        actualiser();
        return donnees != null
                && disponible()
                && !ETAT.monde().isEmpty()
                && !ETAT.session().isEmpty()
                && ETAT.monde().equals(donnees.getString("assistant_monde"))
                && ETAT.session().equals(donnees.getString("assistant_session"));
    }

    /** Appelée juste avant l'événement JS, avec le contexte réseau conservé par Architectury. */
    public static synchronized boolean annoterPaquet(Object contexte, CompoundTag donnees) {
        actualiser();
        if (donnees == null) return false;
        // Supprimer toute annotation distante, même sans l'accesseur Forge en mode historique.
        donnees.remove("assistant_monde");
        donnees.remove("assistant_session");
        if (!(contexte instanceof OrigineForge source)) return false;
        NetworkEvent.Context forge = source.assistantia$contexte();
        if (forge == null
                || !ETAT.origineValide(forge.getNetworkManager())
                || forge.getNetworkManager() != connexion()) return false;
        String monde = disponible() ? ETAT.monde() : "";
        String session = disponible() ? ETAT.session() : "";
        if (monde.isEmpty() || session.isEmpty()) return mode == Mode.HISTORIQUE;
        donnees.putString("assistant_monde", monde);
        donnees.putString("assistant_session", session);
        return true;
    }

    @SubscribeEvent
    public static synchronized void connexion(ClientPlayerNetworkEvent.LoggingIn event) {
        actualiser();
        exporter();
    }

    @SubscribeEvent
    public static synchronized void deconnexion(ClientPlayerNetworkEvent.LoggingOut event) {
        if (!ETAT.deconnecter(event.getConnection())) return;
        // Ne pas réinterroger Minecraft ici : il peut encore référencer l'ancien listener.
        exporterEtat("", "", "");
    }

    @SubscribeEvent
    public static synchronized void tick(TickEvent.ClientTickEvent event) {
        if (event.phase != TickEvent.Phase.END) return;
        actualiser();
        exporter();
    }

    private static void lireActivation() {
        long maintenant = System.nanoTime();
        if (maintenant < prochaineLecture) return;
        prochaineLecture = maintenant + 1_000_000_000L;
        try {
            if (Files.notExists(MARKER)) {
                mode = Mode.HISTORIQUE;
                return;
            }
            if (Files.isSymbolicLink(MARKER)
                    || !Files.isRegularFile(MARKER)
                    || Files.size(MARKER) > 8192) {
                mode = Mode.BLOQUE;
                return;
            }
            JsonObject marker = JsonParser.parseString(Files.readString(MARKER)).getAsJsonObject();
            if (!marker.has("v")
                    || !marker.get("v").isJsonPrimitive()
                    || !marker.getAsJsonPrimitive("v").isNumber()
                    || !marker.get("v").getAsString().equals("1")
                    || !marker.has("actif")
                    || !marker.get("actif").isJsonPrimitive()
                    || !marker.getAsJsonPrimitive("actif").isBoolean()) {
                mode = Mode.BLOQUE;
                return;
            }
            if (!marker.get("actif").getAsBoolean()) {
                mode = Mode.HISTORIQUE;
                return;
            }
            mode =
                    texteValide(marker, "monde", "m1_[0-9a-f]{64}")
                                    && texteValide(marker, "revision", "[0-9a-f]{64}")
                                    && texteValide(marker, "preuve_restauration", "[0-9a-f]{64}")
                            ? Mode.ISOLE
                            : Mode.BLOQUE;
        } catch (IOException | RuntimeException e) {
            mode = Mode.BLOQUE;
        }
    }

    private static boolean texteValide(JsonObject objet, String cle, String motif) {
        return objet.has(cle)
                && objet.get(cle).isJsonPrimitive()
                && objet.getAsJsonPrimitive(cle).isString()
                && objet.get(cle).getAsString().matches(motif);
    }

    private static void exporter() {
        var mc = Minecraft.getInstance();
        boolean valide = disponible();
        exporterEtat(
                valide ? ETAT.monde() : "",
                valide ? ETAT.session() : "",
                valide ? dimension(mc) : "");
    }

    /** La clé de dimension est unique par dimension : son texte n'est refait qu'au changement. */
    private static String dimension(Minecraft mc) {
        Object cle = mc.level.dimension();
        if (cle != dimensionLue) {
            dimensionTexte = mc.level.dimension().location().toString();
            dimensionLue = cle;
        }
        return dimensionTexte;
    }

    /**
     * Écrit dès que l'identité change, sinon une fois par seconde : Python la juge périmée après 4
     * s. Le fichier est remplacé sur le fil d'écriture, jamais sur le thread client.
     */
    private static void exporterEtat(String monde, String session, String dimension) {
        long maintenant = System.nanoTime();
        if (monde.equals(vueMonde)
                && session.equals(vueSession)
                && dimension.equals(vueDimension)
                && mode == vueMode
                && maintenant < prochaineEcriture) return;
        prochaineEcriture = maintenant + 1_000_000_000L;
        vueMonde = monde;
        vueSession = session;
        vueDimension = dimension;
        vueMode = mode;
        JsonObject objet = new JsonObject();
        objet.addProperty("v", 1);
        objet.addProperty("monde", monde);
        objet.addProperty("session", session);
        objet.addProperty("dimension", dimension);
        objet.addProperty("t", System.currentTimeMillis());
        Ecritures.publier(EXPORT, Ecritures.texte(objet.toString()));
    }
}
