"""Contrat du collecteur Forge solo, avec des clés AE2 synthétiques et sans démarrer le jeu."""

from tests.test_change_only_exports import JAVA, ROOT, JavaContract


class PatternsSoloTests(JavaContract):
    def test_solo_grids_include_16_authorized_access_points_without_loading_chunks(self):
        source = (JAVA / "PatternsMe.java").read_text(encoding="utf-8")
        fixture = (ROOT / "tests/java/fr/assistantia/PatternsGrillesTest.java").read_text(
            encoding="utf-8"
        )
        sections = [
            ("static final int RAYON_CHUNKS", "static final int PROVIDERS_MAX"),
            ("private record Lieu(", "/** Réseaux ME proches, providers"),
            ("private static Object grilleExposee(", "/**"),
            ("private static Recherche grillesProches(", "/**"),
            (
                "private static boolean groupeAccessible(",
                "private static JsonObject decrireProvider(",
            ),
        ]
        methods = "\n".join(
            source[source.index(a) : source.index(b, source.index(a))] for a, b in sections
        )
        output = self.compile_and_run(
            {},
            [],
            "fr.assistantia.PatternsGrillesTest",
            [("PatternsGrillesTest.java", fixture.replace("// GRILLES", methods))],
        )
        self.assertIn("PASS accès ME", output)

    def test_patterns_refresh_with_screen_and_busy_cpu(self):
        source = (JAVA / "PatternsMe.java").read_text(encoding="utf-8")
        fixture = (ROOT / "tests/java/fr/assistantia/PatternsCadenceTest.java").read_text(
            encoding="utf-8"
        )
        sections = [
            ("static final long PERIODE_MS", "private PatternsMe()"),
            ("public static void demander(", "private static void lireEnSolo("),
            ("public static CompoundTag demande()", "public static String erreur()"),
            ("public static boolean transmettre(", "private static String dimensionActuelle("),
            ("static boolean publier(", "static void nommer("),
            ("private static JsonArray tableau(", "private static String texte("),
        ]
        methods = "\n".join(source[source.index(a) : source.index(b)] for a, b in sections)
        code = fixture.replace("// CADENCE", methods.replace("System.currentTimeMillis()", "clock"))
        output = self.compile_and_run(
            {}, [], "fr.assistantia.PatternsCadenceTest", [("PatternsCadenceTest.java", code)]
        )
        self.assertIn("PASS cadence ME", output)

    def test_patterns_solo(self):
        source = (JAVA / "PatternsMe.java").read_text(encoding="utf-8")
        fixture = (ROOT / "tests/java/fr/assistantia/PatternsSoloTest.java").read_text(
            encoding="utf-8"
        )

        # Compiler les blocs réels de Lecture avec les seules signatures AE2 utiles au test.
        def bloc(debut, fin):
            start = source.index(debut)
            return source[start : source.index(fin, start)]

        production = "\n".join(
            (
                bloc("static final int PROVIDERS_MAX", "private static CompoundTag enAttente"),
                bloc("private static final class Rejet", "private static Api api()"),
                bloc("private static String id(Api a,", "        /**"),
                bloc("private static Object grilleExposee(", "        /**"),
            )
        )
        output = self.compile_and_run(
            {},
            [],
            "fr.assistantia.PatternsSoloTest",
            [("PatternsSoloTest.java", fixture.replace("// COLLECTEUR_SOLO", production))],
        )
        self.assertEqual(
            output.splitlines(),
            ["PASS grilles", "PASS rejets", "PASS stock", "PASS limites", "PASS taille"],
        )
