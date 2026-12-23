"""Contrat du collecteur Forge solo, avec des clés AE2 synthétiques et sans démarrer le jeu."""

from tests.test_change_only_exports import JAVA, ROOT, JavaContract


class PatternsSoloTests(JavaContract):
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
