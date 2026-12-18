"""Relevé des patterns AE2 du script serveur, exécuté hors jeu sur des simulations KubeJS et AE2."""

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from monifactory_assistant.game.patterns import read_survey

ROOT = Path(__file__).resolve().parents[1]


def run(scenario="normal"):
    node = shutil.which("node")
    if not node:
        raise unittest.SkipTest("Node.js requis")
    with tempfile.TemporaryDirectory() as folder:
        out = Path(folder) / "patterns.json"
        result = subprocess.run(
            [
                node,
                str(ROOT / "tests/js/serveur_patterns.js"),
                str(ROOT / "serveur/assistant_ia_serveur.js"),
                str(out),
                scenario,
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=30,
        )
        if result.returncode != 0:
            raise AssertionError(result.stdout + result.stderr)
        return json.loads(out.read_text(encoding="utf-8"))


class ServerPatternsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sent = run()
        cls.frame = cls.sent["trame"]
        cls.patterns = {p["o"][0][0]: p for p in cls.frame["patterns"]}

    def test_survey_reads_providers_and_buffers_of_the_largest_networks_first(self):
        self.assertEqual(self.sent["canal"], "assistant_ia_patterns")
        self.assertEqual(self.frame["v"], 1)
        self.assertEqual(self.frame["n"], 3)
        self.assertEqual(self.frame["dimension"], "minecraft:overworld")
        self.assertEqual(self.frame["erreurs"], [])
        self.assertFalse(self.frame["tronque"])
        self.assertEqual([g["noeuds"] for g in self.frame["reseaux"]], [30, 3])
        self.assertEqual([g["providers"] for g in self.frame["reseaux"]], [2, 0])
        provider, buffer = self.frame["providers"]
        self.assertEqual(provider["p"], [3, 64, 2])
        self.assertEqual(provider["b"], "ae2:pattern_provider")
        self.assertEqual(provider["m"], "gtceu:lv_macerator")
        self.assertEqual(provider["nom"], "LV Macerator")
        self.assertEqual(provider["prio"], 5)
        self.assertEqual(buffer["b"], "gtceu:me_pattern_buffer")
        self.assertEqual(buffer["m"], "gtceu:large_chemical_reactor")
        # Le provider de la zone protégée n'est ni lu ni décrit.
        self.assertEqual(self.frame["masques"], 1)
        # Réparti sur plusieurs ticks.
        self.assertGreater(self.sent["tours"], 1)

    def test_patterns_keep_inputs_amounts_me_stock_and_their_providers(self):
        self.assertEqual(len(self.frame["patterns"]), 3)
        crushed = self.patterns["gtceu:crushed_iron_ore"]
        self.assertEqual(crushed["d"], "ae2:processing_pattern")
        self.assertEqual(
            crushed["i"], [[["minecraft:iron_ore", "minecraft:deepslate_iron_ore"], 1, 70]]
        )
        # Le même pattern encodé deux fois est gardé une fois, avec ses deux providers.
        self.assertEqual(crushed["pv"], [0, 1])
        stick = self.patterns["minecraft:stick"]
        self.assertEqual(stick["r"], "minecraft:stick")
        self.assertEqual(len(stick["i"][0][0]), 6)
        self.assertEqual(stick["i"][0][1:], [2, 12])
        self.assertEqual(stick["o"], [["minecraft:stick", 4]])
        acid = self.patterns["gtceu:sulfuric_acid"]
        self.assertEqual(acid["i"][1], [["minecraft:water"], 1000, 64000])
        self.assertEqual(acid["pv"], [1])
        self.assertEqual(sorted(self.frame["fluides"]), ["gtceu:sulfuric_acid", "minecraft:water"])

    def test_stock_keeps_pattern_items_and_large_stocks_only(self):
        stock = self.frame["reseaux"][0]["stock"]
        self.assertEqual(stock["minecraft:iron_ore"], 40)
        self.assertEqual(stock["minecraft:water"], 64000)
        self.assertEqual(stock["minecraft:cobblestone"], 5000)
        self.assertNotIn("minecraft:dirt", stock)
        self.assertFalse(self.frame["stock_partiel"])

    def test_frame_is_read_by_the_assistant(self):
        frame = dict(self.frame, recu=self.frame["t"])
        survey = read_survey(frame, now_ms=self.frame["t"] + 5000)
        self.assertIsNotNone(survey)
        self.assertEqual(len(survey.patterns), 3)
        self.assertEqual(survey.age_s, 5)
        self.assertEqual(survey.stock["minecraft:cobblestone"], 5000)
        kinds = sorted(p.kind for p in survey.patterns)
        self.assertEqual(kinds, ["crafting", "processing", "processing"])

    def test_cached_items_never_sum_different_units_or_tagged_variants(self):
        frame = run("ambigus")["trame"]
        self.assertEqual(frame["version_serveur"], 15)
        for grid in frame["reseaux"]:
            self.assertEqual(set(grid["stock_ambigu"]), {"test:commun", "test:nbt"})
            self.assertNotIn("test:commun", grid["stock"])
            self.assertNotIn("test:nbt", grid["stock"])
            self.assertEqual(grid["stock"]["minecraft:iron_ore"], 40)
            self.assertEqual(set(grid["stock_fluides"]), {"minecraft:water", "test:fluide"})
            self.assertEqual(grid["stock"]["test:fluide"], 5000)

    def test_nothing_is_sent_without_network_or_from_another_dimension(self):
        self.assertEqual(run("vide")["envois"], 0)
        self.assertEqual(run("autre-dimension")["envois"], 0)
        self.assertEqual(run("reconnexion")["envois"], 0)

    def test_world_owner_and_loaded_chunk_permissions_gate_grid_discovery(self):
        self.assertEqual(self.sent["accesRefuses"], 0)
        self.assertTrue(all(g["node_authorized"] for g in self.frame["reseaux"]))
        self.assertEqual(run("retrait")["envois"], 0)

    def test_cpu_needs_all_blocks_loaded_and_authorized(self):
        principal, small = self.frame["reseaux"]
        (cpu,) = principal["cpus"]
        self.assertEqual(cpu["p"], [6, 64, 2])
        self.assertTrue(cpu["active"] and cpu["busy"])
        self.assertEqual((cpu["bytes"], cpu["coprocessors"]), (4096, 2))
        self.assertEqual(
            cpu["job"],
            {"id": "minecraft:stick", "amount": 4, "total": 32, "progress": 10, "elapsed_ms": 1350},
        )
        self.assertLessEqual(self.frame["debut"], cpu["sample_ms"])
        self.assertLessEqual(cpu["sample_ms"], self.frame["t"])
        self.assertTrue(principal["cpus_partial"])
        self.assertNotIn("cpus", small)
        self.assertTrue(small["cpus_partial"])


if __name__ == "__main__":
    unittest.main()
