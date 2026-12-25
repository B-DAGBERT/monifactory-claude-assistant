"""Relevé des patterns AE2 du script serveur, exécuté hors jeu sur des simulations KubeJS et AE2."""

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from monifactory_assistant.game.patterns import read_survey
from tests.test_kubejs_exports import run_script

ROOT = Path(__file__).resolve().parents[1]


def run(scenario="normal"):
    node = shutil.which("node")
    if not node:
        raise unittest.SkipTest("Node.js requis")
    with tempfile.TemporaryDirectory() as folder:
        out = Path(folder) / "patterns.json"
        result = subprocess.run(
            [
                node,
                str(ROOT / "tests/js/serveur_patterns.js"),
                str(ROOT / "serveur/assistant_ia_serveur.js"),
                str(out),
                scenario,
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=30,
        )
        if result.returncode != 0:
            raise AssertionError(result.stdout + result.stderr)
        return json.loads(out.read_text(encoding="utf-8"))


class ServerPatternsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sent = run()
        cls.frame = cls.sent["trame"]
        cls.patterns = {p["o"][0][0]: p for p in cls.frame["patterns"]}

    def test_survey_reads_providers_and_buffers_of_the_largest_networks_first(self):
        self.assertEqual(self.sent["canal"], "assistant_ia_patterns")
        self.assertEqual(self.frame["v"], 1)
        self.assertEqual(self.frame["n"], 3)
        self.assertEqual(self.frame["dimension"], "minecraft:overworld")
        self.assertEqual(self.frame["erreurs"], [])
        self.assertFalse(self.frame["tronque"])
        self.assertEqual([g["noeuds"] for g in self.frame["reseaux"]], [30, 3])
        self.assertEqual([g["providers"] for g in self.frame["reseaux"]], [2, 0])
        provider, buffer = self.frame["providers"]
        self.assertEqual(provider["p"], [3, 64, 2])
        self.assertEqual(provider["b"], "ae2:pattern_provider")
        self.assertEqual(provider["m"], "gtceu:lv_macerator")
        self.assertEqual(provider["nom"], "LV Macerator")
        self.assertEqual(provider["prio"], 5)
        self.assertEqual(buffer["b"], "gtceu:me_pattern_buffer")
        self.assertEqual(buffer["m"], "gtceu:large_chemical_reactor")
        # Le provider de la zone protégée n'est ni lu ni décrit.
        self.assertEqual(self.frame["masques"], 1)
        # Réparti sur plusieurs ticks.
        self.assertGreater(self.sent["tours"], 1)

    def test_patterns_keep_inputs_amounts_me_stock_and_their_providers(self):
        self.assertEqual(len(self.frame["patterns"]), 3)
        crushed = self.patterns["gtceu:crushed_iron_ore"]
        self.assertEqual(crushed["d"], "ae2:processing_pattern")
        self.assertEqual(
            crushed["i"], [[["minecraft:iron_ore", "minecraft:deepslate_iron_ore"], 1, 70]]
        )
        # Le même pattern encodé deux fois est gardé une fois, avec ses deux providers.
        self.assertEqual(crushed["pv"], [0, 1])
        stick = self.patterns["minecraft:stick"]
        self.assertEqual(stick["r"], "minecraft:stick")
        self.assertEqual(len(stick["i"][0][0]), 6)
        self.assertEqual(stick["i"][0][1:], [2, 12])
        self.assertEqual(stick["o"], [["minecraft:stick", 4]])
        acid = self.patterns["gtceu:sulfuric_acid"]
        self.assertEqual(acid["i"][1], [["minecraft:water"], 1000, 64000])
        self.assertEqual(acid["pv"], [1])
        self.assertEqual(sorted(self.frame["fluides"]), ["gtceu:sulfuric_acid", "minecraft:water"])

    def test_stock_keeps_pattern_items_and_large_stocks_only(self):
        stock = self.frame["reseaux"][0]["stock"]
        self.assertEqual(stock["minecraft:iron_ore"], 40)
        self.assertEqual(stock["minecraft:water"], 64000)
        self.assertEqual(stock["minecraft:cobblestone"], 5000)
        self.assertNotIn("minecraft:dirt", stock)
        self.assertFalse(self.frame["stock_partiel"])

    def test_partial_patterns_never_receive_stock_or_credit(self):
        frame = run("incomplets")["trame"]
        self.assertEqual(frame["patterns_omis"], 8)
        specific = frame.pop("specific_patterns")
        self.assertEqual(len(specific), 2)
        self.assertEqual(specific[0]["i"], [[["test:entree", ["test:tag", 1]], 1]])
        self.assertEqual(specific[1]["o"], [[["test:tag", 1], 1]])
        self.assertEqual([x["index"] for x in specific], [1, 2])
        self.assertNotIn("test:sans_api", json.dumps(specific))
        self.assertTrue(frame["tronque"] and frame["stock_partiel"])
        self.assertEqual(frame["patterns"], self.frame["patterns"])
        self.assertEqual(sorted(frame["fluides"]), sorted(self.frame["fluides"]))
        self.assertNotIn("test:", json.dumps(frame))
        self.assertEqual(frame["erreurs"], [])

    def test_eight_variants_are_not_silently_reported_as_six(self):
        frame = run("variantes")["trame"]
        self.assertEqual(frame["patterns_omis"], 0)
        self.assertEqual(len(frame["patterns"]), 3)
        stick = next(p for p in frame["patterns"] if p.get("r") == "minecraft:stick")
        self.assertEqual(len(stick["i"][0][0]), 8)
        self.assertEqual(stick["i"][0][1:], [2, 12])
        self.assertEqual(frame["reseaux"][0]["stock"]["minecraft:oak_planks"], 12)

    def test_crafting_status_includes_in_flight_outputs_missing_from_plan(self):
        result = run("identites-demande-v19")
        self.assertEqual(result["lecturesPrivees"], 0)
        self.assertEqual(result["appelsAttente"], 2)
        frame = result["trame"]
        job = frame["reseaux"][0]["cpus"][0]["job"]
        status = job["crafting_status"]
        self.assertFalse(status["partial"])
        self.assertIn(["gtceu:radon", 1250, "mB"], job["waiting"])
        self.assertCountEqual(
            status["entries"],
            [
                ["gtceu:radon", "mB", 500, 1250, 0],
                ["ae2:cell_component_4k", "item", 0, 2, 0],
                ["ae2:cell_component_16k", "item", 0, 0, 1],
                ["minecraft:glass", "item", 2, 0, 0],
                ["example:reserve", "item", 1, 0, 0],
            ],
        )

    def test_cpu_private_keys_are_never_counted_and_revocation_drops_the_frame(self):
        result = run("identites-demande-v19-nbt")
        self.assertEqual(result["lecturesPrivees"], 0)
        frame = result["trame"]
        self.assertNotIn("private:", json.dumps(frame))
        job = frame["reseaux"][0]["cpus"][0]["job"]
        self.assertTrue(job["crafting_status"]["partial"])
        self.assertIn(["gtceu:radon", 1250, "mB"], job["waiting"])
        revoked = run("identites-demande-v19-retrait")
        self.assertGreater(revoked["appelsPlan"], 0)
        self.assertTrue(revoked["trame"]["droits_indisponibles"])
        self.assertEqual(revoked["trame"]["reseaux"], [])
        self.assertNotIn("gtceu:radon", json.dumps(revoked["trame"]))

    def test_cpu_malformed_counts_exceptions_and_missing_api_do_not_forge_zeroes(self):
        result = run("identites-demande-v19-valeurs")
        self.assertNotIn("Message", json.dumps(result))
        job = result["trame"]["reseaux"][0]["cpus"][0]["job"]
        self.assertNotIn("suspended", job)
        self.assertEqual(
            job["crafting_status"],
            {"entries": [["gtceu:radon", "mB", None, 100, None]], "partial": True},
        )
        self.assertEqual(job["waiting"], [["gtceu:radon", 100, "mB"]])
        missing = run("identites-demande-v19-sans-actif")["trame"]["reseaux"][0]["cpus"][0]["job"]
        self.assertNotIn("waiting", missing)
        self.assertTrue(missing["crafting_status"]["partial"])
        self.assertIn(["gtceu:radon", "mB", 500, None, 0], missing["crafting_status"]["entries"])
        for suffix in ("attentes", "reserve", "variantes"):
            with self.subTest(suffix=suffix):
                result = run("identites-demande-v19-" + suffix)
                self.assertEqual(result["lecturesPrivees"], 0)
                job = result["trame"]["reseaux"][0]["cpus"][0]["job"]
                self.assertTrue(job["crafting_status"]["partial"])
                self.assertIn(["ae2:cell_component_4k", 2, "item"], job["waiting"])

    def test_unbounded_plans_skip_pending_only(self):
        for suffix in ("plan", "sans-plan", "sorties"):
            with self.subTest(suffix=suffix):
                result = run("identites-demande-v19-" + suffix)
                self.assertEqual(result["lecturesPrivees"], 0)
                self.assertEqual(result["appelsPlan"], 0)
                job = result["trame"]["reseaux"][0]["cpus"][0]["job"]
                self.assertTrue(job["crafting_status"]["partial"])
                self.assertIn(
                    ["gtceu:radon", "mB", 500, 1250, None], job["crafting_status"]["entries"]
                )
                self.assertIn(["gtceu:radon", 1250, "mB"], job["waiting"])

    def test_cpu_time_budget_prioritizes_active_keys_and_stops_on_duplicate_outputs(self):
        slow = run("identites-demande-v19-budget")
        status = slow["trame"]["reseaux"][0]["cpus"][0]["job"]["crafting_status"]
        self.assertTrue(status["partial"])
        self.assertEqual(slow["appelsPlan"], 8)
        self.assertEqual(len(status["entries"]), 8)
        self.assertTrue(all(entry[3] > 0 for entry in status["entries"]))
        repeated = run("identites-demande-v19-budget-doublons")
        job = repeated["trame"]["reseaux"][0]["cpus"][0]["job"]
        self.assertEqual(job["tasks_count"], 32)
        self.assertTrue(job["crafting_status"]["partial"])
        self.assertEqual(repeated["lecturesPrivees"], 0)
        self.assertEqual(repeated["appelsPlan"], 3)

    def test_waiting_set_and_packet_limits_preserve_the_old_cpu_summary(self):
        result = run("identites-demande-v19-long")
        self.assertEqual(result["appelsAttente"], 33)
        self.assertEqual(result["appelsPlan"], 32)
        job = result["trame"]["reseaux"][0]["cpus"][0]["job"]
        self.assertTrue(job["crafting_status"]["partial"])
        self.assertEqual(len(job["crafting_status"]["entries"]), 32)
        self.assertEqual(len(job["waiting"]), 8)
        big = run("identites-demande-v19-taille")["trame"]
        self.assertLessEqual(len(json.dumps(big, separators=(",", ":")).encode()), 600000)
        self.assertEqual(big["patterns"], result["trame"]["patterns"])
        self.assertFalse(big["tronque"])
        kept = big["reseaux"][0]["cpus"][0]["job"]
        self.assertNotIn("crafting_status", kept)
        self.assertEqual(kept["waiting"], job["waiting"])
        self.assertEqual(kept["progress"], job["progress"])

    def test_limit_reasons_and_waiting_for_authorized_keys_only(self):
        frame = run("identites-demande-v17")["trame"]
        self.assertEqual(frame["pattern_format"], 2)
        self.assertEqual(frame["patterns_omis"], 4)
        self.assertTrue(frame["tronque"] and frame["cpu_survey_complete"])
        self.assertNotIn("private:", json.dumps(frame))
        self.assertNotIn("invalid recipe", json.dumps(frame))
        provider = frame["providers"][0]
        self.assertEqual((provider["n"], provider["doublons"], provider["omis"]), (7, 1, 4))
        self.assertEqual(
            [x["code"] for x in provider["rejets"]],
            ["variant_limit", "variant_budget", "secondary_key", "tagged_input"],
        )
        self.assertEqual(
            provider["rejets"][0],
            {"i": 3, "r": "example:too_many", "variants": 513, "code": "variant_limit"},
        )
        self.assertEqual(len(frame["patterns"][1]["i"][0][0]), 256)
        job = frame["reseaux"][0]["cpus"][0]["job"]
        self.assertFalse(job["suspended"])
        self.assertEqual(job["tasks_count"], 1)
        self.assertTrue(job["waiting_partial"])
        self.assertEqual(job["waiting"], [["ae2:cell_component_4k", 2, "item"]])

    def test_v17_partial_plan_and_pending_outputs_are_independent(self):
        frame = run("identites-demande-final")["trame"]
        job = frame["reseaux"][0]["cpus"][0]["job"]
        self.assertTrue(job["suspended"] and job["waiting_partial"])
        self.assertEqual(job["waiting"], [["ae2:cell_component_16k", 1, "item"]])
        self.assertNotIn("tasks_count", job)
        control = run("identites-demande-plafond")
        self.assertEqual(control["lecturesPrivees"], 0)
        job = control["trame"]["reseaux"][0]["cpus"][0]["job"]
        self.assertEqual(job["tasks_count"], 9)
        self.assertEqual(job["waiting"], [[f"example:water_{i}", 144, "mB"] for i in range(8)])
        self.assertTrue(job["waiting_partial"])

    def test_busy_without_task_breaks_coverage_and_idle_leftovers_are_reported(self):
        missing = run("identites-demande-sans-tache")["trame"]
        self.assertFalse(missing["cpu_survey_complete"])
        self.assertTrue(missing["reseaux"][0]["cpus_partial"])
        idle = run("identites-demande-restes")["trame"]
        self.assertTrue(idle["cpu_survey_complete"])
        cpu = idle["reseaux"][0]["cpus"][0]
        self.assertTrue(cpu["cant_store_items"])
        self.assertNotIn("job", cpu)

    def test_frame_budget_counts_each_occurrence_including_removed_duplicates(self):
        frame = run("identites-demande-grand")["trame"]
        self.assertLessEqual(len(json.dumps(frame, separators=(",", ":")).encode()), 600000)
        self.assertGreater(len(frame["patterns"]), 20)
        self.assertLess(len(frame["patterns"]), 29)
        self.assertTrue(frame["cpu_survey_complete"] and frame["tronque"])
        self.assertEqual(frame["patterns_omis"], (29 - len(frame["patterns"])) * 4)
        for provider in frame["providers"]:
            self.assertEqual(provider["doublons"], len(frame["patterns"]))
            self.assertEqual(provider["n"], provider["omis"] + 2 * provider["doublons"])
            self.assertEqual({e["code"] for e in provider["rejets"]}, {"payload_limit"})
            self.assertEqual(len({e["i"] for e in provider["rejets"]}), provider["omis"])
        self.assertTrue(all(len(p["i"][0][0]) == 256 for p in frame["patterns"]))

    def test_oversized_headers_revoke_a_previous_survey(self):
        frame = run("identites-demande-trop-grand")["trame"]
        self.assertTrue(frame["droits_indisponibles"])
        self.assertEqual(frame["providers"], [])
        self.assertEqual(frame["reseaux"], [])

    def test_pattern_balance_is_never_copied_between_grids(self):
        frame = run("deux-grilles")["trame"]
        matching = [p for p in frame["patterns"] if p["o"][0][0] == "gtceu:crushed_iron_ore"]
        self.assertEqual([(p["pv"], p["i"][0][2]) for p in matching], [([0, 1], 70), ([2], 6)])

    def test_tagged_job_output_is_not_credit_for_an_ordinary_item(self):
        frame = run("tache-nbt")["trame"]
        self.assertNotIn("job", frame["reseaux"][0]["cpus"][0])
        self.assertTrue(frame["reseaux"][0]["cpus_partial"])
        self.assertNotIn("minecraft:stick", json.dumps(frame["patterns"]))

    def test_frame_is_read_by_the_assistant(self):
        frame = dict(self.frame, recu=self.frame["t"])
        survey = read_survey(frame, now_ms=self.frame["t"] + 5000)
        self.assertIsNotNone(survey)
        self.assertEqual(len(survey.patterns), 3)
        self.assertEqual(survey.age_s, 5)
        self.assertEqual(survey.stock["minecraft:cobblestone"], 5000)
        kinds = sorted(p.kind for p in survey.patterns)
        self.assertEqual(kinds, ["crafting", "processing", "processing"])

    def test_cached_items_never_sum_different_units_or_tagged_variants(self):
        frame = run("ambigus")["trame"]
        self.assertEqual(frame["version_serveur"], 21)
        for grid in frame["reseaux"]:
            self.assertEqual(set(grid["stock_ambigu"]), {"test:commun", "test:nbt"})
            self.assertNotIn("test:commun", grid["stock"])
            self.assertNotIn("test:nbt", grid["stock"])
            self.assertEqual(grid["stock"]["minecraft:iron_ore"], 40)
            self.assertEqual(set(grid["stock_fluides"]), {"minecraft:water", "test:fluide"})
            self.assertEqual(grid["stock"]["test:fluide"], 5000)

    def test_nothing_is_sent_without_network_or_from_another_dimension(self):
        self.assertEqual(run("vide")["envois"], 0)
        self.assertEqual(run("autre-dimension")["envois"], 0)
        self.assertEqual(run("reconnexion")["envois"], 0)

    def test_providers_only_exposing_directional_nodes_require_a_single_grid(self):
        for case, sizes in [("faces-uniques", [30, 3]), ("faces-ambigues", [])]:
            with self.subTest(case=case):
                result = run(case)
                self.assertEqual(result["accesRefuses"], 0)
                self.assertEqual([g["noeuds"] for g in result["trame"]["reseaux"]], sizes)
                self.assertEqual(len(result["trame"]["providers"]), 2 if sizes else 0)

    def test_world_owner_and_loaded_chunk_permissions_gate_grid_discovery(self):
        self.assertEqual(self.sent["accesRefuses"], 0)
        self.assertTrue(all(g["node_authorized"] for g in self.frame["reseaux"]))

    def test_matrix_core_requires_the_visible_block_and_its_own_grid(self):
        for suffix in ("", "-interdit", "-cache", "-grille", "-bloc"):
            with self.subTest(suffix=suffix):
                result = run("identites-demande-matrice" + suffix)
                self.assertEqual(result["lecturesPrivees"], 0)
                frame = result["trame"]
                self.assertEqual(frame["masques"], int(bool(suffix)))
                self.assertEqual(len(frame["providers"]), 2 if suffix else 3)
                self.assertTrue(frame["reseaux"][0]["cpus"])
                sticks = [p for p in frame["patterns"] if p.get("r") == "minecraft:stick"]
                if suffix:
                    self.assertFalse(sticks)
                    self.assertNotIn([10, 64, 2], [p["p"] for p in frame["providers"]])
                else:
                    self.assertEqual(len(sticks), 1)
                    core = frame["providers"][sticks[0]["pv"][0]]
                    self.assertEqual(core["p"], [10, 64, 2])
                    self.assertEqual(core["b"], "expatternprovider:assembler_matrix_pattern")
                    self.assertEqual(core["n"], 1)

    def test_lost_permission_invalidates_the_previous_frame_without_revealing_data(self):
        for scenario in (
            "retrait",
            "identites-demande-matrice-retrait",
            "identites-demande-matrice-remplacement",
            "identites-retrait-cpu",
            "identites-retrait-provider",
            "identites-retrait-grille",
            "faces-retrait",
            "ftb-indisponible",
        ):
            with self.subTest(scenario=scenario):
                result = run(scenario)
                self.assertEqual(result["envois"], 1)
                self.assertEqual(result["accesRefuses"], 0)
                self.assertEqual(result["lecturesPrivees"], 0)
                self.assertEqual(result["canal"], "assistant_ia_patterns")
                self.assertEqual(result["parties"], 1)
                frame = result["trame"]
                self.assertLessEqual(frame["debut"], frame["t"])
                self.assertEqual(
                    frame,
                    {
                        "v": 1,
                        "version_serveur": 21,
                        "n": 3,
                        "debut": frame["debut"],
                        "t": frame["t"],
                        "dimension": "minecraft:overworld",
                        "droits_indisponibles": True,
                        "masques": 1,
                        "tronque": True,
                        "stock_partiel": True,
                        "reseaux": [],
                        "providers": [],
                        "patterns": [],
                        "fluides": [],
                        "erreurs": [],
                    },
                )

    def test_client_forwards_the_empty_notice_only_in_the_current_session(self):
        notice = run("identites-retrait-grille")["trame"]
        received = run_script(
            self,
            "var notice = "
            + json.dumps(notice)
            + r""";
            var W = 'm1_' + 'a'.repeat(64), S = '1'.repeat(32);
            identiteForge.monde = () => W;
            identiteForge.session = () => S;
            identiteForge.releveCourant = d => d.ok;
            tick(20);
            r.frames = [];
            PatternsStub.transmettre = (d,n,m,s,dim) => {
              r.frames.push([n,s,dim,JSON.parse(d.getString('p0'))]);
              return true;
            };
            for (const [ok,session] of [[false,S],[true,'2'.repeat(32)],[true,S]]) {
              const keys = {assistant_monde: W, assistant_session: session, p0: JSON.stringify(notice)};
              const data = {ok, getInt: k => 1, getString: k => keys[k] || ''};
              recevoirs['assistant_ia_patterns']({data});
            }
            """,
        )
        self.assertEqual(received["frames"], [[1, "1" * 32, "minecraft:overworld", notice]])

    def test_native_task_identity_survives_only_while_authorized(self):
        result = run("identites")
        self.assertEqual(result["lecturesPrivees"], 0)
        first, same, new_job, new_cpu, hidden, restored, revoked, new_access = result["series"]
        self.assertEqual(revoked, [])
        grid = first[0]["grid_epoch"]
        self.assertNotEqual(grid, first[1]["grid_epoch"])
        self.assertTrue(all(g[0]["grid_epoch"] == grid for g in (same, new_cpu, hidden, restored)))
        self.assertNotEqual(grid, new_access[0]["grid_epoch"])
        self.assertEqual(hidden[0]["cpus"], [])

        def ids(grids):
            (cpu,) = grids[0]["cpus"]
            return cpu["cpu_epoch"], cpu["job"]["job_epoch"]

        for token in (grid, *ids(first)):
            self.assertTrue(0 < token < 2**53)
        self.assertEqual(ids(first), ids(same))
        self.assertEqual(ids(first)[0], ids(new_job)[0])
        self.assertNotEqual(ids(first)[1], ids(new_job)[1])
        for previous, current in ((new_job, new_cpu), (new_cpu, restored), (restored, new_access)):
            self.assertNotEqual(ids(previous)[0], ids(current)[0])
            self.assertNotEqual(ids(previous)[1], ids(current)[1])
        self.assertNotIn("grid_epoch", self.frame["reseaux"][0])

    def test_reload_does_not_restore_the_identity_of_a_previous_scan(self):
        first, second = run("identites-rechargement")["series"]
        self.assertNotEqual(first[0]["grid_epoch"], second[0]["grid_epoch"])
        before, after = first[0]["cpus"][0], second[0]["cpus"][0]
        self.assertNotEqual(before["cpu_epoch"], after["cpu_epoch"])
        self.assertNotEqual(before["job"]["job_epoch"], after["job"]["job_epoch"])

    def test_grid_identity_survives_sort_but_never_a_new_connection(self):
        first, sorted_again, reconnected = run("identites-ordre")["series"]
        for key in ("grid_epoch", "noeuds"):
            self.assertEqual(first[0][key], sorted_again[1][key])
        self.assertNotEqual(sorted_again[1]["grid_epoch"], reconnected[1]["grid_epoch"])
        jobs = [
            g["cpus"][0]["job"]["job_epoch"] for g in (first[0], sorted_again[1], reconnected[1])
        ]
        self.assertEqual(jobs[0], jobs[1])
        self.assertNotEqual(jobs[1], jobs[2])

    def test_idle_identity_slots_expire_and_do_not_accumulate(self):
        result = run("identites-borne")
        self.assertEqual(result["nombre"], 7)  # La première trame occupe déjà une des 8 places.
        self.assertTrue(result["libere"])

    def test_cpu_needs_all_blocks_loaded_and_authorized(self):
        principal, small = self.frame["reseaux"]
        (cpu,) = principal["cpus"]
        self.assertEqual(cpu["p"], [6, 64, 2])
        self.assertTrue(cpu["active"] and cpu["busy"])
        self.assertEqual((cpu["bytes"], cpu["coprocessors"]), (4096, 2))
        self.assertEqual(
            cpu["job"],
            {
                "id": "minecraft:stick",
                "amount": 4,
                "unit": "item",
                "total": 32,
                "progress": 10,
                "elapsed_ms": 1350,
            },
        )
        self.assertLessEqual(self.frame["debut"], cpu["sample_ms"])
        self.assertLessEqual(cpu["sample_ms"], self.frame["t"])
        self.assertTrue(principal["cpus_partial"])
        self.assertNotIn("cpus", small)
        self.assertTrue(small["cpus_partial"])


if __name__ == "__main__":
    unittest.main()
