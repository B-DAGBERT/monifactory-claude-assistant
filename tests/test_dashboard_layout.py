"""Y dashboard at 320 x 240, 480 x 270 and 640 x 360 with the shared Theme, without Minecraft.

The real EcranAssistant, Base and Discussion tabs are drawn against the widget stubs of the vein
tab harness: their buttons really render, so a label cut by « … » is visible in the drawn texts.
"""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests.test_vein_tab import STUBS as VEIN_STUBS

ROOT = Path(__file__).resolve().parents[1]

# Seuls les stubs Minecraft et Forge du harnais des filons servent ici, pas ceux des filons.
STUBS = {nom: corps for nom, corps in VEIN_STUBS.items() if nom.startswith("net.")}
STUBS.update(
    {
        "net.minecraft.ChatFormatting": "public enum ChatFormatting {BOLD,AQUA}",
        "net.minecraft.network.chat.Component": """
public class Component {protected final StringBuilder text;Component(String t){text=new StringBuilder(t);}
 public static MutableComponent literal(String t){return new MutableComponent(t);}
 public static MutableComponent empty(){return new MutableComponent("");}
 public String getString(){return text.toString();}@Override public String toString(){return getString();}}
""",
        "net.minecraft.network.chat.MutableComponent": """
public class MutableComponent extends Component {MutableComponent(String t){super(t);}
 public MutableComponent append(String s){text.append(s);return this;}
 public MutableComponent append(Component c){text.append(c.getString());return this;}
 public MutableComponent withStyle(net.minecraft.ChatFormatting f){return this;}}
""",
        "org.lwjgl.glfw.GLFW": """
public class GLFW {public static final int GLFW_KEY_ENTER=257,GLFW_KEY_KP_ENTER=335,GLFW_KEY_UP=265,GLFW_KEY_DOWN=264,GLFW_KEY_PAGE_UP=266,GLFW_KEY_PAGE_DOWN=267,GLFW_MOUSE_BUTTON_LEFT=0;}
""",
        "org.slf4j.Logger": "public class Logger {public void warn(String m,Throwable t){}}",
        "com.mojang.logging.LogUtils": """
public class LogUtils {public static org.slf4j.Logger getLogger(){return new org.slf4j.Logger();}}
""",
        "net.minecraft.client.Minecraft": """
public class Minecraft {private static Minecraft instance;public final net.minecraft.client.gui.Font font=new net.minecraft.client.gui.Font();
 public final MouseHandler mouseHandler=new MouseHandler();public net.minecraft.client.gui.screens.Screen screen;
 public final Player player=new Player();public net.minecraft.world.level.Level level=new net.minecraft.world.level.Level();
 public net.minecraft.client.multiplayer.ClientPacketListener connexion=new net.minecraft.client.multiplayer.ClientPacketListener();
 public final Clavier keyboardHandler=new Clavier();
 public net.minecraft.client.multiplayer.ClientPacketListener getConnection(){return connexion;}
 public class Player {public net.minecraft.world.level.Level level(){return level;}}
 public static class Clavier {public String copie="";public void setClipboard(String s){copie=s;}}
 public static Minecraft getInstance(){if(instance==null)instance=new Minecraft();return instance;}
 public void setScreen(net.minecraft.client.gui.screens.Screen s){screen=s;}}
""",
        "net.minecraft.resources.ResourceKey": "public record ResourceKey<T>(String name) {}",
        "net.minecraft.world.level.Level": """
public record Level(net.minecraft.resources.ResourceKey<Level> dimension) {
 public Level(){this(new net.minecraft.resources.ResourceKey<>("overworld"));}}
""",
        "net.minecraft.client.multiplayer.ClientPacketListener": """
public class ClientPacketListener {
 public final java.util.List<String> commandes=new java.util.ArrayList<>();public boolean connected=true;
 public ClientPacketListener getConnection(){return this;}public boolean isConnected(){return connected;}
 public void sendCommand(String s){commandes.add(s);}}
""",
        "net.minecraft.client.gui.screens.ReceivingLevelScreen": """
public class ReceivingLevelScreen extends Screen {
 public ReceivingLevelScreen(){super(net.minecraft.network.chat.Component.empty());}}
""",
        "net.minecraftforge.client.event.ClientPlayerNetworkEvent": """
public class ClientPlayerNetworkEvent {public static class LoggingOut {}}
""",
        "net.minecraftforge.event.TickEvent": """
public class TickEvent {
 public enum Phase {START,END}
 public static class ClientTickEvent {public final Phase phase;public ClientTickEvent(Phase p){phase=p;}}}
""",
        "net.minecraftforge.eventbus.api.SubscribeEvent": "public @interface SubscribeEvent {}",
        "net.minecraft.client.gui.components.EditBox": """
import net.minecraft.client.gui.Font;import net.minecraft.network.chat.Component;
public class EditBox extends AbstractWidget {private String value="";private java.util.function.Consumer<String> responder=s->{};public boolean editable=true;
 public EditBox(Font f,int x,int y,int w,int h,Component c){super(x,y,w,h,c);}
 public void setMaxLength(int n){}public void setHint(Component c){}public void setTextColor(int c){}public void setTextColorUneditable(int c){}
 public void setBordered(boolean b){}public boolean isVisible(){return visible;}public void setEditable(boolean b){editable=b;}public void tick(){}
 public void setResponder(java.util.function.Consumer<String> r){responder=r;}public void setValue(String s){value=s;responder.accept(s);}
 public String getValue(){return value;}
 @Override public void renderWidget(net.minecraft.client.gui.GuiGraphics g,int mx,int my,float t){}}
""",
        "net.minecraft.client.gui.screens.Screen": """
import net.minecraft.client.*;import net.minecraft.client.gui.*;import net.minecraft.network.chat.Component;
import net.minecraft.client.gui.components.AbstractWidget;
public class Screen {protected Minecraft minecraft;protected Font font=new Font();protected final Component title;public int width,height;
 public final java.util.List<Object> widgets=new java.util.ArrayList<>();
 public Screen(Component t){title=t;}protected void init(){}
 public void init(Minecraft mc,int w,int h){minecraft=mc;width=w;height=h;widgets.clear();init();}
 protected <T>T addRenderableWidget(T w){widgets.add(w);return w;}
 protected void setInitialFocus(AbstractWidget w){w.setFocused(true);}
 public void setTooltipForNextRenderPass(java.util.List<net.minecraft.util.FormattedCharSequence> l){}
 public void renderBackground(GuiGraphics g){}public void tick(){}
 public void render(GuiGraphics g,int mx,int my,float t){for(Object w:widgets)((AbstractWidget)w).render(g,mx,my,t);}
 public boolean keyPressed(int k,int s,int m){if(k==256){onClose();return true;}return false;}
 public boolean mouseClicked(double x,double y,int b){for(Object w:widgets)if(((AbstractWidget)w).mouseClicked(x,y,b))return true;return false;}
 public boolean mouseScrolled(double x,double y,double d){return false;}
 public boolean mouseDragged(double x,double y,int b,double dx,double dy){return false;}
 public boolean mouseReleased(double x,double y,int b){return false;}
 public boolean isPauseScreen(){return true;}public void onClose(){minecraft.setScreen(null);}}
""",
        "fr.assistantia.Pont": """
import com.google.gson.*;
public class Pont {public static JsonObject vue=new JsonObject();public static boolean actif=true,relance,envoiPossible=true;
 public static int tentatives;
 public static final java.util.List<JsonObject> envois=new java.util.ArrayList<>();
 public static JsonObject vue(){return vue;}
 public static JsonObject partie(String k){return vue.has(k)&&vue.get(k).isJsonObject()?vue.getAsJsonObject(k):new JsonObject();}
 public static String texte(JsonObject j,String k){return j.has(k)&&!j.get(k).isJsonNull()?j.get(k).getAsString():"";}
 public static boolean vrai(JsonObject j,String k){return j.has(k)&&j.get(k).isJsonPrimitive()&&j.get(k).getAsBoolean();}
 public static double nombre(JsonObject j,String k,double d){return j.has(k)&&j.get(k).isJsonPrimitive()?j.get(k).getAsDouble():d;}
 public static JsonArray liste(JsonObject j,String k){return j.has(k)&&j.get(k).isJsonArray()?j.getAsJsonArray(k):new JsonArray();}
 public static boolean assistantActif(){return actif;}public static boolean relanceEnCours(){return relance;}
 public static String cleContexte(){return "legacy";}
 public static boolean relancer(){return false;}
 public static boolean envoyer(JsonObject j){tentatives++;if(!envoiPossible)return false;
  int n=1000+envois.size();j.addProperty("n",n);j.addProperty("requete","id-"+n);envois.add(j.deepCopy());return true;}
 public static net.minecraft.world.item.ItemStack objet(String id){return new net.minecraft.world.item.ItemStack(id);}}
""",
        "net.minecraft.client.gui.GuiGraphics": """
import net.minecraft.client.gui.Font;import net.minecraft.util.FormattedCharSequence;
public class GuiGraphics {public static java.util.List<String> textes=new java.util.ArrayList<>();
 public static java.util.List<int[]> positions=new java.util.ArrayList<>();
 public void fill(int a,int b,int c,int d,int color){}public void renderOutline(int x,int y,int w,int h,int c){}
 public int drawString(Font f,String s,int x,int y,int c,boolean shadow){textes.add(s);positions.add(new int[]{x,y,f.width(s),c});return x;}
 public int drawString(Font f,FormattedCharSequence s,int x,int y,int c,boolean shadow){StringBuilder b=new StringBuilder();s.accept((i,st,p)->{b.appendCodePoint(p);return true;});return drawString(f,b.toString(),x,y,c,shadow);}
 public void renderItem(net.minecraft.world.item.ItemStack s,int x,int y){}
 public void enableScissor(int a,int b,int c,int d){}public void disableScissor(){}}
""",
        "fr.assistantia.Hud": "public class Hud {public static int couleur(String n){return 0x6BE36B;}}",
        "fr.assistantia.Fullbright": """
public class Fullbright {public static final String CLE="local_fullbright";public static boolean actif;
 public static boolean actif(){return actif;}public static void regler(boolean v){actif=v;}
 public static String description(){return "Éclaire les grottes au maximum, sans torche. Réglage local mémorisé.";}}
""",
        "fr.assistantia.SacsFabrication": """
public class SacsFabrication {public static final String CLE="local_backpack_craft";private static boolean actif=true;
 public static boolean actif(){return actif;}public static void regler(boolean v){actif=v;}
 public static String description(){return "Compte le contenu des sacs portés dans les besoins de craft.";}}
""",
        "net.minecraftforge.fml.loading.FMLPaths": """
public enum FMLPaths {CONFIGDIR;
 public java.nio.file.Path get(){return java.nio.file.Path.of(System.getProperty("test.config"));}}
""",
        "fr.assistantia.Ecritures": """
import java.nio.file.*;
public class Ecritures {
 public record Contenu(String texte){public Contenu persistant(){return this;}}
 public static Contenu texte(String texte){return new Contenu(texte);}
 public static String erreur(Path cible){return null;}
 public static void publier(Path cible,Contenu contenu){
  try{Files.writeString(cible,contenu.texte());}catch(java.io.IOException e){throw new AssertionError(e);}}}
""",
        "fr.assistantia.CatalogueProduction": """
public class CatalogueProduction {public static boolean apercuCourant(com.google.gson.JsonObject j){return true;}}
""",
        "fr.assistantia.OngletRecette": """
import net.minecraft.client.gui.components.AbstractWidget;
public class OngletRecette {public static int[] zone;public boolean actif;
 public void init(java.util.function.Consumer<AbstractWidget> a){}public void visible(boolean v){actif=v;if(!v)zone=null;}
 public void render(net.minecraft.client.gui.GuiGraphics g,int x,int y,int l,int b,int mx,int my){zone=new int[]{x,y,l,b};}
 public boolean cliquer(double x,double y,int b){return false;}public boolean defiler(double x,double y,double d){return false;}
 public boolean glisser(double y){return false;}public void relacher(){}}
""",
        "fr.assistantia.OngletFilons": """
import net.minecraft.client.gui.components.AbstractWidget;
public class OngletFilons {public static int[] zone;
 public void init(java.util.function.Consumer<AbstractWidget> a,int h){}public void visible(boolean v){if(!v)zone=null;}
 public void render(net.minecraft.client.gui.GuiGraphics g,int x,int y,int l,int b,int mx,int my){zone=new int[]{x,y,l,b};}
 public boolean cliquer(double x,double y,int b){return false;}public boolean defiler(double x,double y,double d){return false;}
 public boolean glisser(double y){return false;}public void relacher(){}}
""",
        "fr.assistantia.EcranConfigurationIA": """
public class EcranConfigurationIA extends net.minecraft.client.gui.screens.Screen {
 public EcranConfigurationIA(net.minecraft.client.gui.screens.Screen p){super(net.minecraft.network.chat.Component.literal("Modèles IA"));}}
""",
        "fr.assistantia.EcranProduction": """
public class EcranProduction extends net.minecraft.client.gui.screens.Screen {
 public EcranProduction(net.minecraft.client.gui.screens.Screen p){super(net.minecraft.network.chat.Component.literal("Production"));}}
""",
        "fr.assistantia.EcranDiagnostic": """
public class EcranDiagnostic extends net.minecraft.client.gui.screens.Screen {
 public EcranDiagnostic(net.minecraft.client.gui.screens.Screen p){super(net.minecraft.network.chat.Component.literal("Diagnostic"));}}
""",
    }
)

HARNESS = r"""
package fr.assistantia;
import com.google.gson.*;
import java.util.*;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.GuiGraphics;
import net.minecraft.client.gui.components.*;

public class DashboardLayoutTest {
 static final String[] ONGLETS={"Recette","Base","Discussion","Filons","Réglages"};
 static List<AbstractWidget> widgets(EcranAssistant s){return s.widgets.stream().map(w->(AbstractWidget)w).toList();}
 static BoutonTheme bouton(EcranAssistant s,String titre){
  return (BoutonTheme)widgets(s).stream().filter(w->w instanceof BoutonTheme&&w.getMessage().getString().equals(titre)).findFirst().orElseThrow(()->new AssertionError(titre));}
 static ChampTheme question(EcranAssistant s){return (ChampTheme)widgets(s).stream().filter(w->w instanceof ChampTheme).max(Comparator.comparingInt(AbstractWidget::getY)).orElseThrow();}
 static void render(EcranAssistant s){GuiGraphics.textes.clear();GuiGraphics.positions.clear();s.render(new GuiGraphics(),-1,-1,0);}
 static int[] ecrit(String debut){for(int i=0;i<GuiGraphics.textes.size();i++)if(GuiGraphics.textes.get(i).startsWith(debut))return GuiGraphics.positions.get(i);return null;}
 static int[] interrupteur(String titre,String etat){
  int[] ligne=ecrit(titre);if(ligne==null)return null;
  int[] plusProche=null;int distance=Theme.LIGNE*2;
  for(int i=0;i<GuiGraphics.textes.size();i++){
   int[] p=GuiGraphics.positions.get(i);int ecart=Math.abs(p[1]-ligne[1]);
   if(p[0]>ligne[0]&&ecart<distance&&GuiGraphics.textes.get(i).equals(etat)){plusProche=p;distance=ecart;}
  }
  return plusProche;
 }
 static int[] boite(AbstractWidget w){return w instanceof ChampTheme?new int[]{w.getX()-1,w.getY()-1,w.getWidth()+2,w.getHeight()+2}:new int[]{w.getX(),w.getY(),w.getWidth(),w.getHeight()};}
 /** Every visible widget: theme height, inside the panel, labels complete, no overlap. */
 static void dedans(EcranAssistant s,String cas){
  var v=widgets(s).stream().filter(w->w.visible).toList();
  for(var w:v){int[] b=boite(w);String nom=w.getMessage().getString();
   assert b[0]>=10&&b[1]>=10&&b[0]+b[2]<=s.width-10&&b[1]+b[3]<=s.height-10:cas+": outside the panel "+nom+" "+Arrays.toString(b);
   assert b[3]==Theme.BOUTON:cas+": standard height "+nom;
   if(w instanceof BoutonTheme)assert GuiGraphics.textes.contains(nom):cas+": label cut "+nom;}
  for(int i=0;i<v.size();i++)for(int j=i+1;j<v.size();j++){int[] a=boite(v.get(i)),b=boite(v.get(j));
   assert a[0]+a[2]<=b[0]||b[0]+b[2]<=a[0]||a[1]+a[3]<=b[1]||b[1]+b[3]<=a[1]:cas+": overlap "+v.get(i).getMessage().getString()+" / "+v.get(j).getMessage().getString();}
 }
 /** The hint is drawn grey, inside the field's text area, cut with « … » when longer. */
 static void indice(ChampTheme champ,String debut,String cas){
  int[] p=ecrit(debut);assert p!=null:cas+": hint drawn";
  assert p[3]==Theme.TEXTE_SECONDAIRE:cas+": grey hint";
  assert p[0]==champ.getX()+4&&p[0]+p[2]<=champ.getX()+champ.getWidth()-4:cas+": hint inside the field "+Arrays.toString(p);
 }
 static JsonObject reglage(String cle,String nom,String description,boolean valeur){var r=new JsonObject();r.addProperty("cle",cle);r.addProperty("nom",nom);r.addProperty("description",description);r.addProperty("valeur",valeur);return r;}
 static JsonObject accuse(JsonObject ecran,long n,String id,String etat){
  var demandes=new JsonObject();var recu=new JsonObject();recu.addProperty("n",n);
  recu.addProperty("id",id);recu.addProperty("etat",etat);
  demandes.add("derniere",recu);ecran.add("demandes",demandes);return recu;
 }
 static void etatReglages(){
  var etat=new EtatReglages();var ecran=new JsonObject();var reglages=new JsonArray();
  var voix=reglage("voix","Voix","",false);reglages.add(voix);ecran.add("reglages",reglages);
  var connexion=new Object();var niveau=new Object();
  var initial=new EtatReglages.Contexte("legacy",connexion,niveau);
  etat.observer(initial,true,ecran,0);
  assert etat.cliquer("voix",1);etat.echecEnvoi();
  assert !etat.enAttente()&&etat.information().contains("impossible")&&!etat.cliquer("voix",5);
  assert etat.cliquer("voix",500);etat.envoyer("voix",true,5,"a",500);
  assert !etat.cliquer("panneau",510);
  accuse(ecran,5,"autre","refusee");etat.observer(initial,true,ecran,520);
  assert etat.enAttente()&&etat.information().contains("attente");
  accuse(ecran,5,"a","refusee");etat.observer(initial,true,ecran,530);
  assert !etat.enAttente()&&etat.information().contains("refusé")&&!EtatReglages.valeurPubliee(ecran,"voix");
  assert etat.cliquer("voix",900);etat.envoyer("voix",true,6,"b",900);
  accuse(ecran,6,"b","traitee");etat.observer(initial,true,ecran,1000);
  assert etat.enAttente(): "l'accusé seul ne change pas la valeur";
  accuse(ecran,7,"c","traitee");voix.addProperty("valeur",true);etat.observer(initial,true,ecran,1100);
  assert !etat.enAttente()&&etat.information().isEmpty()&&EtatReglages.valeurPubliee(ecran,"voix");
  assert !etat.cliquer("voix",1120):"double clic ignoré même après publication rapide";
  assert etat.cliquer("voix",1300);etat.envoyer("voix",false,8,"d",1300);
  etat.observer(initial,true,ecran,1300+EtatReglages.DELAI_REPONSE);
  assert !etat.enAttente()&&etat.information().contains("Aucune confirmation");
  assert etat.cliquer("voix",50000);etat.envoyer("voix",false,9,"e",50000);
  accuse(ecran,9,"e","expiree");etat.observer(initial,true,ecran,50100);
  assert !etat.enAttente()&&etat.information().contains("expirée");
  assert etat.cliquer("voix",50500);etat.envoyer("voix",false,10,"f",50500);
  accuse(ecran,10,"f","interrompue");etat.observer(initial,true,ecran,50600);
  assert !etat.enAttente()&&etat.information().contains("interrompu");
  assert etat.cliquer("voix",51000);etat.envoyer("voix",false,11,"g",51000);
  etat.observer(initial,false,ecran,51100);
  assert !etat.enAttente()&&etat.information().contains("Assistant arrêté");
  assert etat.cliquer("voix",51500);etat.envoyer("voix",false,12,"h",51500);
  var change=new EtatReglages.Contexte("legacy",connexion,new Object());
  etat.observer(change,true,ecran,51600);
  assert !etat.enAttente()&&etat.information().contains("dimension changée");
  assert etat.cliquer("voix",51601);etat.envoyer("voix",false,13,"i",51601);
  accuse(ecran,12,"h","refusee");etat.observer(change,true,ecran,51602);
  assert etat.enAttente():"ancienne réponse ignorée";
  etat.observer(new EtatReglages.Contexte("legacy",new Object(),new Object()),true,ecran,51603);
  assert !etat.enAttente()&&etat.information().contains("Connexion");
 }
 static void ticks(int n){
  for(int i=0;i<n;i++)for(var phase:net.minecraftforge.event.TickEvent.Phase.values())
   VolParDimension.tick(new net.minecraftforge.event.TickEvent.ClientTickEvent(phase));
 }
 static void vol(Minecraft mc){
  var surface=new net.minecraft.world.level.Level();
  var nether=new net.minecraft.world.level.Level(new net.minecraft.resources.ResourceKey<>("nether"));
  var commandes=mc.connexion.commandes;
  VolParDimension.regler(false);
  assert !VolParDimension.actif();
  mc.level=surface;ticks(1);mc.level=nether;ticks(25);
  assert commandes.isEmpty():"idle when disabled";
  VolParDimension.regler(true);ticks(25);
  assert commandes.isEmpty():"activating is not a dimension change";
  mc.level=surface;mc.screen=new net.minecraft.client.gui.screens.ReceivingLevelScreen();ticks(30);
  assert commandes.isEmpty():"waits for the terrain screen";
  mc.screen=null;ticks(9);assert commandes.isEmpty();
  ticks(1);assert commandes.equals(java.util.List.of("fly"));
  ticks(9);assert commandes.size()==1;
  ticks(21);assert commandes.equals(java.util.List.of("fly","fly")):"exactly two spaced commands";
  mc.level=new net.minecraft.world.level.Level();ticks(25);
  assert commandes.size()==2:"respawn in the same dimension sends nothing";
  mc.level=nether;ticks(1);VolParDimension.regler(false);VolParDimension.regler(true);ticks(25);
  assert commandes.size()==2:"disabling cancels pending sends";
  mc.level=surface;ticks(11);assert commandes.size()==3;
  mc.level=nether;ticks(25);assert commandes.size()==5:"only the new pair runs after another change";
  mc.level=surface;ticks(1);mc.connexion.connected=false;ticks(25);
  assert commandes.size()==5:"a closed connection receives nothing";
  VolParDimension.deconnexion(new net.minecraftforge.client.event.ClientPlayerNetworkEvent.LoggingOut());
  mc.connexion=new net.minecraft.client.multiplayer.ClientPacketListener();
  mc.level=nether;ticks(25);
  assert mc.connexion.commandes.isEmpty()&&commandes.size()==5:"first dimension on reconnect does not send";
  VolParDimension.regler(false);VolParDimension.deconnexion(null);
  mc.level=surface;
 }
 public static void main(String[] args)throws Exception{
  if(args.length>0&&args[0].equals("vol-disabled")){
   for(int i=0;i<100&&VolParDimension.actif();i++)Thread.sleep(10);
   assert !VolParDimension.actif():"explicit opt-out survives restart";
   var mc=Minecraft.getInstance();
   mc.level=new net.minecraft.world.level.Level();ticks(1);
   mc.level=new net.minecraft.world.level.Level(new net.minecraft.resources.ResourceKey<>("nether"));ticks(25);
   assert mc.connexion.commandes.isEmpty():"saved opt-out sends no commands";
   return;
  }
  if(args.length>0&&args[0].equals("vol-default")){
   assert VolParDimension.actif():"default enabled without a preference file";
   var mc=Minecraft.getInstance();
   var surface=new net.minecraft.world.level.Level();
   var nether=new net.minecraft.world.level.Level(new net.minecraft.resources.ResourceKey<>("nether"));
   mc.level=surface;ticks(25);
   assert mc.connexion.commandes.isEmpty():"first dimension sends no commands";
   for(int i=0;i<100&&mc.connexion.commandes.isEmpty();i++){
    mc.level=surface;ticks(1);mc.level=nether;ticks(25);
    if(mc.connexion.commandes.isEmpty())Thread.sleep(10);
   }
   assert mc.connexion.commandes.equals(java.util.List.of("fly","fly")):"default sends two commands";
   return;
  }
  if(args.length>0&&args[0].equals("drawers-disabled")){
   for(int i=0;i<100&&ReglageDrawers.actif();i++)Thread.sleep(10);
   assert !ReglageDrawers.actif():"explicit false must survive restart";
   return;
  }
  etatReglages();
  var mc=Minecraft.getInstance();
  var ecran=new JsonObject();Pont.vue.add("ecran",ecran);Pont.vue.addProperty("moteur","Codex");
  ecran.add("question_recue",new JsonObject());ecran.addProperty("serveur",true);ecran.addProperty("coffres",12);
  var reglages=new JsonArray();
  reglages.add(reglage("enchainer","Objectif suivant automatique","Un objectif terminé, le suivant du plan se prépare tout seul.",true));
  reglages.add(reglage("surbrillance","Surbrillance des besoins","Les objets nécessaires à l'objectif brillent dans les coffres.",true));
  reglages.add("ancienne entrée invalide");
  var voixPubliee=reglage("voix","Lecture à voix haute","Les réponses et les messages de l'assistant sont lus à voix haute.",false);
  reglages.add(voixPubliee);
  reglages.add(reglage("panneau","Panneau en jeu","En haut à gauche, la prochaine étape du plan de l'onglet Recette. Les réponses restent dans leur bulle.",true));
  reglages.add(reglage("progression","Annonces de progression","Un message quand une quête est terminée, un filon repéré ou une machine retenue.",true));
  reglages.add(reglage("faisceaux","Faisceau de guidage","Le faisceau bleu vers la destination (coffre, filon, lieu demandé).",true));
  reglages.add(reglage("remplir","Remplissage de l'établi","À l'établi, les boutons Remplir et Tout pour la fabrication attendue.",true));
  reglages.add(reglage("coffres","Retrait depuis les coffres","Dans un coffre, le panneau qui prend les ingrédients de l'arbre EMI en cours.",true));
  ecran.add("reglages",reglages);
  var machines=new JsonArray();
  for(int i=0;i<20;i++){var m=new JsonObject();m.addProperty("nom",String.format("Machine %02d",i));m.addProperty("item","gtceu:machine_"+i);m.addProperty("etat","En marche");m.addProperty("couleur","vert");m.addProperty("x",i);m.addProperty("y",64);m.addProperty("z",-i);machines.add(m);}
  ecran.add("machines",machines);
  var conversation=new JsonArray();
  for(int i=0;i<12;i++){var m=new JsonObject();m.addProperty("de",i%2==0?"toi":"claude");m.addProperty("texte","Message "+i+" : comment faire un Basic Bender avec 4 Iron Plate et un circuit ?");conversation.add(m);}
  ecran.add("conversation",conversation);
  boolean premier=true;
  for(int[] taille:new int[][]{{320,240},{480,270},{640,360}}){
   int w=taille[0],h=taille[1];String cas=w+"x"+h;
   mc.level=new net.minecraft.world.level.Level();
   var s=new EcranAssistant();mc.screen=s;s.init(mc,w,h);
   List<BoutonTheme> onglets=new ArrayList<>();for(String n:ONGLETS)onglets.add(bouton(s,n));
   render(s);
   if(premier)assert onglets.get(0).choisi():"Recette is the tab opened first";
   premier=false;
   for(int i=0;i<ONGLETS.length;i++){var o=onglets.get(i);
    assert o.genre()==Theme.Genre.ONGLET&&o.getY()==onglets.get(0).getY()&&o.getHeight()==Theme.BOUTON:cas+" tab "+ONGLETS[i];
    if(i>0)assert o.getX()>=onglets.get(i-1).getX()+onglets.get(i-1).getWidth():cas+" tabs overlap";}
   var champ=question(s);var envoyer=bouton(s,"Envoyer");
   assert envoyer.genre()==Theme.Genre.PRINCIPAL&&champ.getY()-1==envoyer.getY()&&champ.getHeight()+2==envoyer.getHeight():cas+": question bar and Envoyer share one height";
   int ligneStatut=envoyer.getY()-Theme.ECART-Theme.BOUTON;
   assert champ.isFocused():cas+": running assistant: the question field has the focus";
   render(s);assert ecrit("Une question")==null:cas+": no hint over a focused field";
   champ.setFocused(false);render(s);indice(champ,"Une question",cas+" hint");champ.setFocused(true);
   for(int i=0;i<ONGLETS.length;i++){
    onglets.get(i).onPress();render(s);String onglet=cas+" "+ONGLETS[i];
    for(int k=0;k<ONGLETS.length;k++)assert onglets.get(k).choisi()==(k==i)&&onglets.get(k).active:onglet+": open tab underlined, every tab clickable";
    for(String n:ONGLETS)assert GuiGraphics.textes.contains(n):onglet+": tab label cut "+n;
    dedans(s,onglet);
    int[] statut=ecrit("●");boolean local=i==0||i==3;
    assert (statut==null)==local:onglet+": status row only on the assistant tabs";
    if(!local){int[] texte=ecrit("Codex");assert texte!=null&&texte[2]>0&&texte[1]==ligneStatut+4&&texte[0]+texte[2]<=w-18:onglet+": status text "+Arrays.toString(texte);}
    int[] zone=i==0?OngletRecette.zone:i==3?OngletFilons.zone:null;
    if(zone!=null)assert zone[0]>=20&&zone[0]+zone[2]<=w-18&&zone[1]>=onglets.get(0).getY()+Theme.BOUTON+Theme.ECART&&zone[3]<=champ.getY()-1-Theme.ECART:onglet+": content area "+Arrays.toString(zone);
   }
   // Stopped assistant: red status and a themed Relancer on the assistant tabs, nothing on Recette/Filons.
   Pont.actif=false;
   onglets.get(1).onPress();render(s);var relancer=bouton(s,"Relancer l’assistant");
   int[] arret=ecrit("Assistant arrêté");
   assert relancer.visible&&arret!=null&&arret[2]>0&&arret[0]+arret[2]<=relancer.getX()-Theme.ECART:cas+": stopped status beside Relancer";
   dedans(s,cas+" stopped");
   onglets.get(0).onPress();render(s);
   assert relancer.visible&&ecrit("Assistant arrêté")!=null&&OngletRecette.zone[3]<=ligneStatut-Theme.ECART:cas+": stopped assistant shown on Recette too";
   dedans(s,cas+" stopped Recette");
   onglets.get(3).onPress();render(s);assert relancer.visible&&ecrit("Assistant arrêté")!=null:cas+": and on Filons";
   Pont.actif=true;onglets.get(0).onPress();render(s);
   assert !relancer.visible&&ecrit("●")==null&&OngletRecette.zone[3]==champ.getY()-1-Theme.ECART:cas+": running assistant: Recette keeps its full height";
   // Opened while the assistant is stopped: Recette shows the status and Relancer, the field
   // keeps no focus so its grey hint says the question cannot leave.
   Pont.actif=false;var arretee=new EcranAssistant();mc.screen=arretee;arretee.init(mc,w,h);
   bouton(arretee,"Recette").onPress();render(arretee);var champArret=question(arretee);
   assert !champArret.isFocused()&&bouton(arretee,"Relancer l’assistant").visible&&ecrit("Assistant arrêté")!=null:cas+": stopped at opening";
   indice(champArret,"L’assistant est arrêté",cas+" stopped hint");
   if(w==320)assert GuiGraphics.textes.stream().anyMatch(t->t.startsWith("L’assistant est arrêté")&&t.endsWith(Theme.POINTS)):"long hint cut at 320";
   dedans(arretee,cas+" stopped at opening");
   Pont.actif=true;mc.screen=s;render(s);
   // Update banner: themed, Masquer at the standard height, the content starts below it.
   ecran.addProperty("mise_a_jour","Mise à jour prête : relance l’assistant pour l’installer, puis Minecraft pour le mod.");ecran.addProperty("mise_a_jour_id","maj-"+w);
   render(s);var masquer=bouton(s,"Masquer");
   assert masquer.visible&&ecrit("Mise à jour")!=null&&OngletRecette.zone[1]>=masquer.getY()+masquer.getHeight()+Theme.ECART:cas+": banner above the content";
   dedans(s,cas+" banner");
   masquer.onPress();render(s);assert !masquer.visible&&OngletRecette.zone[1]<masquer.getY()+Theme.BOUTON:cas+": hidden banner frees its row";
   // Réglages: each toggle is a theme button drawn in the scrolled list; a click changes the setting.
   onglets.get(4).onPress();render(s);
   assert ecrit("Objectif suivant")==null&&ecrit("Surbrillance des besoins")==null:cas+": retired settings from an old assistant stay hidden";
   assert GuiGraphics.textes.contains("✘ Désactivé")&&GuiGraphics.textes.contains("✔ Activé"):cas+": toggles drawn";
   int avantSac=Pont.envois.size();int[] sac=interrupteur("Backpacks","✔ Activé");
   assert sac!=null:cas+": backpack option visible and on by default";
   s.mouseClicked(sac[0]+2,sac[1]+2,0);render(s);
   sac=interrupteur("Backpacks","✘ Désactivé");
   assert !SacsFabrication.actif()&&sac!=null&&Pont.envois.size()==avantSac:cas+": backpack option applies locally";
   s.mouseClicked(sac[0]+2,sac[1]+2,0);render(s);
   assert SacsFabrication.actif()&&Pont.envois.size()==avantSac:cas+": backpack option can be reenabled";
   Pont.actif=false;render(s);
   bouton(s,"Indicateurs visuels…").onPress();
   var sous=(EcranIndicateurs)mc.screen;sous.init(mc,w,h);
   var preference=java.nio.file.Path.of(System.getProperty("test.config"),"assistantia-drawers-pleins.txt");
   for(var opt:ReglagesVisuels.Option.values()){
    var widget=sous.widgets.stream().map(v->(BoutonTheme)v).filter(v->v.getMessage().getString().endsWith(" "+opt.nom)).findFirst().orElseThrow();
    for(int k=0;k<14&&!widget.visible;k++)sous.mouseScrolled(w/2,h/2,-1);
    assert widget.visible:opt.nom;
    boolean avantOption=opt.active();
    sous.mouseClicked(widget.getX()+2,widget.getY()+2,0);
    assert opt.active()!=avantOption;
    if(opt==ReglagesVisuels.Option.DRAWERS)assert java.nio.file.Files.readString(preference).equals("false");
    sous.mouseClicked(widget.getX()+2,widget.getY()+2,0);
    assert opt.active()==avantOption;
   }
   assert Pont.envois.size()==avantSac;
   sous.onClose();assert mc.screen==s;
   for(String choix:new String[]{"10 s","20 s","30 s","Ne pas afficher","5 s"}) {
    render(s);bouton(s,"Bulle · "+choix).onPress();
   }
   render(s);
   int[] vol=interrupteur("Vol au changement","✔ Activé");
   for(int k=0;k<4&&(vol==null||vol[1]+2>=ligneStatut-Theme.ECART);k++){
    s.mouseScrolled(w/2,h/2,-1);render(s);vol=interrupteur("Vol au changement","✔ Activé");}
   assert vol!=null&&VolParDimension.actif():cas+": flight option defaults on";
   s.mouseClicked(vol[0]+2,vol[1]+2,0);render(s);
   var preferenceVol=preference.resolveSibling("assistantia-vol-dimension.txt");
   assert !VolParDimension.actif()&&java.nio.file.Files.readString(preferenceVol).equals("false")
       &&Pont.envois.size()==avantSac:cas+": flight option works without the assistant";
   vol=interrupteur("Vol au changement","✘ Désactivé");assert vol!=null;
   s.mouseClicked(vol[0]+2,vol[1]+2,0);render(s);
   assert VolParDimension.actif()&&java.nio.file.Files.readString(preferenceVol).equals("true");
   Pont.actif=true;
   s.mouseScrolled(w/2,h/2,-1);render(s);
   int[] voix=interrupteur("Lecture à voix","✘ Désactivé");
   for(int k=0;k<4&&(voix==null||voix[1]+2>=ligneStatut-Theme.ECART);k++){
    s.mouseScrolled(w/2,h/2,-1);render(s);voix=interrupteur("Lecture à voix","✘ Désactivé");}
   assert GuiGraphics.textes.stream().anyMatch(t->t.startsWith("Les réponses")):cas+": description drawn";
   assert voix!=null:cas+": voice toggle visible";
   int avant=Pont.envois.size();s.mouseClicked(voix[0]+2,voix[1]+2,0);
   assert Pont.envois.size()==avant+1&&Pont.texte(Pont.envois.get(avant),"cle").equals("voix")&&Pont.vrai(Pont.envois.get(avant),"valeur"):cas+": toggle click sends the setting";
   s.mouseClicked(voix[0]+2,voix[1]+2,0);render(s);
   assert Pont.envois.size()==avant+1&&ecrit("Réglage en attente")!=null:cas+": single request with a visible pending status";
   assert interrupteur("Lecture à voix","✘ Désactivé")!=null:cas+": still displays the applied value";
   voixPubliee.addProperty("valeur",true);render(s);
   assert interrupteur("Lecture à voix","✔ Activé")!=null&&ecrit("Réglage en attente")==null:cas+": published value completes the request";
   voixPubliee.addProperty("valeur",false);render(s);
   // Discussion: scrolling up shows « Derniers messages », a theme button inside the view.
   onglets.get(2).onPress();render(s);
   assert !bouton(s,"Derniers messages ↓").visible:cas+": follows the last message";
   s.mouseScrolled(w/2,h/2,10);render(s);
   assert bouton(s,"Derniers messages ↓").visible:cas+": scrolled up";
   dedans(s,cas+" discussion scrolled");
   var derniers=bouton(s,"Derniers messages ↓");int[] dessous=null;
   for(int k=0;k<120&&dessous==null&&derniers.visible;k++){
    for(int i=0;i<GuiGraphics.textes.size();i++){int[] t=GuiGraphics.positions.get(i);
     if(GuiGraphics.textes.get(i).equals("Copier")&&t[0]<derniers.getX()+derniers.getWidth()&&t[0]+t[2]>derniers.getX()&&t[1]<derniers.getY()+derniers.getHeight()&&t[1]+9>derniers.getY())dessous=t;}
    if(dessous==null){s.mouseScrolled(w/2,h/2,-1.0/33);render(s);}}
   assert dessous!=null&&derniers.visible:cas+": a Copier label lies under the button";
   int cx=(Math.max(dessous[0],derniers.getX())+Math.min(dessous[0]+dessous[2],derniers.getX()+derniers.getWidth()))/2;
   int cy=(Math.max(dessous[1],derniers.getY())+Math.min(dessous[1]+9,derniers.getY()+derniers.getHeight()))/2;
   s.mouseClicked(cx,cy,0);render(s);
   assert mc.keyboardHandler.copie.isEmpty()&&!derniers.visible:cas+": the button wins over the card under it";
   // Base: machines in cards, the list scrolls with the wheel.
   onglets.get(1).onPress();render(s);
   assert GuiGraphics.textes.stream().anyMatch(t->t.startsWith("20 machines · 12 coffres")):cas+": summary line";
   assert GuiGraphics.textes.stream().anyMatch(t->t.contains("Machine 00"))&&GuiGraphics.textes.stream().noneMatch(t->t.contains("Machine 19")):cas+": last machine below the list";
   for(int k=0;k<40;k++)s.mouseScrolled(w/2,h/2,-1);render(s);
   assert GuiGraphics.textes.stream().anyMatch(t->t.contains("Machine 19"))&&GuiGraphics.textes.stream().noneMatch(t->t.contains("Machine 00")):cas+": scrolled to the last machine";
   for(int k=0;k<40;k++)s.mouseScrolled(w/2,h/2,1);
  }
  mc.level=new net.minecraft.world.level.Level();
  var echec=new EcranAssistant();echec.init(mc,640,360);bouton(echec,"Réglages").onPress();render(echec);
  int[] voix=interrupteur("Lecture à voix","✘ Désactivé");
  assert voix!=null:"voice visible before injected failure";
  Pont.envoiPossible=false;
  int avant=Pont.envois.size();int tentatives=Pont.tentatives;
  echec.mouseClicked(voix[0]+2,voix[1]+2,0);echec.mouseClicked(voix[0]+2,voix[1]+2,0);render(echec);
  assert Pont.envois.size()==avant&&Pont.tentatives==tentatives+1:"failed write and double click submit no extra request";
  assert ecrit("Envoi du réglage impossible")!=null&&interrupteur("Lecture à voix","✘ Désactivé")!=null;
  Pont.envoiPossible=true;mc.level=new net.minecraft.world.level.Level();render(echec);
  echec.mouseClicked(voix[0]+2,voix[1]+2,0);
  var requete=Pont.envois.get(avant);
  accuse(ecran,requete.get("n").getAsLong(),Pont.texte(requete,"requete"),"refusee");
  render(echec);
  assert ecrit("Réglage refusé")!=null&&interrupteur("Lecture à voix","✘ Désactivé")!=null;
  var saisie=question(echec);saisie.setFocused(true);saisie.setValue("Brouillon en cours");
  assert !echec.keyPressed(265,0,0)&&saisie.getValue().equals("Brouillon en cours");
  bouton(echec,"Discussion").onPress();render(echec);
  assert echec.keyPressed(265,0,0)&&saisie.getValue().startsWith("Message 10"):"fallback for older assistant";
  assert echec.keyPressed(264,0,0)&&saisie.getValue().equals("Brouillon en cours");
  var questions=new JsonArray();for(int i=0;i<60;i++)questions.add("Question "+i);
  ecran.add("questions_recentes",questions);render(echec);
  int envois=Pont.envois.size();
  assert echec.keyPressed(265,0,0)&&saisie.getValue().equals("Question 59");
  for(int i=0;i<60;i++)assert echec.keyPressed(265,0,0);
  assert saisie.getValue().equals("Question 10"):"only the last 50 questions";
  questions=new JsonArray();questions.add("Nouvelle question vocale");
  ecran.add("questions_recentes",questions);render(echec);
  assert echec.keyPressed(264,0,0)&&saisie.getValue().equals("Question 11"):"stable position after refresh";
  for(int i=0;i<60;i++)assert echec.keyPressed(264,0,0);
  assert saisie.getValue().equals("Brouillon en cours");
  assert echec.keyPressed(265,0,0)&&saisie.getValue().equals("Nouvelle question vocale");
  assert Pont.envois.size()==envois:"recalling a message never sends it";
  echec.keyPressed(257,0,0);render(echec);
  assert Pont.envois.size()==envois+1&&saisie.getValue().equals("Nouvelle question vocale");
  assert echec.keyPressed(264,0,0)&&saisie.getValue().equals("Nouvelle question vocale"):"no recall while awaiting acknowledgement";
  requete=Pont.envois.get(envois);
  ecran.add("question_recue",accuse(ecran,requete.get("n").getAsLong(),Pont.texte(requete,"requete"),"acceptee"));render(echec);
  assert echec.keyPressed(264,0,0)&&saisie.getValue().isEmpty():"accepted send resets the draft";
  ReglageDrawers.regler(false);
  mc.screen=null;
  vol(mc);
  System.out.println("PASS dashboard layout");
 }
}
"""


class DashboardLayoutTests(unittest.TestCase):
    def test_tabs_status_question_bar_and_lists_fit_small_screens(self):
        home = Path(os.environ.get("JAVA_HOME", "/nonexistent"))
        javac = str(home / "bin/javac") if (home / "bin/javac").exists() else shutil.which("javac")
        java = str(home / "bin/java") if (home / "bin/java").exists() else shutil.which("java")
        gson = next((Path.home() / ".gradle/caches").glob("**/gson-2.10.1.jar"), None)
        if not javac or not java or gson is None:
            self.skipTest("JDK 17 and cached Gson required")
        with tempfile.TemporaryDirectory() as temporary, tempfile.TemporaryDirectory() as config:
            directory = Path(temporary)
            sources = []
            for name, body in STUBS.items():
                package = name.rsplit(".", 1)[0]
                path = directory / (name.replace(".", "/") + ".java")
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(f"package {package};\n{body}", encoding="utf-8")
                sources.append(str(path))
            harness = directory / "DashboardLayoutTest.java"
            harness.write_text(HARNESS, encoding="utf-8")
            sources.append(str(harness))
            for name in (
                "Theme",
                "BoutonTheme",
                "ChampTheme",
                "BarreDefilement",
                "DispositionCoffre",
                "EcranAssistant",
                "OngletBase",
                "OngletDiscussion",
                "EtatDiscussion",
                "EtatReglages",
                "ReglageDrawers",
                "ReglagesVisuels",
                "EcranIndicateurs",
                "VolParDimension",
                "AvisMiseAJour",
                "GroupesMachines",
            ):
                sources.append(str(ROOT / f"mod/src/main/java/fr/assistantia/{name}.java"))
            classpath = str(directory) + os.pathsep + str(gson)
            compiled = subprocess.run(
                [javac, "-encoding", "UTF-8", "-cp", classpath, "-d", str(directory), *sources],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=120,
            )
            self.assertEqual(compiled.returncode, 0, compiled.stdout + compiled.stderr)
            command = [
                java,
                "-ea",
                "-Dfile.encoding=UTF-8",
                "-Dstdout.encoding=UTF-8",
                f"-Dtest.config={config}",
                "-cp",
                classpath,
                "fr.assistantia.DashboardLayoutTest",
            ]
            result = subprocess.run(
                command,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=60,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("PASS dashboard layout", result.stdout)
            result = subprocess.run(
                [*command, "drawers-disabled"], capture_output=True, text=True, timeout=10
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            result = subprocess.run(
                [*command, "vol-disabled"], capture_output=True, text=True, timeout=10
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            (Path(config) / "assistantia-vol-dimension.txt").unlink()
            result = subprocess.run(
                [*command, "vol-default"], capture_output=True, text=True, timeout=10
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
