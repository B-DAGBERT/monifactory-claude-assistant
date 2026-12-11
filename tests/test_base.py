"""Base complète relevée par le serveur : débits à plein régime, chaînes, lignes et mémoire du monde."""

import json
import unittest
from types import SimpleNamespace

from monifactory_assistant.application.ai_memory import AiMemory
from monifactory_assistant.game.base import (
    BASE_MEMORY,
    BaseModel,
    describe_chain,
    find_items,
    load_base,
    merge_surveys,
    overview,
    read_base,
    solve_chain,
    target_text,
    world_machines_text,
)

NOW = 1_800_000_000_000


def recipe(du, **content):
    return {"id": "test:recette", "du": du, "eu": 30, **content}


def survey(machines, **extra):
    return {
        "v": 1,
        "t": NOW,
        "recu": NOW,
        "dimension": "javd:void",
        "chunks": [[0, 0]],
        "machines": machines,
        **extra,
    }


def machine(x, block, rc=None, **extra):
    data = {"p": [x, 64, 0], "b": block, **extra}
    if rc is not None:
        data["rc"] = rc
    return data


class FakeBridge:
    def __init__(self, files=None):
        self.files = dict(files or {})

    def read(self, name):
        text = self.files.get(name)
        return json.loads(text) if isinstance(text, str) else text

    def write(self, name, data):
        self.files[name] = json.loads(json.dumps(data))

    def write_text(self, name, text):
        self.files[name] = text

    def data_path(self, name):
        return None


class RatesTests(unittest.TestCase):
    def test_full_speed_rates_skip_tools_and_weight_chanced_outputs(self):
        model = BaseModel(
            survey(
                [
                    machine(
                        1,
                        "gtceu:lv_macerator",
                        recipe(
                            40,
                            ii=[["gtceu:iron_ore", 2], ["gtceu:programmed_circuit", 1, 0]],
                            oi=[["gtceu:iron_dust", 4], ["gtceu:nickel_dust", 1, 0.25]],
                        ),
                        t=1,
                    )
                ]
            ),
            NOW,
        )
        macerator = model.machines[(1, 64, 0)]
        self.assertEqual(macerator.inputs, {"gtceu:iron_ore": 1.0})
        self.assertEqual(macerator.outputs, {"gtceu:iron_dust": 2.0, "gtceu:nickel_dust": 0.125})
        text = model.recipe_text(macerator)
        self.assertIn("[non consommé : 1 Programmed Circuit]", text)
        self.assertIn("1 Nickel Dust (25 %)", text)
        self.assertIn("à plein régime : 1/s Iron Ore", text)

    def test_malformed_entries_are_ignored(self):
        model = BaseModel(
            survey(
                [
                    {"p": [1, 2], "b": "gtceu:lv_bender"},
                    {"p": [1, 2, 3]},
                    "texte",
                    machine(5, "gtceu:lv_bender", {"du": 0, "oi": [["x", 1]]}),
                    machine(6, "gtceu:lv_bender", recipe(20, oi=[["x", "beaucoup"], [3, 1]])),
                ],
                tuyaux=[[0, 0, 0, 9, 1], "x", [1, 1, 1]],
                types_tuyaux=[{"k": "i"}],
            ),
            NOW,
        )
        self.assertEqual(sorted(model.machines), [(5, 64, 0), (6, 64, 0)])
        self.assertFalse(model.recipe_machines())
        self.assertEqual(model.pipes, {})


class ChainTests(unittest.TestCase):
    def setUp(self):
        # Wood Tar (566 mB/s) -> Toluene (75 mB par 1 000 mB) -> Gasoline ; un concurrent boit le Wood Tar.
        self.model = BaseModel(
            survey(
                [
                    machine(1, "gtceu:pyrolyse_oven", recipe(20, of=[["gtceu:wood_tar", 500]])),
                    machine(
                        2,
                        "gtceu:distillation_tower",
                        recipe(
                            20, **{"if": [["gtceu:wood_tar", 1000]]}, of=[["gtceu:toluene", 75]]
                        ),
                    ),
                    machine(
                        3,
                        "gtceu:lv_chemical_reactor",
                        recipe(
                            20,
                            **{"if": [["gtceu:toluene", 100], ["gtceu:naphtha", 500]]},
                            of=[["gtceu:gasoline", 1000]],
                        ),
                    ),
                    machine(
                        4,
                        "gtceu:lv_centrifuge",
                        recipe(
                            20, **{"if": [["gtceu:wood_tar", 1000]]}, oi=[["gtceu:carbon_dust", 1]]
                        ),
                    ),
                ],
                noms={
                    "gtceu:wood_tar": "Wood Tar",
                    "gtceu:toluene": "Toluene",
                    "gtceu:gasoline": "Gasoline",
                },
            ),
            NOW,
        )

    def test_shared_input_limits_the_chain_and_names_the_root_cause(self):
        chain = solve_chain(self.model, "gtceu:gasoline")
        # 500 mB/s de Wood Tar partagés à parts égales entre la tour et la centrifugeuse.
        self.assertAlmostEqual(chain.utilisation[(2, 64, 0)], 0.25)
        self.assertAlmostEqual(chain.utilisation[(4, 64, 0)], 0.25)
        # 18,75 mB/s de Toluene pour 100 demandés : le réacteur tourne à 18,75 %.
        self.assertAlmostEqual(chain.made, 187.5)
        self.assertEqual(chain.made_full, 1000)
        self.assertEqual(chain.external, {"gtceu:naphtha": 93.75})
        text = describe_chain(self.model, "gtceu:gasoline")
        self.assertIn("Production possible : 188 mB/s Gasoline", text)
        self.assertIn("Facteur limitant : Toluene ← Wood Tar", text)
        lines = text.splitlines()
        steps = [line for line in lines if line.startswith("  - ")]
        self.assertIn("Pyrolyse Oven", steps[0])
        self.assertIn("Lv Chemical Reactor", steps[-1])
        self.assertIn("Apports extérieurs", lines[-1])

    def test_items_are_found_by_their_game_name(self):
        self.assertEqual(
            find_items(self.model, "Combien de gasoline par seconde ?"), ["gtceu:gasoline"]
        )
        self.assertEqual(find_items(self.model, "Et le Wood Tar ?"), ["gtceu:wood_tar"])
        self.assertEqual(find_items(self.model, "Bonjour"), [])
        self.assertIsNone(solve_chain(self.model, "gtceu:naphtha"))


class LinesTests(unittest.TestCase):
    def test_pipes_storage_and_auto_output_link_machines_but_me_does_not(self):
        model = BaseModel(
            survey(
                [
                    machine(0, "gtceu:lv_mixer", recipe(20, oi=[["a", 1]]), so=["east", 1]),
                    machine(1, "gtceu:lv_bender", recipe(20, ii=[["a", 1]], oi=[["b", 1]])),
                    machine(3, "gtceu:steel_drum"),
                    machine(5, "gtceu:lv_lathe", recipe(20, ii=[["b", 1]], oi=[["c", 1]])),
                    machine(7, "gtceu:lv_wiremill", recipe(20, ii=[["c", 1]], oi=[["d", 1]])),
                ],
                # Bender -> pipe -> drum -> pipe -> lathe ; le Wiremill ne touche que le ME.
                tuyaux=[[2, 64, 0, 0, 0b110000], [4, 64, 0, 0, 0b110000]],
                types_tuyaux=[{"b": "gtceu:tin_item_pipe", "k": "i", "r": 0.25}],
                me=[
                    {"p": [6, 64, 0], "b": "ae2:interface"},
                    {"p": [8, 64, 0], "b": "ae2:interface"},
                ],
            ),
            NOW,
        )
        self.assertEqual(len(model.lines), 1)
        self.assertEqual([m.position for m in model.lines[0]], [(0, 64, 0), (1, 64, 0), (5, 64, 0)])
        self.assertNotIn((7, 64, 0), model.line_of)
        self.assertTrue(model.me_links[(7, 64, 0)])
        self.assertIn("sortie auto objets vers Lv Bender", model.pipe_links[(0, 64, 0)][0])
        self.assertIn("16 objets/s", " ".join(model.pipe_links[(1, 64, 0)]))
        text = overview(model)
        self.assertIn("Ligne 1 : ", text)
        detail = target_text(model, (1, 64, 0), detailed=True)
        self.assertIn("Bloc regardé à l’ouverture du menu : Lv Bender en 1 64 0", detail)
        self.assertIn("Sa ligne de production (ligne 1)", detail)

    def test_multiblock_parts_belong_to_their_controller(self):
        model = BaseModel(
            survey(
                [
                    machine(
                        0,
                        "gtceu:electric_blast_furnace",
                        recipe(100, ii=[["gtceu:iron_dust", 1]], oi=[["gtceu:steel_ingot", 1]]),
                        f=1,
                        ot=3,
                        ev=512,
                        coil=["cupronickel", 1800, 1],
                        parts=[[1, 64, 0], [2, 64, 0]],
                    ),
                    machine(1, "gtceu:mv_energy_input_hatch", t=2),
                    machine(2, "gtceu:mv_energy_input_hatch", t=2),
                ]
            ),
            NOW,
        )
        furnace = model.machines[(0, 64, 0)]
        self.assertEqual(model.owner[(2, 64, 0)], (0, 64, 0))
        setup = model.setup_text(furnace)
        self.assertIn("2x Mv Energy Input Hatch (MV) → tension HV (512 EU/t)", setup)
        self.assertIn("bobines Cupronickel (1 800 K)", setup)
        self.assertIn("Electric Blast Furnace (HV) en 0 64 0", overview(model))
        self.assertNotIn("Mv Energy Input Hatch x2", overview(model))


class MemoryTests(unittest.TestCase):
    def test_unloaded_chunks_keep_the_previous_survey(self):
        old = survey(
            [machine(1, "gtceu:lv_bender"), {"p": [330, 64, 50], "b": "gtceu:lv_lathe"}],
            chunks=[[0, 0], [20, 3]],
        )
        new = survey(
            [machine(1, "gtceu:lv_bender", s="IDLE")],
            t=NOW + 60_000,
            recu=NOW + 60_000,
            chunks=[[0, 0]],
            non_charges=[[20, 3]],
        )
        merged = merge_surveys(new, old)
        kept = [m for m in merged["machines"] if m["b"] == "gtceu:lv_lathe"]
        self.assertEqual(kept[0]["anc"], NOW)
        self.assertEqual(len(merged["machines"]), 2)
        # Un chunk relu sans la machine l’a vraiment perdue.
        reread = survey([], t=NOW + 120_000, recu=NOW + 120_000, chunks=[[0, 0], [20, 3]])
        self.assertEqual(merge_surveys(reread, merged)["machines"], [])

    def test_malformed_chunk_lists_are_ignored(self):
        old = survey(
            [machine(1, "gtceu:lv_bender")], types_autres=[["liste"]], autres=[[1, 64, 0, 0]]
        )
        new = survey([], chunks=[5, "x", [1], [0, 0]], non_charges=None, incomplets=[["a", 1]])
        merged = merge_surveys(new, old)
        self.assertEqual((merged["machines"], merged["autres"]), ([], []))

    def test_world_memory_is_written_once_and_used_without_a_fresh_survey(self):
        bridge = FakeBridge({"base.json": survey([machine(1, "gtceu:lv_bender")])})
        surveys = read_base(bridge, "javd:void")
        self.assertEqual(list(surveys), ["javd:void"])
        memory = bridge.files[BASE_MEMORY]
        self.assertIn('"javd:void"', memory)
        writes = []
        bridge.write_text = lambda name, text: writes.append(name)
        read_base(bridge, "javd:void")
        self.assertEqual(writes, [])
        bridge.files = {BASE_MEMORY: memory}
        snapshot = load_base(bridge, "javd:void", NOW)
        self.assertEqual(len(snapshot.models[0].machines), 1)
        self.assertIn("1 machines GregTech", overview(snapshot.models[0]))
        self.assertIsNone(load_base(FakeBridge(), "javd:void"))
        self.assertIsNone(read_base(FakeBridge({"base.json": {"v": 2}}), None).get("x"))

    def test_without_survey_every_known_machine_is_listed_by_type(self):
        machines = [
            {
                "bloc": "gtceu:lv_bender",
                "nom": "LV Bender",
                "x": i,
                "y": 64,
                "z": 0,
                "dimension": "d",
            }
            for i in range(70)
        ]
        machines.append({"bloc": "gtceu:lv_input_hatch", "x": 0, "y": 0, "z": 0, "dimension": "d"})
        text = world_machines_text(SimpleNamespace(machines=lambda: machines), "d")
        self.assertIn("- LV Bender x70 (d) en 0 64 0", text)
        self.assertIn("et 62 autres", text)
        self.assertNotIn("hatch", text.lower())


class AiMemoryTests(unittest.TestCase):
    def test_notes_are_deduplicated_shortened_numbered_and_forgotten_by_text(self):
        memory = AiMemory(FakeBridge(), clock=lambda: NOW / 1000)
        self.assertEqual(memory.notes_text(), "")
        self.assertTrue(memory.remember("Ligne Gasoline : LCR en 232 76 147."))
        self.assertTrue(memory.remember("ligne gasoline  LCR en 232 76 147"))
        self.assertTrue(memory.remember("Préfère\nles réponses courtes " + "x" * 600))
        notes = memory.notes()
        self.assertEqual(len(notes), 2)
        self.assertLessEqual(len(notes[1]["texte"]), 300)
        self.assertNotIn("\n", notes[1]["texte"])
        self.assertIn("1. Ligne Gasoline : LCR en 232 76 147.", memory.notes_text())
        self.assertEqual(memory.forget_texts([notes[0]["texte"]]), 1)
        self.assertEqual(len(memory.notes()), 1)
        self.assertFalse(memory.remember("   "))

    def test_exchanges_are_kept_per_world_and_cleared(self):
        memory = AiMemory(FakeBridge(), clock=lambda: NOW / 1000)
        for index in range(15):
            memory.record_exchange(f"Question {index}", f"Réponse {index}", "monde-a")
        memory.record_exchange("Ailleurs", "Autre réponse", "monde-b")
        recent = memory.recent_exchanges("monde-a")
        self.assertEqual(len(recent), 6)
        self.assertEqual(recent[-1], ("Question 14", "Réponse 14"))
        self.assertEqual(memory.recent_exchanges("monde-b"), [("Ailleurs", "Autre réponse")])
        self.assertEqual(memory.recent_exchanges(None), [])
        memory.clear_exchanges()
        self.assertEqual(memory.recent_exchanges("monde-a"), [])


if __name__ == "__main__":
    unittest.main()
