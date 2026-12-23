"""Cas V3 sur montages fictifs. L’autonomie concerne une charge et une route précises."""

import copy
import unittest

from monifactory_assistant.mcp_server import multiblocks, power
from monifactory_assistant.mcp_server.service import SIZES, Service, encode
from tests.test_mcp_power import EAST, UP, WEST, load, network, scenario_a, scenario_d
from tests.test_mcp_server import Game, save
from tests.test_mcp_v2 import options


class StartBudget(Game):
    def test_running_load_explains_why_delaying_the_start_is_impossible(self):
        base = scenario_d()
        base["machines"][2]["s"] = "WORKING"
        self.update("base", **base)
        sim = power.PowerSimulation(starts=[power.Start((1, 2, 0), 40)])
        report = Service(self.reader, history=False).call("power", options(simulation=sim))
        self.assertIn("déjà en marche", report["summary"])
        self.assertFalse(report["observations"])
        self.assertNotIn("start_comparison", report)

    def test_line_and_diagnosis_do_not_promise_a_gain_refused_by_the_branch(self):
        base = scenario_d()
        for i, recipe, ingredient, product, ticks, eut in [
            (2, "test:finish", "test:a", "test:x", 100, 7680),
            (4, "test:start", "test:ore", "test:a", 50, 128),
        ]:
            base["machines"][i].update(
                s="WORKING",
                rc=dict(id=recipe, ii=[[ingredient, 1]], oi=[[product, 1]], du=ticks, eu=eut),
            )
        service = Service(self.reader, history=False)
        q = options(
            item="test:x",
            target_per_min=13,
            detail="detailed",
            supplies=[],
            max_additions=1,
            max_eut=None,
            horizon_minutes=None,
            stock_only=False,
            keep_tier=True,
        )
        for amps in (32, 4):
            base["types_tuyaux"][0]["a"] = amps
            self.update("base", **base)
            report = service.call("production", q)
            scenario = report["simulation"]
            line = report["installed_line"]
            self.assertEqual(line["nominal_per_min"], 12)
            if amps == 32:
                self.assertEqual(line["extra_station_gain_per_min"], 12)
                self.assertEqual(report["diagnosis"][0]["gain_per_min"], 12)
                continue
            self.assertEqual(scenario["single_power"], "limited")
            self.assertEqual(scenario["power"]["routable_eut"], 384)
            self.assertIsNone(scenario["gain_per_min"])
            self.assertIsNone(line["extra_station_gain_per_min"])
            self.assertEqual(line["nominal_extra_station_gain_per_min"], 12)
            self.assertIsNone(report["diagnosis"][0]["gain_per_min"])
            self.assertIn("électrique", report["diagnosis"][0]["cause"])

    def test_16_phases_keep_final_load_and_last_blocker_even_in_summary(self):
        base = scenario_d()
        for x in range(9, 17):
            hatch, controller = copy.deepcopy(base["machines"][1:3])
            hatch["p"][0] = controller["p"][0] = controller["parts"][0][0] = x
            base["machines"].extend([hatch, controller])
            base["tuyaux"][-1][4] |= EAST
            base["tuyaux"].append([x, 0, 0, 0, WEST | UP])
        for m in base["machines"][2::2]:
            m["rc"]["id"] = "example:" + "x" * 112
        base["machines"][-1]["rc"]["temperature"] = 9000
        self.data["base"].update(base)
        save(self.directory, self.data)
        service = Service(self.reader, history=False)
        sim = power.PowerSimulation(
            starts=[power.Start((x, 2, 0), (x - 1) * 40) for x in range(1, 17)],
            supply_eut=14000,
            reserve_eu=352000,
        )
        for detail, size in (("summary", 3), ("normal", 8), ("detailed", 16)):
            report = service.call("power", options(detail=detail, simulation=sim))
            self.assertLessEqual(len(encode(report)), SIZES[detail])
            row = report["start_comparison"]
            self.assertEqual(len(row["controller_checks"]), size)
            self.assertIn("recipe_conditions", row["reserve_limits"])
            self.assertTrue(any("temperature" in c["blockers"] for c in row["controller_checks"]))
            self.assertEqual(row["phases"][-1]["demand_eut"], 12 * 7680 + 4 * 6400)
            if detail == "summary":
                self.assertEqual(row["phases_count"], 16)
                self.assertEqual(row["controller_count"], 16)
                self.assertTrue(row["details_limited"])


class SharedLines(unittest.TestCase):
    def test_upstream_reserve_cannot_fix_undersized_diode(self):
        sim = power.PowerSimulation(supply_eut=1200, reserve_eu=84800)
        row = network(power.query(scenario_a(1), simulation=sim))
        self.assertEqual(row["deficit_eut"], 3712)
        self.assertNotIn("upstream_reserve_ticks", row)
        self.assertIn("distribution", row["reserve_limits"])

    def test_missing_telemetry_never_borrows_a_reserve(self):
        for issue in ("unknown_load", "losses", "incomplete", "overvoltage"):
            base = scenario_a(4)
            if issue == "unknown_load":
                del base["machines"][-1]["rc"]
            if issue == "losses":
                base["types_tuyaux"][1]["perte"] = 1
            if issue == "incomplete":
                base["incomplets"] = 1
            if issue == "overvoltage":
                base["types_tuyaux"][1]["v"] = 512
            with self.subTest(issue=issue):
                sim = power.PowerSimulation(supply_eut=1000, reserve_eu=20000)
                self.assertNotIn(
                    "upstream_reserve_ticks", network(power.query(base, simulation=sim))
                )
                self.assertEqual(power.extension_margin(base, {(3, 1, 0): 64})["status"], "unknown")

    def test_no_double_credit_from_two_branches_or_two_plans(self):
        base = scenario_a(4)
        original = copy.deepcopy(base)
        check = power.ExtensionCheck(base)
        # 8192 - 3 * 1920 = 2432 EU/t disponibles pour les deux ajouts ensemble.
        single = check({(3, 1, 0): 1920})
        self.assertEqual(single["status"], "conditional")
        self.assertEqual(single["shortfall_eut"], 0)
        double = check({(3, 1, 0): 1920, (5, 1, 0): 1920})
        self.assertEqual(double["status"], "limited")
        self.assertEqual(double["requested_eut"], 3840)
        self.assertEqual(double["routable_eut"], 2432)
        self.assertEqual(double["shortfall_eut"], 1408)
        self.assertIn((2, 0, 0), double["limiting_segments"])
        self.assertEqual(check({(3, 1, 0): 1920}), single)
        self.assertEqual(original, base)

    def test_upstream_load_and_missing_target(self):
        base = scenario_a(4)
        base["machines"].append(load(1))
        base["tuyaux"][0][4] |= UP
        base["machines"][0]["en"][-1] = 4
        check = power.ExtensionCheck(base)
        self.assertEqual(check({(3, 1, 0): 800})["shortfall_eut"], 288)
        self.assertEqual(check({(2, 0, 0): 10})["status"], "unknown")
        self.assertEqual(check({(55, 0, 0): 10})["status"], "unknown")
        self.assertEqual(
            power.extension_margin(scenario_a(None), {(5, 1, 0): 1})["status"], "unknown"
        )

    def test_idle_controller_keeps_its_hatch_limit(self):
        data = scenario_d()
        pos = (1, 2, 0)
        checked = power.extension_margin(data, {pos: 10000}, existing={pos})
        self.assertEqual(checked["status"], "limited")
        self.assertEqual(checked["shortfall_eut"], 1808)
        self.assertIn((1, 1, 0), checked["limiting_segments"])
        self.assertEqual(power.extension_margin(data, {pos: 10000})["status"], "conditional")

    def test_partial_coverage_cannot_erase_a_proved_limit_on_another_line(self):
        data = scenario_a(4)
        data["types_tuyaux"][1]["perte"] = 3
        checked = power.extension_margin(data, {(3, 1, 0): 3000, (9, 9, 9): 320})
        self.assertEqual(checked["status"], "limited")
        self.assertEqual(checked["shortfall_lower_eut"], 568)
        self.assertIsNone(checked["routable_eut"])
        self.assertEqual(checked["issues"], ["connection", "losses"])


class Starts(unittest.TestCase):
    def timeline(self, base, reserve=352000, supply=14000, delays=(0, 40, 80)):
        sim = power.PowerSimulation(
            starts=[power.Start((x, 2, 0), t) for x, t in zip((1, 2, 5), delays)],
            supply_eut=supply,
            reserve_eu=reserve,
        )
        return power.query(base, simulation=sim)["start_comparison"]

    def test_two_furnaces_one_freezer_same_grid(self):
        base = scenario_d()
        original = copy.deepcopy(base)
        row = self.timeline(base)
        self.assertEqual(row["current"]["loads"], 0)
        self.assertEqual([s["demand_eut"] for s in row["phases"]], [7680, 15360, 21760])
        self.assertEqual(row["simultaneous"]["deficit_eut"], 7760)
        self.assertAlmostEqual(row["simultaneous"]["reserve_ticks"], 352000 / 7760, places=2)
        # 40 ticks à 1360 EU/t avant l’arrivée du dernier poste.
        self.assertEqual(row["phases"][-1]["reserve_at_start_eu"], 297600)
        self.assertAlmostEqual(row["staggered_reserve_ticks"], 80 + 297600 / 7760, places=2)
        self.assertEqual(row["steady_deficit_eut"], 7760)
        self.assertIsNone(row["accepted_generation_eut"])
        self.assertEqual(base, original)

    def test_existing_demand_survives_and_reserve_exhausts_before_last_start(self):
        base = scenario_d()
        base["machines"][6]["s"] = "WORKING"
        row = self.timeline(base, reserve=27200)
        self.assertEqual(row["current"]["recipe_demand_eut"], 7680)
        self.assertEqual(row["staggered_reserve_ticks"], 20)
        self.assertFalse(row["all_starts_covered"])
        self.assertIsNone(row["phases"][-1]["reserve_at_start_eu"])

    def test_only_whole_ticks_support_a_start_without_a_reserve_recharge_credit(self):
        row = self.timeline(scenario_d(), reserve=1, supply=21758, delays=(0, 0, 50))
        self.assertEqual(row["whole_ticks_covered"], 50)
        self.assertFalse(row["all_starts_covered"])
        self.assertEqual(row["staggered_reserve_ticks"], 50.5)
        row = self.timeline(scenario_d(), reserve=None, supply=21760)
        self.assertEqual(row["steady_deficit_eut"], 0)
        self.assertIsNone(row["staggered_reserve_ticks"])
        self.assertTrue(row["all_starts_covered"])

    def test_every_staggered_start_matches_a_tick_by_tick_reference(self):
        # Le témoin calcule directement le débit de chaque tick et débite la même réserve.
        for delays in ((9, 2, 18), (0, 0, 0), (7, 7, 9), (31, 25, 1)):
            for reserve in (0, 1, 1360, 13_600, 50_000, 129_123):
                row = self.timeline(scenario_d(), reserve=reserve, supply=14000, delays=delays)
                left = reserve
                for tick in range(100):
                    draw = sum(eut for t, eut in zip(delays, (7680, 7680, 6400)) if tick >= t)
                    left -= max(0, draw - 14000)
                    if left < 0:
                        break
                with self.subTest(delays=delays, reserve=reserve):
                    self.assertEqual(row["whole_ticks_covered"], tick)

    def test_insufficient_line_and_partial_machine(self):
        base = scenario_d()
        base["types_tuyaux"][0]["a"] = 8
        row = self.timeline(base)
        self.assertEqual(row["distribution_deficit_eut"], 5376)
        self.assertIsNone(row["staggered_reserve_ticks"])
        self.assertIn("distribution", row["reserve_limits"])
        base = scenario_d()
        del base["machines"][4]["rc"]
        row = self.timeline(base)
        self.assertIsNone(row["staggered_reserve_ticks"])
        self.assertIsNone(row["steady_deficit_eut"])
        self.assertIn("unknown_load", row["reserve_limits"])

    def test_unformed_or_unverified_controller_suspends_simulation(self):
        for change in (
            {"f": 0},
            {"parts_partial": True},
            {"parts": []},
            {"parts": [[1, 1, 0], [1, 1, 0]]},
        ):
            data = scenario_d()
            data["machines"][2].update(change)
            row = self.timeline(data)
            self.assertIn("controller", row["reserve_limits"])
            self.assertIsNone(row["staggered_reserve_ticks"])
            self.assertIsNone(row["all_starts_covered"])

    def test_schedule_validation_and_ambiguous_starts(self):
        q = power.Start((1, 2, 0), 0)
        for build in (
            lambda: power.Start((1, 2, 0), -1),
            lambda: power.Start((1, 2, 0), True),
            lambda: power.Start((1, 2, 0), 1000001),
            lambda: power.PowerSimulation(starts=[q, q]),
            lambda: power.PowerSimulation(starts=[q], simultaneous=True),
            lambda: power.PowerSimulation(starts=[power.Start((x, 2, 0), 0) for x in range(17)]),
            lambda: power.query(scenario_a(2), simulation=power.PowerSimulation(starts=[q])),
            lambda: power.query(
                scenario_d(),
                (1, 0, 0),
                simulation=power.PowerSimulation(starts=[power.Start((1, 1, 0), 0)]),
            ),
        ):
            with self.assertRaises(ValueError):
                build()

    def test_stated_conditions_are_not_deduced_from_overclock(self):
        base = scenario_d()
        ctrl = base["machines"][2]
        ctrl["rc"].update(
            temperature=3000, conditions=[{"key": "cleanroom", "reverse": False, "or": False}]
        )
        row = multiblocks.query(base, (1, 2, 0))["observations"][0]
        self.assertIn("temperature", row["last_recipe_check"]["blockers"])
        self.assertIn("cleanroom", row["last_recipe_check"]["unknown"])
        self.assertIn("maintenance", row["last_recipe_check"]["unknown"])
        self.assertFalse(row["last_recipe_check"]["admissible"])
        self.assertIn("recipe_conditions", self.timeline(base)["reserve_limits"])
        ctrl["rc"]["temperature"] = 2800
        base["machines"].append(
            {
                "b": multiblocks.CLEANROOM,
                "p": [-1, 2, 0],
                "f": 1,
                "clean": {"receivers": [ctrl["p"]], "ready": False},
            }
        )
        check = multiblocks.query(base, (1, 2, 0))["observations"][0]["last_recipe_check"]
        self.assertIn("cleanroom", check["blockers"])
        ctrl["rc"]["conditions"][0]["reverse"] = True
        check = multiblocks.query(base, (1, 2, 0))["observations"][0]["last_recipe_check"]
        self.assertNotIn("cleanroom", check["blockers"])
        self.assertIn("conditions", check["unknown"])
