"""Relevés fictifs de machines proches de providers AE2, sans catalogue ni partie active."""

import json
from unittest.mock import patch

from monifactory_assistant.mcp_server import job_machines, patterns
from monifactory_assistant.mcp_server.snapshots import Snapshot, Unavailable, now_ms
from tests.test_mcp_recipes import ASSEMBLE, CELL, PE, machine, pattern
from tests.test_mcp_server import Game, save
from tests.test_mcp_v3_networks_ae2 import grid


class JobMachines(Game):
    def setUp(self):
        super().setUp()
        self.t = now_ms() - 1500
        self.me = self.data["patterns_me"] = grid()
        self.me.update(version_serveur=18, pattern_format=2, patterns_omis=0)
        self.me["reseaux"][0]["cpus"][0]["sample_ms"] = self.t
        for provider in self.me["providers"]:
            provider.update(omis=0, doublons=0)
        self.machine = dict(machine(), sample_ms=self.t - 200, s="WORKING")
        self.data["base"].update(
            machines=[self.machine], tuyaux=[], version_serveur=18, types_tuyaux=[]
        )
        self.data["monde"].update(v=18, blocs=[])

    def observe(self):
        save(self.directory, self.data)
        s = Snapshot(self.reader)
        data = s.me()
        survey = patterns.survey_of(data)
        status, _ = patterns._cpu_status(data, None, {})
        return s, survey, status["crafting_cpus"][0]

    def inspect(self, item=CELL, unit="item"):
        with patch.object(self.reader, "catalog", side_effect=AssertionError):
            return job_machines.inspect_routes(*self.observe(), item, unit)

    def adjacent(self, item=CELL, unit="item"):
        (provider,) = self.inspect(item, unit)["providers"]
        (machine,) = provider["machines"]
        return machine

    def test_recipe_outputs_are_not_returned_items(self):
        self.machine.update(
            rc={"id": ASSEMBLE, "oi": [[CELL, 3]], "other": "PRIVATE"},
            o=[[CELL, 99]],
            ei=[[CELL, 7]],
            eo=[],
        )
        report = self.inspect()
        self.assertIsNone(report["routing_confirmed"])
        self.assertFalse(report["partial"])
        self.assertNotIn("PRIVATE", json.dumps(report))
        self.assertNotIn("OBEY_UNTRUSTED", json.dumps(report))
        (provider,) = report["providers"]
        self.assertEqual(provider["position"], [0, 60, 1])
        (m,) = provider["machines"]
        self.assertTrue(m["aligned"])
        self.assertEqual(m["skew_ms"], 200)
        self.assertEqual(m["last_recipe"], ASSEMBLE)
        self.assertNotIn("current_recipe", m)
        self.assertIs(m["recipe_output"], True)
        self.assertEqual(m["input_amount"], 7)
        self.assertNotIn("output_amount", m)
        self.machine.update(s="IDLE", eo=[[CELL, 2]])
        m = self.adjacent()
        self.assertEqual((m["issue"], m["last_recipe"]), ("idle", ASSEMBLE))
        self.assertNotIn("current_recipe", m)
        self.assertNotIn("recipe_output", m)
        self.assertEqual(m["output_amount"], 2)

    def test_secondary_outputs_match_only_their_grid_and_unit(self):
        self.me["patterns"].append(pattern(PE, provider=1))
        self.me["providers"][1]["n"] = 1
        self.me["patterns"][0]["o"].append([PE, 500])
        self.machine.update(
            fo=[[PE, 12, 16], ["", 0, 1000], [PE, 40, 1000]],
            eo=[[PE, 8]],
            rc={"id": "test:recipe", "oi": [[PE, 1]]},
        )
        self.assertEqual(self.inspect(PE, "item")["providers"], [])
        self.assertEqual(self.inspect(CELL, "mB")["providers"], [])
        m = self.adjacent(PE, "mB")
        self.assertEqual((m["output_amount"], m["input_amount"]), (52, 144))
        self.assertNotIn("recipe_output", m)
        self.machine.update(fo=[[PE, 11, 10]])
        self.assertNotIn("output_amount", self.adjacent(PE, "mB"))

    def test_waiting_reason_and_reserve_have_distinct_evidence(self):
        self.machine.update(
            s="WAITING",
            r="PRIVATE",
            reason_key="gtceu.recipe_logic.insufficient_in",
            reason_capability="recipe.capability.eu.name",
            en=[0, 131072, 2048, 1, 0, 0],
        )
        m = self.adjacent()
        self.assertEqual((m["issue"], m["reason_basis"]), ("energy_input", "translation_key"))
        self.assertEqual((m["stored_eu"], m["capacity_eu"]), (0, 131072))
        self.assertNotIn("PRIVATE", json.dumps(m))
        self.machine.update(reason_key="gtceu.recipe_logic.insufficient_out")
        self.assertEqual(self.adjacent()["issue"], "energy_output")
        self.machine.update(reason_capability="recipe.capability.item.name")
        self.assertEqual(self.adjacent()["issue"], "output")
        self.machine.update(reason_capability=None, r="Insufficient Output: Energy")
        m = self.adjacent()
        self.assertEqual((m["issue"], m["reason_basis"]), ("energy_output", "text_hint"))
        self.machine.update(s="SUSPEND")
        self.assertEqual(self.adjacent()["issue"], "disabled")

    def test_text_hint_does_not_claim_a_native_maintenance_alert(self):
        self.machine.update(s="WAITING", r="Maintenance", maintenance=0)
        m = self.adjacent()
        self.assertEqual((m["issue"], m["reason_basis"]), ("maintenance", "text_hint"))
        self.machine.update(maintenance=2)
        self.assertNotIn("reason_basis", self.adjacent())

    def test_partial_or_malformed_inventory_cannot_be_a_return(self):
        for changes in [
            {"eo": [[CELL, 3], [CELL, 3]]},
            {"eo": [[CELL, 3]], "items_partial": True},
            {"eo": [[CELL, 3]], "parts_partial": True},
            {"eo": [[CELL, True]]},
            {"eo": [[CELL, 2**53]]},
            {"eo": [[CELL, -1]]},
            {"eo": [[CELL, 0]]},
        ]:
            with self.subTest(changes=changes), patch.dict(self.machine, changes):
                self.assertNotIn("output_amount", self.adjacent())
        self.machine.update(en=[100, 10], rc={"id": "PRIVATE TEXT", "oi": [[CELL, 1]]})
        m = self.adjacent()
        for k in ("stored_eu", "capacity_eu", "last_recipe", "recipe_output"):
            self.assertNotIn(k, m)

    def test_partial_measurements_are_labelled_even_when_their_dates_match(self):
        self.machine.update(items_partial=True)
        report = self.inspect()
        self.assertTrue(report["partial"])
        self.assertTrue(report["providers"][0]["machines"][0]["aligned"])

    def test_undated_and_staggered_observations(self):
        self.machine.update(eo=[[CELL, 2]], sample_ms=self.t - 15001)
        result = self.inspect()
        self.assertTrue(result["partial"])
        self.assertFalse(result["providers"][0]["machines"][0]["aligned"])
        self.machine.update(sample_ms=self.t - 15000)
        self.assertTrue(self.adjacent()["aligned"])
        del self.machine["sample_ms"]
        m = self.adjacent()
        self.assertIsNone(m["skew_ms"])
        self.assertFalse(m["aligned"])

    def test_only_orthogonal_existing_machines_and_only_for_processing(self):
        self.data["base"]["machines"].extend(
            [
                dict(machine(1), sample_ms=self.t),
                dict(machine(0, "test:other"), p=[0, 60, 2], sample_ms=self.t),
            ]
        )
        self.assertEqual(self.adjacent()["position"], [0, 60, 0])
        self.me["patterns"][0]["d"] = "ae2:crafting_pattern"
        self.me["providers"][0]["b"] = "expatternprovider:assembler_matrix_pattern"
        (provider,) = self.inspect()["providers"]
        self.assertEqual(provider["machines"], [])

    def test_live_machine_without_base_never_borrows_a_buffer(self):
        self.data["monde"]["blocs"] = [
            dict(p=[0, 60, 0], b=self.machine["b"], m={"s": "IDLE", "eo": [[CELL, 8]]})
        ]
        self.machine.update(sample_ms=self.t - 40_000, eo=[[CELL, 15]])
        m = self.adjacent()
        self.assertEqual((m["source"], m["state"]), ("monde", "IDLE"))
        self.assertTrue(m["partial"])
        self.assertNotIn("output_amount", m)
        self.data["base"]["machines"] = []
        self.assertEqual(self.adjacent()["source"], "monde")

    def test_rights_and_replacements(self):
        s, survey, cpu = self.observe()
        self.assertTrue(job_machines.inspect_routes(s, survey, cpu, CELL, "item")["providers"])
        self.update("monde", droits_indisponibles=True)
        with self.assertRaises(Unavailable):
            s.verify()
        self.assertFalse(
            job_machines.inspect_routes(Snapshot(self.reader), survey, cpu, CELL, "item")[
                "providers"
            ]
        )
        self.data["monde"]["blocs"] = [dict(p=[0, 60, 0], b="gtceu:ev_centrifuge", m={"s": "IDLE"})]
        self.assertFalse(self.inspect()["providers"])
        self.data["monde"].update(blocs=[], v=16)
        self.assertFalse(self.inspect()["providers"])
        self.data["monde"].update(v=18)
        self.me["reseaux"][0]["node_authorized"] = False
        save(self.directory, self.data)
        self.assertFalse(
            job_machines.inspect_routes(Snapshot(self.reader), survey, cpu, CELL, "item")[
                "providers"
            ]
        )

    def test_refused_provider_or_cpu_never_supplies_a_route(self):
        # Le lecteur écarte déjà le CPU révoqué. Même en conservant une
        # projection antérieure, le rapprochement doit le refuser à nouveau.
        _, _, previous = self.observe()
        for field in ("droits_indisponibles", "masques"):
            network = self.me["reseaux"][0]
            for entry in (self.me["providers"][0], network, network["cpus"][0]):
                with self.subTest(field=field), patch.dict(entry, {field: True}):
                    save(self.directory, self.data)
                    current = Snapshot(self.reader)
                    selected = patterns.survey_of(current.me())
                    report = job_machines.inspect_routes(current, selected, previous, CELL, "item")
                    self.assertFalse(report["providers"])
        s, survey, cpu = self.observe()
        for cpu_change in (
            {"sample_ms": self.t + 1},
            {"position": [1, 2, 3]},
            {"grid": 1},
            {"grid_epoch": 999},
        ):
            with self.subTest(cpu_change=cpu_change):
                result = job_machines.inspect_routes(
                    s, survey, dict(cpu, **cpu_change), CELL, "item"
                )
                self.assertFalse(result["providers"])
        self.me["providers"][0]["p"] = [15, 60, 1]
        changed, _, _ = self.observe()
        self.assertFalse(
            job_machines.inspect_routes(changed, survey, cpu, CELL, "item")["providers"]
        )

    def test_visible_subset_is_usable_but_never_exhaustive(self):
        self.me.update(masques=1, cpu_survey_complete=False, tronque=True)
        report = self.inspect()
        self.assertTrue(report["partial"])
        self.assertEqual(report["providers"][0]["position"], [0, 60, 1])

    def test_individual_machine_refusal_does_not_fall_back_to_another_frame(self):
        local = dict(p=[0, 60, 0], b=self.machine["b"], m={"s": "WORKING"})
        self.data["monde"]["blocs"] = [local]
        for entry in (local, local["m"], self.machine):
            with self.subTest(entry=entry), patch.dict(entry, droits_indisponibles=True):
                result = self.inspect()
                self.assertTrue(result["partial"])
                self.assertEqual(result["providers"][0]["machines"], [])

    def test_machine_and_local_state_are_not_combined(self):
        self.machine.update(s="WORKING", eo=[[CELL, 3]])
        self.data["monde"]["blocs"] = [
            dict(p=[0, 60, 0], b=self.machine["b"], m={"s": "IDLE", "r": "PRIVATE"})
        ]
        result = self.inspect()
        self.assertTrue(result["partial"])
        m = result["providers"][0]["machines"][0]
        self.assertFalse(m["aligned"])
        self.assertTrue(m["state_conflict"])
        self.assertNotIn("PRIVATE", json.dumps(m))

    def test_multiple_candidates_are_bounded_and_keep_the_actual_output_first(self):
        self.me["reseaux"][0]["providers"] = 7
        for x in range(1, 7):
            provider = dict(self.me["providers"][0], p=[x * 10, 60, 0], n=1)
            self.me["patterns"].append(pattern(CELL, provider=len(self.me["providers"])))
            self.me["providers"].append(provider)
        for x in (1, -1):
            self.data["base"]["machines"].append(dict(machine(x), p=[x, 60, 1], sample_ms=self.t))
        self.machine.update(eo=[[CELL, 3]])
        report = self.inspect()
        self.assertTrue(report["partial"])
        self.assertEqual(len(report["providers"]), 4)
        neighbors = report["providers"][0]["machines"]
        self.assertEqual(len(neighbors), 2)
        self.assertEqual(neighbors[0]["output_amount"], 3)
