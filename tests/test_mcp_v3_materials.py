"""V3. Contrôles sur copies temporaires, sans profil, serveur ou donnée du joueur."""

import json
import unittest
from functools import lru_cache
from itertools import product

from monifactory_assistant.mcp_server import chains, recipes, stock
from monifactory_assistant.mcp_server.snapshots import Snapshot, Unavailable
from tests.test_mcp_recipes import ASSEMBLE, CELL, DIAMOND, DUST, FLAWLESS, LENS, PE
from tests.test_mcp_server import Game, save


class AllocationOracle(unittest.TestCase):
    def test_all_three_slot_assignments(self):
        # Choisir récursivement une unité pour la première demande restante
        # (y compris le cas où elle reste découverte). Aucune règle du moteur.
        items = ("test:a", "test:b", "test:c")
        allowed = [
            tuple(key for i, key in enumerate(items) if mask & (1 << i)) for mask in range(1, 8)
        ]
        examples = 0
        for choices in product(allowed, repeat=3):

            @lru_cache(maxsize=None)
            def optimum(left, inventory):
                if not any(left):
                    return 0
                first = next(i for i, amount in enumerate(left) if amount)
                rest = tuple(n - (i == first) for i, n in enumerate(left))
                best = optimum(rest, inventory)
                for j, key in enumerate(items):
                    if key in choices[first] and inventory[j]:
                        remaining = tuple(n - (i == j) for i, n in enumerate(inventory))
                        best = max(best, 1 + optimum(rest, remaining))
                return best

            for needs in product((1, 2), repeat=3):
                for inventory in product(range(3), repeat=3):
                    supply = dict(zip(items, inventory))
                    result, clipped = recipes._assign(choices, needs, supply)
                    self.assertFalse(clipped)
                    self.assertEqual(
                        sum(sum(v.values()) for v in result), optimum(needs, inventory)
                    )
                    for key, quantity in supply.items():
                        self.assertLessEqual(sum(v[key] for v in result), quantity)
                    for row, need, members in zip(result, needs, choices):
                        self.assertLessEqual(sum(row.values()), need)
                        self.assertTrue(set(row).issubset(members))
                    examples += 1
        self.assertEqual(examples, 74088)


class CatalogIntegrity(Game):
    def test_interruption_generation_switch_and_recovery(self):
        manifest = self.directory / "recettes_info.json"
        active = self.directory / "recettes_b_0.json"
        pending = self.directory / "recettes_a_0.json"
        index = self.reader.catalog()
        pending.write_text('{"generation":"new"')
        self.assertIs(index, self.reader.catalog())
        manifest.write_text(json.dumps(dict(self.manifest, groupe="a", generation="new")))
        with self.assertRaises(Unavailable):
            Snapshot(self.reader).catalog()
        self.assertIsNone(self.reader.index)
        pending.write_bytes(active.read_bytes())
        with self.assertRaises(Unavailable):
            Snapshot(self.reader).catalog()
        pending.write_text(json.dumps(dict(self.part, generation="new")))
        recovered = self.reader.catalog()
        self.assertIsNot(index, recovered)
        self.assertTrue(recovered.coverage()["complete"])
        self.assertEqual(recovered.coverage()["declared"], len(self.part["recettes"]))
        manifest.unlink()
        with self.assertRaises(Unavailable):
            Snapshot(self.reader).catalog()

    def test_partial_failures_keep_their_status(self):
        self.manifest["ratees"] = 2
        self.part["details"][ASSEMBLE] = {"partial": True}
        self.write()
        coverage = self.reader.catalog().coverage()
        self.assertTrue(coverage["indexed"])
        self.assertTrue(coverage["generation_verified"])
        self.assertFalse(coverage["complete"])
        self.assertEqual(coverage["failed"], 2)
        self.assertEqual(coverage["details_partial"], 1)

    def test_details_without_evidence_cannot_be_applied_to_another_recipe(self):
        self.part["details"]["test:absent"] = {"fluids": [DUST]}
        self.write()
        with self.assertRaises(Unavailable):
            Snapshot(self.reader).catalog()

    def test_duplicate_recipe_ids_do_not_replace_each_other(self):
        self.part["recettes"].append(
            f"gtceu:mixer | test:unsafe => test:other | {ASSEMBLE} | 10t 2EU/t"
        )
        self.manifest["nombre"] += 1
        self.write()
        index = self.reader.catalog()
        self.assertNotIn(ASSEMBLE, index.by_id)
        self.assertTrue(index.coverage()["generation_complete"])
        self.assertEqual(index.coverage()["ambiguous_ids"], 1)
        self.assertFalse(index.coverage()["complete"])
        self.assertFalse(recipes.query(index, CELL, 1, "stock", {}, {}, "normal")["observations"])

    def test_conflicting_tag_members_do_not_leak_into_the_tree(self):
        self.part["recettes"].append("emi:tag | test:unsafe =>  | emi:/tag/item/forge/lenses/white")
        self.manifest["nombre"] += 1
        self.write()
        index = self.reader.catalog()
        self.assertEqual(index.coverage()["ambiguous_ids"], 1)
        self.assertEqual(index.members("#forge:lenses/white"), [])


class ObservedAmounts(Game):
    def test_two_grids_two_halves_one_personal_inventory(self):
        for network in self.data["patterns_me"]["reseaux"]:
            network["stock_fluides"] = []
        save(self.directory, self.data)
        result = stock.query(Snapshot(self.reader), DUST, quantity=4000)
        # 3328 dans un double coffre. Les deux grilles voient 3328 et 500.
        # Le sac (3) est inclus dans les dix objets portés.
        self.assertEqual(result["planning_hint"], 3328)
        self.assertIsNone(result["physically_unique"])
        self.assertEqual(result["observed_bounds"]["lower"], 3328)
        self.assertEqual(result["observed_bounds"]["upper"], 3328 + 3328 + 500 + 10)
        self.assertEqual(result["available_for_calculation"], 3328)
        self.assertEqual(result["unconfirmed"], 672)
        self.assertIsNone(result["reserved"])
        self.assertIsNone(result["transferable"])
        self.assertIsNone(result["unreserved"])

    def test_only_a_physical_view_has_a_unique_quantity(self):
        self.update("monde", blocs=[])
        self.update("patterns_me", reseaux=[])
        result = stock.query(Snapshot(self.reader), DUST)
        self.assertEqual(result["physically_unique"], 10)
        self.assertEqual(result["observed_bounds"]["upper"], 10)
        self.assertEqual(result["observed_bounds"]["lower"], 10)
        unknown = stock.query(Snapshot(self.reader), "test:missing", quantity=5)
        self.assertIsNone(unknown["observed_bounds"]["upper"])
        self.assertIsNone(unknown["observed_bounds"]["lower"])
        self.assertIsNone(unknown["available_for_calculation"])
        self.assertIsNone(unknown["unconfirmed"])

    def test_network_masks_unknown_units_and_duplicate_excluded_inventory(self):
        first = {"node_authorized": True, "stock": {"test:alias": 5}}
        self.update("patterns_me", reseaux=[first])
        report = stock.query(Snapshot(self.reader), "test:alias")
        self.assertIsNone(report["unit"])
        self.assertIsNone(report["observed_bounds"]["lower"])
        self.assertIsNone(report["physically_unique"])
        for flags in ({"node_authorized": False}, {"tronque": True}, {"stock_partiel": True}):
            self.assertIsNone(stock.network_stock({}, dict(first, **flags)))
        self.assertIsNone(stock.network_stock({"stock_partiel": True}, first))
        typed = dict(first, stock_fluides=[], stock_ambigu=["test:alias"])
        self.assertNotIn("test:alias", stock.network_stock({}, typed)[0])
        self.update("patterns_me", reseaux=[dict(first, stock_fluides=[])])
        self.update(
            "monde",
            blocs=[
                {"p": [0, 60, 0], "b": "minecraft:barrel", "o": [["test:alias", 5]], "exclu": True}
            ],
        )
        result = stock.query(Snapshot(self.reader), "test:alias")
        self.assertIsNone(result["observed_bounds"]["lower"])
        self.assertIsNone(result["planning_hint"])

    def test_malformed_tank_is_not_zero_and_machine_is_not_stock(self):
        self.update(
            "base",
            machines=[{"b": "gtceu:ev_assembler", "p": [7, 60, 7], "fi": [[PE, None, 1000]]}],
            tuyaux=[],
        )
        self.assertFalse(stock.query(Snapshot(self.reader), PE)["observations"])
        self.update(
            "base", machines=[{"b": "gtceu:ev_assembler", "p": [7, 60, 7], "fi": [[PE, 6, 1000]]}]
        )
        report = stock.query(Snapshot(self.reader), PE)
        self.assertEqual(report["observations"][0]["unit"], "mB")
        self.assertEqual(report["observations"][0]["amount"], 6)
        self.assertIsNone(report["planning_hint"])
        self.assertIsNone(report["physically_unique"])


class MaterialPlans(Game):
    def add_recipes(self, lines):
        self.part["recettes"].extend(lines)
        self.manifest["nombre"] = len(self.part["recettes"])
        self.write()
        self.index = self.reader.catalog()

    def test_competing_alternatives_and_a_second_demand_for_the_same_unit(self):
        for i, inputs in enumerate(
            (
                "test:a|test:b + test:a|test:c",
                "test:c|test:a + test:b|test:a",
                "test:a|test:b + test:a|test:b",
            )
        ):
            target = f"test:two_{i}"
            self.add_recipes([f"minecraft:crafting | {inputs} => {target} | test:mix_{i}"])
            row = self.search(target, stock={"test:a": 1, "test:b": 1})["observations"][0]
            self.assertEqual(row["missing_inputs"], 0)
            self.assertEqual(
                sorted(k for r in row["inputs"] for k in r["covered"]), ["test:a", "test:b"]
            )
            scarce = self.search(target, stock={"test:a": 1})["observations"][0]
            self.assertEqual(scarce["missing_inputs"], 1)
            self.assertEqual(sum(r["unconfirmed"] for r in scarce["inputs"]), 1)
            plan = chains.query(self.index, target, 1, {"test:a": 1, "test:b": 1}, {}, "normal")
            self.assertEqual(plan["material_plan"], "complete")
            self.assertEqual([x["recipe"] for x in plan["observations"]], [f"test:mix_{i}"])

    def test_mixed_units_are_neither_interchangeable_nor_spendable(self):
        self.add_recipes([f"minecraft:crafting | {PE}|{DIAMOND} => test:bad | test:mixed_units"])
        supplied = {DIAMOND: 1, PE: 1000}
        row = self.search("test:bad", stock=supplied)["observations"][0]
        self.assertTrue(row["inputs"][0]["unit_conflict"])
        self.assertEqual(row["missing_inputs"], 1)
        plan = chains.query(self.index, "test:bad", 1, supplied, {}, "normal")
        self.assertEqual(plan["material_plan"], "partial")

    def test_malformed_conditions_are_not_treated_as_missing_restrictions(self):
        self.part["details"]["test:unknown"] = {"conditions": [42]}
        self.add_recipes(["minecraft:crafting | test:part => test:case | test:unknown"])
        row = self.search("test:case", stock={"test:part": 1})["observations"][0]
        self.assertTrue(row["details_incomplete"])
        self.assertEqual(row["readiness"], "conditions")
        self.assertFalse(self.index.coverage()["complete"])

    def test_self_input_requires_an_initial_seed_and_net_yield(self):
        self.add_recipes(
            [
                "minecraft:crafting | test:seed + 2x test:ore => 2x test:seed | test:growth",
                "minecraft:crafting | test:loss => test:loss | test:no_growth",
            ]
        )
        supplied = {"test:seed": 1, "test:ore": 4}
        row = self.search("test:seed", 3, stock=supplied)["observations"][0]
        self.assertEqual(row["batches"], 2)
        self.assertEqual(row["net_per_batch"], 1)
        self.assertEqual(row["missing_inputs"], 0)
        self.assertEqual(row["startup_required"], 1)
        self.assertNotEqual(
            self.search("test:loss", 3, stock={"test:loss": 1})["observations"][0]["readiness"],
            "candidate",
        )
        plan = chains.query(self.index, "test:seed", 3, supplied, {}, "normal")
        self.assertEqual(plan["material_plan"], "complete")
        self.assertEqual(plan["observations"][0]["batches"], 2)
        plan = chains.query(self.index, "test:seed", 3, {"test:ore": 4}, {}, "normal")
        self.assertEqual(plan["material_plan"], "partial")
        self.assertEqual(plan["unconfirmed"], [{"item": "test:seed", "amount": 1, "unit": "item"}])

    def test_lens_in_a_matching_machine_is_not_spent_as_another_ingredient(self):
        machine = {
            "b": "gtceu:hv_laser_engraver",
            "p": [2, 2, 3],
            "s": "IDLE",
            "ei": [[LENS, 1]],
        }
        base = {"machines": [machine]}
        stock_seen = {DIAMOND: 8}
        row = recipes.query(self.index, FLAWLESS, 4, "stock", stock_seen, base, "normal")[
            "observations"
        ][0]
        self.assertEqual(row["equipped_matches"], 1)
        self.assertEqual(row["idle_matches"], 1)
        self.assertEqual(row["missing_inputs"], 0)
        self.assertEqual(sum(i.get("already_equipped", 0) for i in row["inputs"]), 1)
        machine["ei"] = [["gtceu:unrelated_lens", 1]]
        row = next(
            r
            for r in recipes.query(self.index, FLAWLESS, 4, "stock", stock_seen, base, "normal")[
                "observations"
            ]
            if r["recipe"] == "test:flawless"
        )
        self.assertEqual(row["equipped_matches"], 0)
        self.assertEqual(row["missing_inputs"], 1)

    def test_coproduct_minimum_and_expected_output(self):
        self.add_recipes(
            [
                "gtceu:mixer | test:base => 4x test:primary + 2x test:side (25%) + test:side | test:multi | 40t 16EU/t"
            ]
        )
        row = self.search("test:primary", 7)["observations"][0]
        self.assertEqual(row["batches"], 2)
        side = next(o for o in row["yields"] if o["item"] == "test:side")
        self.assertEqual((side["minimum"], side["mean"], side["unit"]), (2, 3, "item"))

    def test_bundle_uses_shared_intermediate_once(self):
        from monifactory_assistant.mcp_server.investment import investment_cost

        self.add_recipes(
            [
                "minecraft:crafting | 2x test:plate => test:left | test:left_recipe",
                "minecraft:crafting | 3x test:plate => test:right | test:right_recipe",
                "minecraft:crafting | test:ore => 2x test:plate | test:rolling",
            ]
        )
        available = {"test:plate": 2, "test:ore": 1, "test:left": 1}
        cost = investment_cost(self.index, {"test:left": 2, "test:right": 1}, available, {})
        self.assertEqual(cost["covered"], {"test:left": 1})
        self.assertEqual(cost["remaining"], {"test:left": 1, "test:right": 1})
        self.assertEqual(cost["unconfirmed"], [{"item": "test:ore", "unit": "item", "amount": 1}])
        self.assertTrue(cost["partial"])
        self.assertEqual(available, {"test:plate": 2, "test:ore": 1, "test:left": 1})
        cost = investment_cost(
            self.index, {"test:right": 1, "test:left": 2}, dict(available, **{"test:ore": 2}), {}
        )
        self.assertFalse(cost["partial"])
        self.assertFalse(cost["unconfirmed"])
        self.assertEqual(
            sum(s["batches"] for s in cost["steps"] if s["recipe"] == "test:rolling"), 2
        )
