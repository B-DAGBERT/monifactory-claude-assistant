"""Terminal AE2 : même panneau que la Collecte, utilisable d'un simple clic."""

import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JAVA = ROOT / "mod/src/main/java/fr/assistantia"


def source(chemin):
    return (JAVA / f"{chemin}.java").read_text(encoding="utf-8")


def corps(texte, signature):
    debut = texte.index(signature)
    fin = texte.index("{", debut)
    profondeur = 1
    while profondeur:
        fin += 1
        profondeur += (texte[fin] == "{") - (texte[fin] == "}")
    return texte[debut : fin + 1]


class MeTerminalPanelTests(unittest.TestCase):
    def setUp(self):
        self.terminal = source("compat/emi/TerminalMe")

    def test_single_click_keeps_its_release_away_from_the_terminal(self):
        # Player report: the button only worked while held. Released over the terminal, the
        # click put down or threw the stack that the withdrawal held on the cursor.
        clic = corps(self.terminal, "public static void clic(ScreenEvent.MouseButtonPressed.Pre")
        self.assertIn("RelachementSouris.consommer(event);", clic)
        self.assertIn("priority = EventPriority.HIGHEST", self.terminal)
        self.assertIn('terminer("Retrait ME arrêté.")', clic)
        self.assertIn('terminer("Retrait ME interrompu.")', clic)
        self.assertNotIn("BoutonTheme", self.terminal)
        self.assertNotIn("event.addListener", self.terminal)

    def test_panel_matches_the_chest_collecte(self):
        self.assertIn("DispositionCoffre.calculer(", self.terminal)
        self.assertIn("PanneauAssistant.fond(", self.terminal)
        self.assertIn("PanneauAssistant.titre(", self.terminal)
        self.assertIn('NOM = "Réseau ME"', self.terminal)
        for libelle in ('PRENDRE = "Prendre"', 'TOUT = "Tout"', 'ARRETER = "Arrêter"'):
            self.assertIn(libelle, self.terminal)
        rendu = corps(self.terminal, "public static void rendu(ScreenEvent.Render.Post")
        self.assertIn("Theme.Genre.PRINCIPAL", rendu)
        self.assertIn("Theme.Genre.DANGER", rendu)
        zone = corps(self.terminal, "static void zoneEmi(")
        self.assertIn("d.cadre()", zone)

    def test_ligne_me_affiche_le_stock_et_explique_un_retrait_suspendu(self):
        rendu = corps(self.terminal, "public static void rendu(ScreenEvent.Render.Post")
        self.assertIn("vue.stock(lot.serial())", rendu)
        self.assertIn("vue.aVerifier().contains(lot.serial())", rendu)
        self.assertIn('"?"', rendu)
        self.assertIn(" en stock dans le réseau ME", rendu)
        self.assertIn("Retrait manuel dans le terminal AE2", rendu)

    def test_click_reads_the_terminal_again_and_can_take_one_item(self):
        lancer = corps(self.terminal, "private static void lancer(")
        self.assertIn("actualiser(true);", lancer)
        self.assertIn("selection == null", lancer)
        self.assertIn("l.serial() == selection", lancer)
        self.assertNotIn("clique à nouveau", lancer)
        self.assertLess(lancer.index("actualiser(true)"), lancer.index("receptionCollecte("))

    def test_end_of_withdrawal_refreshes_without_hiding_the_panel(self):
        terminer = corps(self.terminal, "private static void terminer(String texte)")
        self.assertIn("actualiser(true);", terminer)

    def test_panel_allocates_buffer_before_withdrawable_me_entries(self):
        actualiser = corps(self.terminal, "private static void actualiser(boolean complet)")
        self.assertIn("vue.tampon() == revisionTampon", actualiser)
        self.assertIn("StockFabricationEmi.courant(", actualiser)
        self.assertIn(
            "couverture.retraitsReseau(instantane.machines(), instantane.lots())", actualiser
        )
        self.assertIn("stock.get(i)", actualiser)
        self.assertRegex(actualiser, r"entree\.fluide\(\),\s+quantites\[i\]")
        lecture = corps(self.terminal, "private static List<Entree> lire(")
        self.assertIn("entrees(repo, recherche.filtre(), complet || avecFluides)", lecture)
        self.assertIn("ComparaisonEmi.meme(emi, v)", lecture)
        entrees = corps(self.terminal, "private static Collection<?> entrees(")
        self.assertIn("!complet && index != null", entrees)
        self.assertIn("ACCES.entrees().invoke(repo)", entrees)

    def test_crafting_panel_avoids_the_me_panel(self):
        self.assertIn("PanneauAssistant.poser(affiche, disposition.cadre());", self.terminal)
        self.assertIn("PanneauAssistant.occupeeEtPanneau(ecranActuel)", source("AideEcran"))

    def test_retrait_par_piles_attend_le_serveur_et_respecte_le_quota(self):
        home = Path(os.environ.get("JAVA_HOME", "/nonexistent"))
        suffix = ".exe" if os.name == "nt" else ""
        javac, java = (
            str(home / f"bin/{nom}{suffix}")
            if (home / f"bin/{nom}{suffix}").is_file()
            else shutil.which(nom)
            for nom in ("javac", "java")
        )
        if not javac or not java:
            self.skipTest("JDK 17 requis pour le contrat de retrait ME")
        fixture = (ROOT / "tests/java/fr/assistantia/RetraitTerminalMeTest.java").read_text(
            encoding="utf-8"
        )
        # Utiliser la quantité de production avant toute projection en entier pour le plan.
        quantite = re.search(
            r"new Entree\(serial, cle, pile, null, (.+)\)\);", self.terminal
        ).group(1)
        fixture = fixture.replace(
            "/* STOCK_NATIF */ actif.stock", re.sub(r"\bn\b", "actif.stock", quantite)
        )
        debut = self.terminal.index("private static AbstractContainerMenu menu;")
        fin = self.terminal.index("private static boolean erreur;", debut)
        champs = (
            corps(self.terminal, "private record Lot(")
            + corps(self.terminal, "private record Ligne(")
            + corps(self.terminal, "private record Acces(")
            + corps(self.terminal, "private record Vue(")
            + corps(self.terminal, "private record Entree(")
            + self.terminal[debut:fin]
        )
        traitement = "\n".join(
            corps(self.terminal, signature)
            for signature in (
                "private static void avancer(",
                "private static boolean posteARevalider(",
                "private static boolean verifierPrise(",
                "private static void verifierClic(",
                "private static void lancer(",
                "private static void observer(",
                "private static void actualiser(",
                "private static List<Ligne> lignes(",
                "private static boolean memeStock(",
                "private static void retirer(Lot",
                "private static List<PlanRetrait.Stock<ItemStack>> stocks(",
                "private static int volumeRetrait(",
                "private static void clicCase(",
                "private static String bilan(",
                "private static Slot destinationFermee(",
                "public static void confirmer(Object lien, int conteneur, int",
                "public static void confirmer(Object lien, int conteneur, List",
                "private static void attendre(",
                "private static void terminer(",
            )
        )
        suivi = source("compat/emi/SuiviLotsEmi")
        preuve = "\n".join(
            corps(suivi, signature)
            for signature in ("record DepotMe(", "interface ReceptionCollecte ")
        )
        fixture = (
            fixture.replace("// EXTRACTION_CHAMPS", champs)
            .replace("// EXTRACTION_PREUVE", preuve)
            .replace(
                "// EXTRACTION_TRAITEMENT",
                traitement.replace("TerminalMe.class", "RetraitTerminalMeTest.class"),
            )
        )
        entrees = source("compat/emi/EntreesTerminalMe")
        fixture = fixture.replace(
            "// EXTRACTION_LIRE_SERVEUR",
            corps(entrees, "void lire(").replace("void lire(", "void lireNatif(", 1),
        )
        for marque, signature in (
            ("MOUVEMENTS", "private static final class Mouvements"),
            ("IDENTITE_MESURE", "boolean identique(Mesure"),
            ("OBSERVER_SERVEUR", "private Mesure observer("),
            ("RETIRER_SERVEUR", "void retirer("),
        ):
            fixture = fixture.replace("// EXTRACTION_" + marque, corps(entrees, signature))
        with tempfile.TemporaryDirectory() as dossier:
            chemin = Path(dossier) / "RetraitTerminalMeTest.java"
            chemin.write_text(fixture, encoding="utf-8")
            compilation = subprocess.run(
                [javac, "-encoding", "UTF-8", "-d", dossier, str(chemin)],
                capture_output=True,
                encoding="utf-8",
                timeout=30,
            )
            self.assertEqual(compilation.returncode, 0, compilation.stderr)
            for scenario in (
                "quantites",
                "capacites",
                "contexte",
                "confirmation",
                "reception",
                "fermeture",
                "paquets-fermes",
                "livraison-inconnue",
                "livraison-verifiee",
                "retrait-identifie",
                "reappro",
                "reappro-verifie",
                "mesure",
                "plafond",
                "tout-piles-poste",
                "prendre-pile-entamee",
                "prendre-pile-distante",
                "refus-partiel-solde",
                "reponses-distantes",
                "arret-distant",
                "echap-distant",
                "refus-distant",
                "refus-total-distant",
                "place-distante",
                "prendre-redstone-distante",
                "tout-redstone-distante",
            ):
                with self.subTest(scenario=scenario):
                    resultat = subprocess.run(
                        [
                            java,
                            "-ea",
                            "-cp",
                            dossier,
                            "fr.assistantia.RetraitTerminalMeTest",
                            scenario,
                        ],
                        capture_output=True,
                        encoding="utf-8",
                        timeout=15,
                    )
                    self.assertEqual(resultat.returncode, 0, resultat.stdout + resultat.stderr)


if __name__ == "__main__":
    unittest.main()
