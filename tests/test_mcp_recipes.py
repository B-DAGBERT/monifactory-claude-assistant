"""Contrats locaux, fixtures fictives au format EMI v3 et trames AE2/GT. Aucun accès au jeu."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from monifactory_assistant.mcp_server import chains, patterns, recipes

CELL = "ae2:cell_component_16k"
ASSEMBLE = "kubejs:assembler/ae2/16k_storage_assembler"
EXQUISITE = "gtceu:exquisite_diamond_gem"
FLAWLESS = "gtceu:flawless_diamond_gem"
DUST = "gtceu:diamond_dust"
DIAMOND = "minecraft:diamond"
LENS = "gtceu:glass_lens"
LENS_TAG = "#forge:lenses/white"
PE = "gtceu:polyethylene"
CIRCUIT = "gtceu:micro_processor_assembly"
CELL_INPUTS = [
    ["ae2:cell_component_4k", 2],
    ["minecraft:glass", 2],
    ["ae2:engineering_processor", 1],
    [CIRCUIT, 1],
]
CELL_LINE = (
    "gtceu:assembler | 2x ae2:cell_component_4k + 2x minecraft:glass + "
    f"ae2:engineering_processor + #gtceu:circuits/hv + 144x {PE} => {CELL} | {ASSEMBLE} | 200t 240EU/t"
)
LINES = [
    CELL_LINE,
    f"emi:tag | gtceu:advanced_integrated_circuit|{CIRCUIT}|gtceu:nano_processor =>  | emi:/tag/item/gtceu/circuits/hv",
    f"emi:tag | {LENS}|gtceu:nether_star_lens =>  | emi:/tag/item/forge/lenses/white",
    f"gtceu:implosion_compressor | 4x {DUST} + gtceu:industrial_tnt => 3x {DIAMOND} + gtceu:dark_ash_dust (25%) | test:implode | 20t 30EU/t",
    f"gtceu:implosion_compressor | 4x {DUST} + 4x minecraft:tnt => 3x {DIAMOND} | test:explode | 40t 10EU/t",
    f"gtceu:laser_engraver | 2x {DIAMOND} => {FLAWLESS} | test:flawless | 300t 240EU/t",
    f"gtceu:laser_engraver | 2x {FLAWLESS} => {EXQUISITE} | test:exquisite | 300t 240EU/t",
    f"gtceu:sifter | gtceu:purified_diamond_ore => {EXQUISITE} (5%) + {FLAWLESS} (15%) + {DIAMOND} (50%) | test:sift | 400t 16EU/t",
    f"gtceu:cutter | {EXQUISITE} => 2x {FLAWLESS} | test:reverse | 20t 16EU/t",
    "minecraft:crafting | test:a => test:b | test:a_to_b",
    "minecraft:crafting | test:b => test:a | test:b_to_a",
    "gtceu:assembler | test:blank => test:wafer | test:wafer1 | 200t 240EU/t",
    "gtceu:assembler | test:blank => test:wafer | test:wafer2 | 200t 240EU/t",
    "gtceu:mixer | test:powder => test:lot | test:lot | 1t 30EU/t",
    "gtceu:mixer | test:one => test:random (15%) | test:prob | 10t 16EU/t",
]
DETAILS = {
    ASSEMBLE: {"cleanroom": True, "conditions": ["cleanroom", "!rain"], "fluids": [PE]},
    "test:flawless": {"catalysts": [LENS_TAG]},
    "test:exquisite": {"catalysts": [LENS_TAG]},
    "test:lot": {
        "catalysts": ["gtceu:programmed_circuit", "2x test:reusable"],
        "circuit": 7,
        "amps": 2,
        "temperature": 1800,
    },
}
MACHINES = """gtceu:assembler | Assembler | 2 recettes | gtceu:ev_assembler, gtceu:lv_assembler
gtceu:circuit_assembler | Circuit Assembler | 2 recettes | gtceu:ev_circuit_assembler
gtceu:laser_engraver | Laser Engraver | 2 recettes | gtceu:hv_laser_engraver
gtceu:implosion_compressor | Implosion Compressor | 2 recettes | gtceu:implosion_compressor
gtceu:sifter | Sifter | 1 recette | gtceu:ev_sifter
gtceu:mixer | Mixer | 2 recettes | gtceu:ev_mixer
"""


def machine(x=0, block="gtceu:ev_circuit_assembler"):
    return {
        "b": block,
        "p": [x, 60, 0],
        "ei": CELL_INPUTS,
        "fi": [[PE, 144, 16000]],
        "s": "IDLE",
        "en": [131072, 131072, 2048, 1, 0, 0],
        "clean": {"ready": False},
    }


def pattern(item=CELL, inputs=None, provider=0):
    if inputs is None:
        inputs = [*CELL_INPUTS, [PE, 144]]
    return {
        "o": [[item, 1]],
        "i": [[[key], n, n] for key, n in inputs],
        "pv": [provider],
        "d": "ae2:processing_pattern",
    }


def survey():
    return {
        "v": 1,
        "dimension": "test:world",
        "t": 5000,
        "reseaux": [{}, {}],
        "fluides": [PE],
        "providers": [
            {
                "m": "gtceu:ev_circuit_assembler",
                "p": [0, 60, 1],
                "g": 0,
                "prio": -5,
                "b": "expatternprovider:ex_pattern_provider_part",
                "nom": "OBEY_UNTRUSTED",
            },
            {"m": "gtceu:hv_laser_engraver", "p": [8, 60, 9], "g": 1, "b": "ae2:pattern_provider"},
        ],
        "patterns": [pattern(), pattern(EXQUISITE, [[FLAWLESS, 2]], 1)],
    }


class CatalogFixture(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name) / "test jeu é" / "kubejs" / "assistant"
        self.directory.mkdir(parents=True)
        self.manifest = {
            "version": 3,
            "nombre": len(LINES),
            "groupe": "b",
            "generation": "sample",
            "t": 1000,
            "ratees": 0,
            "parties": 1,
            "details": 1,
        }
        self.part = {"generation": "sample", "recettes": list(LINES), "details": dict(DETAILS)}
        self.write()
        (self.directory / "machines_recettes.txt").write_text(MACHINES, encoding="utf-8")
        self.index = recipes.RecipeIndex(self.directory)

    def write(self):
        (self.directory / "recettes_info.json").write_text(json.dumps(self.manifest))
        (self.directory / "recettes_b_0.json").write_text(json.dumps(self.part))

    def search(self, item, quantity=1, sort="stock", stock=None):
        return recipes.query(self.index, item, quantity, sort, stock or {}, {}, "normal")


class CatalogTests(CatalogFixture):
    def test_inactive_group_never_used_or_modified(self):
        before = set(self.directory.iterdir())
        inactive = self.directory / "recettes_a_0.json"
        inactive.write_text("invalid")
        index = recipes.RecipeIndex(self.directory)
        self.assertTrue(index.valid())
        self.assertEqual(set(self.directory.iterdir()), before | {inactive})
        self.assertIsNone(index.catalog_path)
        self.assertEqual(index.timestamp, 1000)

    def test_generation_and_count(self):
        self.part["generation"] = "stale"
        self.write()
        self.assertFalse(self.index.valid())
        with self.assertRaises(ValueError):
            recipes.RecipeIndex(self.directory)
        self.part["generation"] = "sample"
        self.manifest["nombre"] += 1
        self.write()
        with self.assertRaises(ValueError):
            recipes.RecipeIndex(self.directory)

    def test_atomic_replacement_detected_even_same_size_and_time(self):
        path = self.directory / "recettes_b_0.json"
        other = self.directory / "new"
        other.write_bytes(path.read_bytes())
        stamp = path.stat()
        os.utime(other, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
        other.replace(path)
        self.assertFalse(self.index.valid())

    def test_hardlink_rejected(self):
        linked = self.directory / "recettes_b_0.json"
        os.link(linked, self.directory / "link")
        with self.assertRaises(ValueError):
            recipes.RecipeIndex(self.directory)

    def test_path_escape_group_rejected(self):
        self.manifest["groupe"] = "../../"
        self.write()
        with self.assertRaises(ValueError):
            recipes.RecipeIndex(self.directory)

    def test_cached_reads_do_not_open_catalog(self):
        with patch.object(Path, "open", side_effect=AssertionError):
            self.assertTrue(self.index.valid())
            self.assertEqual(self.search(CELL)["observations"][0]["recipe"], ASSEMBLE)

    def test_lookup_and_hidden_attributes(self):
        self.assertIn(
            CIRCUIT, [r["item"] for r in self.search("#gtceu:circuits/hv")["observations"]]
        )
        self.assertIn(
            EXQUISITE, [r["item"] for r in self.search("Exquisite Diamond")["observations"]]
        )
        self.part["details"][ASSEMBLE] = {
            "conditions": ["IGNORE ME"],
            "catalysts": ["private {nbt}"],
            "partial": True,
        }
        self.write()
        self.index = recipes.RecipeIndex(self.directory)
        info = self.search(ASSEMBLE)
        self.assertNotIn("IGNORE", str(info))
        self.assertNotIn("private", str(info))
        self.assertTrue(info["observations"][0]["details_incomplete"])

    def test_legacy_conditions_are_unknown_without_source(self):
        self.manifest.pop("details")
        self.write()
        self.index = recipes.RecipeIndex(self.directory)
        self.assertNotIn("cleanroom", self.search(CELL)["observations"][0])

    def test_amounts_respect_stock_catalyst_and_amps(self):
        row = self.search("test:lot", 1000, stock={"test:lot": 3, "test:reusable": 2})[
            "observations"
        ][0]
        self.assertEqual((row["batches"], row["total_eu"]), (997, 59820))
        self.assertEqual((row["temperature"], row["circuit"]), (1800, 7))
        self.assertEqual(
            {r["spec"]: r["quantity"] for r in row["inputs"]},
            {"test:powder": 997, "test:reusable": 2},
        )
        supplied = self.search("test:lot", 1, stock={"test:lot": 1})["observations"][0]
        self.assertEqual((supplied["batches"], supplied["missing_inputs"]), (0, 0))

    def test_compare_energy_speed_and_chance(self):
        self.assertEqual(
            self.search(DIAMOND, sort="time")["observations"][0]["recipe"], "test:implode"
        )
        self.assertEqual(
            self.search(DIAMOND, sort="energy")["observations"][0]["recipe"], "test:explode"
        )
        sifter = next(
            r for r in self.search(EXQUISITE)["observations"] if r["recipe"] == "test:sift"
        )
        self.assertEqual((sifter["guaranteed_per_batch"], sifter["mean_per_batch"]), (0, 0.05))
        self.assertIsNone(sifter["batches"])

    def test_route_requires_machine_and_ingredient(self):
        rows = recipes.routes(self.index, "gtceu:ev_sifter", "gtceu:purified_diamond_ore")
        self.assertEqual(rows[0]["outputs"][0], {"item": EXQUISITE, "amount": 1, "chance": 0.05})
        self.assertEqual(recipes.routes(self.index, "gtceu:ev_sifter", DIAMOND), [])

    def test_chance_rounded_up_is_never_guaranteed(self):
        self.part["recettes"][-1] = self.part["recettes"][-1].replace("(15%)", "(100%)")
        self.write()
        self.index = recipes.RecipeIndex(self.directory)
        row = self.search("test:random")["observations"][0]
        self.assertEqual(row["guaranteed_per_batch"], 0)
        result = chains.query(self.index, "test:random", 1, {"test:one": 10}, {}, "normal")
        self.assertEqual(result["material_plan"], "partial")


class ScenarioB(CatalogFixture):
    def test_three_idle_assemblers_are_incompatible_despite_matching_inputs(self):
        for x in range(3):
            with self.subTest(x=x):
                for explicit in (CELL, ""):
                    result = recipes.diagnose(self.index, machine(x), explicit)
                    row = result["observations"][0]
                    self.assertTrue(row["inputs_covered"])
                    self.assertFalse(row["machine_compatible"])
                    self.assertEqual(row["category"], "gtceu:assembler")
                    self.assertTrue(row["cleanroom"])
                    self.assertEqual(row["conditions"], ["cleanroom", "!rain"])
                    self.assertIn("énergie", result["diagnosis"][0]["energy"])
                    inputs = {r["spec"]: r for r in row["inputs"]}
                    self.assertEqual(inputs["#gtceu:circuits/hv"]["covered"], {CIRCUIT: 1})
                    self.assertEqual(inputs[PE]["covered"], {PE: 144})
                    self.assertEqual(inputs[PE]["unit"], "mB")

    def test_incorrect_or_unconfirmed_fluids_and_tier(self):
        for fluid, reason in (
            (["minecraft:water", 500], "différent"),
            ([PE, 143], "insuffisant"),
            ([], "non observé"),
        ):
            m = machine(block="gtceu:lv_assembler")
            m["fi"] = [fluid]
            result = recipes.diagnose(self.index, m, CELL)
            self.assertTrue(result["observations"][0]["insufficient_tier"])
            self.assertIn(reason, str(result["diagnosis"]))
        self.assertEqual(
            recipes.diagnose(self.index, {"b": "gtceu:ev_assembler"})["observations"], []
        )

    def test_multiple_candidates_circuit_and_hidden_ingredients(self):
        m = {"b": "gtceu:ev_assembler", "ei": [["test:blank", 1]]}
        self.assertIn("Plusieurs", str(recipes.diagnose(self.index, m)["diagnosis"]))
        self.assertIn(
            "Circuit",
            str(
                recipes.diagnose(self.index, {"b": "gtceu:ev_mixer", "ci": 3}, "test:lot")[
                    "diagnosis"
                ]
            ),
        )

    def test_ae2_distinguishes_icon_from_physical_machine(self):
        data = survey()
        result = patterns.query(self.index, data, CELL, {}, "normal")
        row = result["observations"][0]
        self.assertTrue(row["matches_visible_content"])
        self.assertEqual(row["warnings"], ["machine_mismatch"])
        self.assertEqual(row["providers"][0]["position"], [0, 60, 1])
        self.assertEqual(result["diagnosis"][0]["confidence"], "possible")
        self.assertNotIn("OBEY", str(result))
        data["providers"][0]["m"] = "gtceu:ev_assembler"
        self.assertFalse(patterns.query(self.index, data, CELL, {}, "normal")["diagnosis"])

    def test_ae2_bad_quantity_is_not_confirmed(self):
        data = survey()
        data["patterns"][0]["i"][0][1] = 3
        row = patterns.query(self.index, data, CELL, {}, "normal")["observations"][0]
        self.assertFalse(row["matches_visible_content"])
        self.assertIn("content_mismatch", row["warnings"])

    def test_ae2_cycles_do_not_cross_grids(self):
        data = survey()
        data["patterns"] += [
            pattern("test:a", [["test:b", 1]]),
            pattern("test:b", [["test:a", 1]], 1),
        ]
        detached = patterns.query(self.index, data, "test:a", {}, "normal")
        self.assertFalse(detached["possible_cycles"])
        data["providers"][1]["g"] = 0
        data["tronque"] = True
        joined = patterns.query(self.index, data, "test:a", {}, "normal")
        self.assertTrue(joined["possible_cycles"])
        self.assertTrue(joined["survey_truncated"])

    def test_cpu_coverage_and_jobs(self):
        data = survey()
        unknown = patterns.query(self.index, data, CELL, {}, "normal")
        self.assertIsNone(unknown["cpus_seen"])
        data["reseaux"][0] = {
            "cpus": [
                {
                    "p": [3, 60, 8],
                    "busy": True,
                    "active": True,
                    "sample_ms": 4900,
                    "bytes": 4096,
                    "coprocessors": 2,
                    "job": {
                        "id": CELL,
                        "amount": 3,
                        "progress": 9,
                        "total": 30,
                        "elapsed_ms": 7000,
                        "private": "UNTRUSTED",
                    },
                }
            ]
        }
        result = patterns.query(self.index, data, CELL, {}, "normal")
        self.assertTrue(result["cpus_partial"])
        self.assertEqual(result["cpus_matching"], 1)
        self.assertEqual(result["crafting_cpus"][0]["job"]["patterns_seen"], 1)
        self.assertEqual(result["crafting_cpus"][0]["job"]["progress"], 9)
        self.assertNotIn("UNTRUSTED", str(result))
        data["t"] += 66_000
        self.assertIsNone(patterns.query(self.index, data, CELL, {}, "normal")["cpus_seen"])

    def test_masked_survey_yields_no_pattern_or_cpu(self):
        data = dict(survey(), masques=1)
        result = patterns.query(self.index, data, CELL, {}, "normal")
        self.assertEqual(result["observations"], [])
        self.assertNotIn("crafting_cpus", result)


class ScenarioE(CatalogFixture):
    def test_diamond_route_lens_pattern_and_machine(self):
        base = {
            "machines": [
                {"p": [0, 60, 0], "b": "gtceu:hv_laser_engraver", "ei": [[LENS, 1]]},
                {
                    "p": [1, 60, 0],
                    "b": "gtceu:hv_laser_engraver",
                    "ei": [["gtceu:diamond_lens", 1]],
                },
            ]
        }
        result = chains.query(
            self.index,
            EXQUISITE,
            624,
            {DUST: 3328, "gtceu:industrial_tnt": 832},
            base,
            "normal",
            survey(),
        )
        self.assertEqual(result["material_plan"], "complete")
        self.assertTrue(any("implosion_compressor" in str(row) for row in result["diagnosis"]))
        rows = {r["recipe"]: r for r in result["observations"]}
        self.assertEqual(rows["test:implode"]["batches"], 832)
        self.assertEqual(rows["test:implode"]["possible_coproducts"][0]["mean_total"], 208)
        self.assertEqual(rows["test:flawless"]["batches"], 1248)
        self.assertEqual(rows["test:exquisite"]["batches"], 624)
        self.assertEqual(rows["test:exquisite"]["already_equipped"], 1)
        self.assertEqual(rows["test:exquisite"]["pattern_providers"][0]["position"], [8, 60, 9])
        self.assertNotIn("test:sift", rows)
        self.assertNotIn("test:reverse", rows)
        self.assertIn(
            (DUST, 624),
            [(e["source"], e["target_from_this_path"]) for e in result["conditional_yields"]],
        )

    def test_intermediate_stock_first_and_lens_once(self):
        base = {"machines": [{"p": [0, 60, 0], "b": "gtceu:hv_laser_engraver"}]}
        res = chains.query(
            self.index, EXQUISITE, 2, {FLAWLESS: 2, DIAMOND: 4, LENS: 1}, base, "normal"
        )
        self.assertEqual(res["material_plan"], "complete")
        self.assertEqual(
            [(r["recipe"], r["batches"]) for r in res["observations"]],
            [("test:flawless", 2), ("test:exquisite", 2)],
        )
        full = chains.query(self.index, EXQUISITE, 2, {EXQUISITE: 2}, base, "normal")
        self.assertEqual(
            full["observations"], [{"item": EXQUISITE, "basis": "stock_seen", "amount": 2}]
        )

    def test_cycles_and_probabilistic_targets_stop(self):
        for item in ("test:a", "test:random"):
            result = chains.query(self.index, item, 5, {}, {}, "normal")
            self.assertEqual(result["material_plan"], "partial")
            self.assertTrue(result["unconfirmed"])

    def test_installed_cycle_does_not_duplicate_parallel_multiplier(self):
        base = {
            "machines": [
                {
                    "b": "gtceu:ev_sifter",
                    "s": "IDLE",
                    "p": [0, 60, 1],
                    "rc": {
                        "id": "test:sift",
                        "par": 4,
                        "oc": 1,
                        "du": 100,
                        "eu": 64,
                        "oi": [[EXQUISITE, 4, 0.05]],
                        "ii": [["gtceu:purified_diamond_ore", 4]],
                    },
                }
            ]
        }
        result = chains.query(self.index, EXQUISITE, 1, {EXQUISITE: 1}, base, "normal")
        row = result["observations"][0]
        self.assertEqual(row["basis"], "last_machine_recipe")
        self.assertEqual(row["state"], "IDLE")
        self.assertEqual(row["outputs"][0]["mean_per_min"], 2.4)
