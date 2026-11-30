package fr.assistantia.compat.emi;

import appeng.api.stacks.GenericStack;
import appeng.client.gui.me.common.MEStorageScreen;
import appeng.client.gui.me.crafting.CraftAmountScreen;
import appeng.menu.me.common.GridInventoryEntry;
import appeng.menu.me.common.MEStorageMenu;
import appeng.menu.me.crafting.CraftAmountMenu;
import appeng.menu.me.items.PatternEncodingTermMenu;
import dev.emi.emi.api.EmiApi;
import dev.emi.emi.api.recipe.EmiRecipe;
import dev.emi.emi.api.stack.EmiIngredient;
import dev.emi.emi.api.stack.EmiStack;
import fr.assistantia.ArbreEmi;
import fr.assistantia.CoffreTampon;
import fr.assistantia.Emi;
import fr.assistantia.PlanRetrait;
import fr.assistantia.compat.emi.PlisFabricationEmiTest.Node;
import fr.assistantia.compat.emi.PlisFabricationEmiTest.Tree;
import java.util.IdentityHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.resources.ResourceLocation;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.ItemStack;

public final class AutocraftMeTest {
    private static final String FUSED = "enderio:fused_quartz", QUARTZ = "minecraft:quartz";
    private static final String MOULE = "gtceu:block_casting_mold";

    private record Resultat(
            List<PlanRetrait.Prise> retraits, List<FabricationMe.Proposition> propositions) {}

    private static EmiStack pile(String id, int quantite) {
        return EmiStack.of(new ItemStack(id, quantite));
    }

    private static void recetteQuartz(Node node) {
        node.recipe =
                new EmiRecipe() {
                    @Override
                    public ResourceLocation getId() {
                        return new ResourceLocation("kubejs:alloy_smelter/fused_quartz");
                    }

                    @Override
                    public List<EmiIngredient> getInputs() {
                        return List.of(pile(QUARTZ, 3), pile(MOULE, 1));
                    }

                    @Override
                    public List<EmiStack> getOutputs() {
                        return node.ingredient.getEmiStacks();
                    }
                };
    }

    private static Resultat calculer(
            Node racine,
            List<PlanRetrait.Stock<EmiStack>> personnel,
            List<PlanRetrait.Stock<ItemStack>> me,
            Map<Object, Long> patterns)
            throws Exception {
        var instantane = InstantaneArbreEmi.lire(new Tree(racine));
        var cles = new IdentityHashMap<EmiStack, Object>();
        for (var pile : instantane.variantes())
            cles.put(pile, AutocraftMe.cle(pile.getItemStack()));
        var commandes = new FabricationMe(cles, patterns);
        var stock = StockFabricationEmi.courant(personnel, me);
        var physique = stock.physiques();
        var retraits =
                stock.retraitsReseau(
                        instantane.machines(),
                        instantane.lots(),
                        Map.of(),
                        Set.of(),
                        commandes::proposer);
        assert stock.physiques().equals(physique) : "aucune proposition dans le stock";
        return new Resultat(retraits, commandes.propositions());
    }

    private static PlanRetrait.Stock<ItemStack> me(String id, int quantite) {
        return new PlanRetrait.Stock<>(new ItemStack(id, 1), quantite, false);
    }

    private static ItemStack variante(String variante) {
        var pile = new ItemStack("test:composant", 1);
        var tag = new CompoundTag();
        tag.putString("variante", variante);
        pile.setTag(tag);
        return pile;
    }

    private static void plan() throws Exception {
        var fuse = new Node(FUSED, 12, new Node(QUARTZ, 3));
        recetteQuartz(fuse);
        var cle = AutocraftMe.cle(new ItemStack(FUSED, 1));
        var quartz = AutocraftMe.cle(new ItemStack(QUARTZ, 1));
        var patterns = Map.of(cle, 7L, quartz, 8L);
        var personne = List.of(new PlanRetrait.Stock<>(pile(FUSED, 3), 3, true));
        var partiel = calculer(fuse, personne, List.of(me(FUSED, 4), me(QUARTZ, 15)), patterns);
        assert partiel.retraits().equals(List.of(new PlanRetrait.Prise(0, 4))) : partiel;
        assert partiel.propositions().size() == 1 : partiel;
        assert partiel.propositions().get(0).quantite() == 5 : partiel;

        CoffreTampon.piles = List.of(new ItemStack(FUSED, 2));
        var tampon = calculer(fuse, personne, List.of(me(FUSED, 4)), patterns);
        assert tampon.retraits().equals(List.of(new PlanRetrait.Prise(0, 2))) : tampon;
        assert tampon.propositions().get(0).quantite() == 5 : tampon;
        CoffreTampon.piles = List.of();

        var zero = calculer(fuse, List.of(), List.of(), patterns);
        assert zero.retraits().isEmpty() && zero.propositions().size() == 1 : zero;
        assert zero.propositions().get(0).quantite() == 12 : zero;
        assert AutocraftMe.craftable(new GridInventoryEntry(0, true));
        assert !AutocraftMe.craftable(new GridInventoryEntry(0, false));
        var sans = calculer(fuse, List.of(), List.of(), Map.of());
        assert sans.propositions().size() == 1 && !sans.propositions().get(0).peutCommander()
                : sans;
        assert sans.propositions().get(0).recette() == fuse.recipe;
        var transfert = new MEStorageScreen(new PatternEncodingTermMenu());
        assert FabricationMe.ouvrirRecette(transfert, fuse.recipe);
        assert Emi.grille.getInputs().size() == 1;
        var quartzEncode = (EmiStack) Emi.grille.getInputs().get(0);
        assert quartzEncode.getId().toString().equals(QUARTZ) && quartzEncode.getAmount() == 3;
        assert Emi.grille.getOutputs().get(0).getId().toString().equals(FUSED);
        assert FabricationMe.ouvrirRecette(new MEStorageScreen(new MEStorageMenu()), fuse.recipe);
        assert EmiApi.recette == fuse.recipe;

        var autreBranche = new Node("test:racine", 1, fuse, new Node(QUARTZ, 2));
        var offres = calculer(autreBranche, List.of(), List.of(), patterns).propositions();
        assert offres.size() == 2
                && offres.get(0).quantite() == 12
                && offres.get(1).quantite() == 2;
        var recu = calculer(fuse, personne, List.of(me(FUSED, 9)), patterns);
        assert recu.retraits().equals(List.of(new PlanRetrait.Prise(0, 9))) : recu;
        assert recu.propositions().isEmpty();

        var cibleA = new Node("test:composant", 3);
        var pileA = variante("A");
        var cleA = AutocraftMe.cle(pileA);
        var cleB = AutocraftMe.cle(variante("B"));
        cibleA.ingredient = EmiStack.of(pileA);
        assert calculer(cibleA, List.of(), List.of(), Map.of(cleB, 9L)).propositions().isEmpty();
        var exact = calculer(cibleA, List.of(), List.of(), Map.of(cleA, 7L, cleB, 9L));
        assert exact.propositions().size() == 1 && exact.propositions().get(0).serial() == 7L;
    }

    private static void menus() throws Exception {
        var mc = Minecraft.getInstance();
        mc.player = new Player();
        mc.level = new Object();
        var menu = new MEStorageMenu();
        var terminal = new MEStorageScreen(menu);
        mc.screen = terminal;
        mc.player.containerMenu = menu;
        var tree = new Tree(new Node(FUSED, 12));
        ArbreEmi.arbre = tree;
        var arbre = InstantaneArbreEmi.lire(tree);
        var pile = variante("A");
        var cle = AutocraftMe.cle(pile);
        var offre = new FabricationMe.Proposition(cle, pile, 7L, 5, null);
        AutocraftMe.ouvrirSuivi(terminal);
        assert terminal.suivis == 1;

        AutocraftMe.ouvrir(terminal, arbre, offre);
        AutocraftMe.ouvrir(terminal, arbre, offre);
        assert menu.ouvertures == 1 && menu.serial == 7;
        var montant = new CraftAmountMenu();
        var natif = new CraftAmountScreen(montant);
        mc.screen = natif;
        mc.player.containerMenu = montant;
        AutocraftMe.preRemplir(natif);
        assert !natif.initialise() && AutocraftMe.enAttente() : "slot AE2 pas encore synchronisé";
        montant.produit = new GenericStack(appeng.api.stacks.AEItemKey.of(pile), 1);
        AutocraftMe.preRemplir(natif);
        assert natif.initialise() && natif.valeur() == 5 && !AutocraftMe.enAttente();
        assert montant.produit.amount() == 1 : "préremplissage local, aucun changement du menu";

        // AE2 refuse une ouverture, ou le joueur sort avant qu'elle soit appliquée.
        rejouerSansPrefill(terminal, arbre, offre, () -> AutocraftMe.changementEcran(new Screen()));
        rejouerSansPrefill(terminal, arbre, offre, () -> mc.connection = new Object());
        rejouerSansPrefill(terminal, arbre, offre, () -> tree.batches = 2);
        tree.batches = 1;
        var autre =
                new FabricationMe.Proposition(AutocraftMe.cle(variante("B")), pile, 9L, 5, null);
        rejouerSansPrefill(terminal, InstantaneArbreEmi.lire(tree), autre, () -> {});
    }

    private static void rejouerSansPrefill(
            MEStorageScreen terminal,
            InstantaneArbreEmi arbre,
            FabricationMe.Proposition offre,
            Runnable changement)
            throws Exception {
        var mc = Minecraft.getInstance();
        mc.screen = terminal;
        mc.player.containerMenu = terminal.getMenu();
        AutocraftMe.ouvrir(terminal, arbre, offre);
        assert AutocraftMe.enAttente();
        changement.run();
        var montant = new CraftAmountMenu();
        montant.produit = new GenericStack(appeng.api.stacks.AEItemKey.of(variante("A")), 1);
        var natif = new CraftAmountScreen(montant);
        mc.screen = natif;
        mc.player.containerMenu = montant;
        AutocraftMe.preRemplir(natif);
        assert !natif.initialise() && natif.valeur() == 1 && !AutocraftMe.enAttente();
    }

    public static void main(String[] args) throws Exception {
        switch (args[0]) {
            case "plan" -> plan();
            case "menus" -> menus();
            default -> throw new IllegalArgumentException(args[0]);
        }
    }
}
