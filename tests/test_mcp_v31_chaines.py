"""Trames synthétiques. Les recettes candidates et chances ne prouvent aucun transfert."""

from monifactory_assistant.mcp_server import service
from tests.test_mcp_server import Game
from tests.test_mcp_v2 import options
from tests.test_mcp_v3_holdout import station


class ProductionEvidence(Game):
    def report(self, rows, item="lab:bonus", **kwargs):
        self.update("base", machines=rows, tuyaux=[])
        params = dict(
            item=item,
            detail="detailed",
            target_per_min=120,
            supplies=[],
            max_additions=64,
            max_eut=None,
            horizon_minutes=None,
            stock_only=False,
            keep_tier=True,
        )
        return service.Service(self.reader, history=False).call(
            "production", options(**(params | kwargs))
        )

    def test_flat_buffers_drop_mixed_units_and_invalid_contents(self):
        m = station(0, "lab:a", 200, [["lab:raw", 1]], [["lab:mid", 1]])
        for fields, entering, leaving in (
            (
                dict(
                    ei=[["lab:y", 2]],
                    fi=[["lab:y", 500, 1000]],
                    eo=[["lab:x", 2, 64]],
                    fo=[["lab:x", 500, 1000]],
                ),
                {},
                {},
            ),
            (dict(fo=[["lab:x", 500, 100]], fi=[["lab:y", 99, 2]]), {}, {}),
            (dict(eo=[["lab:x", 2]], items_partial=True), {}, {}),
            (dict(ei=[["lab:y", 2]], fo=[["lab:x", 500, 1000]]), {"lab:y": 2}, {"lab:x": 500}),
        ):
            result = self.report([dict(m, **fields)], item="lab:mid")
            cycle = next(
                row for row in result["observations"] if row["basis"] == "last_machine_recipe"
            )
            self.assertEqual(cycle["seen_inputs"], entering)
            self.assertEqual(cycle["seen_outputs"], leaving)

    def test_multiple_stations_never_sum_unknown_overlapping_tanks(self):
        a = station(0, "lab:a", 200, [["lab:raw", 1]], [], of=[["lab:liquid", 1]])
        b = station(1, "lab:b", 100, [], [["lab:x", 1]], fluids=[["lab:liquid", 1]])
        for qty, count, expected in ((500, 1, None), (70, 1, 70), (70, 2, None)):
            producers = [dict(a, p=[0, 0, i], fo=[["lab:liquid", qty, 100]]) for i in range(count)]
            r = self.report([*producers, b], item="lab:x")
            self.assertEqual(r["installed_line"]["stages"][0]["output_slots_seen"], expected)

    def test_secondary_product_is_not_an_unlimited_supply(self):
        mid, other = ["lab:mid", 1], ["lab:other", 1]
        a = station(0, "lab:a", 200, [["lab:raw", 1]], [other, mid])
        b = station(1, "lab:b", 100, [mid], [["lab:x", 1]])
        c = station(2, "lab:c", 50, [["lab:x", 1]], [["lab:y", 1]])
        for outputs in ([other, mid], [mid, other]):
            a["rc"]["oi"] = outputs
            for state in ("WORKING", "IDLE"):
                a["s"] = state
                r = self.report([a, b, c], item="lab:y", target_per_min=12)
                self.assertEqual(
                    r["production_graph"]["nominal_per_min"], 6 if state == "WORKING" else 0
                )
                if "installed_line" in r:
                    self.assertEqual(state, "WORKING")
                    self.assertEqual(r["installed_line"]["nominal_per_min"], 6)
                    self.assertEqual(r["installed_line"]["extra_station_gain_per_min"], 6)

    def test_primary_output_stacks_and_chances_match_the_graph(self):
        mid = ["lab:mid", 1]
        bonus = ["lab:mid", 8, 0.25]
        a = station(0, "lab:a", 200, [["lab:raw", 1]], [mid])
        b = station(1, "lab:b", 100, [mid], [["lab:x", 1]])
        for stacks, rate, gain in (
            ([mid, mid], 12, 0),
            ([bonus, mid, ["lab:mid", 1, 1]], 12, 0),
            ([mid, bonus], 6, 6),
        ):
            a["rc"]["oi"] = stacks
            r = self.report([a, b], item="lab:x", target_per_min=12)
            self.assertEqual(r["installed_line"]["nominal_per_min"], rate)
            self.assertEqual(r["production_graph"]["nominal_per_min"], rate)
            self.assertEqual(r["simulation"]["before_per_min"], rate)
            self.assertEqual(r["diagnosis"][0]["gain_per_min"], gain)
            self.assertEqual(r["simulation"]["best_single_gain_per_min"], gain)
        a["rc"].update(oi=[mid], of=[mid])
        self.assertNotIn("installed_line", self.report([a, b], item="lab:x"))

    def test_disabled_upstream_is_not_an_unlimited_external_supply(self):
        a = station(0, "lab:a", 200, [["lab:raw", 1]], [["lab:mid", 1]])
        b = station(1, "lab:b", 100, [["lab:mid", 1]], [["lab:x", 1]])
        c = station(2, "lab:c", 100, [["lab:x", 1]], [["lab:y", 1]])
        for rows, item in (([a, b], "lab:x"), ([a, b, c], "lab:y")):
            a["maintenance"] = 1
            r = self.report(rows, item=item, target_per_min=12)
            self.assertNotIn("installed_line", r)
            self.assertEqual(r["production_graph"]["nominal_per_min"], 0)
            self.assertFalse(any(d.get("gain_per_min") for d in r["diagnosis"]))
            a["maintenance"] = 0
            r = self.report(rows, item=item, target_per_min=12)
            self.assertEqual(r["installed_line"]["nominal_per_min"], 6)

    def test_emi_duplicate_stack_fallback_preserves_partial_validation(self):
        self.part["recettes"].append(
            "gtceu:assembler | lab:raw => lab:mid + lab:mid + lab:mid (25%) | lab:a | 200t 32EU/t"
        )
        self.manifest["nombre"] = len(self.part["recettes"])
        self.write()
        a = station(0, "lab:a", 200, [["lab:raw", 1]], [["lab:mid", 1]], partial=True)
        b = station(1, "lab:b", 100, [["lab:mid", 1]], [["lab:x", 1]])
        r = self.report([a, b], item="lab:x", target_per_min=12)
        self.assertEqual(r["installed_line"]["nominal_per_min"], 12)
        self.assertEqual(r["production_graph"]["nominal_per_min"], 12)
        a["rc"]["oi"] *= 3
        self.assertNotIn("installed_line", self.report([a, b], item="lab:x"))

    def test_two_paths_to_the_same_machine_count_only_once(self):
        split = station(0, "lab:split", 200, [["lab:oil", 1]], [["lab:log", 3], ["lab:resin", 1]])
        press = station(
            1,
            "lab:press",
            120,
            [["lab:log", 1]],
            [["lab:resin", 1, 0.6], ["lab:bonus", 1, 0.4], ["lab:dust", 2]],
        )
        mills = [
            station(
                i,
                "lab:mill",
                60,
                [["lab:resin", 1]],
                [["lab:dust", 1], ["lab:bonus", 1, 0.2]],
                par=3,
            )
            for i in (2, 3)
        ]
        press.update(active_ticks=17)
        for rows in ([split, press, *mills], [*mills, press, split]):
            r = self.report(rows)
            cycles = [m for m in r["observations"] if m["basis"] == "last_machine_recipe"]
            self.assertEqual(len(cycles), 4)
            self.assertEqual(len({tuple(m["position"]) for m in cycles}), 4)
            self.assertEqual(
                next(m["active_ticks"] for m in cycles if m["recipe"] == "lab:press"), 17
            )
            p = r["production_graph"]["chance_output"]
            self.assertEqual((p["stations"], p["nominal_mean_per_min"]), (3, 12))
            self.assertEqual(p["guaranteed_per_min"], 0)
            self.assertIsNone(r["production_graph"]["measured_per_min"])
            self.assertIsNone(r["simulation"]["target_met"])
            self.assertNotIn("after_per_min", r["simulation"])

    def test_no_probability_assumed_on_incomplete_or_stopped_cycles(self):
        m = station(1, "lab:press", 120, [["lab:log", 1]], [["lab:chip", 1], ["lab:bonus", 1, 0.4]])
        for variant in (
            dict(m, s="IDLE"),
            dict(m, on=0),
            dict(m, rc=dict(m["rc"], partial=True)),
            dict(m, rc=dict(m["rc"], ii=[["lab:bonus", 1]])),
        ):
            self.assertNotIn("chance_output", self.report([variant])["production_graph"])

    def test_idle_emi_alternatives_are_not_assigned_or_added_together(self):
        self.part["recettes"].extend(
            f"gtceu:macerator_recycling | lab:junk{i} => lab:finished | gtceu:macerator/junk{i} | 10t 2EU/t"
            for i in range(50)
        )
        self.part["recettes"].extend(
            [
                "gtceu:assembler | 3x lab:input => 2x lab:finished | lab:known | 400t 32EU/t",
                "gtceu:assembler | lab:other => lab:finished | lab:other_route | 200t 32EU/t",
                "gtceu:assembler | lab:third => lab:finished (15%) | lab:bonus_route | 100t 32EU/t",
            ]
        )
        self.manifest["nombre"] = len(self.part["recettes"])
        self.write()
        machine = dict(b="gtceu:ev_assembler", p=[1, 12, 3], s="IDLE", active_ticks=0, ei=[])
        other = dict(b=machine["b"], p=[2, 12, 3], s="IDLE")
        rows = [
            machine,
            other,
            dict(machine, p=[3, 12, 3], on=0),
            dict(machine, p=[4, 12, 3], s="WORKING"),
        ]
        self.update("inventaire_joueur", inventaire={"lab:finished": 4000}, backpacks={})
        report = self.report(rows, item="lab:finished")
        self.assertIsNone(report["simulation"]["target_met"])
        self.assertNotIn("nominal_per_min", report["production_graph"])
        evidence = report["production_graph"]["idle_candidates"]
        self.assertEqual((evidence["stations"], evidence["recipes"]), (2, 2))
        self.assertEqual(evidence["empty_item_inputs"], 1)
        self.assertEqual((evidence["active_ticks_seen"], evidence["active_ticks_zero"]), (1, 1))
        row = next(r for r in evidence["examples"] if r["recipe"] == "lab:known")
        self.assertEqual(row["required_per_min"], {"lab:input": 180})
        target = self.report(rows, item="lab:finished", position=other["p"])
        self.assertEqual(target["production_graph"]["idle_candidates"]["stations"], 1)
        blocked = self.report(rows, item="lab:finished", position=rows[2]["p"])
        self.assertNotIn("idle_candidates", blocked["production_graph"])
