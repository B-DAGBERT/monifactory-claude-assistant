"""Contrat des décisions prises par le serveur intégré avec les API facultatives du pack."""

import subprocess
import tempfile
import unittest
from pathlib import Path

from tests.test_logout_world_references import JAVA, compiler, jdk

FTB = "dev.ftb.mods.ftbchunks."
CHUNK = "dev.ftb.mods.ftblibrary.math.ChunkDimPos"
STUBS = {
    "net.minecraft.core.BlockPos": "public record BlockPos(int x) {}",
    "net.minecraft.world.entity.Entity": "public class Entity {}",
    "net.minecraft.world.InteractionHand": "public enum InteractionHand { MAIN_HAND }",
    "net.minecraft.server.level.ServerPlayer": """public class ServerPlayer extends net.minecraft.world.entity.Entity {
 public final net.minecraft.world.level.Level niveau=new net.minecraft.world.level.Level();
 public net.minecraft.world.level.Level level(){return niveau;}
}""",
    "net.minecraft.world.level.Level": """import net.minecraft.core.BlockPos;
public class Level {
 public boolean hasChunkAt(BlockPos p){return p.x()!=1;}
 public boolean mayInteract(net.minecraft.server.level.ServerPlayer j,BlockPos p){
  if(p.x()==2) throw new IllegalStateException();return p.x()!=3;}
}""",
    "net.minecraftforge.fml.ModList": """public class ModList {
 public static boolean charge; public static ModList get(){return new ModList();}
 public boolean isLoaded(String mod){return charge && mod.equals("ftbchunks");}
}""",
    CHUNK: """public record ChunkDimPos(net.minecraft.world.level.Level level,net.minecraft.core.BlockPos pos) {}""",
    FTB + "api.Protection": "public enum Protection { INTERACT_BLOCK }",
    FTB + "api.ClaimedChunkManager": """import net.minecraft.core.BlockPos;
import net.minecraft.world.entity.Entity;
public class ClaimedChunkManager {
 public Object getChunk(dev.ftb.mods.ftblibrary.math.ChunkDimPos pos){return pos.pos().x()==4 ? null : this;}
 public Boolean shouldPreventInteraction(Entity player,net.minecraft.world.InteractionHand hand,
      BlockPos pos,Protection protection,Entity other){
   if(pos.x()==6)throw new IllegalStateException();
   if(pos.x()==7)return null;
   return pos.x()==5;
 }
}""",
    FTB + "api.FTBChunksAPI": """public class FTBChunksAPI {
 public static class API {
  public boolean isManagerLoaded(){return pret;}
  public ClaimedChunkManager getManager(){return new ClaimedChunkManager();}
 }
 public static boolean pret;public static API api(){return new API();}
}""",
    FTB + "FTBChunksWorldConfig": """public class FTBChunksWorldConfig {
 public static class Valeur {public Boolean active=false;public Boolean get(){return active;}}
 public static final Valeur DISABLE_PROTECTION=new Valeur();
 public static boolean noWilderness(net.minecraft.server.level.ServerPlayer player){return true;}
}""",
}

HARNESS = """package fr.assistantia;
import net.minecraft.core.BlockPos;
import net.minecraft.server.level.ServerPlayer;
import net.minecraftforge.fml.ModList;
import dev.ftb.mods.ftbchunks.api.FTBChunksAPI;
import dev.ftb.mods.ftbchunks.FTBChunksWorldConfig;
public class VisuelsAccessTest {
 public static void main(String[] args) {
    var joueur=new ServerPlayer();
    var libre=DroitsIndicateurs.pour(joueur);
    assert libre.test(new BlockPos(0));
    for(int x=1;x<=3;x++) assert !libre.test(new BlockPos(x));
    ModList.charge=true;
    assert !DroitsIndicateurs.pour(joueur).test(new BlockPos(0));
    FTBChunksAPI.pret=true;
    var claims=DroitsIndicateurs.pour(joueur);
    assert claims.test(new BlockPos(0));
    for(int x=1;x<=7;x++) assert !claims.test(new BlockPos(x)):x;
    FTBChunksWorldConfig.DISABLE_PROTECTION.active=null;
    assert !DroitsIndicateurs.pour(joueur).test(new BlockPos(0));
    FTBChunksWorldConfig.DISABLE_PROTECTION.active=true;
    assert DroitsIndicateurs.pour(joueur).test(new BlockPos(5));
    assert !DroitsIndicateurs.pour(joueur).test(new BlockPos(3));
 }
}
"""


class VisualAccessTests(unittest.TestCase):
    def test_world_and_ftb_must_authorize_each_position(self):
        with tempfile.TemporaryDirectory() as directory:
            main = Path(directory) / "VisuelsAccessTest.java"
            main.write_text(HARNESS)
            compiler(
                directory,
                STUBS,
                JAVA / "ApiIndicateurs.java",
                JAVA / "DroitsIndicateurs.java",
                main,
            )
            subprocess.run(
                [jdk()[0], "-ea", "-cp", directory, "fr.assistantia.VisuelsAccessTest"], check=True
            )
