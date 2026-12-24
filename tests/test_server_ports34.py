"""Contrats des parts AE2 par face. Node simule l'hôte sans lancer Minecraft."""

import json
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class ServerPortTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        node = shutil.which("node")
        if not node:
            raise unittest.SkipTest("Node.js requis")
        cls.samples = json.loads(
            subprocess.check_output(
                [
                    node,
                    str(ROOT / "tests/js/serveur_ports34.js"),
                    str(ROOT / "serveur/assistant_ia_serveur.js"),
                ],
                encoding="utf-8",
                timeout=15,
            )
        )

    def test_only_simulate_a_reserved_key_on_the_target_face_for_a_pending_recipe(self):
        sample = self.samples["provider"]
        port = sample["ports"][0]
        self.assertEqual(port["face"], "down")
        self.assertEqual(port["target"]["p"], [1, 1, 3])
        self.assertEqual(port["accepts"], {"item": True, "fluid": False})
        self.assertEqual(port["probes"], [{"item": "test:iron", "unit": "item", "accepted": True}])
        self.assertTrue(port["config"]["send_pending"])
        self.assertEqual(port["contents"][0]["amount"], 1)
        self.assertEqual(
            [x for x in sample["calls"] if x[0] != "target"],
            [
                ["ITEM_HANDLER", "up"],
                ["FLUID_HANDLER", "up"],
                ["adapter", True, 1, "up", True],
                ["test:iron", 1, "SIMULATE"],
            ],
        )
        fluid = self.samples["fluid"]
        self.assertIn(["test:gas", 1, "SIMULATE"], fluid["calls"])
        self.assertEqual(
            fluid["ports"][0]["probes"][-1], {"item": "test:gas", "unit": "mB", "accepted": False}
        )
        self.assertNotIn("accepts", self.samples["broken"]["ports"][0])

    def test_do_not_simulate_network_storage_or_infer_failure_without_adapter(self):
        for name in ("linked", "noAdapter"):
            self.assertNotIn("probes", self.samples[name]["ports"][0])
            self.assertFalse(any(c[0].startswith("test:") for c in self.samples[name]["calls"]))
        self.assertNotIn("adapter", [c[0] for c in self.samples["linked"]["calls"]])

    def test_exclude_inaccessible_targets_before_reading_them_and_recheck(self):
        self.assertEqual(self.samples["wrong"]["ports"], [])
        self.assertTrue(self.samples["wrong"]["partial"])
        for name in ("denied", "hidden"):
            sample = self.samples[name]
            self.assertTrue(sample["partial"])
            self.assertNotIn("target", sample["ports"][0])
            self.assertNotIn("accepts", sample["ports"][0])
            self.assertNotIn("probes", sample["ports"][0])
            self.assertFalse(any(c[0] != "target" for c in sample["calls"]))
        self.assertFalse(self.samples["hidden"]["calls"])
        self.assertTrue(self.samples["provider"]["before"])
        self.assertFalse(self.samples["provider"]["revoked"])
        self.assertFalse(self.samples["provider"]["replaced"])

    def test_configured_slots_are_not_physical_stock(self):
        storage = self.samples["storage"]["ports"][0]
        self.assertEqual(storage["mode"], "exclude")
        self.assertEqual(storage["config"]["access"], "READ")
        self.assertEqual(storage["filters"], [{"item": "test:gas", "unit": "mB", "amount": 0}])
        self.assertFalse(storage["filter_partial"])
        self.assertNotIn("contents", storage)
        iface = self.samples["iface"]["ports"][0]
        self.assertEqual(iface["filters"][0]["amount"], 12)
        self.assertEqual(iface["contents"], [{"item": "test:gas", "unit": "mB", "amount": 1000}])

    def test_tagged_and_oversized_filters_are_explicitly_partial(self):
        tagged = self.samples["tagged"]["ports"][0]
        self.assertTrue(tagged["filter_partial"])
        self.assertNotIn("test:private", json.dumps(tagged))
        self.assertEqual(tagged["config"]["redstone"], "LOW_SIGNAL")
        limit = self.samples["limit"]["ports"][0]
        self.assertEqual(limit["mode"], "include")
        self.assertTrue(limit["filter_partial"])
        self.assertEqual(len(limit["filters"]), 32)
