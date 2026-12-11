"""Patterns AE2 : recette reconnue, meilleure voie à la progression du joueur, chaîne et maillons."""

import unittest
from collections import defaultdict
from types import SimpleNamespace

from monifactory_assistant.game.craft_tree import Possessions, parse_recipe
from monifactory_assistant.game.patterns import (
    MISSING,
    PatternCheck,
    describe_patterns,
    parse_pattern,
    read_survey,
    wants_patterns,
)

NOW = 1_800_000_000_000

LINES = [
    "minecraft:crafting | #gtceu:tools/crafting_hammers + gtceu:steel_ingot + gtceu:steel_ingot"
    " => gtceu:steel_plate | gtceu:shaped/plate_steel",
    "gtceu:bender | gtceu:steel_ingot => gtceu:steel_plate"
    " | gtceu:bender/bend_steel_ingot_to_plate | 100t 24EU/t",
    # Meilleure encore, mais EV : jamais proposée tant que l’EV n’est pas atteint.
    "gtceu:forming_press | gtceu:steel_ingot => 2x gtceu:steel_plate"
    " | gtceu:forming_press/plate_ev | 100t 2048EU/t",
    "gtceu:electric_blast_furnace | gtceu:steel_dust => gtceu:steel_ingot"
    " | gtceu:electric_blast_furnace/blast_steel | 800t 120EU/t",
    "gtceu:macerator | minecraft:iron_ingot => gtceu:iron_dust"
    " | gtceu:macerator/macerate_iron_ingot | 98t 2EU/t",
    "gtceu:macerator | gtceu:steel_ingot => gtceu:steel_dust"
    " | gtceu:macerator/macerate_steel_ingot | 98t 2EU/t",
    "minecraft:crafting | gtceu:steel_plate + gtceu:steel_plate + gtceu:steel_plate"
    " + gtceu:steel_plate + #gtceu:tools/crafting_wrenches + gtceu:steel_plate"
    " + gtceu:steel_plate + gtceu:steel_plate + gtceu:steel_plate"
    " => gtceu:lv_machine_casing | gtceu:shaped/casing_lv",
    "gtceu:assembler | gtceu:lv_machine_casing + 2x gtceu:tin_single_cable"
    " => gtceu:lv_machine_hull | gtceu:assembler/hull_lv | 50t 16EU/t",
    "gtceu:assembler | gtceu:tin_single_wire + gtceu:rubber_plate => gtceu:tin_single_cable"
    " | gtceu:assembler/cover_tin_wire_single_rubber | 100t 8EU/t",
    "gtceu:wiremill | gtceu:tin_ingot => 2x gtceu:tin_single_wire"
    " | gtceu:wiremill/mill_tin_wire | 100t 7EU/t",
    # Deux voies pour le même objet : l’une passe par trois étapes, l’autre par un
    # ingrédient déjà automatisé.
    "gtceu:assembler | gtceu:rare_part => gtceu:gizmo | gtceu:assembler/gizmo_rare | 100t 30EU/t",
    "gtceu:assembler | gtceu:rare_sub => gtceu:rare_part | gtceu:assembler/rare_part | 100t 30EU/t",
    "gtceu:assembler | gtceu:rare_dust => gtceu:rare_sub | gtceu:assembler/rare_sub | 100t 30EU/t",
    "gtceu:assembler | gtceu:common_part => gtceu:gizmo"
    " | gtceu:assembler/gizmo_common | 100t 30EU/t",
    "gtceu:assembler | gtceu:steel_plate => gtceu:common_part"
    " | gtceu:assembler/common_part | 100t 30EU/t",
    # Un ingrédient qui ne se fait qu’en EV : la voie actuelle bute dessus.
    "gtceu:assembler | gtceu:ev_part => gtceu:widget | gtceu:assembler/widget_ev_part | 100t 30EU/t",
    "gtceu:assembler | gtceu:hard_metal => gtceu:ev_part | gtceu:assembler/ev_part | 100t 2048EU/t",
    "gtceu:assembler | 2x gtceu:steel_ingot => gtceu:widget | gtceu:assembler/widget_steel"
    " | 100t 30EU/t",
    "gtceu:fluid_solidifier | gtceu:plate_casting_mold + 144x gtceu:steel => gtceu:steel_plate"
    " | gtceu:fluid_solidifier/solidify_steel_plate | 40t 7EU/t",
]
MACHINES = {
    "gtceu:bender": ["gtceu:lv_bender", "gtceu:mv_bender"],
    "gtceu:forming_press": ["gtceu:ev_forming_press"],
    "gtceu:electric_blast_furnace": ["gtceu:electric_blast_furnace"],
    "gtceu:macerator": ["gtceu:lv_macerator", "gtceu:mv_macerator"],
    "gtceu:assembler": ["gtceu:lv_assembler", "gtceu:mv_assembler"],
    "gtceu:wiremill": ["gtceu:lv_wiremill"],
}


def index(lines=LINES, machines=MACHINES):
    by_output, by_category, by_name = defaultdict(list), defaultdict(list), defaultdict(set)
    machine_of = defaultdict(list)
    for line in lines:
        by_category[line.partition(" | ")[0]].append(line)
        recipe = parse_recipe(line)
        for item, _ in recipe.outputs:
            by_output[item].append(line)
            by_name[item.split(":")[-1]].add(item)
    for category, ids in machines.items():
        for machine in ids:
            machine_of[machine].append((category, category.split(":")[1].title(), "1"))
    return SimpleNamespace(
        by_output=by_output,
        by_category=by_category,
        by_name=by_name,
        machines=defaultdict(list, machines),
        machine_of=machine_of,
        knows_item=lambda item: item in by_output,
    )


def pattern(kind, inputs, outputs, providers, recipe=None):
    raw = {
        "d": f"ae2:{kind}_pattern",
        "i": [[[item] if isinstance(item, str) else item, n] for item, n in inputs],
        "o": [[item, n] for item, n in outputs],
        "pv": providers,
    }
    if recipe:
        raw["r"] = recipe
    return raw


PLATE = pattern(
    "crafting",
    [("gtceu:steel_hammer", 1), ("gtceu:steel_ingot", 1), ("gtceu:steel_ingot", 1)],
    [("gtceu:steel_plate", 1)],
    [0],
    "gtceu:shaped/plate_steel",
)
DUST = pattern("processing", [("minecraft:iron_ingot", 4)], [("gtceu:iron_dust", 4)], [1])


PROVIDERS = [
    {"p": [0, 64, 0], "nom": "Molecular Assembler", "m": "ae2:molecular_assembler"},
    {"p": [2, 64, 0], "nom": "LV Macerator", "m": "gtceu:lv_macerator"},
    {"p": [4, 64, 0], "nom": "LV Assembler", "m": "gtceu:lv_assembler"},
    {"p": [6, 64, 0], "nom": "LV Bender", "m": "gtceu:lv_bender"},
]


def survey(patterns, stock=None, providers=PROVIDERS):
    return {
        "v": 1,
        "t": NOW,
        "recu": NOW,
        "dimension": "minecraft:overworld",
        "reseaux": [{"noeuds": 120, "stock": stock or {"gtceu:steel_ingot": 500}}],
        "providers": providers,
        "patterns": patterns,
        "noms": {
            "gtceu:steel_plate": "Steel Plate",
            "gtceu:steel_ingot": "Steel Ingot",
            "gtceu:tin_single_cable": "1x Tin Cable",
        },
        "fluides": [],
    }


def check(data, machines=("gtceu:lv_bender",), stock=None, items=()):
    owned = Possessions(stock or {}, frozenset(machines))
    text, covered = describe_patterns(data, index(), owned, items, now_ms=NOW + 90_000)
    return text, covered


class PatternCheckTests(unittest.TestCase):
    def test_hammer_plate_pattern_is_beaten_by_the_owned_bender_never_by_an_ev_press(self):
        text, _ = check(survey([PLATE]), machines=("gtceu:lv_bender", "gtceu:mv_macerator"))
        self.assertIn("relevé il y a 90 s", text)
        self.assertIn("tension atteinte : MV", text)
        self.assertIn(
            "Steel Plate [gtceu:steel_plate] : ton pattern crafting (recette gtceu:shaped/plate_steel",
            text,
        )
        self.assertIn(
            "Mieux : Bender (gtceu:bender) · gtceu:bender/bend_steel_ingot_to_plate", text
        )
        self.assertIn("[machine présente : gtceu:lv_bender]", text)
        self.assertIn(
            "entrées moins chères par Steel Plate [gtceu:steel_plate] : Steel (en équivalent"
            " lingot) 2 → 1 (−50%)",
            text,
        )
        # La presse EV ferait mieux encore, mais la tension n’est pas atteinte.
        self.assertNotIn("forming_press/plate_ev", text)

    def test_a_machine_not_yet_owned_is_proposed_only_when_it_can_be_built(self):
        text, _ = check(survey([PLATE], providers=PROVIDERS[:3]), machines=())
        self.assertIn("[machine à fabriquer : gtceu:lv_bender]", text)
        # Sans aucune machine électrique vue, rien n’indique que le LV est atteint.
        text, _ = check(survey([PLATE], providers=PROVIDERS[:1]), machines=())
        self.assertNotIn("bend_steel_ingot_to_plate", text)
        self.assertIn("aucune machine électrique vue", text)

    def test_processing_batch_is_recognised_and_a_faster_owned_machine_is_named(self):
        text, _ = check(survey([DUST]), machines=("gtceu:mv_macerator",))
        self.assertNotIn("recette n’est pas dans le catalogue", text)
        self.assertIn("Mêmes recettes, machine d’un tier au-dessus disponible :", text)
        self.assertIn(
            "- gtceu:lv_macerator (1 patterns : gtceu:iron_dust) → gtceu:mv_macerator"
            " (déjà posée) : jusqu’à x2 plus rapide",
            text,
        )

    def test_chain_of_an_item_lists_each_pattern_and_the_missing_link(self):
        hull = pattern(
            "processing",
            [("gtceu:lv_machine_casing", 1), ("gtceu:tin_single_cable", 2)],
            [("gtceu:lv_machine_hull", 1)],
            [2],
        )
        casing = pattern(
            "crafting",
            [("gtceu:steel_wrench", 1), ("gtceu:steel_plate", 8)],
            [("gtceu:lv_machine_casing", 1)],
            [0],
            "gtceu:shaped/casing_lv",
        )
        data = survey([hull, casing, PLATE, DUST])
        text, covered = check(
            data,
            machines=("gtceu:lv_bender", "gtceu:lv_assembler"),
            items=["gtceu:lv_machine_hull"],
        )
        self.assertEqual(covered, {"gtceu:lv_machine_hull"})
        chain = text.split("Chaîne demandée, pattern par pattern :")[1]
        self.assertLess(
            chain.index("gtceu:lv_machine_hull"), chain.index("gtceu:lv_machine_casing")
        )
        self.assertIn("Steel Plate [gtceu:steel_plate] : pattern crafting", chain)
        # La poudre de fer ne fait pas partie de la chaîne de la carcasse.
        self.assertNotIn("iron_dust", text)
        self.assertIn("Maillons sans pattern ni stock ME suffisant", text)
        self.assertIn(
            "- 2x 1x Tin Cable [gtceu:tin_single_cable] par craft de gtceu:lv_machine_hull :"
            " 0 dans le réseau ME ; pattern à créer : Assembler (gtceu:assembler)"
            " · gtceu:assembler/cover_tin_wire_single_rubber",
            text,
        )
        # L’acier est en stock ME : pas un maillon manquant, même sans pattern.
        self.assertNotIn("Steel Ingot [gtceu:steel_ingot] par craft", text)
        # Les outils sont rendus après le craft, mais AE2 doit en trouver un dans le réseau.
        self.assertIn(
            "- 1x gtceu:steel_hammer par craft de Steel Plate [gtceu:steel_plate] : 0 dans le"
            " réseau ME ; rendu après chaque craft : un exemplaire à ranger dans le réseau ME",
            text,
        )

    def test_input_stock_covers_every_variant_and_pushed_molds_are_flagged(self):
        hammered = dict(PLATE)
        hammered["i"] = [
            [["gtceu:steel_hammer", "gtceu:iron_hammer"], 1, 1],
            [["gtceu:steel_ingot"], 2, 500],
        ]
        cast = pattern(
            "processing",
            [("gtceu:plate_casting_mold", 1), ("gtceu:steel", 144)],
            [("gtceu:steel_plate", 1)],
            [4],
        )
        providers = PROVIDERS + [
            {"p": [8, 64, 0], "b": "ae2:pattern_provider", "m": "gtceu:lv_fluid_solidifier"},
        ]
        data = survey([hammered, cast], providers=providers)
        data["fluides"] = ["gtceu:steel"]
        text, _ = check(data, machines=("gtceu:lv_bender",))
        self.assertNotIn("gtceu:steel_hammer par craft", text)
        self.assertIn("Patterns processing qui poussent un objet que la machine garde", text)
        self.assertIn("- Steel Plate [gtceu:steel_plate] : pousse gtceu:plate_casting_mold", text)
        self.assertIn("1x gtceu:plate_casting_mold (rendu) + 144 mB gtceu:steel", text)

    def test_an_automated_ingredient_saves_steps(self):
        gizmo = pattern("processing", [("gtceu:rare_part", 1)], [("gtceu:gizmo", 1)], [2])
        common = pattern("processing", [("gtceu:steel_plate", 1)], [("gtceu:common_part", 1)], [2])
        text, _ = check(survey([gizmo, common]), machines=("gtceu:lv_assembler",))
        self.assertIn(
            "gtceu:gizmo : ton pattern processing (recette gtceu:assembler/gizmo_rare", text
        )
        self.assertIn("Mieux : Assembler (gtceu:assembler) · gtceu:assembler/gizmo_common", text)
        self.assertIn(
            "évite 3 maillons sans pattern ni stock : gtceu:rare_dust, gtceu:rare_part,"
            " gtceu:rare_sub",
            text,
        )
        self.assertIn("consomme autre chose ou davantage : gtceu:common_part 1 par objet", text)
        # La plaque d’acier du pattern de common_part n’est ni automatisée ni en stock.
        self.assertIn("à automatiser ou stocker en plus : Steel Plate [gtceu:steel_plate]", text)

    def test_a_pattern_stuck_on_an_unreached_tension_gets_a_feasible_route(self):
        widget = pattern("processing", [("gtceu:ev_part", 1)], [("gtceu:widget", 1)], [2])
        text, _ = check(survey([widget]), machines=("gtceu:lv_assembler",))
        self.assertIn("Mieux : Assembler (gtceu:assembler) · gtceu:assembler/widget_steel", text)
        self.assertIn(
            "ta voie actuelle bute sur gtceu:ev_part (tension EV pas atteinte) ; celle-ci est"
            " faisable à ta progression",
            text,
        )
        self.assertIn("évite 1 maillon sans pattern ni stock : gtceu:ev_part", text)
        self.assertIn(
            "- 1x gtceu:ev_part par craft de gtceu:widget : 0 dans le réseau ME ; pattern à créer :"
            " Assembler (gtceu:assembler) · gtceu:assembler/ev_part",
            text,
        )
        self.assertIn("[tension EV pas encore atteinte]", text)

    def test_duplicate_patterns_and_unknown_recipes_are_reported(self):
        bender = pattern("processing", [("gtceu:steel_ingot", 1)], [("gtceu:steel_plate", 1)], [3])
        odd = pattern("processing", [("gtceu:mystery", 3)], [("gtceu:iron_dust", 1)], [1])
        text, _ = check(survey([PLATE, bender, odd]), machines=("gtceu:lv_bender",))
        self.assertIn("Plusieurs patterns pour un même objet :", text)
        self.assertIn("- Steel Plate [gtceu:steel_plate] : 2 patterns différents", text)
        self.assertIn("tu as déjà un pattern de cette recette", text)
        self.assertIn("recette n’est pas dans le catalogue", text)
        self.assertIn("(gtceu:iron_dust)", text)

    def test_same_inputs_identify_the_recipe_even_when_the_provider_feeds_another_machine(self):
        bender = pattern("processing", [("gtceu:steel_ingot", 2)], [("gtceu:steel_plate", 2)], [2])
        checker = PatternCheck(
            read_survey(survey([bender]), NOW), index(), Possessions({}, frozenset())
        )
        found = checker.identify(checker.survey.patterns[0])
        self.assertEqual(found.recipe_id, "gtceu:bender/bend_steel_ingot_to_plate")
        # Une quantité différente sur une autre machine : ce n’est plus cette recette.
        odd = pattern("processing", [("gtceu:steel_ingot", 3)], [("gtceu:steel_plate", 2)], [2])
        checker = PatternCheck(
            read_survey(survey([odd]), NOW), index(), Possessions({}, frozenset())
        )
        self.assertIsNone(checker.identify(checker.survey.patterns[0]))

    def test_missing_survey_explains_how_to_get_one(self):
        self.assertEqual(check(None)[0], MISSING)
        self.assertEqual(check({"v": 2, "patterns": []})[0], MISSING)
        text, _ = check(survey([]))
        self.assertIn("Aucun pattern encodé dans les providers relevés", text)

    def test_unreadable_entries_are_ignored(self):
        self.assertIsNone(parse_pattern({"o": [["gtceu:x", 0]]}))
        self.assertIsNone(parse_pattern("x"))
        parsed = parse_pattern(
            {
                "d": "ae2:processing_pattern",
                "i": [[["gtceu:a", 1, "b"], 2], [["gtceu:a"], 3], "x", [[], 1]],
                "o": [["gtceu:b", 1], ["gtceu:b", 1], [1, 2]],
                "pv": [1, 1.0, -1, "x"],
            }
        )
        self.assertEqual(parsed.inputs, ((("gtceu:a",), 5),))
        self.assertEqual(parsed.outputs, (("gtceu:b", 2),))
        self.assertEqual(parsed.providers, (1,))
        self.assertEqual(parsed.kind, "processing")
        data = survey([PLATE])
        data["reseaux"] = [{"stock": {"gtceu:a": "x", "gtceu:b": 4}}, "x"]
        self.assertEqual(read_survey(data, NOW).stock, {"gtceu:b": 4})

    def test_pattern_questions_are_recognised(self):
        self.assertTrue(wants_patterns(["verifie", "mes", "patterns"]))
        self.assertTrue(wants_patterns(["mon", "autocraft"]))
        self.assertFalse(wants_patterns(["comment", "faire", "steel", "plate"]))


if __name__ == "__main__":
    unittest.main()
