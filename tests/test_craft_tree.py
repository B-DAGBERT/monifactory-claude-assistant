"""Arbre de fabrication complet : recette la plus simple, blocages lointains, boucles et tags."""

import unittest
from collections import defaultdict
from types import SimpleNamespace

from monifactory_assistant.game.craft_tree import (
    CraftTree,
    Possessions,
    parse_recipe,
    tier_of_eut,
    wants_tree,
)


def index(lines, machines):
    by_output, by_category = defaultdict(list), defaultdict(list)
    for line in lines:
        by_category[line.partition(" | ")[0]].append(line)
        recipe = parse_recipe(line)
        if recipe is None:
            continue
        for item, _ in recipe.outputs:
            by_output[item].append(line)
    return SimpleNamespace(
        by_output=by_output,
        by_category=by_category,
        machines=defaultdict(list, machines),
        knows_item=lambda item: item in by_output,
    )


MACHINES = {
    "gtceu:macerator": ["gtceu:lv_macerator", "gtceu:mv_macerator"],
    "gtceu:assembler": ["gtceu:lv_assembler", "gtceu:mv_assembler", "gtceu:hv_assembler"],
    "gtceu:electric_blast_furnace": ["gtceu:electric_blast_furnace"],
    "gtceu:wiremill": ["gtceu:lv_wiremill"],
}


class CraftTreeTests(unittest.TestCase):
    def test_recipe_line_keeps_quantities_duration_and_voltage(self):
        recipe = parse_recipe(
            "gtceu:assembler | 2x gtceu:steel_plate + #gtceu:circuits/lv + 2x gtceu:steel_plate"
            " => gtceu:lv_machine_hull | gtceu:assembler/hull_lv | 50t 16EU/t"
        )
        self.assertEqual(recipe.category, "gtceu:assembler")
        self.assertEqual(
            [(i.spec, i.quantity) for i in recipe.inputs],
            [("gtceu:steel_plate", 4), ("#gtceu:circuits/lv", 1)],
        )
        self.assertEqual((recipe.duration, recipe.eut, recipe.tier), (50, 16, 1))
        self.assertEqual((tier_of_eut(8), tier_of_eut(30), tier_of_eut(7680)), (0, 1, 5))

    def test_feasibility_walks_the_whole_tree_and_reports_a_distant_tension_blocker(self):
        recipes = index(
            [
                "gtceu:assembler | gtceu:special_plate + gtceu:copper_wire => gtceu:gadget"
                " | gtceu:assembler/gadget | 100t 30EU/t",
                "gtceu:assembler | gtceu:special_ingot => gtceu:special_plate"
                " | gtceu:assembler/plate | 100t 30EU/t",
                "gtceu:electric_blast_furnace | gtceu:special_dust => gtceu:special_ingot"
                " | gtceu:electric_blast_furnace/special | 400t 1920EU/t",
            ],
            MACHINES,
        )
        owned = Possessions(
            {"gtceu:copper_wire": 64, "gtceu:special_dust": 64},
            frozenset({"gtceu:mv_assembler", "gtceu:electric_blast_furnace"}),
        )
        text = CraftTree(recipes, owned).build("gtceu:gadget").describe()
        # La recette de l’objet est faisable : le blocage est deux étages plus bas.
        self.assertIn("gtceu:gadget x1 ← gtceu:assembler", text)
        self.assertIn("BLOQUÉ, tension EV pas encore atteinte", text)
        self.assertIn("Blocages trouvés : gtceu:special_ingot demande EV", text)
        self.assertIn("tension maximale observée : MV", text)

    def test_owned_machine_and_stock_are_preferred_and_stop_the_walk(self):
        recipes = index(
            [
                "gtceu:wiremill | gtceu:copper_ingot => 2x gtceu:copper_wire"
                " | gtceu:wiremill/wire | 100t 30EU/t",
                "gtceu:assembler | gtceu:copper_ingot => 2x gtceu:copper_wire"
                " | gtceu:assembler/wire | 100t 30EU/t",
            ],
            MACHINES,
        )
        owned = Possessions({"gtceu:copper_ingot": 500}, frozenset({"gtceu:lv_assembler"}))
        text = CraftTree(recipes, owned).build("gtceu:copper_wire").describe()
        self.assertIn("gtceu:assembler/wire", text)
        self.assertNotIn("gtceu:wiremill/wire", text)
        self.assertIn("gtceu:copper_ingot x1 : en stock (500)", text)
        self.assertIn("Blocages trouvés : aucun", text)

    def test_dust_cycles_and_recycling_only_items_never_hide_the_real_route(self):
        recipes = index(
            [
                # Boucle poudre ↔ petite poudre, avec un peu de poudre en stock.
                "minecraft:crafting | 4x gtceu:small_bauxite_dust => gtceu:bauxite_dust"
                " | gtceu:shaped/small_to_dust",
                "minecraft:crafting | gtceu:bauxite_dust => 4x gtceu:small_bauxite_dust"
                " | gtceu:shaped/dust_to_small",
                "gtceu:macerator | gtceu:bauxite_ore => 2x gtceu:bauxite_dust"
                " | gtceu:macerator/bauxite_ore | 100t 2EU/t",
                # Une plaque qui ne vient que d’un fluide produit par recyclage.
                "gtceu:assembler | 5x gtceu:bauxite_dust + gtceu:odd_plate => gtceu:widget"
                " | gtceu:assembler/widget | 100t 30EU/t",
                "gtceu:macerator_recycling | gtceu:widget => gtceu:odd_plate"
                " | gtceu:macerator/recycle_widget | 100t 2EU/t",
            ],
            MACHINES,
        )
        owned = Possessions(
            {"gtceu:bauxite_dust": 3}, frozenset({"gtceu:lv_macerator", "gtceu:lv_assembler"})
        )
        tree = CraftTree(recipes, owned)
        text = tree.build("gtceu:widget").describe()
        self.assertIn("gtceu:macerator/bauxite_ore", text)
        self.assertNotIn("gtceu:shaped/small_to_dust", text)
        # 3 en stock, 2 à produire : le macerator, pas la boucle par la petite poudre.
        self.assertIn("gtceu:bauxite_dust x5 ← gtceu:macerator", text)
        self.assertIn("gtceu:bauxite_ore x1 : matière première à récolter", text)
        self.assertIn("gtceu:odd_plate x1 : seul un recyclage le produit", text)
        self.assertIn("aucune recette hors recyclage", text)

    def test_tags_pick_a_member_in_stock_and_tools_are_needed_once(self):
        recipes = index(
            [
                "minecraft:crafting | #gtceu:circuits/lv + #gtceu:tools/crafting_hammers"
                " + gtceu:steel_plate => gtceu:lv_part | gtceu:shaped/part",
                "emi:tag | gtceu:basic_circuit|gtceu:microchip =>  | emi:/tag/item/gtceu/circuits/lv",
                "emi:tag | gtceu:iron_hammer|gtceu:steel_hammer =>  "
                "| emi:/tag/item/gtceu/tools/crafting_hammers",
            ],
            MACHINES,
        )
        owned = Possessions(
            {"gtceu:microchip": 10, "gtceu:steel_hammer": 1, "gtceu:steel_plate": 64}, frozenset()
        )
        text = CraftTree(recipes, owned).build("gtceu:lv_part", 8).describe()
        self.assertIn("gtceu:microchip x8 (pour #gtceu:circuits/lv) : en stock (10)", text)
        self.assertIn(
            "gtceu:steel_hammer x1 (pour #gtceu:tools/crafting_hammers) (outil, non consommé)", text
        )

    def test_multiblock_without_tier_follows_the_reached_tension(self):
        recipes = index(
            [
                "gtceu:electric_blast_furnace | gtceu:w_dust => gtceu:w_ingot"
                " | gtceu:electric_blast_furnace/w | 400t 1920EU/t",
            ],
            MACHINES,
        )
        hv = Possessions({}, frozenset({"gtceu:electric_blast_furnace", "gtceu:hv_assembler"}))
        ev = Possessions({}, frozenset({"gtceu:electric_blast_furnace", "gtceu:ev_macerator"}))
        self.assertIn("BLOQUÉ", CraftTree(recipes, hv).build("gtceu:w_ingot").describe())
        self.assertIn(
            "machine présente : gtceu:electric_blast_furnace",
            CraftTree(recipes, ev).build("gtceu:w_ingot").describe(),
        )

    def test_only_fabrication_questions_ask_for_a_tree(self):
        self.assertTrue(wants_tree(["est", "ce", "que", "je", "peux", "faire"]))
        self.assertTrue(wants_tree(["qu", "est", "ce", "qui", "bloque"]))
        self.assertFalse(wants_tree(["ou", "sont", "mes", "lingots"]))


if __name__ == "__main__":
    unittest.main()
