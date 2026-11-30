package fr.assistantia;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;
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
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.HitResult;
import net.minecraftforge.fml.loading.FMLPaths;

/**
 * Réseau du bloc visé : pipes, câbles, covers et machines reliées, relus par le script serveur à la
 * demande. L'ouverture du menu de l'assistant, ou un bloc à interface regardé en jeu (au plus
 * toutes les 30 s), prépare la demande ; le script client l'envoie au serveur et rend la réponse
 * ici. Les infobulles du jeu (débit, tension, capacité) et le nom affiché de chaque pipe, cover et
 * machine s'y ajoutent avant l'écriture de reseau.json, lu seulement par l'IA.
 */
public final class ReseauVise {
    private static final Path FICHIER =
            FMLPaths.GAMEDIR.get().resolve("kubejs").resolve("assistant").resolve("reseau.json");
    static final long PERIODE_MS = 30_000;
    static final long ECART_MIN_MS = 2_000;
    private static final double PORTEE = 24;
    private static final int PARTIES_MAX = 40;
    private static final int INFOBULLES_MAX = 48;
    private static final int LIGNES_MAX = 10;

    private static CompoundTag enAttente;
    private static int numero;
    private static long derniere;
    private static volatile String erreur = "";

    private ReseauVise() {}

    /** Ouverture du menu : relire le réseau du bloc regardé juste avant la question. */
    public static void demander(Minecraft mc) {
        preparer(mc, ECART_MIN_MS);
    }

    /** En jeu : un bloc à interface regardé rafraîchit le relevé, au plus toutes les 30 s. */
    public static void tick(Minecraft mc) {
        if (mc.screen != null || mc.player == null || mc.level == null) return;
        if (System.currentTimeMillis() - derniere < PERIODE_MS) return;
        BlockPos cible = cible(mc);
        if (cible == null || mc.level.getBlockEntity(cible) == null) return;
        preparer(mc, PERIODE_MS);
    }

    private static void preparer(Minecraft mc, long ecart) {
        if (mc.player == null || mc.level == null || !Pont.assistantActif()) return;
        long maintenant = System.currentTimeMillis();
        if (maintenant - derniere < ecart) return;
        CompoundTag d = new CompoundTag();
        d.putInt("n", ++numero);
        d.putString("dimension", mc.level.dimension().location().toString());
        BlockPos cible = cible(mc);
        if (cible != null) {
            d.putInt("x", cible.getX());
            d.putInt("y", cible.getY());
            d.putInt("z", cible.getZ());
        }
        enAttente = d;
        derniere = maintenant;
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

    /** Erreur du dernier relevé illisible, rendue une seule fois (vide sinon). */
    public static String erreur() {
        String e = erreur;
        if (!e.isEmpty()) erreur = "";
        return e;
    }

    /**
     * Réponse du serveur déjà acceptée par le script pour ce contexte. Les infobulles se lisent sur
     * le thread du jeu ; l'écriture se fait sur le fil d'écriture du mod.
     */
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
            erreur = "réseau illisible : " + e.getMessage();
            return false;
        }
        JsonElement valeur = trame.get("dimension");
        String attendue =
                dimension == null || dimension.isEmpty() ? dimensionActuelle(mc) : dimension;
        if (valeur == null || !valeur.isJsonPrimitive() || !valeur.getAsString().equals(attendue)) {
            return false;
        }
        trame.add("infobulles", infobulles(trame, mc));
        trame.addProperty("recu", System.currentTimeMillis());
        if (monde != null && !monde.isEmpty()) {
            trame.addProperty("monde_actif", monde);
            trame.addProperty("session_monde", session == null ? "" : session);
            trame.addProperty("dimension_monde", dimension);
        }
        byte[] octets;
        try {
            octets = Ecritures.serialiser(trame, true).getBytes(StandardCharsets.UTF_8);
        } catch (java.io.IOException e) {
            erreur = "réseau non écrit : " + e.getMessage();
            return false;
        }
        Ecritures.publier(
                FICHIER,
                new Ecritures.Contenu() {
                    protected byte[] produire() {
                        return octets;
                    }
                });
        return true;
    }

    private static String dimensionActuelle(Minecraft mc) {
        return mc.level == null ? "" : mc.level.dimension().location().toString();
    }

    /** Nom affiché et infobulle de chaque pipe, câble, cover et machine du relevé. */
    static JsonObject infobulles(JsonObject trame, Minecraft mc) {
        Set<String> ids = new LinkedHashSet<>();
        JsonElement noeuds = trame.get("noeuds");
        if (noeuds != null && noeuds.isJsonArray()) {
            for (JsonElement element : noeuds.getAsJsonArray()) {
                if (!element.isJsonObject()) continue;
                JsonObject noeud = element.getAsJsonObject();
                String type = texte(noeud.get("k"));
                if (!type.equals("s") && !type.isEmpty()) ids.add(texte(noeud.get("b")));
                JsonElement covers = noeud.get("cv");
                if (covers != null && covers.isJsonArray()) {
                    for (JsonElement cover : covers.getAsJsonArray()) {
                        if (cover.isJsonObject()) ids.add(texte(cover.getAsJsonObject().get("i")));
                    }
                }
            }
        }
        JsonObject resultat = new JsonObject();
        for (String id : ids) {
            if (resultat.size() >= INFOBULLES_MAX) break;
            ResourceLocation cle = id.isEmpty() ? null : ResourceLocation.tryParse(id);
            if (cle == null) continue;
            Item objet = BuiltInRegistries.ITEM.get(cle);
            if (objet == null || objet == Items.AIR) continue;
            try {
                List<Component> bulle =
                        new ItemStack(objet).getTooltipLines(mc.player, TooltipFlag.NORMAL);
                if (bulle.isEmpty()) continue;
                JsonObject entree = new JsonObject();
                entree.addProperty("nom", bulle.get(0).getString().strip());
                JsonArray lignes = new JsonArray();
                for (int i = 1; i < bulle.size() && lignes.size() < LIGNES_MAX; i++) {
                    String ligne = bulle.get(i).getString().strip();
                    if (!ligne.isEmpty()) lignes.add(ligne);
                }
                entree.add("lignes", lignes);
                resultat.add(id, entree);
            } catch (Throwable t) {
                // Une infobulle de mod qui échoue ne bloque pas le relevé.
            }
        }
        return resultat;
    }

    private static String texte(JsonElement valeur) {
        return valeur != null && valeur.isJsonPrimitive() ? valeur.getAsString() : "";
    }
}
