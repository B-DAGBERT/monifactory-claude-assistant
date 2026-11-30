package fr.assistantia.compat.emi;

import com.mojang.logging.LogUtils;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.concurrent.TimeUnit;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.client.gui.screens.inventory.AbstractContainerScreen;
import net.minecraft.world.item.ItemStack;

/** Délègue l'ouverture au serveur AE2 et initialise uniquement le champ de quantité client. */
final class AutocraftMe {
    private record Acces(
            Method craftable,
            Method cle,
            Method interaction,
            Object action,
            Class<?> ecran,
            Method produit,
            Method variante,
            Field champ,
            Field initialise,
            Method quantite,
            Method suivi,
            Field ongletSuivi) {}

    private record Demande(
            AbstractContainerScreen<?> terminal,
            InstantaneArbreEmi arbre,
            Object cle,
            int manque,
            Object connexion,
            Object joueur,
            Object monde,
            long echeance) {
        boolean valable(Minecraft mc) {
            return mc.getConnection() == connexion
                    && mc.player == joueur
                    && mc.level == monde
                    && System.nanoTime() < echeance;
        }
    }

    private static final Acces ACCES = charger();
    private static Demande demande;

    private AutocraftMe() {}

    private static Acces charger() {
        try {
            var entree = Class.forName("appeng.menu.me.common.GridInventoryEntry");
            var cle = Class.forName("appeng.api.stacks.AEItemKey");
            var menu = Class.forName("appeng.menu.me.common.MEStorageMenu");
            var terminal = Class.forName("appeng.client.gui.me.common.MEStorageScreen");
            var action = Class.forName("appeng.helpers.InventoryAction");
            var ecran = Class.forName("appeng.client.gui.me.crafting.CraftAmountScreen");
            var montant = Class.forName("appeng.menu.me.crafting.CraftAmountMenu");
            var pile = Class.forName("appeng.api.stacks.GenericStack");
            var champ = champ(ecran, "amountToCraft");
            var onglet = champ(terminal, "craftingStatusBtn");
            var suivi = terminal.getDeclaredMethod("showCraftingStatus");
            suivi.setAccessible(true);
            return new Acces(
                    entree.getMethod("isCraftable"),
                    cle.getMethod("of", ItemStack.class),
                    menu.getMethod("handleInteraction", long.class, action),
                    action.getField("AUTO_CRAFT").get(null),
                    ecran,
                    montant.getMethod("getWhatToCraft"),
                    pile.getMethod("what"),
                    champ,
                    champ(ecran, "amountInitialized"),
                    champ.getType().getMethod("setLongValue", long.class),
                    suivi,
                    onglet);
        } catch (ClassNotFoundException absent) {
            return null;
        } catch (ReflectiveOperationException | LinkageError incompatible) {
            LogUtils.getLogger().warn("Autocraft AE2 indisponible.", incompatible);
            return null;
        }
    }

    private static Field champ(Class<?> type, String nom) throws NoSuchFieldException {
        var champ = type.getDeclaredField(nom);
        champ.setAccessible(true);
        return champ;
    }

    static boolean disponible() {
        return ACCES != null;
    }

    static boolean craftable(Object entree) throws ReflectiveOperationException {
        return ACCES != null && (boolean) ACCES.craftable().invoke(entree);
    }

    static Object cle(ItemStack pile) throws ReflectiveOperationException {
        return ACCES.cle().invoke(null, pile);
    }

    static boolean enAttente() {
        var mc = Minecraft.getInstance();
        if (demande != null
                && (!demande.valable(mc)
                        || mc.screen != demande.terminal() && !ACCES.ecran().isInstance(mc.screen)))
            demande = null;
        return demande != null;
    }

    static void oublier() {
        demande = null;
    }

    static void changementEcran(Screen screen) {
        if (demande != null && screen != demande.terminal() && !ACCES.ecran().isInstance(screen))
            oublier();
    }

    static void ouvrir(
            AbstractContainerScreen<?> terminal,
            InstantaneArbreEmi arbre,
            FabricationMe.Proposition choix)
            throws ReflectiveOperationException {
        var mc = Minecraft.getInstance();
        if (enAttente()
                || mc.screen != terminal
                || mc.player == null
                || mc.level == null
                || mc.getConnection() == null
                || mc.player.containerMenu != terminal.getMenu()) return;
        ACCES.interaction().invoke(terminal.getMenu(), choix.serial(), ACCES.action());
        demande =
                new Demande(
                        terminal,
                        arbre,
                        choix.cle(),
                        choix.quantite(),
                        mc.getConnection(),
                        mc.player,
                        mc.level,
                        System.nanoTime() + TimeUnit.SECONDS.toNanos(5));
    }

    static void preRemplir(Screen screen) throws ReflectiveOperationException {
        if (!enAttente() || !ACCES.ecran().isInstance(screen)) return;
        var mc = Minecraft.getInstance();
        var montant = ((AbstractContainerScreen<?>) screen).getMenu();
        if (mc.screen != screen || mc.player.containerMenu != montant) return;
        var produit = ACCES.produit().invoke(montant);
        if (produit == null) return;
        var ouverture = demande;
        oublier();
        var natif = fr.assistantia.ArbreEmi.consulte();
        if (!ouverture.cle().equals(ACCES.variante().invoke(produit))
                || natif == null
                || InstantaneArbreEmi.lire(natif) != ouverture.arbre()
                || ACCES.initialise().getBoolean(screen)) return;
        // Une clé objet utilise le type UNITLESS déjà installé dans le constructeur AE2.
        ACCES.quantite().invoke(ACCES.champ().get(screen), (long) ouverture.manque());
        ACCES.initialise().setBoolean(screen, true);
    }

    static boolean suiviDisponible(AbstractContainerScreen<?> screen)
            throws IllegalAccessException {
        // Garder la même disponibilité que l'onglet du terminal natif.
        return ACCES != null
                && ACCES.ongletSuivi().get(screen)
                        instanceof net.minecraft.client.gui.components.AbstractWidget onglet
                && onglet.visible
                && onglet.active;
    }

    static void ouvrirSuivi(AbstractContainerScreen<?> screen) throws ReflectiveOperationException {
        if (suiviDisponible(screen)) ACCES.suivi().invoke(screen);
    }
}
