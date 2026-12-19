"""Relevé complet de la base par le script serveur, exécuté hors jeu sur des simulations KubeJS,
FTB Chunks, GregTech et AE2 (tests/js/serveur_base.js)."""

import json
import math
import re
import shutil
import subprocess
import tempfile
import unittest
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "serveur/assistant_ia_serveur.js"
FACES = ["down", "up", "north", "south", "west", "east"]
STATE_KEYS = {"ei", "eo", "fi", "fo", "o", "fl", "en", "pr", "du", "r"}
PLAYER = (8, 64, 8)
REASON = "Entrée insuffisante : énergie « EU » — tension trop basse…"
PACKET_KEYS = ["demande", "n", "page", "pages", "releve"]


@lru_cache(maxsize=None)
def run(scenario="normal"):
    node = shutil.which("node")
    if not node:
        raise unittest.SkipTest("Node.js requis")
    with tempfile.TemporaryDirectory() as folder:
        out = Path(folder) / "base.json"
        result = subprocess.run(
            [node, str(ROOT / "tests/js/serveur_base.js"), str(SCRIPT), str(out), scenario],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=60,
        )
        if result.returncode != 0:
            raise AssertionError(result.stdout + result.stderr)
        return json.loads(out.read_text(encoding="utf-8"))


def only_survey(scenario="normal"):
    sent = run(scenario)
    surveys = list(sent["releves"].values())
    if len(surveys) != 1:
        raise AssertionError(f"{len(surveys)} relevés envoyés")
    return sent, surveys[0]


def modified_utf8(text):
    """Octets d'un texte écrit par DataOutput.writeUTF (UTF modifié de Java)."""
    total = 0
    for char in text:
        code = ord(char)
        if code > 0xFFFF:
            total += 6  # Deux unités UTF-16 de 3 octets.
        else:
            total += 1 if 1 <= code <= 127 else 2 if code <= 0x7FF else 3
    return total


def distance(position):
    return math.floor(math.dist(position, PLAYER))


def faces(mask):
    return {face for i, face in enumerate(FACES) if mask & (1 << i)}


class ServerBaseSurveyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sent, cls.survey = only_survey()
        cls.frame = cls.survey["trame"]
        cls.machines = {tuple(m["p"]): m for m in cls.frame["machines"]}

    def test_only_the_base_channel_replaces_the_old_network_survey(self):
        source = SCRIPT.read_text(encoding="utf-8")
        self.assertIn("assistant_ia_base", self.sent["canaux"])
        self.assertNotIn("assistant_ia_reseau", self.sent["canaux"])
        self.assertNotIn("assistant_ia_reseau", source)
        self.assertRegex(source, r"(?m)^const VERSION_SERVEUR = 16$")
        self.assertEqual(self.frame["version_serveur"], 16)
        self.assertFalse((ROOT / "tests/js/serveur_reseau.js").exists())

    def test_packet_carries_the_survey_number_request_and_pages(self):
        (packet,) = self.sent["envois"]
        self.assertEqual(packet["canal"], "assistant_ia_base")
        self.assertEqual(packet["cles"], sorted(PACKET_KEYS + ["p0"]))
        self.assertEqual(
            (packet["releve"], packet["demande"], packet["page"], packet["pages"], packet["n"]),
            (1, 7, 0, 1, 1),
        )
        self.assertEqual(self.sent["console"], [])

    def test_header_describes_the_claims_of_the_player_dimension(self):
        frame = self.frame
        self.assertEqual(frame["v"], 1)
        self.assertEqual(frame["n"], 7)
        self.assertIsInstance(frame["t"], int)
        self.assertEqual(frame["dimension"], "minecraft:overworld")
        self.assertEqual(frame["joueur"], list(PLAYER))
        self.assertEqual(frame["zone"], "claims")
        self.assertFalse(frame["tronque"])
        self.assertEqual(frame["erreurs"], [])
        # 5 x 5 chunks autour du joueur et le claim (5, 0) ; le claim (6, 0) n'est pas chargé et
        # le claim du Nether n'est pas dans la dimension du joueur.
        around = {(x, z) for x in range(-2, 3) for z in range(-2, 3)}
        self.assertEqual({tuple(c) for c in frame["chunks"]}, around | {(5, 0)})
        self.assertEqual(frame["chunks"][0], [0, 0])
        self.assertEqual(frame["chunks"][-1], [5, 0])
        self.assertEqual(frame["non_charges"], [[6, 0]])
        self.assertEqual(frame["incomplets"], [])
        reach = [math.floor(math.hypot(x, z)) for x, z in frame["chunks"]]
        self.assertEqual(reach, sorted(reach))

    def test_protected_blocks_are_only_counted(self):
        # Coffre dans le claim d'une autre équipe et machine d'un autre joueur.
        self.assertEqual(self.frame["masques"], 2)
        self.assertNotIn((2, 64, 6), self.machines)
        rows = {tuple(row[:3]) for row in self.frame["autres"]}
        self.assertNotIn((14, 64, 14), rows)

    def test_single_block_machine_reports_recipe_outputs_and_buffers(self):
        furnace = self.machines[(3, 64, 0)]
        self.assertLessEqual(self.frame["debut"], furnace["sample_ms"])
        self.assertLessEqual(furnace["sample_ms"], self.frame["t"])
        self.assertEqual(
            furnace,
            {
                "p": [3, 64, 0],
                "sample_ms": furnace["sample_ms"],
                "b": "gtceu:lv_electric_furnace",
                "t": 1,
                "fa": "north",
                "s": "WORKING",
                "pr": 20,
                "du": 64,
                "rc": {
                    "id": "gtceu:electric_furnace/smelt_iron_dust",
                    "du": 64,
                    "eu": 4,
                    "ii": [["gtceu:iron_dust", 1]],
                    "oi": [["minecraft:iron_ingot", 1]],
                },
                "rt": ["gtceu:electric_furnace"],
                "so": ["east", 1],
                "ci": 2,
                "en": [1200, 16000, 32, 2, 0, 0],
                "ei": [["gtceu:iron_dust", 3]],
                "eo": [],
                "fi": [],
                "fo": [],
            },
        )

    def test_native_energy_faces_diode_and_authorized_cleanroom(self):
        sent, survey = only_survey("energie")
        self.assertEqual(sent["console"], [])
        frame = survey["trame"]
        machines = {tuple(m["p"]): m for m in frame["machines"]}
        diode = machines[(4, 64, 1)]
        self.assertEqual(diode["amps"], 2)
        self.assertEqual((diode["in_faces"], diode["out_faces"]), (31, 32))
        self.assertEqual((diode["in_per_sec"], diode["out_per_sec"]), (4096, 2048))
        self.assertNotIn("amps", machines[(4, 64, 2)])
        self.assertNotIn("in_per_sec", machines[(3, 64, 0)])
        room = machines[(4, 64, 3)]["clean"]
        self.assertEqual(
            room,
            {
                "ready": False,
                "amount": 94,
                "tier": 3,
                "progress": 20,
                "duration": 80,
                "receivers": [[3, 64, 0]],
            },
        )
        self.assertEqual(machines[(4, 64, 4)]["maintenance"], 3)
        hidden = machines[(8, 64, 12)]
        self.assertTrue(hidden["parts_partial"])
        self.assertTrue({"parts", "ev", "ot", "en"}.isdisjoint(hidden))
        cable = next(row for row in frame["tuyaux"] if row[:3] == [8, 64, 14])
        self.assertEqual(cable[4:9], [12, 8, 256, 1.25, 31.5])
        self.assertLessEqual(frame["debut"], cable[9])
        self.assertLessEqual(cable[9], frame["t"])

    def test_multi_tick_survey_never_crosses_a_reconnection(self):
        self.assertEqual(run("reconnexion")["envois"], [])

    def test_native_continuity_stops_at_replacement_and_on_permission_loss(self):
        scans = [
            {tuple(m["p"]): m for m in r["trame"]["machines"]}
            for r in run("identites")["releves"].values()
        ]
        pos = (3, 64, 0)
        first, same, replaced, hidden, restored = scans
        self.assertNotIn(pos, hidden)
        self.assertEqual(first[pos]["active_ticks"], 171)
        self.assertNotIn("active_ticks", first[3, 64, 4])
        token = first[pos]["machine_epoch"]
        self.assertTrue(0 < token < 2**53)
        self.assertEqual(same[pos]["machine_epoch"], token)
        self.assertNotEqual(replaced[pos]["machine_epoch"], token)
        self.assertNotEqual(restored[pos]["machine_epoch"], replaced[pos]["machine_epoch"])
        self.assertEqual(first[3, 64, 4]["machine_epoch"], restored[3, 64, 4]["machine_epoch"])
        self.assertNotIn("machine_epoch", self.machines[pos])
        self.assertNotIn("active_ticks", self.machines[pos])

    def test_optional_machine_identity_budget_keeps_original_survey(self):
        sent, survey = only_survey("identites-limite")
        self.assertEqual(sent["console"], [])
        machines = survey["trame"]["machines"]
        self.assertEqual(len(machines), len(self.machines))
        self.assertEqual(sum("machine_epoch" in m for m in machines), 2)

    def test_native_reason_keys_survive_translation_and_omit_free_text(self):
        _, survey = only_survey("diagnostics")
        frame = survey["trame"]
        rows = {tuple(m["p"]): m for m in frame["machines"]}
        waiting = rows[(3, 64, 4)]
        self.assertEqual(waiting["reason_key"], "gtceu.recipe_logic.insufficient_out")
        self.assertEqual(waiting["reason_capability"], "recipe.capability.eu.name")
        self.assertEqual(waiting["r"], "Übersetzung")
        self.assertEqual(
            rows[(3, 64, 0)]["idle_reasons"],
            [
                {
                    "reason_key": "gtceu.recipe_logic.insufficient_in",
                    "reason_capability": "recipe.capability.fluid.name",
                }
            ],
        )
        self.assertNotIn("reason_key", rows[(85, 64, 5)])
        self.assertNotIn("idle_reasons", waiting)
        self.assertNotIn("texte arbitraire", survey["json"])

    def test_rhino_ingredient_fallback_and_partial_cycles(self):
        sent, survey = only_survey("diagnostics")
        self.assertEqual(sent["console"], [])
        rows = {tuple(m["p"]): m for m in survey["trame"]["machines"]}
        rc = rows[(3, 64, 4)]["rc"]
        self.assertEqual(rc["ii"], [["minecraft:iron_ore", 4], ["minecraft:gold_ore", 2]])
        self.assertEqual(rc["if"], [["minecraft:water", 120]])
        self.assertEqual(
            rc["conditions"],
            [{"key": "gtceu.recipe.condition.cleanroom", "reverse": False, "or": True}],
        )
        self.assertEqual(rc["temperature"], 1700)
        self.assertTrue(rc["partial"])
        self.assertNotIn("oi", rc)
        self.assertEqual(len(rows[(3, 64, 0)]["rc"]["oi"]), 32)
        self.assertTrue(rows[(3, 64, 0)]["rc"]["partial"])
        self.assertNotIn("partial", self.machines[(3, 64, 0)]["rc"])

    def test_survey_errors_do_not_leak_into_the_next_frame(self):
        first, second = [x["trame"] for x in run("erreurs")["releves"].values()]
        self.assertEqual(second["erreurs"], [])
        self.assertEqual(first["erreurs"], ["face de machine"])

    def test_remote_proxies_are_not_local_stores(self):
        _, survey = only_survey("diagnostics")
        self.assertEqual(survey["trame"]["types_autres"], self.frame["types_autres"])

    def test_simple_filters_read_a_copy_without_item_nbt(self):
        _, survey = only_survey("energie")
        covers = {tuple(c["p"]): c["cv"][0] for c in survey["trame"]["covers_tuyaux"]}
        pump = covers[(10, 64, 12)]
        self.assertEqual(pump["filter_mode"], "FILTER_INSERT")
        self.assertEqual(pump["allow_flow"], "DISABLED")
        self.assertEqual(
            pump["rule"],
            {"kind": "fluid", "ids": ["minecraft:water"], "blacklist": True, "ignore_nbt": False},
        )
        self.assertEqual(
            covers[(1, 64, 0)]["rule"],
            {"kind": "item", "ids": ["minecraft:diamond"], "blacklist": False, "ignore_nbt": True},
        )

    def test_generator_recipe_and_fluid_buffers(self):
        turbine = self.machines[(3, 64, 4)]
        self.assertEqual(
            turbine["rc"],
            {
                "id": "gtceu:steam_turbine/steam",
                "du": 10,
                "eu": 32,
                "gen": 1,
                "if": [["gtceu:steam", 640]],
                "of": [["gtceu:distilled_water", 4]],
            },
        )
        self.assertEqual(turbine["sf"], ["up", 1])
        self.assertNotIn("so", turbine)
        self.assertEqual(turbine["fi"], [["gtceu:steam", 3200, 16000]])
        self.assertEqual(turbine["fo"], [["", 0, 16000]])
        self.assertEqual(turbine["en"], [500, 1024, 0, 0, 32, 1])

    def test_formed_multiblock_links_controller_and_parts(self):
        controller = self.machines[(8, 64, 12)]
        parts = [[7, 64, 12], [9, 64, 12], [8, 65, 12], [7, 65, 12], [9, 65, 12]]
        self.assertEqual(controller["f"], 1)
        self.assertEqual((controller["ev"], controller["ot"]), (128, 2))
        self.assertEqual(controller["coil"], ["cupronickel", 1800, 0])
        self.assertEqual(controller["parts"], parts)
        self.assertEqual(controller["en"], [4000, 8192, 128, 2, 0, 0])
        recipe = controller["rc"]
        self.assertEqual(
            (recipe["du"], recipe["eu"], recipe["par"], recipe["oc"]), (250, 120, 2, 1)
        )
        self.assertNotIn("bp", recipe)
        self.assertNotIn("stp", recipe)
        # Circuit non consommé : chance 0 ; sorties à chance : probabilité entre 0 et 1.
        self.assertEqual(
            recipe["ii"], [["minecraft:iron_ingot", 2], ["gtceu:programmed_circuit", 1, 0]]
        )
        self.assertEqual(recipe["oi"], [["gtceu:steel_ingot", 2], ["gtceu:tiny_ash_dust", 1, 0.1]])
        self.assertEqual(recipe["if"], [["gtceu:oxygen", 2000]])
        self.assertEqual(recipe["of"], [["gtceu:carbon_monoxide", 400, 0.5]])
        for position in parts:
            self.assertEqual(self.machines[tuple(position)]["ctrl"], [[8, 64, 12]])
            self.assertNotIn("f", self.machines[tuple(position)])
        input_bus = self.machines[(7, 64, 12)]
        self.assertEqual(input_bus["o"], [["minecraft:iron_ingot", 32]])
        self.assertNotIn("ci", input_bus)
        self.assertNotIn("ds", input_bus)
        output_bus = self.machines[(9, 64, 12)]
        self.assertEqual((output_bus["ds"], output_bus["on"]), (1, 0))
        self.assertEqual(output_bus["o"], [["gtceu:steel_ingot", 5], ["gtceu:tiny_ash_dust", 1]])
        self.assertEqual(self.machines[(8, 65, 12)]["en"], [4000, 8192, 128, 2, 0, 0])
        self.assertEqual(self.machines[(7, 65, 12)]["fl"], [["gtceu:oxygen", 8000, 16000]])
        self.assertEqual(self.machines[(9, 65, 12)]["fl"], [["", 0, 16000]])

    def test_paused_machine_keeps_reason_covers_and_mean_of_random_outputs(self):
        macerator = self.machines[(85, 64, 5)]
        self.assertEqual((macerator["s"], macerator["on"]), ("WAITING", 0))
        self.assertEqual(macerator["r"], REASON)
        self.assertNotIn("pr", macerator)
        self.assertNotIn("du", macerator)
        self.assertEqual(macerator["rt"], ["gtceu:macerator", "gtceu:ore_washer"])
        self.assertEqual(macerator["ra"], 1)
        self.assertEqual(macerator["so"], ["down", 0])
        self.assertEqual(macerator["eo"], [["gtceu:crushed_iron_ore", 12]])
        # Quantité tirée au hasard : sa moyenne, sans tirage. Un fluide consommé par tick compte
        # pour toute la durée du cycle.
        self.assertEqual(
            macerator["rc"]["oi"], [["gtceu:crushed_iron_ore", 2], ["gtceu:stone_dust", 1, 0.14]]
        )
        self.assertEqual(macerator["rc"]["if"], [["gtceu:lubricant", 400]])
        self.assertEqual(
            macerator["cv"],
            [
                {
                    "f": "south",
                    "i": "gtceu:lv_conveyor_module",
                    "r": 8,
                    "io": "IN",
                    "mode": "INSERT_FIRST",
                    "man": "DISABLED",
                    "on": True,
                    "filtre": "gtceu:item_filter",
                }
            ],
        )

    def test_json_is_ascii_so_characters_are_bytes(self):
        text = self.survey["json"]
        self.assertTrue(text.isascii())
        self.assertIn("\\u00e9", text)
        self.assertEqual(modified_utf8(text), len(text))

    def test_pipes_and_cables_are_rows_with_shared_material_types(self):
        frame = self.frame
        rows = {tuple(row[:3]): row for row in frame["tuyaux"]}
        self.assertEqual(set(rows), {(1, 64, 0), (2, 64, 0), (8, 64, 14), (10, 64, 12)})
        types = frame["types_tuyaux"]
        material = {position: types[row[3]] for position, row in rows.items()}
        self.assertEqual(
            material[(1, 64, 0)],
            {"b": "gtceu:tin_small_item_pipe", "k": "i", "r": 0.25, "pr": 4096},
        )
        self.assertIs(material[(1, 64, 0)], material[(2, 64, 0)])
        self.assertEqual(
            material[(8, 64, 14)],
            {"b": "gtceu:tin_single_cable", "k": "e", "v": 32, "a": 1, "perte": 1, "sc": False},
        )
        self.assertEqual(
            material[(10, 64, 12)],
            {
                "b": "gtceu:steel_small_fluid_pipe",
                "k": "f",
                "d": 60,
                "ch": 1,
                "tmax": 2557,
                "gaz": True,
                "acide": False,
                "cryo": False,
                "plasma": False,
            },
        )
        self.assertEqual(len(types), 3)
        # Bit i : face FACES[i] ; les bits au-delà des six faces sont retirés.
        self.assertEqual(faces(rows[(1, 64, 0)][4]), {"west", "east"})
        self.assertEqual(rows[(1, 64, 0)][4], 48)
        self.assertEqual(faces(rows[(8, 64, 14)][4]), {"north", "south"})
        self.assertEqual(faces(rows[(10, 64, 12)][4]), {"west"})
        self.assertEqual(
            frame["covers_tuyaux"],
            [
                {
                    "p": [10, 64, 12],
                    "cv": [
                        {
                            "f": "east",
                            "i": "gtceu:lv_electric_pump",
                            "r": 1280,
                            "io": "OUT",
                            "unite": "MILLI_BUCKET",
                            "man": "DISABLED",
                            "on": False,
                        }
                    ],
                },
                {
                    "p": [1, 64, 0],
                    "cv": [
                        {
                            "f": "west",
                            "i": "gtceu:lv_conveyor_module",
                            "r": 8,
                            "io": "IN",
                            "mode": "INSERT_FIRST",
                            "man": "DISABLED",
                            "on": True,
                            "filtre": "gtceu:item_filter",
                        }
                    ],
                },
            ],
        )

    def test_ae2_blocks_and_cable_parts_but_not_bare_cables(self):
        self.assertEqual(
            self.frame["me"],
            [
                {
                    "p": [12, 64, 2],
                    "b": "ae2:cable_bus",
                    "parts": [["north", "ae2:cable_pattern_provider"]],
                },
                {"p": [13, 64, 2], "b": "ae2:pattern_provider"},
            ],
        )

    def test_other_blocks_skip_signs_and_loot_chests(self):
        frame = self.frame
        others = {tuple(row[:3]): frame["types_autres"][row[3]] for row in frame["autres"]}
        self.assertEqual(
            others,
            {
                (5, 64, 5): "functionalstorage:oak_1",
                (4, 64, 0): "minecraft:chest",
                (0, 64, 0): "minecraft:chest",
            },
        )
        self.assertEqual(len(frame["types_autres"]), 2)

    def test_every_list_runs_from_nearest_to_farthest(self):
        frame = self.frame
        lists = {
            "machines": [m["p"] for m in frame["machines"]],
            "tuyaux": [row[:3] for row in frame["tuyaux"]],
            "covers_tuyaux": [c["p"] for c in frame["covers_tuyaux"]],
            "me": [e["p"] for e in frame["me"]],
            "autres": [row[:3] for row in frame["autres"]],
        }
        for name, positions in lists.items():
            with self.subTest(name):
                reach = [distance(p) for p in positions]
                self.assertEqual(reach, sorted(reach))
        self.assertEqual(lists["machines"][0], [8, 64, 12])
        self.assertEqual(lists["machines"][-1], [85, 64, 5])


class ServerBasePagingTests(unittest.TestCase):
    def test_large_survey_is_split_into_ordered_pages(self):
        sent, survey = only_survey("pages")
        _, normal = only_survey("normal")
        self.assertEqual([e["page"] for e in sent["envois"]], [0, 1, 2, 3])
        self.assertEqual({e["pages"] for e in sent["envois"]}, {4})
        self.assertEqual({e["releve"] for e in sent["envois"]}, {1})
        self.assertEqual({e["demande"] for e in sent["envois"]}, {7})
        self.assertEqual([e["n"] for e in sent["envois"]], [3, 3, 3, 2])
        ticks = [e["tick"] for e in sent["envois"]]
        self.assertEqual(ticks, list(range(ticks[0], ticks[0] + 4)))
        for packet in sent["envois"]:
            self.assertEqual(
                packet["cles"], sorted(PACKET_KEYS + [f"p{i}" for i in range(packet["n"])])
            )
        self.assertTrue(all(size <= 400 for page in survey["morceaux"] for size in page))
        frame = dict(survey["trame"], t=0)
        self.assertEqual(frame, dict(normal["trame"], t=0))

    def test_pages_stay_within_the_byte_limit_even_with_raw_accents(self):
        # Scénario sans jsonAscii : morceaux de 100 caractères, 300 octets au plus par page.
        sent, survey = only_survey("octets")
        self.assertFalse(survey["json"].isascii())
        self.assertEqual(survey["trame"]["machines"][-1]["r"], REASON)
        self.assertTrue(all(size <= 100 for page in survey["morceaux"] for size in page))
        for text in survey["textes"]:
            self.assertLessEqual(modified_utf8(text), 300)
        counts = [len(page) for page in survey["morceaux"]]
        self.assertTrue(any(count < 3 for count in counts[:-1]), counts)
        self.assertEqual(len(counts), survey["pages"])

    def test_oversized_survey_drops_state_then_far_blocks_then_far_pipes(self):
        sent, survey = only_survey("degrade")
        frame = survey["trame"]
        self.assertTrue(frame["tronque"])
        self.assertEqual(survey["pages"], 8)
        self.assertLessEqual(len(survey["json"]), 175 * 3 * 8)
        self.assertEqual(len(frame["machines"]), 9)
        for machine in frame["machines"]:
            self.assertFalse(STATE_KEYS & set(machine), machine["b"])
        self.assertIn("rc", next(m for m in frame["machines"] if m["p"] == [3, 64, 0]))
        self.assertEqual(len(frame["me"]), 2)
        self.assertEqual(frame["autres"], [])
        all_pipes = [(1, 64, 0), (2, 64, 0), (8, 64, 14), (10, 64, 12)]
        all_pipes += [(x, 70, 1) for x in range(16, 46)]
        kept = [tuple(row[:3]) for row in frame["tuyaux"]]
        dropped = set(all_pipes) - set(kept)
        self.assertTrue(kept and dropped)
        self.assertLessEqual(max(map(distance, kept)), min(map(distance, dropped)))
        covered = [tuple(c["p"]) for c in frame["covers_tuyaux"]]
        self.assertEqual(covered, [(10, 64, 12), (1, 64, 0)])
        self.assertIn((45, 70, 1), dropped)


class ServerBaseLimitsTests(unittest.TestCase):
    def test_list_caps_mark_the_survey_and_the_chunks_as_incomplete(self):
        _, survey = only_survey("limites")
        frame = survey["trame"]
        self.assertTrue(frame["tronque"])
        self.assertEqual(
            [len(frame[k]) for k in ("machines", "tuyaux", "me", "autres")], [3, 2, 1, 1]
        )
        self.assertIn([0, 0], frame["incomplets"])
        self.assertIn([5, 0], frame["incomplets"])
        self.assertNotIn([0, 0], frame["chunks"])

    def test_survey_stops_after_its_real_time_budget(self):
        # Horloge de 2 s par lecture : le relevé s'arrête au bout de 60 s, après au moins un bloc
        # par tick. Le chunk en cours et ceux qui restent sont incomplets : le mod garde ce qu'il en
        # savait.
        sent, survey = only_survey("duree")
        frame = survey["trame"]
        self.assertTrue(frame["tronque"])
        self.assertEqual(frame["chunks"], [])
        self.assertEqual(frame["non_charges"], [])
        self.assertEqual(frame["incomplets"][0], [0, 0])
        around = {(x, z) for x in range(-2, 3) for z in range(-2, 3)}
        self.assertEqual({tuple(c) for c in frame["incomplets"]}, around | {(5, 0), (6, 0)})
        self.assertEqual(len(frame["incomplets"]), 27)
        self.assertGreater(len(frame["machines"]), 0)
        self.assertLess(sent["tours"], 60)

    def test_chunks_left_for_lack_of_time_are_read_first_by_the_next_survey(self):
        surveys = run("rotation")["releves"]
        first, second = surveys["1"]["trame"], surveys["2"]["trame"]
        self.assertEqual(first["chunks"], [[0, 0]])
        self.assertTrue(first["tronque"])
        self.assertIn([5, 0], first["incomplets"])
        self.assertNotIn([85, 64, 5], [m["p"] for m in first["machines"]])
        # Lu en dernier cette fois : les chunks laissés passent devant, et tout est relu.
        self.assertFalse(second["tronque"])
        self.assertEqual(second["incomplets"], [])
        self.assertEqual(second["chunks"][-1], [0, 0])
        self.assertEqual(len(second["chunks"]), 26)
        self.assertIn([85, 64, 5], [m["p"] for m in second["machines"]])

    def test_one_survey_per_player_every_600_ticks_serving_the_latest_request(self):
        sent = run("cadence")
        packets = sent["envois"]
        self.assertEqual([(e["releve"], e["demande"]) for e in packets], [(1, 7), (2, 9)])
        self.assertLess(packets[0]["tick"], 600)
        self.assertGreaterEqual(packets[1]["tick"], 601)
        self.assertLess(packets[1]["tick"], 700)
        self.assertGreater(sent["tours"], 1300)

    def test_request_from_another_dimension_is_ignored(self):
        sent = run("autre-dimension")
        # Rien pendant 300 ticks, puis la demande valable (8) malgré une demande du Nether (9) arrivée
        # après elle.
        self.assertEqual([(e["releve"], e["demande"]) for e in sent["envois"]], [(1, 8)])
        self.assertGreater(sent["envois"][0]["tick"], 300)

    def test_without_ftb_chunks_the_base_is_13_by_13_chunks_around_the_player(self):
        _, survey = only_survey("sans-ftb")
        frame = survey["trame"]
        self.assertEqual(frame["zone"], "rayon")
        read = {tuple(c) for c in frame["chunks"] + frame["non_charges"] + frame["incomplets"]}
        self.assertEqual(read, {(x, z) for x in range(-6, 7) for z in range(-6, 7)})
        self.assertIn([5, 0], frame["chunks"])
        # Sans FTB Chunks, seul le propriétaire GregTech masque une machine.
        self.assertEqual(frame["masques"], 1)
        rows = {tuple(row[:3]) for row in frame["autres"]}
        self.assertIn((14, 64, 14), rows)


class ServerBaseSourceTests(unittest.TestCase):
    def test_survey_constants_follow_the_contract(self):
        source = SCRIPT.read_text(encoding="utf-8")
        expected = {
            "BASE_ECART": 600,
            "BASE_BUDGET_MS": 4,
            "BASE_DUREE_MAX": 60000,
            "BASE_CHUNKS_MAX": 1024,
            "BASE_MACHINES_MAX": 4000,
            "BASE_TUYAUX_MAX": 30000,
            "BASE_ME_MAX": 3000,
            "BASE_AUTRES_MAX": 5000,
            "BASE_PARTIES_PAGE": 30,
            "BASE_PAGES_MAX": 8,
            "TAILLE_PARTIE": 20000,
            "TAILLE_MAX": 600000,
        }
        for name, value in expected.items():
            with self.subTest(name):
                match = re.search(rf"(?m)^const {name} = (\d+)", source)
                self.assertIsNotNone(match)
                self.assertEqual(int(match.group(1)), value)


if __name__ == "__main__":
    unittest.main()
