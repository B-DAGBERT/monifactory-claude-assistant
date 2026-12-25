"""The KubeJS client script writes its frames only when they change, off the game thread.

The Java entry points run against small stubs; the client script is replayed tick by tick
in Node.js with the mod present or absent.
"""

import json
import shutil
import subprocess
import unittest
from pathlib import Path

from tests.test_change_only_exports import JAVA, LOGGER, JavaContract

ROOT = Path(__file__).resolve().parents[1]

EXCHANGE_STUBS = {
    **LOGGER,
    "net.minecraft.nbt.CompoundTag": """
public class CompoundTag {private final java.util.Map<String,String> data=new java.util.HashMap<>();
 public void putString(String k,String v){data.put(k,v);}public String getString(String k){return data.getOrDefault(k,"");}}
""",
    "net.minecraft.client.Minecraft": """
public class Minecraft {private static final Minecraft INSTANCE=new Minecraft();public final Options options=new Options();
 public static Minecraft getInstance(){return INSTANCE;}public static class Options {public String languageCode="fr_fr";}}
""",
    "net.minecraftforge.fml.loading.FMLPaths": """
public enum FMLPaths {GAMEDIR;public java.nio.file.Path get(){return java.nio.file.Path.of(System.getProperty("test.game"));}}
""",
}

PORT_SOURCES = [
    str(JAVA / filename)
    for filename in (
        "Ecritures.java",
        "EchangesKubeJS.java",
        "ApiIndicateurs.java",
        "PeinturesGregTech.java",
    )
]
PORT_STUBS = {
    **EXCHANGE_STUBS,
    "net.minecraft.core.BlockPos": """
public record BlockPos(int getX, int getY, int getZ) {}
""",
    "net.minecraft.world.level.ChunkPos": """
public class ChunkPos {
 public final int x,z;
 public ChunkPos(int x,int z){this.x=x;this.z=z;}
 public ChunkPos(net.minecraft.core.BlockPos p){this(p.getX()>>4,p.getZ()>>4);}
 public int hashCode(){return 31*x+z;}
 public boolean equals(Object o){return o instanceof ChunkPos c&&x==c.x&&z==c.z;}
}
""",
    "net.minecraftforge.registries.ForgeRegistries": """
public class ForgeRegistries {public static final ForgeRegistries BLOCKS=new ForgeRegistries();
 public String getKey(String id){return id;}}
""",
    "fr.assistantia.IdentiteMonde": """
public class IdentiteMonde {public static String active="2".repeat(32);
 public static String monde(){return "m1_"+"1".repeat(64);}
 public static String session(){return active;}}
""",
    "com.gregtechceu.gtceu.api.machine.feature.multiblock.IDistinctPart": """
public interface IDistinctPart {boolean isDistinct();}
""",
    "com.gregtechceu.gtceu.api.machine.IMachineBlockEntity": """
public interface IMachineBlockEntity {MetaMachine getMetaMachine();}
""",
    "com.gregtechceu.gtceu.api.machine.MetaMachine": """
public class MetaMachine implements com.gregtechceu.gtceu.api.machine.feature.multiblock.IDistinctPart {
 public int color=-1, reads; public boolean distinct, error;
 public boolean isDistinct(){return distinct;}
 public int getPaintingColor(){reads++; if(error) throw new IllegalStateException(); return color;}
}
""",
    "net.minecraft.client.Minecraft": """
import net.minecraft.core.BlockPos;
import com.gregtechceu.gtceu.api.machine.*;
public class Minecraft {
 private static final Minecraft INSTANCE=new Minecraft();
 public static Minecraft getInstance(){return INSTANCE;}
 public final Options options=new Options();
 public static class Options {public String languageCode="fr_fr";}
 public final Minecraft level=this, player=this;
 public final java.util.Map<BlockPos,Entity> blocks=new java.util.HashMap<>();
 public final java.util.Queue<Runnable> calls=new java.util.concurrent.ConcurrentLinkedQueue<>();
 public boolean loaded=true;
 public void execute(Runnable r){calls.add(r);}
 public boolean isSameThread(){return Thread.currentThread().getName().equals("main");}
 public Minecraft dimension(){return this;}
 public String location(){return "test:world";}
 public net.minecraft.world.level.ChunkPos chunkPosition(){return new net.minecraft.world.level.ChunkPos(0,0);}
 public Minecraft getChunkSource(){return this;}
 public Minecraft getChunkNow(int x,int z){return loaded&&x==0&&z==0?this:null;}
 public java.util.Map<BlockPos,Entity> getBlockEntities(){return blocks;}
 public record Entity(BlockPos getBlockPos,String getBlock, MetaMachine getMetaMachine) implements IMachineBlockEntity {
  public Entity getBlockState(){return this;}
  public Minecraft getLevel(){return INSTANCE;}
  public boolean isRemoved(){return false;}
 }
}
""",
}

EXCHANGE_TEST = r"""
package fr.assistantia;
import com.google.gson.*;
import java.nio.file.*;
import java.util.*;
import net.minecraft.client.Minecraft;
import net.minecraft.nbt.CompoundTag;
public class EchangesKubeJSTest {
 static final String W="m1_"+"a".repeat(64),S="1".repeat(32),DIM="minecraft:overworld";
 static class Equipe {private final Map<Long,Long> completed=new HashMap<>(),started=new HashMap<>(),taskProgress=new HashMap<>();}
 static class Inconnue {private final Map<Long,Long> autre=new HashMap<>();}
 static void check(boolean ok,String m){if(!ok)throw new AssertionError(m);}
 static CompoundTag paquet(String... parties){var t=new CompoundTag();for(int i=0;i<parties.length;i++)t.putString("p"+i,parties[i]);return t;}
 static void receptionSolo(String version,long date,boolean marque)throws Exception{
  var t=paquet("{\"dimension\":\""+DIM+"\",\"v\":"+version+",\"t\":"+date+",\"blocs\":[]}");
  if(marque){t.putString("assistant_monde",W);t.putString("assistant_session",S);}
  check(EchangesKubeJS.transmettreMonde(t,1,W,S,DIM)&&Ecritures.attendre(5000),"world frame published");
 }
 public static void main(String[] args)throws Exception{
  Object fichier=new Object();var equipe=new Equipe();
  String q1=EchangesKubeJS.empreinteQuetes(fichier,equipe),p1=EchangesKubeJS.progresQuetes(equipe);
  check(!q1.isEmpty()&&!p1.isEmpty(),"fingerprints readable");
  check(q1.equals(EchangesKubeJS.empreinteQuetes(fichier,equipe))&&p1.equals(EchangesKubeJS.progresQuetes(equipe)),"stable while unchanged");
  equipe.taskProgress.put(7L,3L);
  String p2=EchangesKubeJS.progresQuetes(equipe);
  check(!p2.equals(p1)&&EchangesKubeJS.empreinteQuetes(fichier,equipe).equals(q1),"task progress changes only the progress fingerprint");
  equipe.taskProgress.put(7L,4L);
  check(!EchangesKubeJS.progresQuetes(equipe).equals(p2),"every progress step detected");
  equipe.completed.put(7L,123456L);
  String q2=EchangesKubeJS.empreinteQuetes(fichier,equipe);
  check(!q2.equals(q1),"completion detected");
  equipe.started.put(8L,1L);
  check(!EchangesKubeJS.empreinteQuetes(fichier,equipe).equals(q2),"started quest detected");
  check(!EchangesKubeJS.empreinteQuetes(new Object(),equipe).equals(EchangesKubeJS.empreinteQuetes(fichier,equipe)),"reloaded quest file detected");
  String avant=EchangesKubeJS.empreinteQuetes(fichier,equipe);Minecraft.getInstance().options.languageCode="en_us";
  check(!EchangesKubeJS.empreinteQuetes(fichier,equipe).equals(avant),"language change detected");
  check(EchangesKubeJS.empreinteQuetes(fichier,new Inconnue()).isEmpty()&&EchangesKubeJS.progresQuetes(new Inconnue()).isEmpty(),"unknown FTB structure falls back");
  check(EchangesKubeJS.empreinteQuetes(null,equipe).isEmpty(),"no quest file");
  Path dossier=Path.of(System.getProperty("test.game"),"kubejs","assistant");
  check(EchangesKubeJS.transmettreMonde(paquet("{\"dimension\":\""+DIM+"\",\"t\":5,","\"blocs\":[]}"),2,W,S,DIM),"frame accepted");
  check(Ecritures.attendre(5000),"frame written");
  var monde=JsonParser.parseString(Files.readString(dossier.resolve("monde.json"))).getAsJsonObject();
  check(monde.get("monde_actif").getAsString().equals(W)&&monde.get("session_monde").getAsString().equals(S)&&monde.get("dimension_monde").getAsString().equals(DIM),"frame annotated with the local context");
  check(monde.get("t").getAsInt()==5&&monde.getAsJsonArray("blocs").size()==0,"frame content kept");
  check(Files.readString(dossier.resolve("monde.json")).contains("\n\t\"blocs\""),"indented like KubeJS");
  check(EchangesKubeJS.recu(W,S,DIM)>0&&EchangesKubeJS.recu(W,"2".repeat(32),DIM)==0,"reception keyed by context");
  String ecrit=Files.readString(dossier.resolve("monde.json"));
  check(EchangesKubeJS.transmettreMonde(paquet("{\"dimension\":\"minecraft:the_nether\",\"t\":6}"),1,W,S,DIM),"queued");
  check(EchangesKubeJS.transmettreMonde(paquet("{\"dimension\":{\"x\":1},\"t\":6}"),1,W,S,DIM),"queued");
  check(Ecritures.attendre(5000)&&Files.readString(dossier.resolve("monde.json")).equals(ecrit),"frame of another dimension never written");
  check(EchangesKubeJS.erreurMonde().isEmpty(),"a dropped frame is not an error");
  check(EchangesKubeJS.transmettreMonde(paquet("{oops"),1,W,S,DIM),"queued");
  check(Ecritures.attendre(5000)&&Files.readString(dossier.resolve("monde.json")).equals(ecrit),"malformed frame never written");
  String erreur=EchangesKubeJS.erreurMonde();
  check(!erreur.isEmpty()&&EchangesKubeJS.erreurMonde().isEmpty(),"malformed frame reported once");
  check(EchangesKubeJS.transmettreMonde(paquet("{\"dimension\":\"x:y\",\"t\":7,\"monde_actif\":\"forged\",\"session_monde\":\"forged\",\"dimension_monde\":\"x:y\",\"recu\":1}"),1,"","",""),"legacy frame");
  check(Ecritures.attendre(5000),"legacy written");
  var ancien=JsonParser.parseString(Files.readString(dossier.resolve("monde.json"))).getAsJsonObject();
  check(ancien.get("t").getAsInt()==7&&!ancien.has("monde_actif"),"legacy frame written without annotation");
  check(!ancien.has("session_monde")&&!ancien.has("dimension_monde")&&ancien.get("recu").getAsLong()>1,"untrusted scope and receipt discarded");
  check(EchangesKubeJS.recu("","","")>0,"legacy reception");
  check(!EchangesKubeJS.transmettreMonde(paquet("{}"),0,W,S,DIM)&&!EchangesKubeJS.transmettreMonde(paquet("{}"),31,W,S,DIM)&&!EchangesKubeJS.transmettreMonde(null,1,W,S,DIM),"part count bounds");
  long local=System.currentTimeMillis();
  receptionSolo("20.0",local,true);
  check(EchangesKubeJS.serveurPatterns(W,S,DIM,local+20_000),"fresh local v20");
  check(!EchangesKubeJS.serveurPatterns(W,S,DIM,local+20_001),"expired v20");
  check(!EchangesKubeJS.serveurPatterns(W,S,DIM,local-1),"clock regression");
  check(!EchangesKubeJS.serveurPatterns(W,"old",DIM,local+1_000),"other connection");
  check(!EchangesKubeJS.serveurPatterns(W,S,"other",local+1_000),"other dimension");
  receptionSolo("21.0",local,true);
  check(EchangesKubeJS.serveurPatterns(W,S,DIM,local+10_000),"fresh local v21");
  for(String version:new String[]{"19","22","21.1","20.2","null","true","\"20\""}) {
   receptionSolo(version,local,true);
   check(!EchangesKubeJS.serveurPatterns(W,S,DIM,local+10_000),"unsupported v"+version);
  }
  receptionSolo("20",local,false);
  check(!EchangesKubeJS.serveurPatterns(W,S,DIM,local+10_000),"unmarked frame");
  receptionSolo("20",local-60_000,true);
  check(!EchangesKubeJS.serveurPatterns(W,S,DIM,local+10_000),"stale world observation");
  receptionSolo("20",local+120_000,true);
  check(!EchangesKubeJS.serveurPatterns(W,S,DIM,local+121_000),"future world observation");
  check(EchangesKubeJS.publier("etat.json","{\"t\":1}")&&EchangesKubeJS.publier("quetes.json","{}"),"script frames accepted");
  check(!EchangesKubeJS.publier("../etat.json","{}")&&!EchangesKubeJS.publier("stockage.json","{}")&&!EchangesKubeJS.publier("etat.json",null),"only the two script frames");
  check(Ecritures.attendre(5000)&&JsonParser.parseString(Files.readString(dossier.resolve("etat.json"))).equals(JsonParser.parseString("{\"t\":1}")),"frame content written");
  check(!EchangesKubeJS.perdu("etat.json")&&!EchangesKubeJS.perdu("quetes.json")&&!EchangesKubeJS.perdu("autre.json"),"written frames are not lost");
  // This Rhino's JSON.stringify writes every number as a double: integers are written back as integers.
  check(EchangesKubeJS.publier("etat.json","{\"version_script\":13.0,\"t\":1.794193700105E12,\"yaw\":90.5,\"inventaire\":{\"a\":12.0},\"liste\":[1.0,2.5,-0.0]}"),"queued");
  check(Ecritures.attendre(5000),"written");
  String etat=Files.readString(dossier.resolve("etat.json"));
  check(etat.contains("\"version_script\": 13,")&&etat.contains("\"t\": 1794193700105,")&&etat.contains("\"yaw\": 90.5")
   &&etat.contains("\"a\": 12\n")&&etat.contains("2.5")&&!etat.contains(".0")&&etat.startsWith("{\n\t\""),etat);
  // A frame the writer could not write (folder impossible to create) is reported lost, then rewritten.
  try(var f=Files.walk(dossier)){f.sorted(Comparator.reverseOrder()).forEach(p->{try{Files.delete(p);}catch(java.io.IOException e){throw new RuntimeException(e);}});}
  Files.writeString(dossier,"not a folder");
  check(EchangesKubeJS.publier("quetes.json","{\"n\":1}"),"queued");
  check(Ecritures.attendre(5000)&&EchangesKubeJS.perdu("quetes.json"),"dropped frame reported lost");
  Files.delete(dossier);
  check(EchangesKubeJS.publier("quetes.json","{\"n\":2}")&&Ecritures.attendre(5000),"republished");
  check(!EchangesKubeJS.perdu("quetes.json")&&Files.readString(dossier.resolve("quetes.json")).contains("\"n\": 2"),"written again");
  try(var fichiers=Files.list(dossier)){check(fichiers.noneMatch(f->f.toString().endsWith(".tmp")),"no temporary file left");}
  System.out.println("EchangesKubeJS OK");
 }
}
"""


MEMORY_TEST = r"""
package fr.assistantia;
import com.google.gson.*;
import java.nio.file.*;
import java.util.*;
import java.util.concurrent.*;
public class MemoireMondeKubeJSTest {
 static final String W="m1_"+"c".repeat(64),W2="m1_"+"d".repeat(64);
 static void check(boolean ok,String m){if(!ok)throw new AssertionError(m);}
 static JsonObject coffres(int n){var j=new JsonObject();var a=new JsonArray();var c=new JsonObject();
  c.addProperty("v",2);c.addProperty("cle","k");c.addProperty("n",n);a.add(c);j.add("conteneurs",a);j.add("machines",new JsonArray());return j;}
 static int n(Map<?,?> m){return ((Number)((Map<?,?>)((List<?>)m.get("conteneurs")).get(0)).get("n")).intValue();}
 // Holds the single writer thread, so that the following writes stay queued.
 static CountDownLatch bloquer(Path ailleurs)throws Exception{
  var latch=new CountDownLatch(1);var entre=new CountDownLatch(1);
  Ecritures.publier(ailleurs,new Ecritures.Contenu(){protected byte[] produire()throws java.io.IOException{
   entre.countDown();try{latch.await(10,TimeUnit.SECONDS);}catch(InterruptedException e){throw new java.io.IOException(e);}return "{}".getBytes();}});
  check(entre.await(5,TimeUnit.SECONDS),"writer thread held");return latch;}
 interface Appel{void run()throws Exception;}
 static void erreur(Appel a,String m)throws Exception{try{a.run();}catch(java.io.IOException attendu){return;}throw new AssertionError(m);}
 public static void main(String[] args)throws Exception{
  Path racine=Path.of(System.getProperty("test.game"),"kubejs","assistant");
  Path partition=racine.resolve("mondes").resolve(W),stockage=partition.resolve("stockage.json");
  var latch=bloquer(racine.resolve("bloquant.json"));
  long debut=System.nanoTime();
  MemoireMondeKubeJS.ecrire(W,"stockage.json",coffres(1));
  MemoireMondeKubeJS.ecrire(W,"stockage.json",coffres(2));
  check((System.nanoTime()-debut)/1_000_000<1000,"the script never waits for the busy writer");
  check(!Files.exists(stockage),"the call returned before any disk work");
  check(n(MemoireMondeKubeJS.lire(W,"stockage.json"))==2,"a read in the same tick sees the queued content");
  check(Ecritures.enAttente(stockage).estForce()&&Ecritures.enAttente(stockage).estPersistant(),"isolated memory is forced to disk and never dropped");
  latch.countDown();
  check(Ecritures.attendre(5000),"flushed");
  check(Files.isDirectory(partition),"partition prepared by the writer thread");
  String ecrit=Files.readString(stockage);
  check(ecrit.equals(coffres(2).toString()),"latest content, compact as before: "+ecrit);
  check(n(MemoireMondeKubeJS.lire(W,"stockage.json"))==2,"read back from disk");
  latch=bloquer(racine.resolve("bloquant.json"));
  MemoireMondeKubeJS.ecrireHistorique("stockage.json",coffres(3));
  var enFile=Ecritures.enAttente(racine.resolve("stockage.json"));
  check(enFile.estPersistant()&&!enFile.estForce(),"legacy memory never dropped, not forced (like JsonIO.write)");
  check(n(MemoireMondeKubeJS.lireHistorique("stockage.json"))==3,"legacy same-tick read");
  latch.countDown();
  check(Ecritures.attendre(5000),"flushed");
  check(Files.readString(racine.resolve("stockage.json")).equals(Ecritures.serialiser(coffres(3),true)),"KubeJS tab layout kept");
  check(n(MemoireMondeKubeJS.lireHistorique("stockage.json"))==3,"legacy read from disk");
  check(MemoireMondeKubeJS.lireHistorique("filons.json")==null,"absent legacy memory is null, like JsonIO.read");
  Files.writeString(racine.resolve("filons.json"),"[]");
  check(MemoireMondeKubeJS.lireHistorique("filons.json")==null,"non-object legacy memory is null");
  for(String nom:new String[]{"etat.json","../stockage.json",null})
   erreur(()->MemoireMondeKubeJS.ecrire(W,nom,coffres(1)),"name refused at once: "+nom);
  erreur(()->MemoireMondeKubeJS.ecrire("m1_bad","stockage.json",coffres(1)),"world id refused at once");
  erreur(()->MemoireMondeKubeJS.ecrireHistorique("quetes.json",coffres(1)),"legacy name refused at once");
  check(Ecritures.attendre(1000),"nothing queued for refused names");
  // A refused partition: never written through, never retried in a loop, reported once without
  // throwing (a world switch is never blocked and the script does not republish the same data).
  Path faux=racine.resolve("mondes").resolve(W2);Files.writeString(faux,"not a folder");
  check(MemoireMondeKubeJS.ecrire(W2,"stockage.json",coffres(7)).isEmpty(),"nothing to report yet");
  check(Ecritures.attendre(5000),"a refused partition is dropped at once");
  String erreur=MemoireMondeKubeJS.ecrire(W2,"stockage.json",coffres(8));
  check(erreur.contains("stockage.json"),"refusal reported to the script: "+erreur);
  check(Ecritures.attendre(5000),"dropped again, no endless retries");
  check(MemoireMondeKubeJS.ecrire(W2,"stockage.json",coffres(8)).isEmpty(),"the same error is reported only once");
  check(Ecritures.attendre(5000)&&Files.readString(faux).equals("not a folder"),"never written through an invalid partition");
  Files.delete(faux);
  check(MemoireMondeKubeJS.ecrire(W2,"stockage.json",coffres(9)).isEmpty(),"no repeated report");
  check(Ecritures.attendre(5000)&&n(MemoireMondeKubeJS.lire(W2,"stockage.json"))==9,"written once the partition is valid");
  check(MemoireMondeKubeJS.ecrire(W2,"stockage.json",coffres(10)).isEmpty()&&Ecritures.attendre(5000),"no error once recovered");
  // Legacy memory blocked by something in the way: kept and retried, never dropped, read back meanwhile.
  Path historique=racine.resolve("stockage.json");Files.delete(historique);
  Files.createDirectories(historique.resolve("dans_le_chemin"));
  check(MemoireMondeKubeJS.ecrireHistorique("stockage.json",coffres(11)).isEmpty(),"queued");
  Thread.sleep(400);
  check(!Ecritures.attendre(100),"still retried, not dropped");
  check(n(MemoireMondeKubeJS.lireHistorique("stockage.json"))==11,"read back from memory while blocked");
  Files.delete(historique.resolve("dans_le_chemin"));Files.delete(historique);
  check(Ecritures.attendre(5000)&&n(MemoireMondeKubeJS.lireHistorique("stockage.json"))==11,"written once unblocked");
  try(var f=Files.walk(racine)){check(f.noneMatch(p->p.toString().endsWith(".tmp")),"no temporary file left");}
  System.out.println("MemoireMondeKubeJS OK");
 }
}
"""


BASE_STUBS = {
    **LOGGER,
    "net.minecraftforge.fml.loading.FMLPaths": EXCHANGE_STUBS[
        "net.minecraftforge.fml.loading.FMLPaths"
    ],
    "net.minecraft.client.Minecraft": """
public class Minecraft {private static final Minecraft INSTANCE = new Minecraft();
 public final Options options = new Options();
 public net.minecraft.client.player.LocalPlayer player; public Niveau level;
 public net.minecraft.world.phys.HitResult hitResult; public Object connection, screen;
 public boolean memeThread = true; public final java.util.List<Runnable> taches = new java.util.ArrayList<>();
 public static Minecraft getInstance() {return INSTANCE;}
 public boolean isSameThread() {return memeThread;} public void execute(Runnable tache) {taches.add(tache);}
 public Object getConnection() {return connection;}
 public static class Options {public String languageCode = "fr_fr";}
 public record Niveau(String id) {public Niveau dimension() {return this;} public Niveau location() {return this;}
  public String toString() {return id;}}}
""",
    "net.minecraft.client.player.LocalPlayer": """
public class LocalPlayer {public net.minecraft.world.phys.HitResult loin;
 public net.minecraft.world.phys.HitResult pick(double portee, float partiel, boolean fluides) {return loin;}}
""",
    "net.minecraft.world.phys.HitResult": """
public class HitResult {public enum Type {MISS, BLOCK, ENTITY} public Type getType() {return Type.MISS;}}
""",
    "net.minecraft.world.phys.BlockHitResult": """
public class BlockHitResult extends HitResult {private final net.minecraft.core.BlockPos pos;
 public BlockHitResult(net.minecraft.core.BlockPos pos) {this.pos = pos;}
 public enum Face {DOWN, UP, NORTH} public Face getDirection() {return Face.NORTH;}
 public Type getType() {return Type.BLOCK;} public net.minecraft.core.BlockPos getBlockPos() {return pos;}}
""",
    "net.minecraft.core.BlockPos": "public record BlockPos(int getX, int getY, int getZ) {}",
    "net.minecraft.nbt.CompoundTag": """
public class CompoundTag {private final java.util.Map<String, Object> data = new java.util.HashMap<>();
 public void putInt(String k, int v) {data.put(k, v);} public void putString(String k, String v) {data.put(k, v);}
 public int getInt(String k) {return data.get(k) instanceof Integer v ? v : 0;}
 public String getString(String k) {return data.get(k) instanceof String v ? v : "";}
 public boolean contains(String k) {return data.containsKey(k);}}
""",
    "net.minecraft.resources.ResourceLocation": """
public class ResourceLocation {private final String id; private ResourceLocation(String id) {this.id = id;}
 public static ResourceLocation tryParse(String id) {
  return id.matches("[a-z0-9_.-]+:[a-z0-9_./-]+") ? new ResourceLocation(id) : null;}
 public String toString() {return id;}}
""",
    "net.minecraft.network.chat.Component": """
public interface Component {String getString(); static Component literal(String texte) {return () -> texte;}}
""",
    "net.minecraft.world.item.Item": """
public class Item {public final String nom; public final java.util.List<String> lignes;
 public long lentMs; public boolean casse;
 public Item(String nom, String... lignes) {this.nom = nom; this.lignes = java.util.List.of(lignes);}}
""",
    "net.minecraft.world.item.Items": """
public class Items {public static final Item AIR = new Item("Air");}
""",
    "net.minecraft.world.item.TooltipFlag": """
public interface TooltipFlag {TooltipFlag NORMAL = new TooltipFlag() {};}
""",
    "net.minecraft.world.item.ItemStack": """
public class ItemStack {public static int noms, bulles; private final Item item;
 public ItemStack(Item item) {this.item = item;}
 public net.minecraft.network.chat.Component getHoverName() {
  noms++; return net.minecraft.network.chat.Component.literal(item.nom);}
 public java.util.List<net.minecraft.network.chat.Component> getTooltipLines(Object joueur, TooltipFlag drapeau) {
  bulles++;
  if (item.casse) throw new IllegalStateException("infobulle de mod");
  if (item.lentMs > 0) {try {Thread.sleep(item.lentMs);} catch (InterruptedException e) {throw new RuntimeException(e);}}
  var bulle = new java.util.ArrayList<net.minecraft.network.chat.Component>();
  bulle.add(net.minecraft.network.chat.Component.literal(item.nom));
  for (String ligne : item.lignes) bulle.add(net.minecraft.network.chat.Component.literal(ligne));
  return bulle;}}
""",
    "net.minecraft.world.level.block.Block": """
public class Block {private final String nom; public Block(String nom) {this.nom = nom;}
 public net.minecraft.network.chat.Component getName() {return net.minecraft.network.chat.Component.literal(nom);}}
""",
    "net.minecraft.world.level.block.Blocks": """
public class Blocks {public static final Block AIR = new Block("Air");}
""",
    "net.minecraft.world.level.material.Fluid": """
public class Fluid {public final String nom; public Fluid(String nom) {this.nom = nom;}}
""",
    "net.minecraft.world.level.material.Fluids": """
public class Fluids {public static final Fluid EMPTY = new Fluid("");}
""",
    "net.minecraftforge.fluids.FluidStack": """
public class FluidStack {private final net.minecraft.world.level.material.Fluid fluide;
 public FluidStack(net.minecraft.world.level.material.Fluid fluide, int quantite) {this.fluide = fluide;}
 public net.minecraft.network.chat.Component getDisplayName() {
  return net.minecraft.network.chat.Component.literal(fluide.nom);}}
""",
    "net.minecraft.core.registries.BuiltInRegistries": """
public class BuiltInRegistries {public static int lectures;
 public static final Registre<net.minecraft.world.item.Item> ITEM = new Registre<>(net.minecraft.world.item.Items.AIR);
 public static final Registre<net.minecraft.world.level.material.Fluid> FLUID =
  new Registre<>(net.minecraft.world.level.material.Fluids.EMPTY);
 public static final Registre<net.minecraft.world.level.block.Block> BLOCK =
  new Registre<>(net.minecraft.world.level.block.Blocks.AIR);
 public static class Registre<T> {private final java.util.Map<String, T> valeurs = new java.util.HashMap<>();
  private final T defaut; Registre(T defaut) {this.defaut = defaut;}
  public T get(net.minecraft.resources.ResourceLocation cle) {lectures++; return valeurs.getOrDefault(cle.toString(), defaut);}
  public void put(String id, T valeur) {valeurs.put(id, valeur);}}}
""",
    "fr.assistantia.Pont": """
public final class Pont {public static boolean actif = true; public static boolean assistantActif() {return actif;}}
""",
    "fr.assistantia.IdentiteMonde": """
public final class IdentiteMonde {public static boolean isole; public static String mondeActif = "", sessionActive = "";
 public static boolean isolation() {return isole;}
 public static String monde() {return mondeActif;} public static String session() {return sessionActive;}}
""",
}


class KubeJSExchangeTests(JavaContract):
    def test_base_survey_pages_are_assembled_named_and_written_off_thread(self):
        output = self.compile_and_run(
            BASE_STUBS,
            [
                str(JAVA / "Ecritures.java"),
                str(JAVA / "ReleveBase.java"),
                str(ROOT / "tests/java/fr/assistantia/ReleveBaseTest.java"),
            ],
            "fr.assistantia.ReleveBaseTest",
        )
        self.assertIn("ReleveBase OK", output)

    def test_kubejs_exchanges_fingerprint_quests_and_relay_server_frames_off_thread(self):
        output = self.compile_and_run(
            PORT_STUBS,
            PORT_SOURCES,
            "fr.assistantia.EchangesKubeJSTest",
            extra=[("fr/assistantia/EchangesKubeJSTest.java", EXCHANGE_TEST)],
        )
        self.assertIn("EchangesKubeJS OK", output)

    def test_kubejs_memories_are_queued_forced_in_isolation_and_read_back_from_memory(self):
        output = self.compile_and_run(
            EXCHANGE_STUBS,
            [str(JAVA / "Ecritures.java"), str(JAVA / "MemoireMondeKubeJS.java")],
            "fr.assistantia.MemoireMondeKubeJSTest",
            extra=[("fr/assistantia/MemoireMondeKubeJSTest.java", MEMORY_TEST)],
        )
        self.assertIn("MemoireMondeKubeJS OK", output)


# ---------- KubeJS client script, replayed tick by tick ----------

SCRIPT_PREFIX = r"""
var horloge = 1000000;
Date.now = () => horloge;
var sansMod = SANS_MOD, publies = [], ecritures = [], transmis = [], erreursConsole = [];
var empreinte = 'Q1', progresEmpreinte = 'P1', recuMs = 0, erreurServeur = '';
var perduQuetes = false, erreurMemoire = '';
var identiteForge = {isolation: () => false, monde: () => '', session: () => ''};
var appels = {chapitres: 0}, termine = {A: true}, progres = 3;
var runTick = null, recevoir = null, recevoirs = {}, memoires = [];
var envoyes = [], baseDemandes = [], baseTransmis = [], baseErreurs = [];
var patternsDemandes = [], patternsTransmis = [], patternsErreurs = [];
var PatternsStub = {
  demande: () => patternsDemandes.shift() || null,
  transmettre: (d, n, m, s, dim) => { patternsTransmis.push([n, m, s, dim]); return true; },
  erreur: () => patternsErreurs.shift() || ''
};
var BaseStub = {
  demande: () => baseDemandes.shift() || null,
  transmettre: (d, n, m, s, dim) => { baseTransmis.push([n, m, s, dim]); return true; },
  erreur: () => baseErreurs.shift() || ''
};
var memoireStub = {lire: () => null, ecrire: () => {}};
if (MEMOIRE_DIFFEREE) {
  memoireStub.lireHistorique = nom => { memoires.push(['lire', nom]); return null; };
  memoireStub.ecrireHistorique = (nom, json) => {
    memoires.push(['ecrire', nom, JSON.parse(JSON.stringify(json))]);
    const e = erreurMemoire; erreurMemoire = ''; return e;
  };
}
var EchangesStub = {
  publier: (nom, texte) => { publies.push([nom, JSON.parse(texte)]); return true; },
  empreinteQuetes: (f, e) => empreinte, progresQuetes: e => progresEmpreinte,
  recu: () => recuMs,
  erreurMonde: () => { const e = erreurServeur; erreurServeur = ''; return e; },
  transmettreMonde: (d, n, m, s, dim) => { transmis.push([n, m, s, dim]); return true; },
  perdu: nom => nom === 'quetes.json' && perduQuetes
};
function composant(s) { return {getString: () => s}; }
var tache = {getTitle: () => composant('Collect'), getMaxProgress: () => 64, getItemStack: () => null};
function quete(code) {
  return {getCodeString: () => code, getTitle: () => composant('Q' + code), isOptional: () => false,
    getTasksAsList: () => [tache], getRawDescription: () => ['desc'], isVisible: () => true};
}
var equipe = {isCompleted: q => termine[q.getCodeString()] === true, canStartTasks: () => true, getProgress: t => progres};
var chapitre = {getTitle: () => composant('Ch'), getQuests: () => [quete('A'), quete('B')]};
var fichierQuetes = {selfTeamData: equipe, getVisibleChapters: e => { appels.chapitres++; return [chapitre]; }};
var QuestFileStub = {exists: () => true, INSTANCE: fichierQuetes};
var Java = {loadClass: function (name) {
  if (name === 'fr.assistantia.EchangesKubeJS') { if (sansMod) throw Error('absent'); return EchangesStub; }
  if (name === 'fr.assistantia.ReleveBase') { if (sansMod) throw Error('absent'); return BaseStub; }
  if (name === 'fr.assistantia.PatternsMe') { if (sansMod) throw Error('absent'); return PatternsStub; }
  if (name === 'dev.ftb.mods.ftbquests.client.ClientQuestFile') return QuestFileStub;
  if (name === 'fr.assistantia.IdentiteMonde') return identiteForge;
  if (name === 'fr.assistantia.MemoireMondeKubeJS') return memoireStub;
  if (name.indexOf('dev.emi') === 0) throw Error('no EMI');
  return function () {};
}};
function pile(id, n) { return {id: id, isEmpty: () => n <= 0, getCount: () => n}; }
var vide = pile('minecraft:air', 0);
var poches = []; for (let i = 0; i < 41; i++) poches.push(vide);
poches[0] = pile('minecraft:iron_ingot', 12);
var coffre = []; for (let i = 0; i < 27; i++) coffre.push(vide);
var position = {x: 0}, jour = 1000, visee = null;
var joueur = {
  getName: () => composant('Damien'), getX: () => position.x, getY: () => 64, getZ: () => 0, getYRot: () => 90,
  getMainHandItem: () => poches[0], getHealth: () => 20, getMaxHealth: () => 20,
  getFoodData: () => ({getFoodLevel: () => 20}), isDeadOrDying: () => false,
  getInventory: () => ({getItem: i => poches[i], getContainerSize: () => 41}),
  rayTrace: () => visee, openInventory: {getItems: () => coffre.concat(poches.slice(0, 36))},
  sendData: (canal, donnees) => envoyes.push([canal, donnees])
};
var Client = {player: joueur, screen: null, font: {width: s => s.length * 6}, options: {hideGui: false},
  level: {dimension: 'minecraft:overworld', getDayTime: () => jour, isRaining: () => false,
    getBlock: (x, y, z) => ({id: 'minecraft:chest'})}};
var JsonIO = {read: () => null, of: v => ({getAsJsonObject: () => v}),
  write: (path, data) => ecritures.push([path, JSON.parse(JSON.stringify(data))]),
  parseRaw: s => { throw Error('fallback parse not expected'); }};
var Platform = {
  isLoaded: id => !sansMod || id !== 'assistantia',
  getMcVersion: () => '1.20.1',
  getInfo(id) {
    if (id === 'emi') throw Error('absent');
    let version = {assistantia: '1.0.0-shared.90', gtceu: '7.5.3', ae2: 'texte non fiable'}[id];
    return version ? {getVersion: () => version} : null;
  }
};
var ClientEvents = {tick: fn => { runTick = fn; }, paintScreen: fn => {}};
var NetworkEvents = {dataReceived: (canal, fn) => {
  recevoirs[canal] = fn;
  if (canal === 'assistant_ia_monde') recevoir = fn;
}};
var console = {error: v => erreursConsole.push(String(v)), warn: () => {}, log: () => {}};
"""

SCRIPT_SUFFIX = r"""
function tick(n) { for (let i = 0; i < (n || 1); i++) { horloge += 50; jour += 1; runTick({}); } }
function compte(liste, nom) { return liste.filter(e => e[0] === nom).length; }
function dernier(liste, nom) { const l = liste.filter(e => e[0] === nom); return l[l.length - 1][1]; }
var r = {};
"""


def run_script(test, scenario, *, without_mod=False, console_errors=(), deferred_memory=False):
    node = shutil.which("node")
    if not node:
        test.skipTest("Node.js requis")
    client = (ROOT / "jeu/assistant_ia.js").read_text(encoding="utf-8")
    source = (
        SCRIPT_PREFIX.replace("SANS_MOD", "true" if without_mod else "false").replace(
            "MEMOIRE_DIFFEREE", "true" if deferred_memory else "false"
        )
        + client
        + SCRIPT_SUFFIX
        + scenario
        + "\nprocess.stdout.write(JSON.stringify({r: r, erreurs: erreursConsole}));"
    )
    result = subprocess.run(
        [node, "-"],
        input=source,
        text=True,
        encoding="utf-8",
        capture_output=True,
        timeout=30,
    )
    test.assertEqual(result.returncode, 0, result.stderr)
    data = json.loads(result.stdout)
    test.assertEqual(data["erreurs"], list(console_errors))
    return data["r"]


class KubeJSChangeOnlyTests(unittest.TestCase):
    def test_loaded_mod_versions_are_native_bounded_and_optional(self):
        r = run_script(self, "tick(20); r = dernier(publies, 'etat.json');")
        self.assertEqual(r["version_script"], 24)
        self.assertEqual(r["version_mod"], "1.0.0-shared.90")
        self.assertEqual(r["versions_chargees"], {"minecraft": "1.20.1", "gtceu": "7.5.3"})
        no_mod = run_script(
            self,
            "tick(20); r = dernier(ecritures, 'kubejs/assistant/etat.json');",
            without_mod=True,
        )
        self.assertIsNone(no_mod["version_mod"])

    def test_native_target_uses_only_the_actual_crosshair(self):
        r = run_script(
            self,
            r"""
        BaseStub.viseeActuelle = () => [2, 64, -3, 5];
        joueur.getXRot = () => -25.5;
        tick(20);
        r.hit = dernier(publies, 'etat.json').cible;
        r.pitch = dernier(publies, 'etat.json').pitch;
        BaseStub.viseeActuelle = () => null;
        tick(20);
        r.miss = dernier(publies, 'etat.json').cible;
        BaseStub.viseeActuelle = () => [4, 33, 5, 2];
        Client.screen = {getTitle: () => composant('Menu')};
        tick(20);
        r.menu = dernier(publies, 'etat.json').cible;
        """,
        )
        self.assertEqual(r["hit"], {"p": [2, 64, -3], "b": "minecraft:chest", "face": "east"})
        self.assertEqual(r["pitch"], -25.5)
        self.assertIsNone(r["miss"])
        self.assertIsNone(r["menu"])

    def test_forge_proof_is_checked_in_legacy_mode_for_all_three_server_channels(self):
        r = run_script(
            self,
            r"""
        var W = 'm1_' + 'a'.repeat(64), S = '1'.repeat(32);
        identiteForge.monde = () => W;
        identiteForge.session = () => S;
        identiteForge.releveCourant = d => d.ok;
        tick(20);
        function page(session, ok) {
          let valeurs = {assistant_monde: W, assistant_session: session};
          return {data: {ok, getInt: k => 1, getString: k => valeurs[k] || ''}};
        }
        for (const canal of ['assistant_ia_base', 'assistant_ia_patterns', 'assistant_ia_monde']) {
          recevoirs[canal](page(S, false));
          recevoirs[canal](page('2'.repeat(32), true));
          recevoirs[canal](page(S, true));
        }
        r.frames = [baseTransmis, patternsTransmis, transmis];
        """,
        )
        frame = [1, "m1_" + "a" * 64, "1" * 32, "minecraft:overworld"]
        self.assertEqual(r["frames"], [[frame], [frame], [frame]])

    def test_state_is_confirmed_every_two_seconds_and_written_on_change(self):
        r = run_script(
            self,
            r"""
        tick(20);
        r.premier = compte(publies, 'etat.json');
        r.heure = dernier(publies, 'etat.json').heure;
        r.date = dernier(publies, 'etat.json').t === horloge;
        tick(20);   // 1 s later: only the day time moved
        r.uneSeconde = compte(publies, 'etat.json');
        tick(20);   // 2 s after the last write
        r.confirmation = compte(publies, 'etat.json');
        r.heureConfirmee = dernier(publies, 'etat.json').heure;
        position.x = 10;
        tick(20);
        r.deplacement = compte(publies, 'etat.json');
        r.x = dernier(publies, 'etat.json').x;
        r.racine = ecritures.filter(e => e[0].indexOf('etat.json') >= 0).length;
        """,
        )
        self.assertEqual(r["premier"], 1)
        self.assertIsNotNone(r["heure"])
        self.assertTrue(r["date"])
        self.assertEqual(r["uneSeconde"], 1, "the day time alone is not a change")
        self.assertEqual(r["confirmation"], 2)
        self.assertGreater(r["heureConfirmee"], r["heure"])
        self.assertEqual(r["deplacement"], 3)
        self.assertEqual(r["x"], 10)
        self.assertEqual(r["racine"], 0, "with the mod, the game thread never writes etat.json")

    def test_legacy_position_carries_the_forge_identity_of_the_sample(self):
        r = run_script(
            self,
            r"""
        identiteForge.monde = () => 'm1_' + 'a'.repeat(64);
        identiteForge.session = () => '1'.repeat(32);
        position.x = 12;
        tick(20);
        r.a = dernier(publies, 'etat.json');
        // A different connection must trigger publication even with the same position.
        identiteForge.monde = () => 'm1_' + 'b'.repeat(64);
        identiteForge.session = () => '2'.repeat(32);
        tick(20);
        r.b = dernier(publies, 'etat.json');
        r.quetes = dernier(publies, 'quetes.json');
        """,
        )
        for frame, world, session in (("a", "a", "1"), ("b", "b", "2")):
            self.assertEqual(r[frame].get("monde_actif"), "m1_" + world * 64)
            self.assertEqual(r[frame]["session_monde"], session * 32)
            self.assertEqual(r[frame]["dimension_monde"], "minecraft:overworld")
            self.assertEqual(r[frame]["x"], 12)
        self.assertNotIn("monde_actif", r["quetes"])

    def test_quests_are_rewritten_only_when_they_change(self):
        r = run_script(
            self,
            r"""
        tick(40);
        r.premier = compte(publies, 'quetes.json');
        r.lecturesInitiales = appels.chapitres;
        tick(200);  // 10 s: next check, nothing changed
        r.inchange = compte(publies, 'quetes.json');
        r.lecturesInchangees = appels.chapitres;
        progresEmpreinte = 'P2'; progres = 12;
        tick(200);  // task progress alone: rewritten at most every 30 s
        r.progresTot = compte(publies, 'quetes.json');
        tick(400);
        r.progres = compte(publies, 'quetes.json');
        r.valeurProgres = dernier(publies, 'quetes.json').disponibles[0].taches[0].progres;
        empreinte = 'Q2'; termine.B = true;
        tick(20);   // etat.json counts the completed quest within a second
        r.etatTerminees = dernier(publies, 'etat.json').quetes_terminees;
        tick(200);
        r.terminee = compte(publies, 'quetes.json');
        r.titres = dernier(publies, 'quetes.json').terminees_titres;
        """,
        )
        self.assertEqual(r["premier"], 1)
        self.assertEqual(r["lecturesInitiales"], 2, "one count for etat.json, one full read")
        self.assertEqual(r["inchange"], 1)
        self.assertEqual(r["lecturesInchangees"], 2, "unchanged quests are never walked again")
        self.assertEqual(r["progresTot"], 1)
        self.assertEqual(r["progres"], 2)
        self.assertEqual(r["valeurProgres"], 12)
        self.assertEqual(r["etatTerminees"], 2)
        self.assertEqual(r["terminee"], 3)
        self.assertEqual(r["titres"], ["Ch > QA", "Ch > QB"])

    def test_without_mod_script_keeps_direct_writes(self):
        r = run_script(
            self,
            r"""
        tick(240);
        r.quetes = ecritures.filter(e => e[0] === 'kubejs/assistant/quetes.json').length;
        r.etat = ecritures.filter(e => e[0] === 'kubejs/assistant/etat.json').length;
        r.publies = publies.length;
        """,
            without_mod=True,
        )
        self.assertEqual(r["publies"], 0)
        self.assertEqual(
            r["quetes"], 2, "without fingerprints, quests are read every 10 s as before"
        )
        self.assertEqual(r["etat"], 6, "state still written on change or every 2 s")

    def test_native_menu_position_and_loaded_chunk_control_chest_history(self):
        r = run_script(
            self,
            r"""
        tick(20);
        var charge = true, air = false, connu = true, menuCoffre = true;
        CoffresNatifs = {
          positionOuverte: () => connu ? {getX: () => 1, getY: () => 64, getZ: () => 2} : null,
          stockageOuvert: () => menuCoffre,
          blocCharge: () => charge
        };
        Client.level.getBlock = (x, y, z) => ({id: air ? 'minecraft:air' : 'minecraft:chest', x, y, z});
        Client.screen = {getTitle: () => composant('Coffre A')};
        visee = {block: {id: 'minecraft:chest', x: 6, y: 64, z: 9}};
        coffre[0] = pile('minecraft:coal', 5); tick(5);
        r.sauve = dernier(ecritures, 'kubejs/assistant/stockage.json').conteneurs[0];
        connu = false;
        Client.screen = {getTitle: () => composant('Autre menu')};
        coffre[0] = pile('minecraft:coal', 8); tick(5);
        r.sansPreuve = Object.values(stockage).map(c => c.objets[0].n);
        connu = true; menuCoffre = false;
        Client.screen = {getTitle: () => composant('Sac porté')};
        tick(5);
        r.autreMenu = Object.values(stockage).map(c => c.objets[0].n);
        charge = false; air = true;
        verifierCarte(stockage, 'minecraft:overworld');
        verifierCarte(stockage, 'minecraft:overworld');
        r.nonCharge = Object.keys(stockage).length;
        charge = true;
        const cle = Object.keys(stockage)[0];
        machines[cle] = {...stockage[cle]};
        verifierCarte(stockage, 'minecraft:overworld');
        verifierCarte(machines, 'minecraft:overworld');
        r.premiereAbsence = Object.keys(stockage).length;
        r.premiereAbsenceMachine = Object.keys(machines).length;
        verifierCarte(stockage, 'minecraft:overworld');
        r.absenceConfirmee = Object.keys(stockage).length;
        """,
        )
        self.assertEqual((r["sauve"]["x"], r["sauve"]["z"]), (1, 2))
        self.assertEqual(r["sansPreuve"], [5])
        self.assertEqual(r["autreMenu"], [5])
        self.assertEqual((r["nonCharge"], r["premiereAbsence"], r["absenceConfirmee"]), (1, 1, 0))
        self.assertEqual(r["premiereAbsenceMachine"], 1)

    def test_chest_memory_is_written_at_most_every_two_seconds_and_on_close(self):
        r = run_script(
            self,
            r"""
        tick(20);
        Client.screen = {getTitle: () => composant('Chest')};
        visee = {block: {id: 'minecraft:chest', x: 1, y: 64, z: 2}};
        var depart = ecritures.length;
        for (let i = 0; i < 24; i++) { coffre[0] = pile('minecraft:coal', i + 1); tick(5); }   // 6 s of sorting
        r.pendant = ecritures.filter(e => e[0] === 'kubejs/assistant/stockage.json').length;
        coffre[0] = pile('minecraft:coal', 99); tick(5);
        Client.screen = null; tick(5);
        r.total = ecritures.filter(e => e[0] === 'kubejs/assistant/stockage.json').length;
        var memoire = dernier(ecritures, 'kubejs/assistant/stockage.json');
        r.contenu = memoire.conteneurs[0].objets;
        """,
        )
        self.assertLessEqual(r["pendant"], 4, "a chest being sorted is not rewritten every 5 ticks")
        self.assertGreaterEqual(r["pendant"], 2)
        self.assertEqual(r["total"], r["pendant"] + 1, "closing the chest writes at once")
        self.assertEqual(r["contenu"], [{"item": "minecraft:coal", "n": 99}])

    def test_chest_memory_is_handed_to_the_mod_writer_without_any_direct_write(self):
        r = run_script(
            self,
            r"""
        tick(20);
        r.lectures = memoires.filter(m => m[0] === 'lire').map(m => m[1]);
        Client.screen = {getTitle: () => composant('Chest')};
        visee = {block: {id: 'minecraft:chest', x: 1, y: 64, z: 2}};
        coffre[0] = pile('minecraft:coal', 4); tick(5);
        Client.screen = null; tick(5);
        var ecrits = memoires.filter(m => m[0] === 'ecrire');
        r.ecrits = ecrits.map(m => m[1]);
        r.objets = ecrits[ecrits.length - 1][2].conteneurs[0].objets;
        r.directes = ecritures.filter(e => e[0].indexOf('stockage.json') >= 0).length;
        """,
            deferred_memory=True,
        )
        self.assertEqual(r["lectures"], ["stockage.json", "filons.json"])
        self.assertEqual(r["ecrits"], ["stockage.json"])
        self.assertEqual(r["objets"], [{"item": "minecraft:coal", "n": 4}])
        self.assertEqual(r["directes"], 0, "the game thread never writes the chest memory")

    def test_first_chest_change_is_written_while_the_chest_is_still_open(self):
        r = run_script(
            self,
            r"""
        tick(20);
        Client.screen = {getTitle: () => composant('Chest')};
        visee = {block: {id: 'minecraft:chest', x: 1, y: 64, z: 2}};
        coffre[0] = pile('minecraft:coal', 3);
        tick(5);   // the first read of this chest is written at once
        r.ouvert = ecritures.filter(e => e[0] === 'kubejs/assistant/stockage.json').length;
        tick(15);  // and etat.json still names the open chest
        r.coffre = dernier(publies, 'etat.json').coffre_ouvert;
        """,
        )
        self.assertEqual(r["ouvert"], 1, "a chest opened for less than 2 s is still announced")
        self.assertEqual(r["coffre"], "minecraft:overworld|1|64|2")

    def test_pending_chest_memory_is_written_on_abrupt_disconnect(self):
        r = run_script(
            self,
            r"""
        tick(20);
        Client.screen = {getTitle: () => composant('Chest')};
        visee = {block: {id: 'minecraft:chest', x: 1, y: 64, z: 2}};
        coffre[0] = pile('minecraft:coal', 3); tick(5);
        coffre[0] = pile('minecraft:coal', 9); tick(5);   // later change: debounced
        r.avant = ecritures.filter(e => e[0] === 'kubejs/assistant/stockage.json').length;
        Client.player = null; Client.screen = null;   // kick or 07:30 restart: no close event
        tick(1);
        var memoire = ecritures.filter(e => e[0] === 'kubejs/assistant/stockage.json');
        r.apres = memoire.length;
        r.objets = memoire[memoire.length - 1][1].conteneurs[0].objets;
        tick(20);
        r.ensuite = ecritures.filter(e => e[0] === 'kubejs/assistant/stockage.json').length;
        """,
        )
        self.assertEqual(r["avant"], 1)
        self.assertEqual(r["apres"], 2, "pending chest memory flushed when the player disappears")
        self.assertEqual(r["objets"], [{"item": "minecraft:coal", "n": 9}])
        self.assertEqual(r["ensuite"], 2, "flushed once, not on every disconnected tick")

    def test_lost_quest_frame_is_republished_without_any_change(self):
        r = run_script(
            self,
            r"""
        tick(40);
        r.premier = compte(publies, 'quetes.json');
        perduQuetes = true;   // the mod could not write it (error, lock held too long)
        tick(200);
        r.republie = compte(publies, 'quetes.json');
        perduQuetes = false;
        tick(200);
        r.stable = compte(publies, 'quetes.json');
        """,
        )
        self.assertEqual([r["premier"], r["republie"], r["stable"]], [1, 2, 2])

    def test_memory_write_error_is_reported_once_and_never_republished(self):
        r = run_script(
            self,
            r"""
        erreurMemoire = 'stockage.json non écrit (IOException : disque plein)';
        tick(20);
        Client.screen = {getTitle: () => composant('Chest')};
        visee = {block: {id: 'minecraft:chest', x: 1, y: 64, z: 2}};
        coffre[0] = pile('minecraft:coal', 3); tick(5);
        tick(40);   // no new change: the mod keeps retrying, the script does not republish
        r.ecrits = memoires.filter(m => m[0] === 'ecrire').length;
        r.erreurs = dernier(publies, 'etat.json').erreurs;
        Client.screen = null; tick(5);
        coffre[0] = pile('minecraft:coal', 4);
        Client.screen = {getTitle: () => composant('Chest')}; tick(5);
        r.suivants = memoires.filter(m => m[0] === 'ecrire').length;
        """,
            deferred_memory=True,
            console_errors=[
                "Assistant IA, mémoire : stockage.json non écrit (IOException : disque plein)"
            ],
        )
        self.assertEqual(r["ecrits"], 1, "the same data is not serialised again every 5 ticks")
        self.assertEqual(
            r["erreurs"], ["mémoire : stockage.json non écrit (IOException : disque plein)"]
        )
        self.assertEqual(r["suivants"], 2, "later changes are still written")

    def test_server_frame_is_handed_to_the_mod_and_errors_still_reported(self):
        r = run_script(
            self,
            r"""
        tick(20);
        erreurServeur = 'relevé illisible';
        recevoir({data: {getInt: k => 2, getString: k => k === 'p0' ? '{"a":' : '1}'}});
        r.transmis = transmis;
        recuMs = 123456;
        tick(20);
        r.recu = dernier(publies, 'etat.json').serveur_recu;
        r.erreurs = dernier(publies, 'etat.json').erreurs;
        r.monde = ecritures.filter(e => e[0].indexOf('monde.json') >= 0).length;
        """,
            console_errors=["Assistant IA, données du serveur : relevé illisible"],
        )
        self.assertEqual(r["transmis"], [[2, "", "", ""]])
        self.assertEqual(r["recu"], 123456)
        self.assertEqual(r["erreurs"], ["données du serveur : relevé illisible"])
        self.assertEqual(r["monde"], 0, "the game thread neither parses nor writes monde.json")

    def test_base_survey_request_and_server_pages_go_through_the_mod(self):
        r = run_script(
            self,
            r"""
        tick(20);
        baseDemandes.push({n: 3, dimension: 'minecraft:overworld'});
        baseErreurs.push('relevé de la base illisible : test');
        tick(6);
        r.demandes = envoyes.filter(e => e[0] === 'assistant_ia_base').map(e => e[1]);
        r.ancienCanal = envoyes.filter(e => e[0] === 'assistant_ia_reseau').length
          + (recevoirs['assistant_ia_reseau'] === undefined ? 0 : 1);
        recevoirs['assistant_ia_base']({data: {getInt: k => 1, getString: k => ''}});
        recevoirs['assistant_ia_base']({data: {getInt: k => 30, getString: k => ''}});
        recevoirs['assistant_ia_base']({data: {getInt: k => 31, getString: k => ''}});
        recevoirs['assistant_ia_base']({data: {getInt: k => 0, getString: k => ''}});
        r.base = baseTransmis;
        r.patterns = patternsTransmis.length;
        r.monde = transmis.length;
        tick(20);
        r.erreurs = dernier(publies, 'etat.json').erreurs;
        """,
            console_errors=["Assistant IA, relevé de la base : relevé de la base illisible : test"],
        )
        # La demande du mod part une fois ; chaque page de 1 à 30 morceaux va au mod, telle quelle.
        self.assertEqual(r["demandes"], [{"n": 3, "dimension": "minecraft:overworld"}])
        self.assertEqual(r["ancienCanal"], 0, "the network-around-the-target channel is gone")
        self.assertEqual(r["base"], [[1, "", "", ""], [30, "", "", ""]])
        self.assertEqual(r["patterns"], 0)
        self.assertEqual(r["monde"], 0)
        self.assertEqual(r["erreurs"], ["relevé de la base : relevé de la base illisible : test"])

    def test_base_survey_pages_need_the_forge_proof_of_the_world_in_isolation(self):
        r = run_script(
            self,
            r"""
        var W = 'm1_' + 'a'.repeat(64), S = '1'.repeat(32);
        identiteForge.isolation = () => true;
        identiteForge.monde = () => W;
        identiteForge.session = () => S;
        tick(20);
        function page(monde, session, n) {
          let valeurs = {assistant_monde: monde, assistant_session: session, p0: '{}'};
          return {data: {getInt: k => n, getString: k => valeurs[k] || ''}};
        }
        recevoirs['assistant_ia_base'](page(W, S, 2));
        recevoirs['assistant_ia_base'](page(W, '2'.repeat(32), 2));
        recevoirs['assistant_ia_base'](page('', '', 2));
        r.base = baseTransmis;
        """,
        )
        # Seules les pages annotées par le mixin pour cette connexion passent, avec leur portée.
        self.assertEqual(r["base"], [[2, "m1_" + "a" * 64, "1" * 32, "minecraft:overworld"]])

    def test_pattern_request_and_server_reply_go_through_the_mod(self):
        r = run_script(
            self,
            r"""
        tick(20);
        patternsDemandes.push({n: 4});
        patternsErreurs.push('patterns AE2 non relus : test');
        tick(6);
        r.demandes = envoyes.filter(e => e[0] === 'assistant_ia_patterns').map(e => e[1]);
        recevoirs['assistant_ia_patterns']({data: {getInt: k => 3, getString: k => ''}});
        recevoirs['assistant_ia_patterns']({data: {getInt: k => 41, getString: k => ''}});
        r.patterns = patternsTransmis;
        r.base = baseTransmis.length;
        r.monde = transmis.length;
        """,
            console_errors=["Assistant IA, patterns AE2 : patterns AE2 non relus : test"],
        )
        # La demande part une fois ; une réponse en 3 parties va au mod, une de 41 parties est refusée.
        self.assertEqual(r["demandes"], [{"n": 4}])
        self.assertEqual(r["patterns"], [[3, "", "", ""]])
        self.assertEqual(r["base"], 0)
        self.assertEqual(r["monde"], 0)

    def test_old_mod_without_pattern_survey_keeps_the_script_running(self):
        r = run_script(
            self,
            r"""
        tick(40);
        r.etats = ecritures.filter(e => e[0].indexOf('etat.json') >= 0).length;
        r.demandes = envoyes.filter(e => e[0] === 'assistant_ia_patterns').length;
        """,
            without_mod=True,
        )
        self.assertGreater(r["etats"], 0)
        self.assertEqual(r["demandes"], 0)


if __name__ == "__main__":
    unittest.main()
