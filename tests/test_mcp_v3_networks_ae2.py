"""Relevés AE2 synthétiques. Aucun appel de craft ou de transfert."""

import copy
from unittest.mock import patch

from monifactory_assistant.mcp_server import patterns
from monifactory_assistant.mcp_server.service import Service
from monifactory_assistant.mcp_server.snapshots import now_ms
from tests.mcp_client import connection
from tests.test_mcp_power import scenario_d
from tests.test_mcp_recipes import CELL, CELL_INPUTS, PE, CatalogFixture, machine, pattern, survey
from tests.test_mcp_server import Game, save
from tests.test_mcp_v2 import options

FOUR = "ae2:cell_component_4k"
ONE = "ae2:cell_component_1k"


def cpu():
    return {
        "p": [0, 60, 8],
        "busy": True,
        "active": True,
        "sample_ms": 4999,
        "cpu_epoch": 7,
        "job": {
            "id": CELL,
            "amount": 2,
            "total": 30,
            "progress": 4,
            "elapsed_ms": 5000,
            "job_epoch": 11,
        },
    }


def sync_counts(data):
    # Le troisième champ représente l'inventaire à la capture, pas le coût par craft.
    stock = data["reseaux"][0]["stock"]
    for pat in data["patterns"]:
        for entry in pat["i"]:
            entry[2] = stock.get(entry[0][0])


def grid():
    d = survey()
    d.update(tronque=False, masques=0, erreurs=[], stock_partiel=False)
    d["patterns"] = [pattern(), pattern(FOUR, [[ONE, 3]])]
    d["providers"][0].update(n=2)
    d["providers"][1].update(n=0)
    d["reseaux"] = [
        {
            "node_authorized": True,
            "providers": 1,
            "stock": {**{k: 2 * n for k, n in CELL_INPUTS}, FOUR: 1, ONE: 8, PE: 288},
            "stock_fluides": [PE],
            "cpus": [cpu()],
            "cpus_partial": False,
            "grid_epoch": 3,
        },
        {
            "node_authorized": True,
            "providers": 1,
            "stock": {ONE: 999, FOUR: 999},
            "stock_fluides": [],
            "cpus": [],
            "cpus_partial": False,
        },
    ]
    sync_counts(d)
    return d


class CraftRoutes(CatalogFixture):
    def report(self, d, item=CELL, n=2, base=None):
        return patterns.query(self.index, d, item, base or {}, "detailed", quantity=n)

    def test_exact_shortfall_with_path_and_provider_and_no_credit_from_other_grid(self):
        d = grid()
        original = copy.deepcopy(d)
        r = self.report(d)
        a, b = r["autocraft"]
        gap = a["first_gap"]
        self.assertEqual(gap["path"], [CELL, FOUR, ONE])
        self.assertEqual(gap["code"], "input_shortfall")
        self.assertEqual(gap["uncovered"], 1)
        self.assertEqual(gap["stock_seen"], 8)
        self.assertEqual(gap["required_total"], 9)
        self.assertEqual(gap["unit"], "item")
        self.assertEqual(gap["providers"], [[0, 60, 1]])
        self.assertEqual(b["first_gap"]["code"], "pattern_absent_in_grid")
        self.assertEqual(a["cpu"]["status"], "busy")
        self.assertEqual(a["cpu"]["matching_jobs"], 1)
        self.assertIsNone(a["result_returned"])
        self.assertIsNone(a["blocked_job"])
        self.assertEqual(d, original)

    def test_grid_running_the_requested_job_comes_before_unrelated_stock(self):
        d = grid()
        d["reseaux"].reverse()
        for provider in d["providers"]:
            provider["g"] = 1 - provider["g"]
        report = self.report(d)
        first = report["autocraft"][0]
        self.assertEqual(first["grid"], 1)
        self.assertEqual(first["first_gap"]["path"], [CELL, FOUR, ONE])
        self.assertIn("grille 1", report["summary"])

    def test_missing_ambiguous_partial_and_untyped_stock_are_not_empty(self):
        for state in ("unknown", "ambiguous", "partial", "untyped"):
            d = grid()
            net = d["reseaux"][0]
            if state == "unknown":
                del net["stock"][ONE]
            if state == "ambiguous":
                net["stock_ambigu"] = [ONE]
            if state == "partial":
                d["stock_partiel"] = True
            if state == "untyped":
                del net["stock_fluides"]
            with self.subTest(state=state):
                gap = self.report(d)["autocraft"][0]["first_gap"]
                self.assertEqual(gap["code"], "stock_unknown")
                self.assertIsNone(gap["stock_seen"])
                self.assertIsNone(gap["uncovered"])

    def test_me_credit_is_unique_across_sibling_subplans_and_coproducts(self):
        d = grid()
        d["patterns"] = [
            pattern("test:z", [["test:a", 1], ["test:b", 1]]),
            pattern("test:a", [["test:chip", 2]]),
            pattern("test:b", [["test:chip", 2]]),
        ]
        d["providers"][0]["n"] = 3
        d["reseaux"][0]["stock"] = {"test:chip": 3}
        sync_counts(d)
        a = self.report(d, "test:z", 1)["autocraft"][0]
        self.assertEqual(a["first_gap"]["uncovered"], 1)
        self.assertEqual(a["first_gap"]["path"], ["test:z", "test:b", "test:chip"])
        d["patterns"][1]["o"].append(["test:b", 1])
        d["patterns"].pop()
        d["providers"][0]["n"] = 2
        a = self.report(d, "test:z", 1)["autocraft"][0]
        self.assertIsNone(a["first_gap"])
        self.assertEqual(a["stock_allocated"], {"test:chip": 2})

    def test_unit_and_unsigned_ambiguity(self):
        d = grid()
        d["reseaux"][0]["stock"].update({ONE: 9, PE: 286})
        sync_counts(d)
        gap = self.report(d)["autocraft"][0]["first_gap"]
        self.assertEqual((gap["uncovered"], gap["unit"]), (2, "mB"))
        d["reseaux"][0]["stock_fluides"] = []
        gap = self.report(d)["autocraft"][0]["first_gap"]
        self.assertEqual(gap["code"], "stock_unknown")
        d["patterns"][0]["i"][-1][0].append("test:alternative")
        gap = self.report(d)["autocraft"][0]["first_gap"]
        self.assertEqual(gap["code"], "variant_choice")

    def test_conflicting_key_or_pattern_omission_prevents_credit(self):
        d = grid()
        d["patterns"] = [pattern("test:x", [["test:chip", 1]])]
        d["providers"][0]["n"] = 1
        d["reseaux"][0]["stock"] = {"test:chip": 10}
        d["patterns"][0]["i"][0][2] = 0
        a = self.report(d, "test:x", 1)["autocraft"][0]
        self.assertEqual(a["first_gap"]["code"], "stock_conflict")
        self.assertEqual(a["material_plan"], "unknown")
        self.assertNotIn("stock_allocated", a)
        d.update(patterns_omis=1, patterns=[], tronque=True, stock_partiel=True)
        a = self.report(d, "test:x", 1)["autocraft"][0]
        self.assertEqual(a["first_gap"]["code"], "pattern_unseen")

    def test_coverage_refusal_and_bad_provider_never_prove_absence(self):
        for mutate in (
            lambda d: d.update(tronque=True),
            lambda d: d["providers"][0].update(n=7),
            lambda d: d["providers"][0].update(g=-1),
            lambda d: d.update(erreurs=["unexpected"]),
            lambda d: d.pop("masques"),
            lambda d: d["patterns"][0]["i"].append([["invalide"], 1]),
        ):
            d = grid()
            mutate(d)
            a = self.report(d, "test:absent")["autocraft"][0]
            self.assertEqual(a["first_gap"]["code"], "pattern_unseen")
        for denied in ("masques", "node_authorized"):
            d = grid()
            if denied == "masques":
                d["masques"] = 1
            else:
                d["reseaux"][0]["node_authorized"] = False
            result = self.report(d)
            self.assertNotIn("autocraft", result)
            self.assertFalse(result["observations"])
            self.assertNotIn("crafting_cpus", result)

    def test_cycles_stop_and_missing_cpu_is_distinct_from_missing_input(self):
        d = grid()
        d["patterns"] = [pattern("test:a", [["test:b", 1]]), pattern("test:b", [["test:a", 1]])]
        d["reseaux"][0].update(cpus=[], cpus_partial=False)
        a = self.report(d, "test:a")["autocraft"][0]
        self.assertEqual(a["first_gap"]["code"], "cycle")
        self.assertEqual(a["first_gap"]["path"], ["test:a", "test:b", "test:a"])
        self.assertEqual(a["cpu"]["status"], "none")
        d["reseaux"][0]["cpus_partial"] = True
        a = self.report(d, "test:a")["autocraft"][0]
        self.assertEqual(a["cpu"]["status"], "unknown")
        d["reseaux"][0].update(
            cpus=[dict(cpu(), active=False, busy=False, job=None)], cpus_partial=False
        )
        self.assertEqual(self.report(d, "test:a")["autocraft"][0]["cpu"]["status"], "inactive")

    def test_incompatible_route_output_wait_and_running_other_recipe_are_conditional(self):
        d = grid()
        m = machine(block="gtceu:ev_assembler")
        m.update(s="WORKING", rc={"id": "test:other"})
        report = self.report(d, base={"machines": [m]})
        station = report["observations"][0]["providers"][0]["adjacent"][0]
        self.assertEqual(station["state"], "busy_other_recipe")
        self.assertIn("cleanroom", station["check"]["blockers"])
        self.assertIsNone(report["observations"][0]["providers"][0]["connection_confirmed"])
        m.update(s="WAITING", reason_key="gtceu.recipe_logic.insufficient_out")
        station = self.report(d, base={"machines": [m]})["observations"][0]["providers"][0][
            "adjacent"
        ][0]
        self.assertEqual(station["state"], "output")
        m["b"] = "gtceu:ev_circuit_assembler"
        station = self.report(d, base={"machines": [m]})["observations"][0]["providers"][0][
            "adjacent"
        ][0]
        self.assertFalse(station["recipe_compatible"])
        d["patterns"][0]["i"][0][1] = 3
        self.assertIn("content_mismatch", self.report(d)["observations"][0]["warnings"])

    def test_cpu_tokens_are_positive_bounded_and_optional(self):
        for epoch in (1, 0, False, 8.5, 2**53, -1, "raw", 175.0):
            d = grid()
            raw = d["reseaux"][0]
            raw["grid_epoch"] = raw["cpus"][0]["cpu_epoch"] = raw["cpus"][0]["job"]["job_epoch"] = (
                epoch
            )
            row = self.report(d)["crafting_cpus"][0]
            expected = int(epoch) if epoch in (1, 175.0) else None
            self.assertEqual(
                [row.get("grid_epoch"), row.get("cpu_epoch"), row["job"].get("job_epoch")],
                [expected] * 3,
            )

    def test_no_total_or_continuity_for_duplicate_cpu_positions(self):
        d = grid()
        d["reseaux"][0]["cpus"].append(cpu())
        r = self.report(d)
        self.assertTrue(r["cpus_partial"])
        self.assertEqual(r["autocraft"][0]["cpu"]["status"], "unknown")
        self.assertEqual(r["cpus_seen"], 1)

    def test_machine_circuit_belongs_to_a_neighbour_not_an_inferred_connection(self):
        d = grid()
        d["patterns"] = [pattern("test:lot", [["test:powder", 1]])]
        d["providers"][0].update(n=1, m="gtceu:ev_mixer")
        m = machine(block="gtceu:ev_mixer")
        m["ci"] = 3
        row = self.report(d, "test:lot", 1, {"machines": [m]})["observations"][0]
        provider = row["providers"][0]
        check = provider["adjacent"][0]["check"]
        self.assertIsNone(provider["connection_confirmed"])
        self.assertEqual((check["circuit"], check["expected_circuit"]), (3, 7))
        self.assertIn("circuit", check["blockers"])

    def test_deep_plan_keeps_direct_batches_and_never_credits_an_incomplete_grid(self):
        d = grid()
        d["patterns"] = [pattern(f"test:t{i}", [[f"test:t{i + 1}", 1]]) for i in range(10)]
        d["patterns"][0] = pattern("test:t0", [["test:t1", 2], [PE, 144]])
        d["patterns"][0]["o"][0][1] = 3
        d["providers"][0]["n"] = 10
        d["reseaux"][0]["stock"] = {"test:t1": 4, PE: 288}
        sync_counts(d)

        def direct():
            return self.report(d, "test:t0", 4)["autocraft"][0]

        full = direct()
        self.assertIsNone(full["first_gap"])
        self.assertEqual(full["stock_allocated"], {"test:t1": 4, PE: 288})
        self.assertEqual(full["steps"], [{"item": "test:t0", "batches": 2}])
        d["reseaux"][0]["stock"]["test:t1"] = 3
        self.assertEqual(direct()["first_gap"]["code"], "stock_conflict")
        sync_counts(d)
        limited = direct()
        self.assertEqual(limited["first_gap"]["code"], "plan_limit")
        self.assertNotIn("stock_allocated", limited)
        d.update(tronque=True, stock_partiel=True, patterns_omis=1)
        partial = direct()
        self.assertEqual(partial["first_gap"]["code"], "plan_limit")
        self.assertIsNone(partial["blocked_job"])
        self.assertEqual(partial["direct_requirements"]["batches"], 2)
        self.assertEqual(
            partial["direct_requirements"]["inputs"],
            [
                {"item": "test:t1", "quantity": 4, "unit": "item"},
                {"item": PE, "quantity": 288, "unit": "mB"},
            ],
        )
        self.assertNotIn("stock_allocated", partial)
        d["patterns"].append(pattern("test:t0", [["test:alternative", 1]]))
        self.assertNotIn("direct_requirements", direct())

    def test_duplicate_provider_and_branch_limits(self):
        d = grid()
        d["patterns"].append(copy.deepcopy(d["patterns"][0]))
        d["providers"][0]["n"] = 3
        self.assertEqual(self.report(d)["autocraft"][0]["first_gap"]["uncovered"], 1)
        d["patterns"][-1] = pattern(CELL, [["test:alternate", 1]])
        self.assertEqual(self.report(d)["autocraft"][0]["first_gap"]["code"], "pattern_choice")
        d["patterns"] = [pattern(f"test:t{i}", [[f"test:t{i + 1}", 1]]) for i in range(10)]
        d["providers"][0]["n"] = 10
        self.assertEqual(
            self.report(d, "test:t0")["autocraft"][0]["first_gap"]["code"], "plan_limit"
        )


class AccessDuringRead(Game):
    def test_protocol_quantity_phases_and_revoked_proof(self):
        with connection(self.game) as client:
            self.data["patterns_me"] = grid()
            self.data["patterns_me"]["reseaux"][0]["cpus"][0]["sample_ms"] = now_ms()
            self.data["base"].update(scenario_d())
            save(self.directory, self.data)
            patterns_args = {"item": CELL, "quantity": 2}
            result = client.call("patterns", **patterns_args)["structuredContent"]
            self.assertEqual(result["autocraft"][0]["first_gap"]["path"], [CELL, FOUR, ONE])
            self.assertEqual(result["crafting_cpus"][0]["job"]["job_epoch"], 11)
            sim = {
                "starts": [
                    {"position": [x, 2, 0], "delay_ticks": t} for x, t in ((1, 0), (2, 40), (5, 80))
                ],
                "supply_eut": 14000,
                "reserve_eu": 352000,
            }
            report = client.call("power", simulation=sim)["structuredContent"]
            self.assertEqual(report["start_comparison"]["whole_ticks_covered"], 118)
            self.assertTrue(
                client.call("power", simulation=dict(sim, simultaneous=True))["isError"]
            )
            self.assertTrue(client.call("patterns", quantity=2)["isError"])
            self.data["patterns_me"]["reseaux"][0]["node_authorized"] = False
            save(self.directory, self.data)
            self.assertTrue(
                client.call("patterns", **patterns_args, expected_proof=result["proof"])["isError"]
            )
            refusal = client.call("patterns", **patterns_args)["structuredContent"]
            self.assertNotIn("autocraft", refusal)
            self.assertNotIn("crafting_cpus", refusal)

    def test_revocation_discards_autocraft_before_return(self):
        self.data["patterns_me"] = grid()
        self.data["patterns_me"]["reseaux"][0]["cpus"][0]["sample_ms"] = now_ms()
        save(self.directory, self.data)
        service = Service(self.reader, history=False)
        q = options(item=CELL, quantity=2)
        self.assertEqual(service.call("patterns", q)["autocraft"][0]["first_gap"]["uncovered"], 1)
        original = patterns.query

        def revoke(*args, **kwargs):
            result = original(*args, **kwargs)
            if "autocraft" in result:
                self.data["patterns_me"]["reseaux"][0]["node_authorized"] = False
                save(self.directory, self.data)
            return result

        with patch.object(patterns, "query", side_effect=revoke):
            response = service.call("patterns", q)
        self.assertFalse(response["observations"])
        self.assertNotIn("autocraft", response)
        self.assertNotIn("crafting_cpus", response)
