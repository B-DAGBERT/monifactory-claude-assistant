"""Collecte 21 et cas limites, sans lecture de partie personnelle."""

import copy
import json

from monifactory_assistant.game.patterns import read_survey
from monifactory_assistant.mcp_server import health, jobs, patterns, specific_patterns
from monifactory_assistant.mcp_server.service import SIZES, Service, encode
from monifactory_assistant.mcp_server.snapshots import now_ms
from tests.mcp_client import connection
from tests.test_mcp_server import DIM, Game, save
from tests.test_mcp_v2 import options
from tests.test_server_patterns import run


class SpecificCards(Game):
    def setUp(self):
        super().setUp()
        self.svc = Service(self.reader, history=False)
        self.addCleanup(self.svc.close)

    def store(self, frame):
        t = now_ms()
        self.data["monde"]["v"] = self.data["base"]["version_serveur"] = frame["version_serveur"]
        self.data["patterns_me"] = frame
        frame.update(t=t, debut=t - 20, dimension=DIM)
        for g in frame["reseaux"]:
            for cpu in g.get("cpus", []):
                cpu["sample_ms"] = t
        save(self.directory, self.data)

    def test_ten_tagged_cards_one_large_group_and_no_nbt_or_inventory_credit(self):
        result = run("identites-demande-v19-specific")
        f = result["trame"]
        self.assertEqual(result["lecturesPrivees"], 0)
        self.assertEqual(f["patterns_omis"], 0)
        self.assertFalse(f["tronque"])
        self.assertNotIn("private:", json.dumps(f))
        self.assertEqual(len(f["specific_patterns"]), 10)
        self.assertNotIn("example:part", json.dumps(f["patterns"]))
        self.assertNotIn("example:plain", json.dumps(f["patterns"]))
        self.assertTrue(read_survey(f).truncated)
        self.assertTrue(patterns.survey_of(f).truncated)
        self.assertEqual(len(patterns.survey_of(f).patterns), 3)
        info = patterns.coverage(f, "normal")["pattern_coverage"]
        self.assertEqual(
            (info["associations"], info["specific_occurrences"], info["gap"]), (13, 10, 0)
        )
        self.assertTrue(info["complete"])
        rows = patterns.variants(f, "example:hull")["observations"]
        choices = [item for row in rows for item in row["options"]]
        self.assertEqual(choices, [f"example:material_{i}" for i in range(459)])
        self.assertNotIn(
            "example:hull", str(patterns.survey_of(dict(f, version_serveur=20)).patterns)
        )

    def test_same_id_variants_stay_distinct_even_with_stock(self):
        f = run("identites-demande-v19-specific-double")["trame"]
        f["reseaux"][0]["stock"]["example:part"] = 100000
        self.store(f)
        info = self.svc.call("patterns", options(mode="coverage"))["pattern_coverage"]
        self.assertEqual(
            (info["occurrences"], info["associations"], info["duplicates"]), (15, 14, 1)
        )
        self.assertEqual(info["specific_occurrences"], 11)
        cards = specific_patterns.read(f, patterns.survey_of(f))
        self.assertEqual([x["variant_ref"] for x in cards[0][1][0][1]], [1, 2, None])
        self.assertEqual(cards[6][2][0][1][0]["variant_ref"], 1)
        self.assertNotIn("100000", str(cards))
        for row in f["specific_patterns"]:
            self.assertTrue(all(len(line) == 2 for line in row["i"]))

    def test_bad_refs_different_grids_and_impossible_indices_cannot_close_a_gap(self):
        f = run("identites-demande-v19-specific")["trame"]
        for change in (
            dict(index=True),
            dict(index=800),
            dict(provider=2),
            dict(index=2),
            dict(o=[[["example:fake", 1], 1]]),
            dict(i=[[["example:plain"], 1]]),
            dict(i=[[[["example:part", True]], 1]]),
            dict(node_authorized=False),
            dict(i=[[[["example:part", 1025]], 1]]),
            dict(i=[[["not an id"], 1]]),
        ):
            bad = copy.deepcopy(f)
            bad["specific_patterns"][0].update(change)
            with self.subTest(change=change):
                view = patterns.coverage(bad, "normal")["pattern_coverage"]
                self.assertTrue(view["count_conflict"])
                self.assertFalse(view["complete"])
                self.assertEqual(view["gap"], 10)
                self.assertIsNone(specific_patterns.read(bad, patterns.survey_of(bad)))
        cross = copy.deepcopy(f)
        cross["providers"][1]["g"] = 1
        cross["reseaux"][0]["providers"] -= 1
        cross["reseaux"][1]["providers"] += 1
        cross["specific_patterns"][0].update(provider=1, index=0)
        self.assertIsNone(specific_patterns.read(cross, patterns.survey_of(cross)))

    def test_counts_are_revalidated_without_loading_emi(self):
        f = run("identites-demande-v19-specific")["trame"]
        self.store(f)
        info = health.readiness(self.data["monde"], self.data["base"], f)
        self.assertEqual(info["server_21"], "reported")
        self.assertEqual(info["specific_occurrences"], 10)
        self.assertTrue(self.svc.call("patterns", options(mode="specific"))["observations"])
        self.assertIsNone(self.reader.index)
        f["providers"][0]["n"] += 1
        self.store(f)
        info = health.readiness(self.data["monde"], self.data["base"], f)
        self.assertIsNone(info["specific_occurrences"])
        r = self.svc.call("patterns", options(mode="specific"))
        self.assertFalse(r["observations"])
        self.assertNotIn("example:part", str(r))

    def test_1024_cpu_samples_include_last_grid_and_round_trip_through_history(self):
        f = run("identites-demande-v19-soixantequatre-grilles")["trame"]
        for i, g in enumerate(f["reseaux"]):
            g["cpus"] = [
                dict(p=[i, 77, j], busy=False, active=True, cpu_epoch=1 + i * 16 + j)
                for j in range(16)
            ]
        self.store(f)
        report, _ = patterns._cpu_status(f, None, {}, limit=jobs.MAX_CPUS)
        rows = report["crafting_cpus"]
        self.assertEqual(len(rows), 1024)
        self.assertFalse(report["cpus_truncated"])
        history = jobs.by_position(jobs.sample(rows), f["t"])
        self.assertEqual(len(history), 1024)
        self.assertEqual(history[63, 77, 15]["grid"], 63)

    def test_special_card_budget_remains_explicit(self):
        f = run("identites-demande-v19-specific-budget")["trame"]
        cov = patterns.coverage(f, "normal")["pattern_coverage"]
        self.assertEqual(cov["specific_occurrences"], 128)
        self.assertEqual(cov["reasons"], {"pattern_limit": 3})
        self.assertEqual(cov["gap"], 3)
        self.assertFalse(cov["count_conflict"] or cov["complete"])

    def test_real_stdio_pagination_filters_revalidation_and_no_hidden_fields(self):
        f = run("identites-demande-v19-specific")["trame"]
        f["specific_patterns"][0].update(tag="PRIVATE_NBT", other="UNTRUSTED")
        self.store(f)
        with connection(self.game) as client:

            def read(**kw):
                r = client.call("patterns", mode="specific", **kw)
                self.assertFalse(r.get("isError"))
                return r["structuredContent"]

            args = dict(grid=0, item="example:part", detail="normal", limit=4)
            cursor = None
            rows = []
            for _ in range(10):
                page = read(cursor=cursor, **args)
                self.assertLessEqual(len(encode(page)), SIZES["normal"])
                self.assertEqual(page["total"], 20)
                rows.extend(page["observations"])
                cursor = page["next_cursor"]
                if not cursor:
                    break
            self.assertIsNone(cursor)
            self.assertEqual(len({(r["index"], r["direction"]) for r in rows}), 20)
            self.assertNotIn("PRIVATE_NBT", str(rows))
            self.assertNotIn("UNTRUSTED", str(rows))
            self.assertEqual(read(grid=1)["total"], 0)
            self.assertEqual(read(position=f["providers"][0]["p"], detail="summary")["total"], 10)
            f["droits_indisponibles"] = True
            self.store(f)
            self.assertNotIn("example:part", str(read()))

    def test_actual_overflow_only_and_versioned_selection(self):
        f = run("identites-demande-v19-soixantequatre-grilles")["trame"]
        self.store(f)
        r = self.svc.call("patterns", options(mode="networks", grid=63))
        self.assertEqual(r["observations"][0]["grid"], 63)
        self.assertEqual(r["me_coverage"]["grid_limit"], 64)
        self.assertFalse(r["me_coverage"]["scan_limited"])
        for change in (
            dict(version_serveur=20),
            dict(version_serveur=19),
            dict(grid_scan=None),
            dict(grid_scan={"seen": 64, "limited": True}),
            dict(grid_scan={"seen": 64, "limited": 0}),
            dict(reseaux=f["reseaux"] + [f["reseaux"][1]], grid_scan={"seen": 65, "limited": True}),
        ):
            self.assertIsNone(patterns.survey_of(dict(f, **change)))
        f = run("identites-demande-v19-soixantecinq-grilles")["trame"]
        self.store(f)
        self.assertTrue(
            self.svc.call("patterns", options(mode="networks"))["me_coverage"]["scan_limited"]
        )
        self.assertFalse(
            self.svc.call("patterns", options(mode="jobs"))["job_tracking"]["cpu_coverage_complete"]
        )
