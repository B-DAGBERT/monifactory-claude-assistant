package fr.assistantia;

import com.mojang.logging.LogUtils;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Properties;
import net.minecraftforge.fml.loading.FMLPaths;

final class ReglagesVisuels {
    enum Option {
        DRAWERS(
                "Stockage",
                "Drawers pleins",
                "À pleine capacité, croix rouge ou croix jaune-orange entourée avec le Void Upgrade."),
        COFFRES(
                "Stockage",
                "Chests et Barrels pleins",
                "Croix rouge lorsque toutes les cases de Sophisticated Storage sont pleines."),
        PRODUCTION(
                "Énergie",
                "Production des générateurs",
                "Ampères moyens livrés au réseau entre deux mesures."),
        ENTREE(
                "Énergie",
                "Entrée max des multiblocs",
                "Capacité des Energy Input Hatches du multibloc formé, par tier."),
        AE2(
                "Réseaux",
                "Canaux AE2",
                "+8/16 indique 8 canaux encore libres ici, en tenant compte du réseau en amont."),
        CABLES(
                "Réseaux",
                "Ampérage des câbles GregTech",
                "Ampères moyens et limite au centre de chaque bloc de câble."),
        BATTERIE(
                "Alertes",
                "Manque d’énergie",
                "Triangle avec batterie sur la machine ou son Controller."),
        SORTIE(
                "Alertes",
                "Sortie bloquée",
                "Triangle avec Chest et flèche lorsque les produits ne peuvent plus sortir.");
        final String groupe, nom, description;

        Option(String groupe, String nom, String description) {
            this.groupe = groupe;
            this.nom = nom;
            this.description = description;
        }

        boolean active() {
            return this == DRAWERS
                    ? ReglageDrawers.actif()
                    : Boolean.parseBoolean(valeurs.getProperty(name()));
        }

        void basculer() {
            if (this == DRAWERS) ReglageDrawers.regler(!active());
            else enregistrer(name(), Boolean.toString(!active()));
        }
    }

    private static final Path fichier =
            FMLPaths.CONFIGDIR.get().resolve("assistantia-indicateurs.properties");
    private static final Properties valeurs = new Properties();
    private static final int[] DUREES = {5, 10, 20, 30, 0};

    static {
        if (Files.isRegularFile(fichier)) {
            try (var lecteur = Files.newBufferedReader(fichier)) {
                valeurs.load(lecteur);
            } catch (IOException | IllegalArgumentException e) {
                LogUtils.getLogger().warn("Lecture des préférences des indicateurs", e);
            }
        }
    }

    static int duree() {
        String choix = valeurs.getProperty("bulle", "10");
        for (int duree : DUREES) if (Integer.toString(duree).equals(choix)) return duree;
        return 10;
    }

    static String choixBulle() {
        return duree() == 0 ? "Ne pas afficher" : duree() + " s";
    }

    static void dureeSuivante() {
        int actuelle = duree();
        for (int i = 0; i < DUREES.length; i++)
            if (DUREES[i] == actuelle) {
                enregistrer("bulle", Integer.toString(DUREES[(i + 1) % DUREES.length]));
                return;
            }
    }

    private static void enregistrer(String cle, String valeur) {
        valeurs.setProperty(cle, valeur);
        var texte = new java.io.StringWriter();
        try {
            valeurs.store(texte, null);
        } catch (IOException impossible) {
            throw new IllegalStateException(impossible);
        }
        Ecritures.publier(fichier, Ecritures.texte(texte.toString()).persistant());
    }

    private ReglagesVisuels() {}
}
