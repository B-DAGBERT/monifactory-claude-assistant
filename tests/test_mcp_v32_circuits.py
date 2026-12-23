"""L’enregistrement d’un Universal Circuit ne prouve pas sa présence dans une carte."""

import hashlib
from unittest.mock import patch

from monifactory_assistant.mcp_server import patterns, recipes
from tests.test_mcp_recipes import CatalogFixture, pattern, survey

OUTPUT = "test:controller"
TAG = "#gtceu:circuits/mv"
FIXED = "gtceu:good_integrated_circuit"
UNIVERSAL = "kubejs:mv_universal_circuit"
RID = "test:controller_by_tag"


class UniversalCircuits(CatalogFixture):
    def setUp(self):
        super().setUp()
        self.part["recettes"].extend(
            [
                f"emi:tag | test:electronic|{FIXED}|test:processor =>  | emi:/tag/item/gtceu/circuits/mv",
                f"minecraft:crafting | 2x {TAG} => {OUTPUT} | {RID}",
            ]
        )
        self.manifest["nombre"] = len(self.part["recettes"])
        self.write()
        self.registry = self.directory.parent / "startup_scripts/registry/item_registry.js"
        self.registry.parent.mkdir(parents=True)
        self.registry.write_bytes(b"fixture")
        proof = hashlib.sha256(self.registry.read_bytes()).hexdigest()
        with patch.object(recipes, "_CIRCUITS", proof):
            self.index = recipes.RecipeIndex(self.directory)
        self.me = survey()
        self.card = dict(pattern(OUTPUT, [[FIXED, 2]]), d="ae2:crafting_pattern", r=RID)
        self.me["patterns"] = [self.card]

    def inspect(self):
        return patterns.query(self.index, self.me, OUTPUT, {}, "normal")["observations"][0]

    def test_registration_is_a_hint_and_does_not_add_stock_or_an_emi_member(self):
        response = self.search(TAG)
        self.assertEqual(response["universal_candidate"]["item"], UNIVERSAL)
        self.assertFalse(response["universal_candidate"]["visible_in_emi_export"])
        self.assertEqual(len(response["observations"]), 3)
        row = self.search(OUTPUT, stock={UNIVERSAL: 2})["observations"][0]["inputs"][0]
        self.assertEqual(row["universal_candidate"], response["universal_candidate"])
        self.assertNotIn(UNIVERSAL, row["options"])
        self.assertEqual(row["unconfirmed"], 2)

    def test_matches_the_exact_card_and_published_options(self):
        item = self.inspect()
        self.assertIn("verify_universal_circuit", item["warnings"])
        (check,) = item["circuit_review"]
        self.assertEqual((check["quantity"], check["visible_in_pattern"]), (2, False))
        self.card["i"][0][0].append(UNIVERSAL)
        item = self.inspect()
        self.assertTrue(item["circuit_review"][0]["visible_in_pattern"])
        self.assertNotIn("verify_universal_circuit", item["warnings"])

    def test_changed_registry_wrong_quantity_or_recipe_do_not_prompt_a_replacement(self):
        self.card["i"][0][1] = 1
        self.assertNotIn("circuit_review", self.inspect())
        self.card["i"][0][1] = 2
        self.card["r"] = "test:wafer1"
        self.assertNotIn("circuit_review", self.inspect())
        self.card["r"] = RID
        self.registry.write_bytes(b"changed")
        self.assertFalse(self.index.valid())
        self.index = recipes.RecipeIndex(self.directory)
        self.assertNotIn("circuit_review", self.inspect())
        self.assertNotIn("universal_candidate", self.search(TAG))

    def test_homonymous_fluid_and_fixed_tier_are_excluded(self):
        self.assertIsNone(self.index.universal_hint("gtceu:programmed_circuit"))
        self.assertIsNone(self.index.universal_hint("#gtceu:circuits/universal"))
        self.index.ambiguous_tags[TAG] = [FIXED]
        self.assertNotIn("circuit_review", self.inspect())
        self.assertNotIn("universal_candidate", self.search(TAG))
