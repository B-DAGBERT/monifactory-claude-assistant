"""Contrats de diagnostic V3.3, des trames serveur au transport stdio."""

import json
from unittest.mock import patch

from monifactory_assistant.mcp_server import crafting_status
from monifactory_assistant.mcp_server.service import SIZES, Service, encode
from monifactory_assistant.mcp_server.snapshots import now_ms
from tests.mcp_client import connection
from tests.test_mcp_recipes import ASSEMBLE, CELL, PE, machine
from tests.test_mcp_server import DIM, Game, save
from tests.test_mcp_v2 import options
from tests.test_mcp_v3_networks_ae2 import FOUR, ONE, grid
from tests.test_server_patterns import run


class Diagnosis(Game):
    def setUp(self):
        super().setUp()
        self.svc = Service(self.reader, history=False)
        self.addCleanup(self.svc.close)
        self.t = now_ms() - 1200
        self.me = self.data["patterns_me"] = grid()
        self.me.update(
            version_serveur=19, pattern_format=2, patterns_omis=0, cpu_survey_complete=True
        )
        for provider in self.me["providers"]:
            provider.update(omis=0, doublons=0)
        self.cpu = self.me["reseaux"][0]["cpus"][0]
        self.cpu["sample_ms"] = self.t
        self.job = self.cpu["job"]
        self.entries = [[CELL, "item", 0, 1, 1], [FOUR, "item", 1, 0, 1], [PE, "mB", 44, 0, 0]]
        self.job.update(
            unit="item",
            suspended=False,
            crafting_status={"partial": False, "entries": self.entries},
        )
        self.machine = dict(machine(), sample_ms=self.t - 200, s="IDLE", eo=[[CELL, 1]])
        self.data["base"].update(
            machines=[self.machine], tuyaux=[], version_serveur=19, types_tuyaux=[]
        )
        self.data["monde"].update(v=19, blocs=[])

    def call(self, mode="diagnosis", **kw):
        save(self.directory, self.data)
        with patch.object(self.reader, "catalog", side_effect=AssertionError):
            return self.svc.call("patterns", options(mode=mode, **kw))

    def test_return_is_not_a_delivery_or_a_blockage(self):
        self.job.update(waiting=[[CELL, 1, "item"]])
        result = self.call(item=CELL, position=self.cpu["p"])
        cpu, target, *_ = result["observations"]
        self.assertEqual(
            (cpu["type"], cpu["state"], cpu["focus"]["machine"]), ("cpu", "return_path", [0, 60, 0])
        )
        self.assertIsNone(cpu["blocked"])
        self.assertIsNone(cpu["delivered"])
        self.assertEqual(result["diagnosis"], [])
        self.assertFalse(cpu["counts_partial"])
        self.assertEqual(target["active"], 1)
        self.assertIsNone(target["routes"]["routing_confirmed"])
        self.assertNotIn("OBEY_UNTRUSTED", str(result))
        self.assertEqual(self.call(item=ONE)["observations"], [])
        self.assertEqual(self.call(position=[0, 60, 0])["observations"], [])
        result = self.call(component=ONE)
        self.assertEqual(result["observations"], [])
        self.assertIsNone(result["job_tracking"]["jobs_seen"])
        self.assertEqual(result["status"], "UNKNOWN")

    def test_one_visible_batch_with_separate_fluid_and_unknown_inventory(self):
        self.entries[0][3] = 0
        cpu, target = self.call(component=CELL)["observations"]
        self.assertEqual(cpu["state"], "pending_inputs")
        batch = target["candidate_batch"]
        self.assertTrue(batch["candidate_only"])
        inputs = {r["item"]: r for r in batch["inputs"]}
        self.assertEqual(inputs[FOUR]["gap_in_cpu"], 1)
        self.assertEqual(inputs[FOUR]["pending"], 1)
        self.assertEqual((inputs[PE]["unit"], inputs[PE]["gap_in_cpu"]), ("mB", 100))
        self.assertIsNone(inputs["minecraft:glass"]["gap_in_cpu"])
        self.assertNotIn("missing", str(target))
        self.me["patterns"].append(dict(self.me["patterns"][0], i=[[[ONE], 2, None]]))
        self.assertNotIn("candidate_batch", self.call(component=CELL)["observations"][1])

    def test_machine_reason_only_for_aligned_active_matching_candidate(self):
        self.machine.update(
            s="WAITING",
            eo=[],
            reason_key="gtceu.recipe_logic.insufficient_in",
            reason_capability="recipe.capability.eu.name",
        )
        self.assertEqual(self.call()["observations"][0]["state"], "machine_energy_input")
        self.machine["sample_ms"] = self.t - 15001
        self.assertEqual(self.call()["observations"][0]["state"], "return_wait")
        self.machine.update(sample_ms=self.t, b="gtceu:lv_macerator")
        self.assertEqual(self.call()["observations"][0]["state"], "return_wait")
        self.machine.update(b=machine()["b"])
        self.entries[0][3] = 0
        self.assertEqual(self.call()["observations"][0]["state"], "pending_inputs")

    def test_working_recipe_and_storage_do_not_start_a_fake_return(self):
        self.machine.update(s="WORKING", eo=[], rc={"id": ASSEMBLE, "oi": [[CELL, 2]]})
        cpu = self.call()["observations"][0]
        self.assertEqual(cpu["state"], "processing")
        self.job["suspended"] = True
        self.assertEqual(self.call()["observations"][0]["state"], "suspended")
        self.cpu.pop("job")
        self.cpu.update(busy=False, cant_store_items=True)
        (cpu,) = self.call()["observations"]
        self.assertEqual(cpu["state"], "storage")
        self.assertNotIn("focus", cpu)
        self.cpu["cant_store_items"] = False
        self.assertEqual(self.call()["observations"], [])

    def test_fallback_does_not_invent_new_counters(self):
        for version in (18, 17, 16):
            self.me["version_serveur"] = self.data["base"]["version_serveur"] = self.data["monde"][
                "v"
            ] = version
            self.job.update(waiting=[[CELL, 2, "item"]])
            rows = self.call()["observations"]
            self.assertTrue(rows[0]["counts_partial"])
            if version == 16:
                self.assertEqual(len(rows), 1)
            else:
                self.assertEqual(rows[1]["active"], 2)
                self.assertIsNone(rows[1]["pending"])
                self.assertIsNone(rows[1]["stored"])
        self.me["version_serveur"] = self.data["base"]["version_serveur"] = self.data["monde"][
            "v"
        ] = 18
        self.job.pop("waiting")
        cpu, target = self.call()["observations"]
        self.assertTrue(target["target_only"])
        self.assertEqual(cpu["state"], "observing")
        self.assertNotIn("check", target)

    def test_malformed_and_duplicate_rows_unknown_are_never_summed(self):
        raw = {
            "entries": [
                [CELL, "item", 2, 3, None],
                [FOUR, "item", 1, 0, 2],
                [FOUR, "item", 1, 0, 3],
                [CELL, "mB", 20, None, 0],
                [ONE, "EU", 1, 0, 0],
                ["secret", None, None, None, None],
                ["example:meta", "item", 0, 0, 1, {"nbt": "SECRET"}],
                {"name": "SECRET"},
                [{}, []],
            ],
            "partial": False,
            "extra": "SECRET",
        }
        for i, v in enumerate((True, 2**53, 2**53 + 1, -1, 1.5, "1", {})):
            raw["entries"].append([f"example:bad_{i}", "item", v, 0, 0])
        status = crafting_status.read(raw, {})
        self.assertTrue(status["partial"])
        self.assertEqual(
            [(r["item"], r["unit"]) for r in status["entries"]], [(CELL, "item"), (CELL, "mB")]
        )
        self.assertNotIn("SECRET", json.dumps(status))
        self.assertIsNone(crafting_status.read(dict(raw, partial=1), {}))
        self.assertIsNone(crafting_status.read(dict(raw, entries=raw["entries"] * 4), {}))
        self.job.update(waiting=[[CELL, 2, "item"]])
        result = self.call()
        self.assertNotIn(CELL, [r["item"] for r in result["observations"][1:]])
        self.assertTrue(result["counts_partial"])
        self.assertIn("contradictoires", str(result["limitations"]))

    def test_version_conflict_and_no_access(self):
        self.me["droits_indisponibles"] = True
        self.assertEqual(self.call()["observations"], [])
        self.me.pop("droits_indisponibles")
        self.data["base"]["version_serveur"] = 18
        self.assertEqual(self.call()["status"], "CONFLICT")
        self.assertEqual(self.call()["observations"], [])
        self.data["base"]["version_serveur"] = 19
        self.me["reseaux"][0]["node_authorized"] = False
        self.assertEqual(self.call()["observations"], [])

    def test_compact_summary_and_32_components_are_pageable(self):
        self.entries[:] = [
            [f"example:item_{i:02d}_" + ("a" * 210), "item", 0, i + 1, 0] for i in range(32)
        ]
        summary = self.call(detail="summary")
        self.assertEqual(len(summary["observations"]), 1)
        self.assertEqual(summary["observations"][0]["components_seen"], 32)
        report = self.call(mode="jobs")
        status = report["observations"][0]["job"]["crafting_status"]
        self.assertEqual(status["positive_keys"]["active"], 32)
        self.assertNotIn("entries", status)
        rows = []
        cursor = None
        for _ in range(10):
            page = self.svc.call("patterns", options(mode="diagnosis", limit=10, cursor=cursor))
            self.assertLessEqual(len(encode(page)), SIZES["normal"])
            rows.extend(page["observations"])
            cursor = page["next_cursor"]
            if not cursor:
                break
        self.assertIsNone(cursor)
        self.assertEqual(len(rows), 33)
        self.assertCountEqual([row["item"] for row in rows[1:]], [r[0] for r in self.entries])

    def test_real_js_fixture_via_stdio_and_invalid_filters(self):
        me = self.data["patterns_me"] = run("identites-demande-v19")["trame"]
        self.data["monde"]["v"] = self.data["base"]["version_serveur"] = me["version_serveur"]
        me.update(t=self.t, debut=self.t - 100, dimension=DIM)
        for g in me["reseaux"]:
            for cpu in g.get("cpus", []):
                cpu["sample_ms"] = self.t
        save(self.directory, self.data)
        with connection(self.game) as client:
            for kw in (
                dict(mode="analysis", component=CELL),
                dict(mode="jobs", position=[0, 1, 2]),
                dict(mode="diagnosis", item=CELL, quantity=2),
                dict(mode="diagnosis", component="message"),
            ):
                self.assertTrue(client.call("patterns", **kw)["isError"])
            ready = client.call("game_status")["structuredContent"]["readiness"]
            self.assertEqual(ready["server_20"], "reported")
            self.assertEqual(ready["crafting_status_seen"], 1)
            result = client.call(
                "patterns",
                mode="diagnosis",
                item=CELL,
                component="gtceu:radon",
                position=[6, 64, 2],
            )["structuredContent"]
            cpu, gas = result["observations"]
            self.assertEqual(
                (gas["unit"], gas["stored"], gas["active"], gas["pending"]), ("mB", 500, 1250, 0)
            )
            self.assertEqual(cpu["components_seen"], 5)
            self.assertEqual(result["job_tracking"]["waiting"], 1)
            self.assertIsNone(cpu["blocked"])
            self.assertNotIn("example:reserve", str(result))
            first = client.call("patterns", mode="diagnosis", limit=1)["structuredContent"]
            me["reseaux"][0]["cpus"][0]["job"]["crafting_status"]["entries"][-1][2] += 1
            save(self.directory, self.data)
            second = client.call("patterns", mode="diagnosis", cursor=first["next_cursor"])
            self.assertNotEqual(second.get("structuredContent", {}).get("status"), "OK")
            self.assertFalse(second.get("structuredContent", {}).get("observations"))

    def test_denied_cluster_or_network_never_exposes_components(self):
        for target in (self.cpu, self.me["reseaux"][0]):
            for changes in (
                {"node_authorized": False},
                {"droits_indisponibles": True},
                {"blocs_masques": [1]},
            ):
                with self.subTest(changes=changes), patch.dict(target, changes):
                    r = self.call()
                    self.assertFalse(r["observations"])
                    self.assertNotIn(FOUR, str(r))

    def test_unknown_server_or_invalid_unit_does_not_authorize_status(self):
        for changes in ({"version_serveur": 21}, {"pattern_format": 1}):
            version = changes.get("version_serveur", 19)
            with (
                patch.dict(self.me, changes),
                patch.dict(self.data["base"], version_serveur=version),
                patch.dict(self.data["monde"], v=version),
            ):
                self.assertNotIn(FOUR, str(self.call()))
        self.job["unit"] = "EU"
        self.assertNotIn(FOUR, str(self.call()))

    def test_provider_omitted_does_not_revoke_another_cluster(self):
        self.me.update(masques=1, cpu_survey_complete=False, tronque=True)
        r = self.call()
        self.assertEqual(r["observations"][0]["state"], "return_path")
        self.assertFalse(r["job_tracking"]["cpu_coverage_complete"])
        self.assertTrue(r["observations"][1]["routes"]["partial"])
