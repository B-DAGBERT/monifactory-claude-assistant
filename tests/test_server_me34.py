"""Relevés KubeJS v21 sur réseaux AE2 simulés, sans action dans le jeu."""

import json
import unittest

from tests.test_server_patterns import run


class GridScanTests(unittest.TestCase):
    def test_fifth_grid_is_read_with_its_own_access_point_stock_and_cpu_coverage(self):
        frame = run("identites-demande-cinq-grilles")["trame"]
        self.assertEqual(frame["version_serveur"], 21)
        self.assertEqual(frame["pattern_format"], 2)
        self.assertEqual(frame["grid_scan"], {"seen": 5, "limited": False})
        grids = frame["reseaux"]
        self.assertEqual([g["noeuds"] for g in grids], [30, 9, 7, 5, 3])
        self.assertEqual([g["p"] for g in grids], [[x, 64, 2] for x in (1, 11, 12, 13, 16)])
        self.assertEqual(len({g["grid_epoch"] for g in grids}), 5)
        self.assertTrue(frame["cpu_survey_complete"])
        self.assertFalse(frame["tronque"])
        self.assertFalse(frame["ports_partial"])
        self.assertEqual(grids[4]["stock"], {"ae2:cell_component_1k": 99})
        for g in grids[:4]:
            self.assertNotIn("ae2:cell_component_1k", g["stock"])

    def test_only_overflow_marks_the_grid_scan_and_rejected_grids_never_contribute(self):
        for count in ("soixantequatre", "soixantecinq"):
            with self.subTest(count=count):
                result = run("identites-demande-v19-" + count + "-grilles")
                frame = result["trame"]
                self.assertEqual(result["lecturesPrivees"], 0)
                limited = count == "soixantecinq"
                self.assertEqual(frame["grid_scan"], {"seen": 64, "limited": limited})
                self.assertIs(frame["tronque"], limited)
                self.assertIs(frame["ports_partial"], limited)
                self.assertIs(frame["cpu_survey_complete"], not limited)
                grids = frame["reseaux"]
                self.assertEqual(len(grids), 64)
                self.assertEqual(
                    [g["noeuds"] for g in grids],
                    [30] + sorted([4 + i % 14 for i in range(62)], reverse=True) + [3],
                )
                self.assertEqual(len({tuple(g["p"]) for g in grids}), 64)
                self.assertEqual(len({g["grid_epoch"] for g in grids}), 64)
                self.assertEqual(grids[-1]["stock"], {"ae2:cell_component_1k": 99})
                self.assertTrue(all(g["node_authorized"] and not g["cpus_partial"] for g in grids))
                cpu = grids[0]["cpus"][0]
                self.assertTrue(cpu["job"]["crafting_status"]["entries"])
                self.assertEqual(frame["erreurs"], [])
                self.assertLessEqual(len(json.dumps(frame, separators=(",", ":")).encode()), 600000)

    def test_larger_network_in_last_chunk_displaces_small_grid_before_any_details_are_read(self):
        result = run("identites-demande-v19-soixantequatre-grilles-tardive")
        frame = result["trame"]
        self.assertEqual(frame["grid_scan"], {"seen": 64, "limited": True})
        grids = frame["reseaux"]
        self.assertEqual(result["lecturesPrivees"], 0)
        self.assertEqual(grids[0]["p"], [17, 64, 2])
        self.assertEqual(grids[0]["noeuds"], 55)
        self.assertEqual(grids[1]["p"], [1, 64, 2])
        self.assertEqual(grids[1]["providers"], 2)
        self.assertTrue(grids[1]["cpus"][0]["job"]["crafting_status"]["entries"])
        self.assertEqual([p["g"] for p in frame["providers"]], [1, 1])
        self.assertNotIn([16, 64, 2], [g["p"] for g in grids])
        self.assertTrue(all("ae2:cell_component_1k" not in g["stock"] for g in grids))

    def test_masked_provider_on_saturated_scan_does_not_remove_accessible_cpu(self):
        result = run("identites-demande-v19-soixantequatre-grilles-masque")
        frame = result["trame"]
        self.assertEqual(frame["grid_scan"], {"seen": 64, "limited": False})
        self.assertFalse(frame["cpu_survey_complete"])
        self.assertEqual(frame["masques"], 1)
        self.assertEqual(result["lecturesPrivees"], 0)
        self.assertTrue(frame["reseaux"][0]["cpus"][0]["job"]["crafting_status"]["entries"])

    def test_sixteenth_access_point_and_provider_part_are_revalidated(self):
        for suffix in ("v19-seize-grilles-retrait", "part-remplacement"):
            with self.subTest(suffix=suffix):
                frame = run("identites-demande-" + suffix)["trame"]
                self.assertTrue(frame["droits_indisponibles"])
                self.assertEqual(frame["n"], 3)
                self.assertEqual(frame["reseaux"], [])
                self.assertEqual(frame["providers"], [])
                self.assertNotIn("ports", frame)
                self.assertNotIn("grid_scan", frame)

    def test_two_parts_on_one_cable_have_distinct_faces_and_grid_checks(self):
        for suffix, faces in (("", ["north", "south"]), ("-grille", ["south"])):
            with self.subTest(suffix=suffix):
                result = run("identites-demande-part" + suffix)
                frame = result["trame"]
                parts = [p for p in frame["providers"] if p["p"] == [3, 64, 2]]
                self.assertEqual([p["face"] for p in parts], faces)
                self.assertEqual(frame["masques"], int(bool(suffix)))
                self.assertEqual(result["lecturesPrivees"], 0)


class PortScanTests(unittest.TestCase):
    def test_large_survey_retains_all_ports_that_fit_and_reports_partial_when_needed(self):
        for suffix in ("courante", "grande"):
            with self.subTest(suffix=suffix):
                result = run("identites-demande-v19-charge-" + suffix)
                frame = result["trame"]
                self.assertEqual(frame["grid_scan"], {"seen": 11, "limited": False})
                self.assertEqual(len(frame["reseaux"][0]["cpus"]), 10)
                self.assertEqual(len(frame["reseaux"][0]["stock"]), 678)
                (busy,) = [cpu for cpu in frame["reseaux"][0]["cpus"] if cpu["busy"]]
                self.assertIn("crafting_status", busy["job"])
                self.assertEqual(len(frame["providers"]), 176)
                self.assertEqual(len(frame["patterns"]), 984)
                self.assertEqual(sum(p["n"] for p in frame["providers"]), 1114)
                self.assertEqual(frame["erreurs"], [])
                self.assertTrue(frame["cpu_survey_complete"])
                self.assertFalse(frame["stock_partiel"])
                self.assertFalse(frame["tronque"])
                n = len(frame["ports"])
                self.assertEqual(len({p["port_epoch"] for p in frame["ports"]}), n)
                self.assertEqual(frame["ports_partial"], suffix == "grande")
                if suffix == "courante":
                    self.assertEqual(n, 218)
                else:
                    self.assertTrue(0 < n < 218)
                self.assertLessEqual(len(json.dumps(frame, separators=(",", ":")).encode()), 600000)

    def test_port_identity_requires_continuous_publication_and_the_same_part(self):
        result = run("identites-demande-v19-port-continuite")
        first, same, replaced, sorted_again, omitted, restored = result["portSeries"]
        self.assertEqual(result["lecturesPrivees"], 0)
        self.assertEqual(first, same)
        self.assertEqual(replaced, sorted_again)
        self.assertEqual(first[:3], restored[:3])
        self.assertEqual(first[:3], omitted[:3])
        self.assertIsNone(omitted[-1])
        identities = {first[-1], replaced[-1], restored[-1]}
        self.assertEqual(len(identities), 3)
        self.assertTrue(all(0 < value < 2**53 for value in identities))

    def test_solid_blocks_publish_their_grid_and_only_unambiguous_targets(self):
        for suffix, provider_id, interface_id, face in (
            ("oriente", "ae2:pattern_provider", "ae2:interface", "up"),
            (
                "multiple",
                "expatternprovider:ex_pattern_provider",
                "expatternprovider:ex_interface",
                "block",
            ),
        ):
            with self.subTest(suffix=suffix):
                result = run("identites-demande-v19-port-bloc-" + suffix)
                frame = result["trame"]
                provider, interface = frame["ports"]
                self.assertFalse(frame["ports_partial"])
                self.assertEqual(provider["b"], provider_id)
                self.assertEqual(provider["face"], face)
                self.assertEqual(provider["g"], 1)
                self.assertEqual(interface["g"], 1)
                self.assertEqual(interface["b"], interface_id)
                self.assertEqual(interface["face"], "block")
                self.assertNotIn("target", interface)
                self.assertEqual(
                    interface["contents"],
                    [{"item": "minecraft:glass", "amount": 7, "unit": "item"}],
                )
                self.assertEqual(
                    interface["filters"], [{"item": "gtceu:helium", "amount": 400, "unit": "mB"}]
                )
                pattern = frame["providers"][0]
                self.assertEqual(pattern["b"], provider_id)
                self.assertEqual(pattern["p"], provider["p"])
                if face == "block":
                    self.assertNotIn("face", pattern)
                    self.assertNotIn("m", pattern)
                    self.assertNotIn("nom", pattern)
                    self.assertNotIn("target", provider)
                    self.assertEqual(result["simulations"], 0)
                else:
                    self.assertEqual(pattern["face"], "up")
                    self.assertIn("m", pattern)
                    self.assertEqual(result["simulations"], 1)
        revoked = run("identites-demande-v19-port-bloc-remplacement")["trame"]
        self.assertTrue(revoked["droits_indisponibles"])
        self.assertNotIn("ports", revoked)

    def test_face_target_and_simulation_survive_grid_reordering(self):
        for suffix, accepted in (("ouvert", True), ("plein", False)):
            with self.subTest(suffix=suffix):
                result = run("identites-demande-v19-port-" + suffix)
                frame = result["trame"]
                self.assertEqual(result["lecturesPrivees"], 0)
                self.assertEqual(result["simulations"], 1)
                self.assertFalse(frame["ports_partial"])
                self.assertTrue(frame["cpu_survey_complete"])
                (port,) = frame["ports"]
                self.assertEqual((port["p"], port["face"], port["g"]), ([3, 64, 2], "up", 1))
                self.assertEqual(frame["providers"][0]["face"], "up")
                self.assertEqual(frame["providers"][0]["g"], 1)
                self.assertEqual(port["target"]["p"], [3, 65, 2])
                self.assertTrue(port["target"]["node_authorized"])
                self.assertEqual(port["target"]["b"], "gtceu:lv_input_bus")
                self.assertLessEqual(frame["debut"], port["sample_ms"])
                self.assertLessEqual(port["sample_ms"], frame["t"])
                self.assertEqual(port["accepts"], {"item": True, "fluid": False})
                self.assertEqual(
                    port["probes"],
                    [{"item": "minecraft:glass", "unit": "item", "accepted": accepted}],
                )

    def test_unauthorized_target_has_neither_identity_nor_probes_and_later_loss_revokes(self):
        first = run("identites-demande-v19-port-protege")
        self.assertEqual(first["lecturesPrivees"], 0)
        self.assertEqual(first["simulations"], 0)
        self.assertTrue(first["trame"]["ports_partial"])
        self.assertTrue(first["trame"]["cpu_survey_complete"])
        self.assertNotIn("private:", json.dumps(first["trame"]))
        self.assertNotIn("m", first["trame"]["providers"][0])
        self.assertNotIn("nom", first["trame"]["providers"][0])
        self.assertTrue(first["trame"]["providers"][0]["n"])
        (port,) = first["trame"]["ports"]
        for key in ("target", "accepts", "probes"):
            self.assertNotIn(key, port)
        denied = run("identites-demande-v19-port-retrait")
        self.assertEqual(denied["simulations"], 1)
        self.assertTrue(denied["trame"]["droits_indisponibles"])
        self.assertNotIn("ports", denied["trame"])
        self.assertEqual(denied["trame"]["reseaux"], [])
        revoked = run("identites-demande-v19-port-retire-groupe")["trame"]
        self.assertTrue(revoked["droits_indisponibles"])
        self.assertEqual(revoked["providers"], [])
        self.assertNotIn("private:", json.dumps(revoked))

    def test_over_budget_ports_are_removed_before_cpu_details_or_patterns(self):
        result = run("identites-demande-v19-port-paquet")
        frame = result["trame"]
        self.assertLessEqual(len(json.dumps(frame, separators=(",", ":")).encode()), 600000)
        self.assertEqual(result["simulations"], 1)
        self.assertEqual(frame["ports"], [])
        self.assertTrue(frame["ports_partial"])
        self.assertTrue(frame["cpu_survey_complete"])
        self.assertTrue(frame["reseaux"][1]["cpus"][0]["job"]["crafting_status"]["entries"])
        self.assertFalse(frame["stock_partiel"])
        self.assertFalse(frame["tronque"])
