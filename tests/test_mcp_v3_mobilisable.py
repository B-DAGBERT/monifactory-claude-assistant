"""Stocks et coûts sur trames synthétiques, sans retrait ni modification de partie."""

from itertools import product

from monifactory_assistant.mcp_server import chains, recipes, stock
from monifactory_assistant.mcp_server.service import Service
from monifactory_assistant.mcp_server.snapshots import Snapshot
from tests.test_mcp_recipes import DUST
from tests.test_mcp_server import Game
from tests.test_mcp_v2 import options


def grid(item, amount, epoch, *, fluid=False):
    return {
        "node_authorized": True,
        "grid_epoch": epoch,
        "stock": {item: amount},
        "stock_fluides": [item] if fluid else [],
    }


class PhysicalViews(Game):
    def report(self, item, quantity=1):
        return Service(self.reader, history=False).call(
            "stock", options(item=item, quantity=quantity, source="all")
        )

    def test_distinct_grids_one_repeat_and_conditional_shortfall(self):
        item = "test:wire"
        self.update("patterns_me", reseaux=[grid(item, n, g) for g, n in [(7, 9), (3, 5), (7, 9)]])
        report = self.report(item, 12)
        # La grille 7 est répétée dans la même trame. La grille 3 peut
        # montrer une partie des mêmes câbles via un Storage Bus.
        self.assertEqual(report["observed_bounds"]["lower"], 9)
        self.assertEqual(report["observed_bounds"]["upper"], 14)
        self.assertEqual(report["unconfirmed_bounds"], {"lower": 0, "upper": 3})
        self.assertEqual(report["unconfirmed"], 3)
        self.assertEqual([r["grid_epoch"] for r in report["observations"]], [7, 3])
        self.assertIsNone(report["physically_unique"])
        self.assertIsNone(report["transferable"])
        self.assertEqual(self.report(item, 18)["unconfirmed_bounds"], {"lower": 4, "upper": 9})

    def test_grid_contradiction_never_retains_the_larger_value(self):
        item = "test:resin"
        first = grid(item, 90, 1)
        for other in (grid(item, 91, 1), grid(item, 90, 1, fluid=True), dict(first, tronque=True)):
            for grids in ([first, other], [other, first]):
                with self.subTest(grids=grids):
                    self.update("patterns_me", reseaux=[*grids, grid(item, 4, 2)])
                    self.assertEqual(stock.indicative(Snapshot(self.reader)).get(item), 4)
                    report = self.report(item)
                    self.assertEqual(report["observed_bounds"]["upper"], 4)
                    self.assertEqual(report["status"], "CONFLICT")
                    self.assertEqual([r["grid_epoch"] for r in report["observations"]], [2])

    def test_excluded_storage_bus_is_not_a_second_eligible_view(self):
        self.update("patterns_me", reseaux=[grid(DUST, 100, 1)])
        self.update(
            "monde",
            blocs=[{"p": [1, 60, 2], "b": "minecraft:barrel", "o": [[DUST, 100]], "exclu": True}],
        )
        report = self.report(DUST, 13)
        rows = {r["source"]: r for r in report["observations"]}
        self.assertEqual(rows["me"]["ineligible"], "possible_storage_alias")
        self.assertEqual(rows["personal"]["backpack_included"], 3)
        self.assertEqual(rows["personal"]["outside_backpack"], 7)
        self.assertEqual(report["observed_bounds"]["upper"], 10)
        self.assertEqual(report["unconfirmed_bounds"], {"lower": 3, "upper": 3})

    def test_backpack_subtotal_is_not_interpolated(self):
        self.update("monde", blocs=[])
        self.update("patterns_me", reseaux=[])
        for bags in ({DUST: 11}, {DUST: True}, {DUST: "3"}, None):
            self.update("inventaire_joueur", backpacks=bags)
            for source in ("personal", "all"):
                with self.subTest(bags=bags, source=source):
                    row = stock.query(Snapshot(self.reader), DUST, source=source)["observations"][0]
                    self.assertEqual(row["amount"], 10)
                    self.assertIsNone(row["backpack_included"])
                    self.assertIsNone(row["outside_backpack"])
        self.update("inventaire_joueur", synchronise=False)
        fallback = self.report(DUST)["observations"][0]
        self.assertEqual(fallback["amount"], 7)
        self.assertIsNone(fallback["backpack_included"])
        self.assertIsNone(fallback["outside_backpack"])

    def test_mixed_units_keep_distinct_bounds(self):
        self.update("monde", blocs=[])
        self.update("patterns_me", reseaux=[grid(DUST, 450, 8, fluid=True), grid(DUST, 4, 3)])
        report = self.report(DUST, 50)
        self.assertIsNone(report["available_for_calculation"])
        self.assertIsNone(report["unconfirmed"])
        self.assertIsNone(report["unconfirmed_bounds"])
        self.assertEqual(
            report["observed_bounds_by_unit"],
            {"item": {"lower": 10, "upper": 14}, "mB": {"lower": 450, "upper": 450}},
        )

    def test_legacy_grid_does_not_become_a_physical_proof(self):
        self.update("monde", blocs=[])
        report = self.report(DUST, 11)
        self.assertIsNone(report["observed_bounds"]["lower"])
        self.assertIsNone(report["unconfirmed_bounds"])
        self.assertEqual(report["planning_hint"], 3328)
        self.assertEqual(report["observed_bounds_by_unit"], {"item": {"lower": 10, "upper": 10}})


class ConditionalRecipes(Game):
    def add(self, *lines, details=None):
        self.part["recettes"].extend(lines)
        self.part["details"].update(details or {})
        self.manifest["nombre"] = len(self.part["recettes"])
        self.write()
        self.index = self.reader.catalog()

    def test_recycling_consumes_the_mold_even_when_seen_in_the_machine(self):
        for name in ("casting_mold", "plate_shape", "blue_lens"):
            item, target, rid = f"test:{name}", f"test:{name}_dust", f"gtceu:macerator/{name}"
            category = "gtceu:macerator_recycling"
            self.add(f"{category} | {item} => 4x {target} | {rid} | 40t 8EU/t")
            self.index.machines[category] = ["gtceu:mv_macerator"]
            machine = {
                "b": "gtceu:mv_macerator",
                "p": [0, 60, 3],
                "rt": ["gtceu:macerator"],
                "ei": [[item, 1]],
            }
            row = recipes.query(
                self.index, target, 9, "stock", {item: 1}, {"machines": [machine]}, "normal"
            )["observations"][0]
            self.assertEqual(row["batches"], 3)
            self.assertEqual(row["consumed_items"], 3)
            self.assertEqual(row["equipped_matches"], 0)
            self.assertEqual(row["inputs"][0]["unconfirmed"], 2)
            self.assertEqual(row["readiness"], "missing_inputs")

    def test_two_catalyst_slots_are_reused_but_do_not_collapse(self):
        self.add(
            "minecraft:crafting | test:ore => test:refined | test:use",
            details={"test:use": {"catalysts": ["test:filter", "2x test:filter"]}},
        )
        for count in (1, 2, 3):
            inputs = {"test:ore": 10, "test:filter": count}
            row = self.search("test:refined", 10, stock=inputs)["observations"][0]
            tools = next(i for i in row["inputs"] if i["spec"] == "test:filter")
            self.assertEqual(tools["quantity"], 3)
            self.assertEqual(tools["unconfirmed"], 3 - count)
            plan = chains.query(self.index, "test:refined", 10, inputs, {}, "normal")
            self.assertEqual(plan["material_plan"], "complete" if count == 3 else "partial")

    def test_homonymous_item_and_fluid_tags_do_not_silently_prefer_items(self):
        self.add(
            "emi:tag | test:chip =>  | emi:/tag/item/test/shared",
            "emi:tag | test:oil =>  | emi:/tag/fluid/test/shared",
            "minecraft:crafting | #test:shared => test:product | test:ambiguous",
        )
        available = {"test:chip": 1, "test:oil": 100}
        row = self.search("test:product", stock=available)["observations"][0]
        slot = row["inputs"][0]
        self.assertTrue(slot["unit_conflict"])
        self.assertEqual(slot["covered"], {})
        self.assertEqual(set(slot["options"]), {"test:chip", "test:oil"})
        self.assertEqual(row["readiness"], "missing_inputs")
        plan = chains.query(self.index, "test:product", 1, available, {}, "normal")
        self.assertEqual(plan["material_plan"], "partial")

    def test_partial_lots_reassign_competing_ingredients_before_counting(self):
        self.add(
            "minecraft:crafting | test:x|test:y + test:x|test:z => 3x test:part | test:join",
            details={"test:join": {"catalysts": ["test:filter"]}},
        )
        for x, y, z, tools in product(range(5), range(5), range(5), range(2)):
            supplied = {"test:x": x, "test:y": y, "test:z": z, "test:filter": tools}
            supplied["test:part"] = 1
            row = self.search("test:part", 11, stock=supplied)["observations"][0]
            # Après déduction du stock fini il faut quatre lots. Chacun prend
            # deux objets distincts, le filtre n'est requis qu'une fois.
            expected = min(4, x + y, x + z, (x + y + z) // 2) if tools else 0
            self.assertEqual(row["batches"], 4)
            self.assertEqual(row["stock_batches_for_request"], expected)
            self.assertEqual(row["stock_net_output"], expected * 3)
            self.assertEqual(row["stock_output_unit"], "item")

    def test_partial_coverage_breaks_ties_only_when_materials_are_visible(self):
        self.add(
            "minecraft:crafting | 2x test:rod => test:pin | test:a",
            "minecraft:crafting | 3x test:bar => 4x test:pin | test:z",
        )
        partial = self.search("test:pin", 12, stock={"test:rod": 6, "test:bar": 6})
        self.assertEqual([r["recipe"] for r in partial["observations"]], ["test:z", "test:a"])
        self.assertEqual([r["stock_net_output"] for r in partial["observations"]], [8, 3])
        unknown = self.search("test:pin", 12, stock={"test:unrelated": 50})
        self.assertTrue(all(r.get("stock_net_output") is None for r in unknown["observations"]))

    def test_repeated_id_in_both_tag_registries_still_has_no_unit(self):
        self.add(
            "emi:tag | test:resin =>  | emi:/tag/item/test/resin",
            "emi:tag | test:resin =>  | emi:/tag/fluid/test/resin",
            "minecraft:crafting | #test:resin => test:plate | test:resin_plate",
        )
        row = self.search("test:plate", stock={"test:resin": 500})["observations"][0]
        self.assertTrue(row["inputs"][0]["unit_conflict"])
        self.assertNotIn("unit", row["inputs"][0])
        self.assertTrue(row["unit_conflict"])
        self.assertNotIn("stock_net_output", row)
        self.assertEqual(row["consumed_items"], 0)
        self.assertEqual(row["consumed_mb"], 0)

    def test_seed_and_reusable_tool_are_funded_once(self):
        self.add(
            "minecraft:crafting | test:seed + 2x test:ore => 3x test:seed | test:growth",
            details={"test:growth": {"catalysts": ["test:filter"]}},
        )
        for seed, count, tools, expected in ((1, 4, 1, 2), (0, 6, 1, 0), (1, 4, 0, 0)):
            available = {"test:seed": seed, "test:ore": count, "test:filter": tools}
            row = self.search("test:seed", 7, stock=available)["observations"][0]
            self.assertEqual(row["stock_batches_for_request"], expected)
            self.assertEqual(row["stock_net_output"], 2 * expected)

    def test_unverified_container_return_is_not_an_additional_source(self):
        self.add(
            "minecraft:crafting | test:ore + test:flask => test:part + test:flask | test:bottle"
        )
        reply = self.search("test:part", 4, stock={"test:ore": 4, "test:flask": 1})
        row = reply["observations"][0]
        self.assertEqual(row["stock_batches_for_request"], 1)
        self.assertEqual(row["returned_inputs_not_credited"], ["test:flask"])
        self.assertIn("retour", " ".join(reply["limitations"]).lower())

    def test_already_covered_probabilistic_product_has_no_cost(self):
        row = self.search("test:random", 1, stock={"test:random": 1})["observations"][0]
        self.assertEqual(row["readiness"], "covered_target")
        self.assertEqual(row["batches"], 0)
        self.assertEqual(row["missing_inputs"], 0)
        self.assertEqual(row["consumed_items"], 0)

    def test_programmed_circuit_without_configuration_is_not_a_ready_machine(self):
        self.add(
            "gtceu:mixer | test:powder => test:slurry | test:unspecified | 120t 8EU/t",
            "gtceu:mixer | test:powder => test:slurry | test:numbered | 120t 8EU/t",
            details={
                "test:unspecified": {"catalysts": ["gtceu:programmed_circuit"]},
                "test:numbered": {"catalysts": ["gtceu:programmed_circuit"], "circuit": 0},
            },
        )
        base = {"machines": [{"b": "gtceu:ev_mixer", "ci": 0, "p": [4, 60, 4], "s": "IDLE"}]}
        reply = recipes.query(
            self.index, "test:slurry", 3, "stock", {"test:powder": 3}, base, "normal"
        )
        ready, unspecified = reply["observations"]
        self.assertEqual(ready["readiness"], "candidate")
        self.assertEqual(ready["circuit"], 0)
        self.assertEqual(unspecified["readiness"], "conditions")
        self.assertIn("circuit", unspecified["best_machine"]["unknown"])
        self.assertEqual(unspecified["condition_matches"], 0)
