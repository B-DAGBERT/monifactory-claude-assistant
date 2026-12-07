"""Contrôles des lectures natives sur des doubles des API publiques GregTech et Sophisticated."""

import subprocess
import tempfile
import unittest
from pathlib import Path

from tests.test_logout_world_references import JAVA, compiler, jdk

MC = "net.minecraft."
GT = "com.gregtechceu.gtceu."
STORAGE = "net.p3pp3rf1y.sophisticatedstorage.block."
STUBS = {
    GT + "api.GTValues": """public class GTValues {
 public static final long[] V={8,32}; public static final String[] VN={"ULV","LV"};}""",
    MC + "core.Direction": """public enum Direction { DOWN,UP,NORTH,SOUTH,WEST,EAST;
 public Direction getOpposite(){return values()[ordinal()^1];}}""",
    MC + "core.BlockPos": """public record BlockPos(int x) {
 public BlockPos relative(Direction d){return new BlockPos(d.ordinal()+1);} }""",
    MC + "world.level.block.Block": "public class Block {public boolean input=true;}",
    MC
    + "world.level.block.state.properties.ChestType": "public enum ChestType { SINGLE, LEFT, RIGHT }",
    MC
    + "world.level.block.state.properties.BlockStateProperties": """public class BlockStateProperties {public static final Object CHEST_TYPE=new Object();}""",
    MC
    + "world.level.block.state.BlockState": """import net.minecraft.world.level.block.state.properties.ChestType;
public class BlockState {
 public net.minecraft.world.level.block.Block getBlock(){return new net.p3pp3rf1y.sophisticatedstorage.block.ChestBlock();}
 public ChestType getValue(Object property){return ChestType.LEFT;}
}""",
    MC + "world.level.Level": """import net.minecraft.world.level.block.entity.BlockEntity;
public class Level {public BlockEntity voisin; public int lectures; public long tick=50;
 public long getGameTime(){return tick;} public BlockEntity getBlockEntity(net.minecraft.core.BlockPos p){lectures++;return voisin;}
}""",
    MC + "world.level.block.entity.BlockEntity": """public class BlockEntity {
 public final net.minecraft.world.level.Level level=new net.minecraft.world.level.Level();
 public net.minecraft.world.level.Level getLevel(){return level;}
 public net.minecraft.core.BlockPos getBlockPos(){return new net.minecraft.core.BlockPos(0);}
 public net.minecraft.world.level.block.state.BlockState getBlockState(){return new net.minecraft.world.level.block.state.BlockState();}
}""",
    MC + "world.entity.player.Player": "public class Player {}",
    MC
    + "world.item.ItemStack": "public class ItemStack {public boolean isEmpty(){return false;}public int getCount(){return 64;}}",
    "net.minecraftforge.items.IItemHandler": """public interface IItemHandler {
 int getSlots();net.minecraft.world.item.ItemStack getStackInSlot(int i);}""",
    "net.p3pp3rf1y.sophisticatedcore.inventory.InventoryHandler": """import net.minecraft.world.item.ItemStack;
public class InventoryHandler implements net.minecraftforge.items.IItemHandler {
 public int getSlots(){return 1;} public ItemStack getStackInSlot(int i){return new ItemStack();}
 public int getStackLimit(int i,ItemStack pile){return 64;}public boolean isInfinite(int i){return false;}
 public boolean isSlotAccessible(int i){return true;}}""",
    STORAGE
    + "ChestBlock": """import net.minecraft.core.Direction;import net.minecraft.world.level.block.state.BlockState;
public class ChestBlock extends net.minecraft.world.level.block.Block {public Direction getFacing(BlockState b){return Direction.NORTH;}
 public static Direction getConnectedDirection(BlockState b){return Direction.EAST;}}""",
    STORAGE
    + "StorageBlockEntity": """public class StorageBlockEntity extends net.minecraft.world.level.block.entity.BlockEntity {
 public StorageWrapper getStorageWrapper(){return new StorageWrapper();}}""",
    STORAGE + "ChestBlockEntity": """public class ChestBlockEntity extends StorageBlockEntity {
 public net.minecraft.core.BlockPos getMainPos(){return getBlockPos();}}""",
    STORAGE
    + "StorageWrapper": """import net.p3pp3rf1y.sophisticatedcore.inventory.InventoryHandler;
public class StorageWrapper {public InventoryHandler getInventoryHandler(){return new InventoryHandler();}}""",
    MC
    + "network.chat.contents.TranslatableContents": "public record TranslatableContents(String getKey) {}",
    MC
    + "network.chat.Component": """import java.util.List;import net.minecraft.network.chat.contents.TranslatableContents;
public record Component(Object getContents,List<Component> getSiblings) {
 public Component(String key,Component... children){this(new TranslatableContents(key),List.of(children));}}""",
    GT
    + "api.machine.IMachineBlockEntity": """public class IMachineBlockEntity extends net.minecraft.world.level.block.entity.BlockEntity {
 public MetaMachine machine;public MetaMachine getMetaMachine(){return machine;}}""",
    GT + "api.machine.MetaMachine": """public class MetaMachine {
 public Boolean owner=true;public net.minecraft.core.BlockPos getPos(){return new net.minecraft.core.BlockPos(10);}
 public final MachineDefinition def=new MachineDefinition();
 public MachineDefinition getDefinition(){return def;}
 public net.minecraft.core.Direction getFrontFacing(){return net.minecraft.core.Direction.NORTH;}}""",
    GT
    + "api.machine.SimpleGeneratorMachine": "public class SimpleGeneratorMachine extends MetaMachine {}",
    GT + "api.machine.MachineDefinition": """public class MachineDefinition {
 public final net.minecraft.world.level.block.Block block=new net.minecraft.world.level.block.Block();
 public net.minecraft.world.level.block.Block getBlock(){return block;}}""",
    GT + "common.machine.owner.MachineOwner": """public class MachineOwner {
 public static Boolean canOpenOwnerMachine(net.minecraft.world.entity.player.Player p,com.gregtechceu.gtceu.api.machine.MetaMachine m){return m.owner;}}""",
    GT + "api.machine.multiblock.PartAbility": """public record PartAbility(boolean match) {
 public static final PartAbility INPUT_ENERGY=new PartAbility(true),OUTPUT_ENERGY=new PartAbility(false);
 public boolean isApplicable(net.minecraft.world.level.block.Block block){return match==block.input;}}""",
    GT + "api.machine.feature.IRecipeLogicMachine": """public interface IRecipeLogicMachine {
 com.gregtechceu.gtceu.api.machine.trait.RecipeLogic getRecipeLogic();}""",
    GT
    + "api.machine.trait.RecipeLogic": """import java.util.*;import net.minecraft.network.chat.Component;
public class RecipeLogic {public enum Status {IDLE,WAITING} public Status getStatus(){return Status.IDLE;}
 public Map<Integer,Component> fails=new LinkedHashMap<>();public Map<Integer,Component> getFailureReasonMap(){return fails;}}""",
    GT + "api.machine.feature.multiblock.IMultiController": """public interface IMultiController {
 boolean isFormed();java.util.List<?> getParts();}""",
    GT
    + "api.capability.IEnergyContainer": """public class IEnergyContainer {public long getInputVoltage(){return 32;}
 public long getInputAmperage(){return 2;}public long getOutputVoltage(){return 0;}}""",
    GT
    + "common.machine.multiblock.part.EnergyHatchPartMachine": """public class EnergyHatchPartMachine extends com.gregtechceu.gtceu.api.machine.MetaMachine {
 public final com.gregtechceu.gtceu.api.capability.IEnergyContainer energyContainer=new com.gregtechceu.gtceu.api.capability.IEnergyContainer();}""",
    GT
    + "common.blockentity.CableBlockEntity": """public class CableBlockEntity extends net.minecraft.world.level.block.entity.BlockEntity {
 public int masque=7; public int getConnections(){return masque;}public long getMaxVoltage(){return 32;} public long getMaxAmperage(){return 2;}
 public double getAverageAmperage(){return 1;}}""",
    "fr.assistantia.ReglagesVisuels": "class ReglagesVisuels {enum Option {PRODUCTION,ENTREE,COFFRES,AE2,CABLES,BATTERIE,SORTIE}}",
    "fr.assistantia.RepereBloc": """import net.minecraft.core.Direction;import net.minecraft.world.level.block.entity.BlockEntity;
record RepereBloc(ReglagesVisuels.Option option,Direction face,String texte) {
 static RepereBloc face(BlockEntity b,Direction f,ReglagesVisuels.Option o,String t,double h){return new RepereBloc(o,f,t);}
 static RepereBloc branche(BlockEntity b,Direction f,ReglagesVisuels.Option o,String t){return new RepereBloc(o,f,t);}
}""",
}

HARNESS = """package fr.assistantia;
import java.util.*;
import static fr.assistantia.ReglagesVisuels.Option.*;
import com.gregtechceu.gtceu.api.machine.*;
import com.gregtechceu.gtceu.api.machine.feature.IRecipeLogicMachine;
import com.gregtechceu.gtceu.api.machine.feature.multiblock.IMultiController;
import com.gregtechceu.gtceu.api.machine.trait.RecipeLogic;
import com.gregtechceu.gtceu.common.machine.multiblock.part.EnergyHatchPartMachine;
import com.gregtechceu.gtceu.common.blockentity.CableBlockEntity;
import net.p3pp3rf1y.sophisticatedstorage.block.ChestBlockEntity;
import net.minecraft.network.chat.Component;
import net.minecraft.core.Direction;
public class MesuresTest {
 public static class Controller extends SimpleGeneratorMachine implements IMultiController,IRecipeLogicMachine {
  final RecipeLogic logic=new RecipeLogic();final EnergyHatchPartMachine hatch=new EnergyHatchPartMachine();
  final EnergyHatchPartMachine dynamo=new EnergyHatchPartMachine();
  Controller(){dynamo.def.block.input=false;}
  public RecipeLogic getRecipeLogic(){return logic;} public boolean isFormed(){return true;}
  public List<?> getParts(){return List.of(hatch,dynamo);}
 }
 static List<ReglagesVisuels.Option> relever(Controller m,Set<ReglagesVisuels.Option> options,Boolean hatch) throws Exception {
   var be=new IMachineBlockEntity();be.machine=m;var lines=new ArrayList<RepereBloc>();
   IndicateursMachines.relever(be,null,p->Boolean.TRUE.equals(hatch),options,lines,new HashMap<>(),new HashMap<>());
   return lines.stream().map(RepereBloc::option).toList();
 }
 static Component cause(String sens,String cap){return new Component("gtceu.recipe_logic.insufficient_"+sens,new Component("recipe.capability."+cap+".name"));}
 public static void main(String[] args) throws Exception {
   var m=new Controller();var eu=cause("in","eu");
   for(String cap:List.of("item","fluid")){
    var out=cause("out",cap);
    for(var ordre:List.of(List.of(eu,out),List.of(out,eu))){
     m.logic.fails.clear();for(var r:ordre)m.logic.fails.put(m.logic.fails.size(),r);
     for(var options:List.of(Set.of(BATTERIE),Set.of(SORTIE),Set.of(BATTERIE,SORTIE)))
       assert new HashSet<>(relever(m,options,true)).equals(options);
    }
    m.logic.fails.clear();m.logic.fails.put(0,eu);
    assert relever(m,Set.of(BATTERIE,SORTIE),true).equals(List.of(BATTERIE));
    m.logic.fails.put(0,out);assert relever(m,Set.of(BATTERIE,SORTIE),true).equals(List.of(SORTIE));
    m.logic.fails.clear();assert relever(m,Set.of(BATTERIE,SORTIE),true).isEmpty();
   }
   m.logic.fails.put(0,eu);var opts=Set.of(ENTREE,BATTERIE);
   assert relever(m,opts,true).equals(List.of(BATTERIE,ENTREE));
   for(Boolean droit:Arrays.asList(false,null)){
    assert relever(m,opts,droit).equals(List.of(BATTERIE));
    m.hatch.owner=droit;assert relever(m,opts,true).equals(List.of(BATTERIE));m.hatch.owner=true;
    var tout=Set.of(BATTERIE,ENTREE,PRODUCTION);
    m.dynamo.owner=droit;assert relever(m,tout,true).equals(List.of(BATTERIE,ENTREE));m.dynamo.owner=true;
    m.hatch.owner=droit;assert relever(m,tout,true).equals(List.of(BATTERIE,PRODUCTION));m.hatch.owner=true;
    m.owner=droit;assert relever(m,opts,true).isEmpty();m.owner=true;
   }
   var chest=new ChestBlockEntity();chest.level.voisin=new ChestBlockEntity();
   var cable=new CableBlockEntity();
   for(Boolean droit:Arrays.asList(true,false,null)){
    int avant=chest.level.lectures;
    var face=IndicateursStockage.facePleine(chest,p->Boolean.TRUE.equals(droit));
    assert (face==Direction.NORTH)==Boolean.TRUE.equals(droit);
    assert chest.level.lectures-avant==(Boolean.TRUE.equals(droit)?1:0);
    var lines=new ArrayList<RepereBloc>();
    IndicateursReseaux.gt(cable,p->p.x()!=2 || Boolean.TRUE.equals(droit),lines,new HashMap<>(),new HashMap<>());
    assert lines.size()==(Boolean.TRUE.equals(droit)?3:2);
   }
   for(int masque:new int[]{0,1,3,5}){
    cable.masque=masque;
    var attendu=new ArrayList<Direction>();
    for(var face:Direction.values())if((masque & (1<<face.ordinal()))!=0)attendu.add(face);
    var lignes=new ArrayList<RepereBloc>();
    var precedent=new HashMap<IndicateursReseaux.Branche,Long>();
    IndicateursReseaux.gt(cable,p->true,lignes,Map.of(),precedent);
    assert lignes.stream().map(RepereBloc::face).toList().equals(attendu);
    assert lignes.stream().allMatch(r->r.texte().equals("?/2 A LV"));
    cable.level.tick+=20;lignes.clear();
    IndicateursReseaux.gt(cable,p->true,lignes,precedent,new HashMap<>());
    assert lignes.stream().map(RepereBloc::face).toList().equals(attendu);
    assert lignes.stream().allMatch(r->r.texte().equals("1/2 A LV"));
   }
 }
}
"""


class VisualMeasurementsTests(unittest.TestCase):
    def test_controller_alerts_hatches_double_chest_and_adjacent_segments(self):
        with tempfile.TemporaryDirectory() as directory:
            main = Path(directory) / "MesuresTest.java"
            main.write_text(HARNESS)
            classes = [
                "ApiIndicateurs",
                "IndicateursMachines",
                "MesuresGregTech",
                "IndicateursReseaux",
                "IndicateursStockage",
            ]
            compiler(directory, STUBS, *(JAVA / (name + ".java") for name in classes), main)
            subprocess.run(
                [jdk()[0], "-ea", "-cp", directory, "fr.assistantia.MesuresTest"], check=True
            )
