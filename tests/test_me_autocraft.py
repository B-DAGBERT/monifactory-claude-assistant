"""Contrats de projection EMI et d'ouverture native avec un terminal AE2 simulé."""

import subprocess
import tempfile
import unittest

from tests.test_emi_backpack_tree import STUBS, compiler_contrats

DOUBLES = {
    "com.mojang.logging.LogUtils": """
public class LogUtils {
 public static LogUtils getLogger(){return new LogUtils();}
 public void warn(String texte, Throwable cause){throw new AssertionError(texte,cause);}
}""",
    "net.minecraft.resources.ResourceLocation": """
public record ResourceLocation(String id) {
 public static ResourceLocation tryParse(String id){return new ResourceLocation(id);}
 @Override public String toString(){return id;}
}""",
    "net.minecraft.client.gui.screens.Screen": "public class Screen {}",
    "net.minecraft.client.gui.components.AbstractWidget": """
public class AbstractWidget {public boolean visible=true,active=true;}""",
    "net.minecraft.client.gui.screens.inventory.AbstractContainerScreen": """
public class AbstractContainerScreen<T extends net.minecraft.world.inventory.AbstractContainerMenu>
 extends net.minecraft.client.gui.screens.Screen {
 private final T menu;
 public AbstractContainerScreen(T menu){this.menu=menu;}
 public T getMenu(){return menu;}
}""",
    "dev.emi.emi.api.recipe.EmiRecipeCategory": "public class EmiRecipeCategory {}",
    "dev.emi.emi.api.widget.WidgetHolder": "public interface WidgetHolder {}",
    "dev.emi.emi.api.recipe.EmiRecipe": STUBS["dev.emi.emi.api.recipe.EmiRecipe"].replace(
        "public interface EmiRecipe {",
        """public interface EmiRecipe {
 default net.minecraft.resources.ResourceLocation getId(){return null;}
 default EmiRecipeCategory getCategory(){return null;}
 default java.util.List<dev.emi.emi.api.stack.EmiIngredient> getInputs(){return java.util.List.of();}
 default int getDisplayWidth(){return 0;}
 default int getDisplayHeight(){return 0;}
 default void addWidgets(dev.emi.emi.api.widget.WidgetHolder holder){}""",
    ),
    "dev.emi.emi.api.EmiApi": """
public class EmiApi {
 public static dev.emi.emi.api.recipe.EmiRecipe recette;
 public static void displayRecipe(dev.emi.emi.api.recipe.EmiRecipe r){recette=r;}
}""",
    "fr.assistantia.Emi": """
public class Emi {
 public static dev.emi.emi.api.recipe.EmiRecipe grille;
 public static boolean remplir(Object recette,
  net.minecraft.client.gui.screens.inventory.AbstractContainerScreen<?> ecran,int fois) {
  if(fois!=1)throw new AssertionError();
  grille=(dev.emi.emi.api.recipe.EmiRecipe)recette;
  return true;
 }
}""",
    "fr.assistantia.ArbreEmi": """
public class ArbreEmi {
 public static Object arbre;
 public static Object consulte(){return arbre;}
}""",
    "appeng.helpers.InventoryAction": "public enum InventoryAction {AUTO_CRAFT}",
    "appeng.api.stacks.AEItemKey": """
public record AEItemKey(String id, net.minecraft.nbt.CompoundTag tag) {
 public static AEItemKey of(net.minecraft.world.item.ItemStack pile) {
  return new AEItemKey(pile.id,pile.getTag());
 }
}""",
    "appeng.api.stacks.GenericStack": "public record GenericStack(AEItemKey what,long amount) {}",
    "appeng.menu.me.common.GridInventoryEntry": """
public record GridInventoryEntry(long stock, boolean isCraftable) {}""",
    "appeng.menu.me.common.MEStorageMenu": """
public class MEStorageMenu extends net.minecraft.world.inventory.AbstractContainerMenu {
 public int ouvertures; public long serial;
 public void handleInteraction(long serial, appeng.helpers.InventoryAction action) {
  if(action!=appeng.helpers.InventoryAction.AUTO_CRAFT)throw new AssertionError();
  this.serial=serial; ouvertures++;
 }
}""",
    "appeng.menu.me.items.PatternEncodingTermMenu": """
public class PatternEncodingTermMenu extends appeng.menu.me.common.MEStorageMenu {}""",
    "appeng.client.gui.me.common.MEStorageScreen": """
public class MEStorageScreen extends
 net.minecraft.client.gui.screens.inventory.AbstractContainerScreen<appeng.menu.me.common.MEStorageMenu> {
 private final net.minecraft.client.gui.components.AbstractWidget craftingStatusBtn =
  new net.minecraft.client.gui.components.AbstractWidget();
 public int suivis;
 public MEStorageScreen(appeng.menu.me.common.MEStorageMenu menu){super(menu);}
 private void showCraftingStatus(){suivis++;}
}""",
    "appeng.menu.me.crafting.CraftAmountMenu": """
public class CraftAmountMenu extends net.minecraft.world.inventory.AbstractContainerMenu {
 public appeng.api.stacks.GenericStack produit;
 public appeng.api.stacks.GenericStack getWhatToCraft(){return produit;}
}""",
    "appeng.client.gui.me.crafting.CraftAmountScreen": """
public class CraftAmountScreen extends
 net.minecraft.client.gui.screens.inventory.AbstractContainerScreen<appeng.menu.me.crafting.CraftAmountMenu> {
 public static class NumberEntryWidget {
  long valeur=1;
  public void setLongValue(long valeur){this.valeur=valeur;}
 }
 private final NumberEntryWidget amountToCraft=new NumberEntryWidget();
 private boolean amountInitialized;
 public CraftAmountScreen(appeng.menu.me.crafting.CraftAmountMenu menu){super(menu);}
 public long valeur(){return amountToCraft.valeur;}
 public boolean initialise(){return amountInitialized;}
}""",
}


class MeAutocraftTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        dossier = tempfile.TemporaryDirectory()
        cls.addClassCleanup(dossier.cleanup)
        cls.classes = dossier.name
        cls.java = compiler_contrats(
            cls.classes,
            DOUBLES,
            (
                "mod/src/main/java/fr/assistantia/compat/emi/FabricationMe.java",
                "mod/src/main/java/fr/assistantia/compat/emi/AutocraftMe.java",
                "tests/java/fr/assistantia/compat/emi/AutocraftMeTest.java",
            ),
        )

    def test_plan_stock_variantes_et_encodage(self):
        self.verifier("plan")

    def test_menu_natif_double_clic_refus_annulation_arbre_reconnexion(self):
        self.verifier("menus")

    def verifier(self, parcours):
        resultat = subprocess.run(
            [
                self.java,
                "-ea",
                "-cp",
                self.classes,
                "fr.assistantia.compat.emi.AutocraftMeTest",
                parcours,
            ],
            text=True,
            capture_output=True,
            timeout=15,
        )
        self.assertEqual(resultat.returncode, 0, resultat.stdout + resultat.stderr)
