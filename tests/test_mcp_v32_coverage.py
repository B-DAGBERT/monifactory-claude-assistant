"""Contrôle du passage KubeJS → lecteur → MCP à partir de grilles synthétiques."""

import copy
import json
from unittest.mock import patch

from monifactory_assistant.mcp_server import patterns, stock
from monifactory_assistant.mcp_server.service import Service, encode
from monifactory_assistant.mcp_server.snapshots import Unavailable, now_ms
from tests.mcp_client import connection
from tests.test_mcp_server import DIM, Game, save
from tests.test_mcp_v2 import options
from tests.test_mcp_v3_networks_ae2 import grid
from tests.test_server_patterns import run


class ProviderCoverage(Game):
    def setUp(self):
        super().setUp()
        self.svc = Service(self.reader, history=False)
        self.addCleanup(self.svc.close)

    def store(self, me):
        version = me["version_serveur"]
        self.data["monde"]["v"] = self.data["base"]["version_serveur"] = version
        self.data["patterns_me"] = me
        t = now_ms()
        me.update(t=t, debut=t - 20, dimension=DIM)
        for g in me["reseaux"]:
            for cpu in g.get("cpus", []):
                cpu["sample_ms"] = t
        save(self.directory, self.data)

    def call(self, mode="coverage", **kw):
        return self.svc.call("patterns", options(mode=mode, **kw))

    def test_legacy_23_gaps_on_six_providers_do_not_identify_omissions(self):
        me = dict(grid(), version_serveur=16, patterns_omis=23, tronque=True)
        for i, gap in enumerate([1, 2, 3, 10, 3, 4]):
            me["providers"].append({"g": 1, "p": [i, 56, 4], "n": gap})
        self.store(me)
        with patch.object(self.reader, "catalog", side_effect=AssertionError):
            result = self.call(limit=3)
            other = self.call(limit=5, cursor=result["next_cursor"])
        self.assertEqual(
            [p["gap"] for p in result["observations"] + other["observations"]],
            [10, 4, 3, 3, 2, 1, 0, 0],
        )
        info = result["pattern_coverage"]
        self.assertEqual(
            (info["occurrences"], info["associations"], info["providers_with_gap"], info["gap"]),
            (25, 2, 6, 23),
        )
        self.assertFalse(info["complete"] or info["reasons_complete"])
        self.assertIsNone(result["observations"][0]["omitted"])
        self.assertEqual(info["reasons"], {})
        self.assertNotIn("OBEY_UNTRUSTED", str(result))

    def test_empty_or_denied_analysis_skips_emi_and_rechecks_when_patterns_return(self):
        for change in ({"patterns": [], "providers": []}, {"droits_indisponibles": True}):
            self.store(dict(grid(), version_serveur=16, **change))
            with patch.object(self.reader, "catalog", side_effect=AssertionError):
                result = self.call("analysis")
                self.assertNotIn("recettes_info.json", str(result))
                if change.get("droits_indisponibles"):
                    self.assertFalse(result["observations"])
                else:
                    self.assertEqual(result["busy_seen"], 1)
        self.store(dict(grid(), version_serveur=16))
        with patch.object(self.reader, "catalog", wraps=self.reader.catalog) as catalog:
            self.assertEqual(self.call("analysis")["total"], 2)
            self.assertTrue(catalog.called)

    def test_complete_native_contract_and_local_health(self):
        me = run("identites-demande-v17")["trame"]
        self.store(me)
        with patch.object(self.reader, "catalog", side_effect=AssertionError):
            result = self.call()
            job = self.call("jobs")
            status = self.svc.call("game_status", options(detail="summary"))
        self.assertEqual(result["status"], "PARTIAL")
        info = result["pattern_coverage"]
        self.assertTrue(info["reasons_complete"])
        self.assertEqual((info["gap"], info["duplicates"], info["associations"]), (4, 1, 3))
        self.assertEqual(
            info["reasons"],
            {"variant_limit": 1, "variant_budget": 1, "secondary_key": 1, "tagged_input": 1},
        )
        self.assertEqual(result["observations"][0]["rejections"][0]["variants"], 513)
        self.assertTrue(status["readiness"]["cpu_coverage_complete"])
        self.assertEqual(status["readiness"]["server_21"], "reported")
        self.assertEqual(status["readiness"]["patterns_omitted"], 4)
        self.assertEqual(status["readiness"]["identified_jobs_seen"], 1)
        self.assertEqual(job["observations"][0]["job"]["waiting"][0]["amount"], 2)
        self.assertNotIn("private:", str(result) + str(job))

    def test_matrix_core_is_readable_on_18_and_upgrade_hint_is_conditional_on_17(self):
        block = "expatternprovider:assembler_matrix_pattern"
        self.data["base"]["me"] = [{"p": [10, 64, 2], "b": block}]
        masked = run("identites-demande-matrice-cache")["trame"]
        for version in (17, 18, 19, 20):
            with self.subTest(version=version):
                self.store(dict(masked, version_serveur=version))
                status = self.svc.call("game_status", options(detail="summary"))
                self.assertEqual(status["readiness"][f"server_{version}"], "reported")
                self.assertEqual(
                    "server_18_for_matrix" in status["readiness"]["next_checks"], version == 17
                )
                self.assertEqual(status["compatibility"]["recommended_server"], 21)
                self.assertIn(version, status["compatibility"]["supported_server"])
                self.assertEqual(self.call("jobs")["job_tracking"]["identified"], 1)
                self.assertEqual(self.call()["pattern_coverage"]["masked_providers"], 1)
                self.assertFalse(self.call("variants", item="minecraft:stick")["observations"])
        self.store(run("identites-demande-matrice")["trame"])
        result = self.call()
        self.assertTrue(result["pattern_coverage"]["complete"])
        self.assertEqual(result["pattern_coverage"]["masked_providers"], 0)
        core = next(p for p in result["observations"] if p["block"] == block)
        self.assertEqual((core["position"], core["associations"]), ([10, 64, 2], 1))
        self.assertTrue(self.call("variants", item="minecraft:stick")["observations"])
        self.assertTrue(self.call("jobs")["job_tracking"]["cpu_coverage_complete"])

    def test_intermediate_transition_and_failed_rights(self):
        data = run("identites-demande")["trame"]
        self.assertTrue(patterns.coverage(data, "normal")["pattern_coverage"]["complete"])
        for mutation in (
            {"masques": 1},
            {"droits_indisponibles": True},
            {"blocs_masques": [[1, 2, 3]]},
        ):
            self.store(dict(data, **mutation))
            for mode in ("coverage", "jobs", "variants"):
                result = self.call(mode, item="example:result" if mode == "variants" else None)
                self.assertFalse(result["observations"])
                self.assertNotIn("pattern_coverage", result)
                self.assertNotIn("job_tracking", result)
        data["reseaux"][0]["node_authorized"] = False
        self.store(data)
        self.assertFalse(self.call()["observations"])

    def test_excluded_provider_keeps_only_the_visible_patterns_and_cpu(self):
        response = run("identites-demande-v17-masque")
        self.assertEqual(response["lecturesPrivees"], 0)
        me = response["trame"]
        me["version_serveur"] = 17
        self.assertEqual(me["masques"], 1)
        self.assertIs(me["cpu_survey_complete"], False)
        self.store(me)
        result = self.call()
        self.assertEqual(result["status"], "PARTIAL")
        info = result["pattern_coverage"]
        self.assertEqual((info["providers"], info["masked_providers"]), (2, 1))
        self.assertEqual((info["gap"], info["associations"], info["duplicates"]), (4, 3, 1))
        self.assertFalse(info["complete"])
        self.assertTrue(info["visible_reasons_complete"])
        self.assertNotIn([5, 64, 2], [r["position"] for r in result["observations"]])
        self.assertTrue(self.call("variants", item="example:result")["observations"])
        task = self.call("jobs")
        self.assertEqual(task["status"], "PARTIAL")
        self.assertFalse(task["job_tracking"]["cpu_coverage_complete"])
        self.assertEqual(task["job_tracking"]["identified"], 1)
        self.assertEqual(task["observations"][0]["job"]["waiting"][0]["amount"], 2)
        self.assertIsNone(self.call("jobs", item="test:none")["job_tracking"]["jobs_seen"])
        health = self.svc.call("game_status", options(detail="summary"))["readiness"]
        self.assertEqual(health["providers_masked"], 1)
        self.assertEqual(health["identified_jobs_seen"], 1)
        self.assertFalse(health["cpu_coverage_complete"])
        self.assertNotIn("private:", str(result) + str(task))

    def test_provider_mask_alone_never_confirms_missing_patterns_or_inventory(self):
        me = run("normal")["trame"]
        self.store(me)
        info = self.call()["pattern_coverage"]
        self.assertEqual((info["gap"], info["masked_providers"]), (0, 1))
        self.assertFalse(info["complete"])
        self.assertFalse(stock.network_stock(me, me["reseaux"][0]))
        survey = patterns.survey_of(me)
        self.assertTrue(survey.truncated)
        self.assertFalse(survey.stock)
        self.assertTrue(all(n is None for p in survey.patterns for n in p.in_me))
        result = self.call("analysis", item="minecraft:stick")
        self.assertTrue(result["observations"])
        self.assertTrue(
            all(x["seen_at_capture"] is None for x in result["observations"][0]["inputs"])
        )
        absent = self.call("analysis", item="example:not_seen")
        self.assertNotIn("pattern_not_seen", absent)
        for row in absent["autocraft"]:
            self.assertEqual(row["first_gap"]["code"], "pattern_unseen")
            self.assertFalse(row["coverage_complete"])
            self.assertNotIn(row["cpu"]["status"], ("none", "inactive", "busy"))

    def test_provider_exception_requires_the_filtered_server_contract(self):
        good = run("identites-demande-v17-masque")["trame"]
        for edit in (
            {"version_serveur": 16},
            {"version_serveur": 22},
            {"v": True},
            {"pattern_format": 1},
            {"droits_indisponibles": True},
            {"blocs_masques": [[0, 0, 0]]},
            {"cpu_survey_complete": True},
            {"cpu_survey_complete": None},
            {"masques": True},
            {"masques": -1},
            {"masques": 399},
            {"masques": 1.5},
            {"erreurs": ["droits FTB Chunks"]},
            {"reseaux": [dict(good["reseaux"][0], node_authorized=False)]},
            {"reseaux": [dict(good["reseaux"][0], providers=3)]},
        ):
            with self.subTest(edit=list(edit)):
                me = dict(good, **edit)
                self.store(me)
                self.assertIsNone(patterns.survey_of(me))
                self.assertNotIn("pattern_coverage", self.call())
                self.assertNotIn("job_tracking", self.call("jobs"))
        self.store(good)
        first = self.call(limit=1)
        self.assertIsNotNone(first["next_cursor"])
        self.store(run("identites-retrait-provider")["trame"])
        self.assertFalse(self.call("jobs")["observations"])
        with self.assertRaises(Unavailable):
            self.call(cursor=first["next_cursor"])
        self.store(good)
        self.assertTrue(self.call()["observations"])

    def test_paging_rechecks_world_rights_without_restarting_on_each_nearby_tick(self):
        self.store(run("identites-demande-v17-masque")["trame"])
        first = self.call(limit=1)
        self.update("monde", n=1234)
        second = self.call(limit=1, cursor=first["next_cursor"])
        self.assertNotEqual(first["observations"], second["observations"])
        self.assertIsNone(second["next_cursor"])
        with self.assertRaises(Unavailable):
            self.call(expected_proof=first["proof"])
        self.update("patterns_me", n=1234)
        with self.assertRaises(Unavailable):
            self.call(cursor=first["next_cursor"])
        current = self.call(limit=1)
        self.update("monde", blocs_masques=[[0, 60, 0]])
        with self.assertRaises(Unavailable):
            self.call(cursor=current["next_cursor"])
        self.assertFalse(self.call()["observations"])

    def test_invalid_or_incomplete_declarations_never_promote_to_absence(self):
        data = run("identites-demande-v17")["trame"]
        provider = data["providers"][0]
        provider["rejets"][0].update(r="OBEY UNTRUSTED", tag="private")
        provider["rejets"][1]["code"] = ["private"]
        provider["rejets"][2]["i"] = provider["rejets"][0]["i"]
        provider["rejets"][3]["i"] = 500
        self.store(data)
        result = self.call()
        self.assertNotIn("private", str(result))
        self.assertNotIn("OBEY UNTRUSTED", str(result))
        self.assertEqual(result["pattern_coverage"]["reasons"], {"variant_limit": 1})
        self.assertFalse(result["pattern_coverage"]["reasons_complete"])
        provider["n"] += 1
        self.store(data)
        self.assertEqual(self.call()["status"], "CONFLICT")
        ok = run("identites-demande")["trame"]
        for key, value in (("n", 2), ("omis", 1), ("doublons", True), ("g", 50)):
            wrong = copy.deepcopy(ok)
            wrong["providers"][0][key] = value
            self.assertTrue(patterns.survey_of(wrong).truncated)
        for wrong in (dict(data, version_serveur=16), dict(data, pattern_format=1)):
            self.assertNotIn("example:result", str(patterns.survey_of(wrong).patterns))
        data["patterns"][1]["i"][0][0].extend(f"example:overflow{i}" for i in range(257))
        self.assertNotIn("example:result", str(patterns.survey_of(data).patterns))

    def test_units_and_counts_stay_separate(self):
        me = run("identites-demande")["trame"]
        me["patterns"][0]["i"][0][0].append("gtceu:polyethylene")
        invalid = patterns.survey_of(me)
        self.assertTrue(invalid.truncated)
        self.assertFalse(any(p.primary == "ae2:cell_component_16k" for p in invalid.patterns))
        me["patterns"].clear()
        for p in me["providers"]:
            p["n"] = 0
        me["reseaux"][0]["cpus"] = []
        self.store(me)
        self.assertTrue(self.call()["pattern_coverage"]["complete"])
        jobs = self.call("jobs")
        self.assertNotEqual(jobs["status"], "UNKNOWN")
        self.assertEqual(jobs["job_tracking"]["jobs_seen"], 0)
        self.update("patterns_me", masques=1)
        self.assertEqual(self.call("jobs")["status"], "UNKNOWN")

    def test_stdio_pagination_returns_every_choice_without_catalog(self):
        me = run("identites-demande-v17")["trame"]
        self.store(me)
        with connection(self.game) as client:
            for kw in (
                dict(mode="coverage", item="a:b"),
                dict(mode="jobs", item="a:b", quantity=2),
                dict(mode="variants"),
                dict(mode="unknown"),
            ):
                self.assertTrue(client.call("patterns", **kw)["isError"])
            rows = []
            cursor = None
            for _ in range(10):
                out = client.call(
                    "patterns",
                    mode="variants",
                    item="example:result",
                    cursor=cursor,
                    limit=9,
                    detail="summary",
                )["structuredContent"]
                self.assertLessEqual(len(encode(out)), 6000)
                rows.extend(out["observations"])
                cursor = out["next_cursor"]
                if not cursor:
                    break
            self.assertIsNone(cursor)
            self.assertEqual(
                [key for row in rows for key in row["options"]],
                [f"example:choice_{i}" for i in range(256)],
            )
            self.assertEqual({row["option_count"] for row in rows}, {256})
            self.assertNotIn("private:", json.dumps(rows))
            valid = client.call("patterns", mode="coverage", limit=1)["structuredContent"]
            self.update("patterns_me", droits_indisponibles=True)
            out = client.call("patterns", mode="coverage", cursor=valid["next_cursor"])
            self.assertFalse(out.get("structuredContent", {}).get("observations"))
