"""Rejeu des trames serveur 16 et des budgets sur une branche synthétique."""

import copy
import json
import unittest

from monifactory_assistant.mcp_server import multiblocks, patterns, power
from monifactory_assistant.mcp_server.snapshots import now_ms
from tests.mcp_client import connection
from tests.test_kubejs_exports import run_script
from tests.test_mcp_power import scenario_d
from tests.test_mcp_recipes import CELL
from tests.test_mcp_server import SCOPE, Game, save
from tests.test_mcp_v3_networks_ae2 import FOUR, ONE
from tests.test_server_base import only_survey
from tests.test_server_patterns import run


class SharedTap(unittest.TestCase):
    def test_idle_controller_and_extra_hatch_use_separate_limits_on_the_same_tap(self):
        data = scenario_d()
        pos = (1, 2, 0)
        check = power.ExtensionCheck(data)
        self.assertEqual(check({pos: 15360}, existing={pos})["shortfall_eut"], 7168)
        self.assertEqual(check({pos: 15360}, existing_loads={pos: 7680})["shortfall_eut"], 0)
        limited = check({pos: 15360}, existing_loads={pos: 10000})
        self.assertEqual(limited["shortfall_eut"], 1808)
        self.assertIn((1, 1, 0), limited["limiting_segments"])
        data["types_tuyaux"][0]["a"] = 6
        line = power.ExtensionCheck(data)({pos: 15360}, existing_loads={pos: 7680})
        self.assertEqual(line["shortfall_eut"], 15360 - 6 * 2048)
        for invalid in (0, True, 1.5, 15361):
            with self.assertRaises(ValueError):
                check({pos: 15360}, existing_loads={pos: invalid})
        with self.assertRaises(ValueError):
            check({pos: 15360}, existing_loads={pos: 10}, existing={pos})


class FirstCycle(unittest.TestCase):
    def report(self, base, offsets=(0, 40, 80), reserve=352000, supply=14000, **kwargs):
        sim = power.PowerSimulation(
            starts=[power.Start((x, 2, 0), t) for x, t in zip((1, 2, 5), offsets)],
            reserve_eu=reserve,
            supply_eut=supply,
            **kwargs,
        )
        return power.query(base, simulation=sim)

    def test_two_furnaces_one_freezer_end_before_the_continuous_budget(self):
        report = self.report(scenario_d())
        comparison = report["start_comparison"]
        self.assertEqual(comparison["whole_ticks_covered"], 118)
        finite = comparison["first_cycle"]
        self.assertEqual(finite["starts_eu"], 64 * (2 * 7680 + 6400))
        together, delayed = finite["simultaneous"], finite["staggered"]
        self.assertEqual(together["ticks"], 64)
        self.assertEqual(together["peak_eut"], 21760)
        self.assertEqual(together["required_reserve_eu"], 7760 * 64)
        self.assertEqual(together["reserve_gap_eu"], 144640)
        self.assertFalse(together["charges_covered"])
        self.assertEqual(delayed["ticks"], 144)
        self.assertEqual(delayed["peak_eut"], 15360)
        self.assertEqual(delayed["required_reserve_eu"], 24 * 1360 + 24 * 80)
        self.assertEqual(delayed["reserve_gap_eu"], 0)
        self.assertTrue(delayed["charges_covered"])

    def test_each_time_slice_respects_the_shared_cable_and_hatch(self):
        for rating, extra_pos, active, covered in (
            (8, None, False, True),
            (7, None, False, False),
            (8, None, True, False),
            (8, 2, False, False),
        ):
            base = scenario_d()
            base["types_tuyaux"][0]["a"] = rating
            if active:
                base["machines"][6]["s"] = "WORKING"
            if extra_pos:
                # La somme ne suffit pas. Le deuxième hatch individuel reste limitant.
                base["machines"][4]["rc"]["eu"] = 8300
                base["machines"][2]["rc"]["eu"] = 6000
            report = self.report(base, supply=100000)
            finite = report["start_comparison"]["first_cycle"]
            if extra_pos:
                self.assertIn("recipe_conditions", finite["issues"])
                continue
            self.assertFalse(finite["simultaneous"]["charges_covered"])
            self.assertEqual(finite["staggered"]["charges_covered"], covered)
            self.assertEqual(
                finite["staggered"]["distribution_deficit_peak_eut"],
                max(0, 15360 + 7680 * active - 2048 * rating),
            )
            # Couvrir les recettes ne garantit pas la recharge simultanée.
            self.assertIn("recharge_overload", [a["code"] for a in report["diagnosis"]])

    def test_intervals_match_an_independent_tick_by_tick_reference(self):
        for offsets in ((0, 1, 5), (9, 0, 37), (8, 8, 8), (0, 11, 24), (10, 4, 17)):
            base = scenario_d()
            base["machines"][6]["s"] = "WORKING"
            for x, duration in zip((1, 2, 5), (11, 13, 7)):
                base["machines"][2 * x]["rc"]["du"] = duration
            schedule = tuple(zip(offsets, (11, 13, 7), (7680, 7680, 6400)))
            demand = [
                7680 + sum(eu for t, n, eu in schedule if t <= tick < t + n)
                for tick in range(max(t + n for t, n, _ in schedule))
            ]
            needed = sum(max(0, value - 14000) for value in demand)
            for reserve in (None, needed - 1, needed):
                result = self.report(base, offsets, reserve)["start_comparison"]
                profile = result["first_cycle"]["staggered"]
                self.assertEqual(profile["peak_eut"], max(demand))
                self.assertEqual(profile["required_reserve_eu"], needed)
                self.assertEqual(
                    profile["charges_covered"], None if reserve is None else reserve >= needed
                )

    def test_only_a_complete_duration_and_configured_idle_machine_give_a_cycle(self):
        for change in (
            lambda m: m["rc"].update(du=0),
            lambda m: m["rc"].update(partial=True),
            lambda m: m.update(pr=6),
            lambda m: m.update(s="WORKING"),
            lambda m: m.update(ev=512),
            lambda m: m.update(on=0),
        ):
            base = scenario_d()
            change(base["machines"][2])
            row = self.report(base)["start_comparison"]
            self.assertTrue(row["first_cycle"]["issues"])
            self.assertNotIn("staggered", row["first_cycle"])
        for override in (
            dict(amps=[power.AmpChange((1, 1, 0), 16)]),
            dict(demand=[power.Load((5, 2, 0), 99)]),
        ):
            row = self.report(scenario_d(), **override)["start_comparison"]
            self.assertIn("duration", row["first_cycle"]["issues"])

    def test_native_cleanroom_key_and_hatch_voltage_conflict(self):
        _, survey = only_survey("diagnostics")
        # Le banc KubeJS fournit une condition alternative. La rendre obligatoire ici.
        condition = next(
            m["rc"]["conditions"][0]
            for m in survey["trame"]["machines"]
            if m.get("rc", {}).get("conditions")
        )
        base = scenario_d()
        machine = base["machines"][2]
        machine["rc"]["conditions"] = [{**condition, "or": False}]
        base["machines"].append(
            {
                "b": multiblocks.CLEANROOM,
                "p": [-1, 2, 0],
                "f": 1,
                "clean": {"receivers": [machine["p"]], "ready": False},
            }
        )
        comparison = self.report(base)["start_comparison"]
        self.assertIn("cleanroom", comparison["controller_checks"][0]["blockers"])
        self.assertIsNone(comparison["whole_ticks_covered"])
        machine["rc"]["conditions"] = [condition]
        machine["ev"] = 512
        comparison = self.report(base)["start_comparison"]
        self.assertIn("controller_conflict", comparison["reserve_limits"])
        self.assertNotIn("cleanroom", comparison["controller_checks"][0]["blockers"])
        self.assertIsNone(comparison["whole_ticks_covered"])


class NativeSignals(Game):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.server = run("identites-demande")
        cls.denied = run("identites-demande-retrait")

    def forward(self, sent):
        self.assertEqual(sent["parties"], 1)
        self.assertEqual((sent["accesRefuses"], sent["lecturesPrivees"]), (0, 0))
        # Le client réel vérifie la portée. La publication Forge est simulée sur disque.
        result = run_script(
            self,
            "var frame = "
            + json.dumps(sent["trame"])
            + r""";
            var W = 'm1_' + '1'.repeat(64), S = '2'.repeat(32);
            identiteForge.monde = () => W;
            identiteForge.session = () => S;
            identiteForge.releveCourant = () => true;
            tick(20);
            PatternsStub.transmettre = (d,n,m,s,dim) => {
              r = {world:m, session:s, dimension:dim, frame:JSON.parse(d.getString('p0'))};
              return true;
            };
            const keys = {assistant_monde: W, assistant_session: S, p0:JSON.stringify(frame)};
            recevoirs['assistant_ia_patterns']({data:{getInt: () => 1, getString: k => keys[k] || ''}});
            """,
        )
        self.assertEqual(result["world"], SCOPE["monde_actif"])
        self.assertEqual(result["session"], SCOPE["session_monde"])
        self.assertEqual(result["dimension"], sent["trame"]["dimension"])
        self.assertEqual(result["frame"], sent["trame"])
        return result["frame"]

    def publish(self, frame):
        save(self.directory, self.data)
        # Seule l'horloge change dans le montage. Les intervalles du script sont conservés.
        stamp = now_ms()
        delta = stamp - frame["t"]
        dimension = frame["dimension"]
        for grid in frame["reseaux"]:
            for cpu in grid["cpus"]:
                cpu["sample_ms"] += delta
        frame.update(t=stamp, recu=stamp, debut=frame["debut"] + delta)
        self.update("identite_monde", dimension=dimension)
        for name in self.data.keys() - {"identite_monde", "patterns_me"}:
            self.update(name, dimension_monde=dimension, dimension=dimension)
        # Une trame de refus remplace tout le fichier, aucune clé du relevé précédent.
        (self.directory / "patterns_me.json").write_text(
            json.dumps({**SCOPE, **frame, "dimension_monde": dimension}), encoding="utf-8"
        )

    def test_authorized_16k_chain_then_provider_right_revoked_over_stdio(self):
        with connection(self.game) as client:
            self.publish(self.forward(self.server))
            args = {"item": CELL, "detail": "detailed"}
            result = client.call("patterns", **args)["structuredContent"]
            primary, other = result["autocraft"]
            self.assertEqual(primary["cpu"]["matching_jobs"], 1)
            self.assertEqual(result["crafting_cpus"][0]["job"]["progress"], 10)
            self.assertTrue(result["crafting_cpus"][0]["job"]["job_epoch"])
            self.assertTrue(primary["coverage_complete"])
            self.assertIsNone(primary["blocked_job"])
            self.assertIsNone(primary["result_returned"])
            self.assertEqual(other["first_gap"]["code"], "pattern_absent_in_grid")
            self.assertEqual(primary["stock_allocated"][FOUR], 1)
            gap = primary["first_gap"]
            self.assertEqual(gap["path"], [CELL, FOUR, ONE])
            self.assertEqual(gap["providers"], [[4, 64, 2]])
            self.assertEqual(gap["code"], "input_shortfall")
            self.assertEqual((gap["stock_seen"], gap["uncovered"]), (0, 3))
            self.assertEqual(gap["stock_basis"], "pattern_counter")
            self.publish(self.forward(self.denied))
            self.assertTrue(
                client.call("patterns", **args, expected_proof=result["proof"])["isError"]
            )
            after = client.call("patterns", **args)["structuredContent"]
            self.assertFalse(after["observations"])
            self.assertNotIn("autocraft", after)
            self.assertNotIn("crafting_cpus", after)
            self.assertNotIn(ONE, json.dumps(after))

    def test_zero_counter_requires_an_exact_complete_and_typed_v16_input(self):
        for change in (
            lambda d: d.update(version_serveur=15),
            lambda d: d.update(stock_partiel=True),
            lambda d: d.update(tronque=True),
            lambda d: d["patterns"][1]["i"][0].pop(),
            lambda d: d["reseaux"][0].pop("stock_fluides"),
            lambda d: d["reseaux"][0].update(stock_ambigu=[ONE], stock_ambigu_total=1),
            lambda d: d["reseaux"][0].update(stock_ambigu_total=100),
        ):
            data = copy.deepcopy(self.server["trame"])
            change(data)
            gap = patterns.query(None, data, CELL, {}, "normal")["autocraft"][0]["first_gap"]
            self.assertEqual(gap["code"], "stock_unknown")
            self.assertIsNone(gap["uncovered"])

    def test_multiple_readings_of_the_same_key_must_agree(self):
        data = copy.deepcopy(self.server["trame"])
        data["patterns"][1]["i"].append([[ONE], 1, 7])
        gap = patterns.query(None, data, CELL, {}, "normal")["autocraft"][0]["first_gap"]
        self.assertEqual(gap["code"], "stock_conflict")

    def test_duplicate_identity_or_stale_cpu_does_not_confirm_a_job(self):
        for change in (
            lambda cpu, frame: cpu.update(sample_ms=frame["debut"] - 1),
            lambda cpu, frame: cpu.update(busy=False),
            lambda cpu, frame: cpu["job"].update(progress=33),
            lambda cpu, frame: frame["reseaux"][1].update(cpus=[dict(cpu, p=[78, 64, 3])]),
        ):
            data = copy.deepcopy(self.server["trame"])
            change(data["reseaux"][0]["cpus"][0], data)
            report = patterns.query(None, data, CELL, {}, "normal")
            self.assertTrue(report["cpus_partial"])
            self.assertIsNone(report["autocraft"][0]["cpu"]["matching_jobs"])
        data = copy.deepcopy(self.server["trame"])
        data["reseaux"][1]["grid_epoch"] = data["reseaux"][0]["grid_epoch"]
        report = patterns.query(None, data, CELL, {}, "normal")
        self.assertNotIn("autocraft", report)
        self.assertNotIn("crafting_cpus", report)
