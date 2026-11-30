"""Relevé de réseau du script serveur, exécuté hors jeu sur des simulations KubeJS et GregTech."""

import json
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

from monifactory_assistant.game.network import describe_network

ROOT = Path(__file__).resolve().parents[1]
RECIPE = (
    "gtceu:electric_furnace | gtceu:iron_dust => minecraft:iron_ingot"
    " | gtceu:electric_furnace/smelt_iron_dust | 128t 4EU/t"
)


def scan():
    node = shutil.which("node")
    if not node:
        raise unittest.SkipTest("Node.js requis")
    with tempfile.TemporaryDirectory() as folder:
        out = Path(folder) / "reseau.json"
        result = subprocess.run(
            [
                node,
                str(ROOT / "tests/js/serveur_reseau.js"),
                str(ROOT / "serveur/assistant_ia_serveur.js"),
                str(out),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=30,
        )
        if result.returncode != 0:
            raise AssertionError(result.stdout + result.stderr)
        return json.loads(out.read_text(encoding="utf-8"))


class ServerNetworkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sent = scan()
        cls.frame = cls.sent["trame"]
        cls.nodes = {tuple(n["p"]): n for n in cls.frame["noeuds"]}

    def test_scan_follows_connected_pipes_from_the_target_to_both_chests(self):
        self.assertEqual(self.sent["canal"], "assistant_ia_reseau")
        self.assertEqual(self.frame["cible"], [3, 64, 0])
        self.assertFalse(self.frame["tronque"])
        self.assertEqual(self.frame["erreurs"], [])
        self.assertEqual(self.nodes[(1, 64, 0)]["c"], ["west", "east"])
        self.assertEqual(self.nodes[(0, 64, 0)]["o"], [["gtceu:iron_dust", 120]])
        # Le coffre de sortie est atteint par la sortie automatique de la machine.
        self.assertEqual(self.nodes[(4, 64, 0)]["o"], [["minecraft:iron_ingot", 40]])
        self.assertEqual(
            self.frame["props"]["gtceu:tin_small_item_pipe"], {"k": "i", "r": 0.25, "pr": 4096}
        )

    def test_machine_cover_recipe_energy_and_buffers_are_read(self):
        furnace = self.nodes[(3, 64, 0)]
        self.assertEqual(
            (furnace["k"], furnace["tier"], furnace["fa"], furnace["so"]),
            ("m", 1, "north", ["east", True]),
        )
        self.assertEqual(furnace["rc"], "gtceu:electric_furnace/smelt_iron_dust")
        self.assertEqual(furnace["en"], [1200, 16000, 32, 2, 0, 0])
        self.assertEqual(furnace["ei"], [["gtceu:iron_dust", 3]])
        cover = self.nodes[(1, 64, 0)]["cv"][0]
        self.assertEqual(
            (cover["f"], cover["i"], cover["r"], cover["io"]),
            ("west", "gtceu:lv_conveyor_module", 8, "IN"),
        )

    def test_description_gives_the_ai_rates_and_links(self):
        frame = dict(self.frame, recu=time.time() * 1000 - 3000)
        recipes = SimpleNamespace(by_category={"gtceu:electric_furnace": [RECIPE]})
        text = describe_network(frame, recipes)
        self.assertIn("autour du bloc visé gtceu:lv_electric_furnace en 3 64 0", text)
        self.assertIn("0.25 stack/s = 16 objets/s", text)
        self.assertIn("débit réglé 8 objets/s", text)
        self.assertIn("consomme 0.312/s gtceu:iron_dust", text)
        self.assertIn("sortie objets face est vers #3 (auto-output ACTIF)", text)
        self.assertIn("relie #2 (face est), #1 (face ouest)", text)
        # Un relevé de plus de 3 minutes n’est plus décrit.
        self.assertEqual(describe_network(dict(frame, recu=time.time() * 1000 - 200_000)), "")


if __name__ == "__main__":
    unittest.main()
