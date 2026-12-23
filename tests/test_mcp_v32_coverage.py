"""Contrôle du passage KubeJS → lecteur → MCP à partir de grilles synthétiques."""

import copy
import json
from unittest.mock import patch

from monifactory_assistant.mcp_server import patterns
from monifactory_assistant.mcp_server.service import Service, encode
from monifactory_assistant.mcp_server.snapshots import now_ms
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
            for cpu in g["cpus"]:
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
        self.assertEqual(result["observations"][0]["rejections"][0]["variants"], 257)
        self.assertTrue(status["readiness"]["cpu_coverage_complete"])
        self.assertEqual(status["readiness"]["server_17"], "reported")
        self.assertEqual(status["readiness"]["patterns_omitted"], 4)
        self.assertEqual(status["readiness"]["identified_jobs_seen"], 1)
        self.assertEqual(job["observations"][0]["job"]["waiting"][0]["amount"], 2)
        self.assertNotIn("private:", str(result) + str(job))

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
        data["patterns"][1]["i"][0][0].append("example:overflow")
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
