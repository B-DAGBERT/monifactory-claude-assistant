"""Chronologie des Crafting CPU sur trames locales synthétiques."""

import sqlite3
import unittest
from contextlib import contextmanager
from unittest.mock import patch

from monifactory_assistant.mcp_server import history, jobs, patterns
from monifactory_assistant.mcp_server.service import Service
from monifactory_assistant.mcp_server.snapshots import Replaced, Snapshot, now_ms
from monifactory_assistant.production.acquisition import capture_stamp
from tests.mcp_client import connection
from tests.test_mcp_recipes import CELL, PE, pattern
from tests.test_mcp_server import Game, save
from tests.test_mcp_v2 import options
from tests.test_mcp_v3_networks_ae2 import FOUR, ONE, grid
from tests.test_server_patterns import run as simulated_server


def four_grids_19():
    """Rejouer les quatre plus grandes de l’ancien serveur à partir du cas à cinq."""
    data = simulated_server("identites-demande-cinq-grilles")["trame"]
    assert len(data["reseaux"]) == 5 and not data["reseaux"][-1]["providers"]
    data.update(
        version_serveur=19, reseaux=data["reseaux"][:4], tronque=True, cpu_survey_complete=False
    )
    for k in ("grid_scan", "ports", "ports_partial"):
        data.pop(k, None)
    for g in data["reseaux"]:
        g.pop("p", None)
    return data


class Timeline(Game):
    def setUp(self):
        super().setUp()
        self.start = now_ms()
        self.me = self.data["patterns_me"] = grid()
        self.me.update(version_serveur=17, tronque=True, patterns_omis=23, cpu_survey_complete=True)
        self.cpu = self.me["reseaux"][0]["cpus"][0]
        self.job = self.cpu["job"]
        self.job.update(total=2147483647, waiting=[[FOUR, 3, "item"]], waiting_partial=True)
        self.history = history.History(self.directory, self.game)
        self.history.folder.mkdir(parents=True)
        self.db = sqlite3.connect(self.history.path)
        self.addCleanup(self.db.close)
        self.history.prepare(self.db)
        self.service = Service(self.reader, history=False)

    @contextmanager
    def at(self, seconds):
        t = self.start + seconds * 1000
        self.cpu["sample_ms"] = t
        self.job["elapsed_ms"] = 5000 + seconds * 1000
        with (
            patch("time.time", return_value=t / 1000),
            patch("tests.test_mcp_server.now_ms", return_value=t),
            patch("monifactory_assistant.mcp_server.snapshots.now_ms", return_value=t),
        ):
            save(self.directory, self.data)
            yield

    def record(self, seconds):
        with self.at(seconds):
            self.history.capture(self.db)

    def report(self, seconds):
        with self.at(seconds):
            snapshot = Snapshot(self.reader)
            output = patterns.query(None, snapshot.me(), CELL, {}, "detailed")
            self.history.compare_jobs(snapshot, output)
            return output

    def view(self, **args):
        return self.service.call("patterns", options(mode="jobs", **args))

    def test_isolated_cpu_proof_despite_pattern_omissions(self):
        self.record(0)
        self.job.update(progress=10000)
        r = self.report(20)
        self.assertIn("trend", r["crafting_cpus"][0])
        self.assertTrue(r["crafting_cpus"][0]["trend"]["same_job_confirmed"])
        self.assertEqual(r["crafting_cpus"][0]["trend"]["progress_delta"], 9996)
        self.assertTrue(r["survey_truncated"])
        self.assertFalse(r["autocraft"][0]["coverage_complete"])
        self.assertIsNone(r["autocraft"][0]["blocked_job"])
        payload = self.db.execute("SELECT payload FROM frames WHERE kind='cpu'").fetchone()[0]
        self.assertNotIn(FOUR, payload.decode())
        self.assertNotIn("waiting", payload.decode())

    def test_frequent_reads_reveal_a_plateau_before_progress_resumes(self):
        self.me.update(tronque=False, patterns_omis=0)
        for sec in (0, 20, 40):
            self.record(sec)
        plateau = self.report(60)
        trend = plateau["crafting_cpus"][0]["trend"]
        self.assertEqual(trend["unchanged_ms"], 60_000)
        self.assertEqual(trend["samples"], 4)
        self.assertTrue(any(x.get("priority") == "P2" for x in plateau["diagnosis"]))
        self.record(60)
        self.job["progress"] += 1
        trend = self.report(80)["crafting_cpus"][0]["trend"]
        self.assertEqual(trend["status"], "advanced")
        self.assertEqual(trend["unchanged_ms"], 0)
        self.assertEqual(trend["samples"], 5)

    def test_incomplete_or_masked_interval_breaks_the_chain(self):
        for field, value in (
            ("masques", 1),
            ("droits_indisponibles", True),
            ("erreurs", ["unavailable"]),
            ("cpu_survey_complete", False),
            ("cpu_survey_complete", 1),
            ("patterns_omis", 0),
        ):
            with self.subTest(field=field, value=value):
                self.record(0)
                with patch.dict(self.me, {field: value}):
                    self.record(20)
                self.assertNotIn("trend", self.report(40)["crafting_cpus"][0])

    def test_filtered_provider_and_verified_cpu_are_independent(self):
        self.me.update(pattern_format=2, masques=1, cpu_survey_complete=False)
        self.record(0)
        self.job["progress"] += 4
        report = self.report(30)
        jobs.annotate_jobs(report, self.me)
        self.assertEqual(report["job_tracking"]["advanced"], 1)
        self.assertFalse(report["job_tracking"]["cpu_coverage_complete"])
        self.assertTrue(report["crafting_cpus"][0]["trend"]["same_job_confirmed"])
        for i, (target, edit) in enumerate(
            (
                (self.me, {"droits_indisponibles": True}),
                (self.me["reseaux"][0], {"cpus_partial": True}),
                (self.me["reseaux"][0], {"node_authorized": False}),
                (self.me, {"cpu_survey_complete": True}),
                (self.job, {"job_epoch": 43}),
            )
        ):
            with self.subTest(edit=edit):
                start = 60 * (i + 1)
                self.record(start)
                with patch.dict(target, edit):
                    self.record(start + 20)
                self.assertNotIn("trend", self.report(start + 40)["crafting_cpus"][0])

    def test_cpu_idle_missing_or_replaced_between_matching_samples(self):
        first = self.me["reseaux"][0]
        changes = (
            (self.cpu, {"busy": False, "job": None}),
            (self.cpu, {"active": False}),
            (self.cpu, {"cpu_epoch": 8}),
            (self.job, {"job_epoch": 99}),
            (self.job, {"amount": 99}),
            (self.job, {"total": 99}),
            (first, {"grid_epoch": 9}),
            (first, {"cpus_partial": True}),
            (first, {"cpus": []}),
            (first, {"node_authorized": False}),
        )
        for i, (source, edit) in enumerate(changes):
            with self.subTest(change=edit):
                base = 60 * i
                self.record(base)
                self.assertIn("trend", self.report(base + 10)["crafting_cpus"][0])
                with patch.dict(source, edit):
                    self.record(base + 20)
                self.assertNotIn("trend", self.report(base + 40)["crafting_cpus"][0])

    def test_limit_to_the_four_largest_grids_keeps_only_verified_task_progress(self):
        data = four_grids_19()
        self.assertEqual([g["noeuds"] for g in data["reseaux"]], [30, 9, 7, 5])
        self.assertTrue(data["tronque"])
        self.assertIs(data["cpu_survey_complete"], False)
        self.assertEqual(data["masques"], 0)
        self.me.clear()
        self.me.update(data)
        self.me.pop("dimension")
        self.me.pop("debut")
        self.cpu = self.me["reseaux"][0]["cpus"][0]
        self.job = self.cpu["job"]
        self.record(0)
        self.job["progress"] += 1
        report = self.report(30)
        jobs.annotate_jobs(report, self.me)
        self.assertEqual(report["job_tracking"]["advanced"], 1)
        self.assertFalse(report["job_tracking"]["cpu_coverage_complete"])
        self.assertTrue(report["crafting_cpus"][0]["trend"]["same_job_confirmed"])
        with self.at(40):
            self.assertIsNone(self.view(item="test:absent")["job_tracking"]["jobs_seen"])
        self.record(50)
        with patch.dict(self.me["reseaux"][-1], cpus_partial=True):
            self.record(60)
        self.assertNotIn("trend", self.report(70)["crafting_cpus"][0])

    def test_incompatible_elapsed_clock_gap_and_rewritten_samples(self):
        self.record(0)
        self.assertNotIn("trend", self.report(361)["crafting_cpus"][0])
        self.assertNotIn("trend", self.report(0)["crafting_cpus"][0])
        with self.at(20):
            self.job["elapsed_ms"] += 1501
            save(self.directory, self.data)
            snapshot = Snapshot(self.reader)
            output = patterns.query(None, snapshot.me(), CELL, {}, "normal")
            self.history.compare_jobs(snapshot, output)
            self.assertNotIn("trend", output["crafting_cpus"][0])
        self.record(20)
        with patch.dict(self.job, job_epoch=99):
            self.record(20)
        self.assertNotIn("trend", self.report(40)["crafting_cpus"][0])

    def test_metadata_refresh_alone_keeps_the_same_cpu_sample_after_revalidation(self):
        self.me.update(pattern_format=2, masques=1, cpu_survey_complete=False)
        path = self.directory / "patterns_me.json"
        self.record(0)
        self.job["progress"] += 1
        with self.at(20):
            self.history.capture(self.db)
            first = Snapshot(self.reader)
            self.assertTrue(first.me())
            inode, mtime, size, ctime = capture_stamp(path)

            def stamp(p):
                return (inode, mtime, size, ctime + 1) if p == path else capture_stamp(p)

            with (
                patch("monifactory_assistant.mcp_server.snapshots.capture_stamp", stamp),
                patch("monifactory_assistant.production.acquisition.capture_stamp", stamp),
            ):
                # La preuve antérieure ne survit pas. La nouvelle lecture doit tout vérifier.
                with self.assertRaises(Replaced):
                    first.verify()
                self.history.capture(self.db)
                fresh = Snapshot(self.reader)
                report = patterns.query(None, fresh.me(), CELL, {}, "detailed")
                self.history.compare_jobs(fresh, report)
                fresh.verify()
                self.assertEqual(report["crafting_cpus"][0]["trend"]["progress_delta"], 1)
                self.assertEqual(
                    self.db.execute("SELECT COUNT(*) FROM frames WHERE kind='cpu'").fetchone()[0],
                    2,
                )

    def test_different_payload_or_file_at_the_same_time_still_cuts_the_cpu_timeline(self):
        path = self.directory / "patterns_me.json"
        for i, change in enumerate(("data", "inode", "mtime")):
            with self.subTest(change=change):
                self.record(i * 60)
                with self.at(i * 60 + 20):
                    self.history.capture(self.db)
                    inode, mtime, size, ctime = capture_stamp(path)
                    if change == "data":
                        self.job["progress"] += 1
                        save(self.directory, self.data)
                        self.assertEqual(capture_stamp(path)[2], size)

                    def stamp(p):
                        if p != path:
                            return capture_stamp(p)
                        return (
                            inode + (change == "inode"),
                            mtime + (change == "mtime"),
                            size,
                            ctime + 1,
                        )

                    with (
                        patch("monifactory_assistant.mcp_server.snapshots.capture_stamp", stamp),
                        patch("monifactory_assistant.production.acquisition.capture_stamp", stamp),
                    ):
                        self.history.capture(self.db)
                        fresh = Snapshot(self.reader)
                        report = patterns.query(None, fresh.me(), CELL, {}, "normal")
                        self.history.compare_jobs(fresh, report)
                        self.assertNotIn("trend", report["crafting_cpus"][0])

    def test_out_of_order_export_does_not_restart_the_series_on_retry(self):
        self.record(0)
        self.record(20)
        self.record(10)
        self.record(10)
        self.assertNotIn("trend", self.report(40)["crafting_cpus"][0])
        self.record(40)
        self.assertIn("trend", self.report(60)["crafting_cpus"][0])

    def test_expired_me_source_breaks_continuity_even_with_fresh_world(self):
        self.record(0)
        with self.at(20):
            self.update("patterns_me", t=self.start - 340_001)
            self.history.capture(self.db)
            expired = self.view()
            self.assertNotIn("job_tracking", expired)
            self.assertFalse(expired["observations"])
        self.assertNotIn("trend", self.report(40)["crafting_cpus"][0])

    def test_readable_but_unidentified_task_is_not_a_proven_trend_on_17(self):
        self.job.pop("job_epoch")
        self.record(0)
        self.assertNotIn("trend", self.report(20)["crafting_cpus"][0])
        with self.at(20):
            report = self.view()
            self.assertEqual(report["job_tracking"]["jobs_seen"], 1)
            self.assertEqual(report["job_tracking"]["identified"], 0)
            self.assertIsNone(report["job_tracking"]["delivered"])

    def test_v16_truncation_cannot_be_bypassed_by_flags_or_native_values(self):
        self.me["version_serveur"] = 16
        self.job["suspended"] = True
        self.record(0)
        self.me.pop("cpu_survey_complete")
        self.record(10)
        self.me.update(tronque=False, patterns_omis=0)
        self.assertNotIn("trend", self.report(20)["crafting_cpus"][0])
        self.record(20)
        cpu = self.report(40)["crafting_cpus"][0]
        self.assertTrue(cpu["trend"]["same_job_confirmed"])
        self.assertNotIn("suspended", cpu["job"])
        self.assertNotIn("waiting", cpu["job"])

    def test_target_unit_must_match_when_known(self):
        self.job["unit"] = "mB"
        self.record(0)
        result = self.report(20)
        cpu = result["crafting_cpus"][0]
        self.assertEqual(cpu["job"]["unit"], "mB")
        self.assertEqual(cpu["job"]["patterns_seen"], 0)
        self.assertEqual(result["autocraft"][0]["cpu"]["matching_jobs"], 0)
        self.assertTrue(cpu["trend"]["same_job_confirmed"])
        self.job["unit"] = "item"
        self.assertNotIn("trend", self.report(20)["crafting_cpus"][0])
        self.job.pop("unit")
        self.assertNotIn("trend", self.report(20)["crafting_cpus"][0])
        self.record(20)
        self.assertIn("trend", self.report(40)["crafting_cpus"][0])

    def test_bounded_window_and_corrupt_intermediate_frame(self):
        for sec in range(0, 221, 10):
            self.record(sec)
        trend = self.report(230)["crafting_cpus"][0]["trend"]
        self.assertEqual(trend["samples"], 20)
        self.assertEqual(trend["window_ms"], 190_000)
        with self.db:
            self.db.execute(
                "UPDATE frames SET payload=? WHERE kind='cpu' AND t=?",
                (b"not-json", self.start + 220_000),
            )
        self.assertNotIn("trend", self.report(230)["crafting_cpus"][0])

    def test_suspension_waiting_and_idle_storage_signal_are_kept_separate(self):
        self.job.update(suspended=True, tasks_count=0)
        self.record(0)
        self.service.history = self.history
        with self.at(80), patch.object(self.history, "start"):
            self.me["reseaux"][1]["cpus"].append(
                dict(
                    self.cpu,
                    p=[8, 60, 9],
                    busy=False,
                    job=None,
                    cpu_epoch=22,
                    cant_store_items=True,
                )
            )
            save(self.directory, self.data)
            report = self.view()
            active, idle = report["observations"]
            state = report["job_tracking"]
            self.assertEqual(state["suspended"], 1)
            self.assertEqual(state["waiting"], 1)
            self.assertEqual(state["storage_issues"], 1)
            self.assertEqual(state["unchanged"], 1)
            self.assertFalse(report["diagnosis"])
            self.assertIn("suspension", active["next_check"])
            self.assertEqual(active["job"]["tasks_count"], 0)
            self.assertIn("rangement", idle["next_check"])
            self.assertNotIn("job", idle)

    def test_output_candidates_respect_grid_and_unit_without_claiming_who_started_it(self):
        self.me["patterns"].extend([pattern(FOUR, [[ONE, 3]], 1), pattern(PE, [[ONE, 1]])])
        self.job.update(
            progress=2**31 - 2,
            waiting=[[FOUR, 3, "item"], [PE, 144, "mB"], [PE, 1, "item"]],
        )
        with self.at(0), patch.object(self.reader, "catalog", side_effect=AssertionError):
            status = self.view(item=CELL, detail="detailed")
            self.assertNotIn("autocraft", status)
            result = status["observations"][0]["job"]
            self.assertEqual(result["progress_basis"], "fixed_scale")
            self.assertLess(result["progress_percent"], 100)
            self.assertEqual(result["amount"], 2)
            self.assertTrue(result["waiting_partial"])
            item, fluid, wrong_unit = result["waiting"]
            self.assertEqual(item["candidate_providers"], [[0, 60, 1]])
            self.assertEqual(fluid["candidate_providers"], [[0, 60, 1]])
            self.assertEqual(fluid["unit"], "mB")
            self.assertFalse(wrong_unit["candidate_providers"])
            self.assertIsNone(status["job_tracking"]["delivered"])

    def test_jobs_paginate_across_grids_and_filter_by_final_item(self):
        for epoch in (5, 6):
            self.me["reseaux"].append(
                dict(self.me["reseaux"][1], grid_epoch=epoch, providers=0, cpus=[], stock={})
            )
        for index in range(1, 64):
            self.me["reseaux"][index // 16]["cpus"].append(
                dict(
                    self.cpu,
                    p=[index, 60, 8],
                    cpu_epoch=100 + index,
                    sample_ms=self.start,
                    busy=False,
                    job=None,
                )
            )
        with self.at(0):
            positions = []
            cursor = None
            for _ in range(14):
                page = self.view(limit=5, cursor=cursor)
                self.assertEqual(page["total"], 64)
                self.assertTrue(page["job_tracking"]["cpu_coverage_complete"])
                self.assertNotIn("crafting_cpus", page)
                positions.extend(r["position"][0] for r in page["observations"])
                cursor = page["next_cursor"]
                if cursor is None:
                    break
            self.assertEqual(positions, list(range(64)))
            self.assertEqual(self.view(item=CELL)["total"], 1)
            self.assertEqual(self.view(item=FOUR)["total"], 0)

    def test_partial_cluster_and_unknown_waits_are_not_empty_counts(self):
        self.job.update(waiting=[], waiting_partial=False)
        self.me["reseaux"][0]["cpus_partial"] = True
        with self.at(0):
            page = self.view()
            self.assertFalse(page["job_tracking"]["cpu_coverage_complete"])
            self.assertIsNone(page["job_tracking"]["waiting"])
            self.assertTrue(page["observations"][0]["job"]["waiting_partial"])
            self.assertIsNone(self.view(item=FOUR)["job_tracking"]["jobs_seen"])

    def test_stdio_revocation_invalidates_proof_and_hides_detail(self):
        self.cpu["sample_ms"] = now_ms()
        save(self.directory, self.data)
        with connection(self.game) as client:
            args = {"mode": "jobs", "item": CELL}
            status = client.call("patterns", **args)["structuredContent"]
            self.assertEqual(status["job_tracking"]["jobs_seen"], 1)
            self.assertTrue(status["observations"][0]["job"]["waiting_partial"])
            self.update("patterns_me", masques=1)
            reply = client.call("patterns", expected_proof=status["proof"], **args)
            self.assertTrue(reply["isError"])
            revoked = client.call("patterns", **args)["structuredContent"]
            self.assertNotIn("job_tracking", revoked)
            self.assertFalse(revoked["observations"])


class NativeEvidence(unittest.TestCase):
    def test_four_grids_alone_do_not_prove_a_consistent_survey(self):
        frame = four_grids_19()
        grids = frame["reseaux"]
        for edit in (
            {"pattern_format": 1},
            {"version_serveur": 20},
            {"tronque": False},
            {"cpu_survey_complete": None},
            {"droits_indisponibles": True},
            {"reseaux": grids[:3]},
            {"reseaux": grids[:3] + [dict(grids[3], providers=1)]},
            {"reseaux": grids[:3] + [dict(grids[3], node_authorized=False)]},
            {"reseaux": grids[:3] + [dict(grids[3], cpus_partial=True)]},
            {"reseaux": grids[:3] + [dict(grids[3], grid_epoch=grids[0]["grid_epoch"])]},
        ):
            with self.subTest(edit=list(edit)):
                data = dict(frame, **edit)
                status, _ = patterns._cpu_status(data, None, {})
                self.assertFalse(jobs.cpu_samples_allowed(data, status))

    def test_server_17_waiting_key_matches_a_provider_in_the_python_reader(self):
        data = simulated_server("identites-demande-v17")["trame"]
        survey = patterns.survey_of(data)
        report, _ = patterns._cpu_status(data, None, patterns._by_grid(survey))
        jobs.annotate_jobs(report, data, survey)
        result = jobs.only(report)
        self.assertTrue(result["job_tracking"]["cpu_coverage_complete"])
        self.assertEqual(result["job_tracking"]["identified"], 1)
        task = result["observations"][0]["job"]
        self.assertEqual((task["item"], task["unit"]), (CELL, "item"))
        self.assertEqual(
            task["waiting"],
            [{"item": FOUR, "amount": 2, "unit": "item", "candidate_providers": [[4, 64, 2]]}],
        )

    def test_ambiguous_malformed_or_excessive_waits_are_never_summed(self):
        result = jobs.waiting(
            {
                "suspended": 1,
                "tasks_count": True,
                "waiting_partial": False,
                "waiting": [
                    [FOUR, 1, "item"],
                    [FOUR, 2, "item"],
                    ["bad id", 1, "item"],
                    [CELL, True, "item"],
                    [ONE, -1, "item"],
                    [PE, 4, "bucket"],
                    [ONE, 5, "item", "extra"],
                    [PE, 72, "mB"],
                    [CELL, 3, "item"],
                ],
            }
        )
        self.assertEqual(
            result,
            {"waiting": [{"item": PE, "amount": 72, "unit": "mB"}], "waiting_partial": True},
        )
        self.assertEqual(jobs.waiting({}), {})
        self.assertEqual(jobs.waiting({"waiting": []}), {"waiting": [], "waiting_partial": True})
