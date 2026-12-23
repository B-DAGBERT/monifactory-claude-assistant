"""L'oracle de taille énumère des postes entiers sans appeler la simulation."""

import itertools
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from monifactory_assistant.mcp_server import service
from tests import test_mcp_v2 as v2
from tests.mcp_client import connection


def oracle(rate, limit):
    feasible = []
    for a, b, c, d in itertools.product(range(limit + 1), repeat=4):
        if (
            a + b + c + d <= limit
            and min((4 + a) * 24, (4 + b) * 24, (8 + c) * 12, (8 + d) * 12) >= rate
        ):
            feasible.append((a + b + c + d, (a, b, c, d)))
    return min(feasible, default=None)


def supplies(rate, priority=0, buffer=0):
    return [
        SimpleNamespace(
            item="test:water", unit="mB", per_min=rate, priority_per_min=priority, buffer=buffer
        )
    ]


class Production(unittest.TestCase):
    def setUp(self):
        self.game = v2.InstalledLines()
        self.game.setUp()
        self.addCleanup(self.game.doCleanups)
        self.m = self.game.machines

    def report(self, **kwargs):
        self.game.update("base", machines=self.m)
        args = dict(
            item="test:dust",
            target_per_min=120,
            supplies=[],
            detail="detailed",
            max_eut=None,
            max_additions=64,
            stock_only=False,
            keep_tier=True,
            horizon_minutes=None,
        )
        opts = v2.options(**(args | kwargs))
        opts.model_dump = lambda exclude: {
            k: str(v) for k, v in sorted((args | kwargs).items()) if k not in exclude
        }
        return service.Service(self.game.reader, history=False).call("production", opts)

    def test_integer_solution(self):
        r = self.report()["simulation"]
        self.assertEqual(r["before_per_min"], 96)
        self.assertEqual(r["after_per_min"], 120)
        self.assertEqual(len(r["limits_before"]), 4)
        self.assertEqual(r["best_single_gain_per_min"], 0)
        self.assertEqual((r["gain_per_min"], r["gain_pct"]), (24, 25))
        self.assertEqual(r["additions"], oracle(120, 7)[0])
        self.assertEqual(r["cost"]["gross"], {"test:mill": 3, "test:wash": 1, "test:heat": 2})
        self.assertEqual(r["requirements_per_min"], {"test:ore": 60, "test:water": 12000})
        self.assertEqual(r["extra_per_min"], {"test:ore": 12, "test:water": 2400})
        self.assertEqual(r["power"]["extra_peak_eut"], 192)
        self.assertIsNone(r["sustained_confirmed"])
        self.assertEqual(
            [x["add"] for x in sorted(r["changes"], key=lambda x: x["recipe"])], [1, 1, 2, 2]
        )
        self.assertEqual(r["cost"]["remaining"], r["cost"]["gross"])

    def test_water_priority_and_temporary_reserve(self):
        for priority, expected in [(0, 100), (2000, 80)]:
            s = self.report(supplies=supplies(10000, priority))["simulation"]
            self.assertEqual(s["after_per_min"], expected)
            self.assertFalse(s["target_met"])
        s = self.report(supplies=supplies(10000, 0, 6000), horizon_minutes=5)["simulation"]
        self.assertEqual(s["buffer_minutes_at_target"], 3)
        self.assertEqual(s["after_per_min"], 100)
        self.assertEqual(s["horizon_ceiling_per_min"], 112)
        self.assertEqual(s["additions"], 6)

    def test_external_supply_bounds_multiple_unassigned_water_sources(self):
        for i in range(2):
            recipe = f"test:water{i}"
            self.game.part["recettes"].append(
                f"gtceu:water | test:feed{i} => 100x test:water | {recipe} | 100t 2EU/t"
            )
            self.game.part["details"][recipe] = {"fluids": ["test:water"]}
            self.m.append(
                dict(
                    p=[i, 1, 0], b="test:water", s="WORKING", rc={"du": 100, "id": recipe, "eu": 32}
                )
            )
        self.game.manifest["nombre"] = len(self.game.part["recettes"])
        self.game.write()
        limit = supplies(10000, 2000)
        default = self.report(supplies=limit)
        self.assertEqual(default["simulation"]["status"], "alternative_recipes")
        self.assertEqual(default["production_graph"]["alternative_item"], "test:water")
        limit[0].external = True
        bounded = self.report(supplies=limit)
        self.assertEqual(bounded["production_graph"]["external_inputs"], ["test:water"])
        self.assertEqual(bounded["production_graph"]["stages_seen"], 4)
        self.assertEqual(bounded["simulation"]["after_per_min"], 80)
        self.assertTrue(bounded["simulation"]["limits_per_min"]["test:water"]["external"])
        limit[0].per_min = 14000
        full = self.report(supplies=limit)["simulation"]
        self.assertEqual(full["after_per_min"], 120)
        self.assertEqual(full["requirements_per_min"], {"test:water": 12000, "test:ore": 60})
        self.assertIsNone(full["sustained_confirmed"])
        self.assertEqual(self.report()["simulation"]["status"], "alternative_recipes")

    def test_summary_retains_external_assumption_when_details_are_cut(self):
        extra = [f"test:ingredient_{n}_" + "a" * 36 for n in range(8)]
        for m in self.m[:4]:
            m["rc"].update(ii=[[k, 1] for k in ["test:ore", *extra]], oi=[["test:crushed", 2]])
        limits = [
            SimpleNamespace(
                item=k, unit="item", per_min=60, priority_per_min=0, buffer=0, external=True
            )
            for k in extra
        ]
        result = self.report(supplies=limits, detail="summary")
        self.assertEqual(result["simulation"]["after_per_min"], 120)
        self.assertNotIn("limits_per_min", result["simulation"])
        self.assertEqual(result["simulation"]["external_supply_count"], len(extra))
        self.assertIn("apport externe", result["summary"])
        self.assertLessEqual(len(service.encode(result)), service.SIZES["summary"])

    def test_budget_and_shortage(self):
        # Le palier intermédiaire nécessite 1+1+1+1, 109 en exige déjà six.
        self.assertEqual(oracle(108, 5)[0], 4)
        self.assertIsNone(oracle(109, 5))
        self.assertEqual(self.report(max_additions=5)["simulation"]["after_per_min"], 108)
        self.assertEqual(self.report(max_eut=768)["simulation"]["after_per_min"], 96)
        self.assertEqual(self.report(stock_only=True)["simulation"]["additions"], 0)
        self.assertEqual(self.report(supplies=supplies(0))["simulation"]["after_per_min"], 0)
        s = self.report(avoid_dimension="test:world")["simulation"]
        self.assertEqual(s["status"], "excluded_dimension")
        self.m[:] = [m for m in self.m if m["b"] != "test:wash"]
        s = self.report()["simulation"]
        self.assertIn("test:pure", s["requirements_per_min"])
        self.assertFalse(s["feasible_confirmed"])

    def test_shared_supplier_off_and_reactivation(self):
        for m in self.m:
            if m["b"] == "test:wash":
                m["s"] = "IDLE"
        r = self.report()["simulation"]
        self.assertEqual(r["before_per_min"], 0)
        self.assertEqual(r["without_build_per_min"], 96)
        self.assertEqual(r["reactivations"], 4)
        self.assertEqual(r["additions"], 6)

    def test_instantaneous_load_is_not_an_average(self):
        limited = self.report(max_eut=8, target_per_min=0.5)["simulation"]
        self.assertEqual(limited["after_per_min"], 0)
        self.assertFalse(limited["target_met"])
        self.assertEqual(limited["power"]["largest_cycle_eut"], 32)
        stagger = self.report(max_eut=64, target_per_min=2)["simulation"]
        self.assertIsNone(stagger["target_met"])
        self.assertTrue(stagger["power"]["needs_scheduling"])
        self.assertEqual(stagger["power"]["simultaneous_peak_eut"], 128)

    def test_whole_stations_separate_demand_and_installed_ceiling(self):
        line = self.report(target_per_min=98)["simulation"]
        self.assertEqual(line["after_per_min"], 108)
        self.assertEqual(line["requirements_per_min"]["test:water"], 10800)
        self.assertEqual(line["extra_per_min"]["test:ore"], 6)
        point = line["operating_point"]
        self.assertEqual((point["per_min"], point["gain_per_min"]), (98, 2))
        self.assertEqual(point["requirements_per_min"]["test:water"], 9800)
        self.assertEqual(point["extra_per_min"]["test:ore"], 1)

    def test_disconnected_and_revoked_during_calculation(self):
        from monifactory_assistant.mcp_server import capacity

        original = capacity.analyse

        def disappear(*args, **kwargs):
            result = original(*args, **kwargs)
            self.game.update("identite_monde", session="d" * 32)
            return result

        with (
            patch.object(capacity, "analyse", side_effect=disappear),
            self.assertRaises(service.Unavailable),
        ):
            self.report()

    def test_selected_branch_is_not_the_first_active_peer(self):
        selected = next(m for m in self.m if m["p"] == [1, 0, 3])
        selected.update(on=0, s="SUSPEND")
        r = self.report(position=selected["p"])
        point = r["production_graph"]["selected_station"]
        self.assertFalse(point["active_in_model"])
        self.assertEqual(point["position"], selected["p"])
        self.assertEqual(point["state"], "SUSPEND")
        self.assertIn(selected["p"], [c["at"] for c in r["simulation"]["changes"]])

    def test_route_count_cap_remains_visible_with_an_empty_queue(self):
        from monifactory_assistant.mcp_server import transport
        from tests.benchmarks.mcp_v3_oracle import fluid_routes

        data = fluid_routes()
        data["machines"] = data["machines"][:1] + [
            {"p": [x, y, z], "b": "test:sink"}
            for x in range(1, 71)
            for y, z in ((1, 0), (-1, 0), (0, 1), (0, -1))
        ]
        data["tuyaux"] = [[x, 0, 0, 0, 63, 0] for x in range(1, 71)]
        result = transport.query(data, (0, 0, 0), "fluid", "test:ethylene", 100, "normal")
        self.assertEqual(result["alternatives_at_start"], 256)
        self.assertTrue(result["flow"]["bounded"])

    def test_idle_chemical_buffer_is_not_a_measured_delivery(self):
        self.m.append(
            dict(p=[7, 12, 9], b="test:reactor", s="IDLE", ci=2, fi=[["test:olefin", 31, 1000]])
        )
        graph = self.report(item="test:olefin")["production_graph"]
        self.assertEqual(graph["unit"], "mB")
        (row,) = graph["buffers"]
        self.assertEqual((row["unit"], row["amount"], row["circuit"]), ("mB", 31, 2))
        self.assertEqual(row["side"], "input")
        self.assertIsNone(row["delivered_per_min"])
        self.assertIsNone(graph["measured_per_min"])

    def test_stdio_constraints_and_budget(self):
        with connection(self.game.game) as c:
            for kw in [
                dict(quantity=1),
                dict(max_eut=-1),
                dict(target_per_min=True),
                dict(supplies=[{"item": "test:water", "per_min": 2, "unit": "L"}]),
                dict(supplies=[vars(supplies(1)[0])] * 2),
                dict(supplies=[{"item": "test:water", "per_min": 2, "unit": "item"}]),
                *(
                    dict(supplies=[dict(item=item, per_min=2, unit=unit, external=external)])
                    for item, unit, external in (
                        ("test:water", "mB", "true"),
                        ("test:water", "item", True),
                        ("test:dust", "item", True),
                        ("test:elsewhere", "item", True),
                    )
                ),
            ]:
                self.assertTrue(
                    c.call("production", item="test:dust", **({"target_per_min": 120} | kw))[
                        "isError"
                    ]
                )
            for detail in service.SIZES:
                r = c.call("production", position=[1, 0, 3], target_per_min=120, detail=detail)
                self.assertFalse(r["isError"], r)
                d = r["structuredContent"]
                self.assertEqual(d["simulation"]["after_per_min"], 120)
                self.assertLessEqual(len(service.encode(d)), service.SIZES[detail])
