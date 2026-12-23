"""Types de patterns et portée d’une icône de groupe. Données entièrement fictives."""

import copy
import sqlite3
from contextlib import closing
from unittest.mock import patch

from monifactory_assistant.mcp_server import health, history, patterns
from monifactory_assistant.mcp_server.service import Service
from monifactory_assistant.mcp_server.snapshots import now_ms
from tests.test_mcp_recipes import CELL, pattern
from tests.test_mcp_server import Game, save
from tests.test_mcp_v2 import options
from tests.test_mcp_v3_networks_ae2 import grid

ICON = "expatternprovider:ex_molecular_assembler"
CODE = "molecular_pattern_mismatch"


def frame():
    data = grid()
    data["providers"][0].update(m=ICON, b="expatternprovider:ex_pattern_provider", n=1)
    data["patterns"] = [pattern()]
    return data


class ProviderType(Game):
    def test_processing_alert_is_conditional_even_when_emi_matches(self):
        data = frame()
        original = copy.deepcopy(data)
        for index in (None, self.index):
            for mode in ("summary", "normal", "detailed"):
                result = patterns.query(index, data, CELL, {}, mode)
                self.assertEqual(result["warnings_by_type"][CODE], 1)
                obs = result["observations"][0]
                self.assertEqual(obs["providers"][0]["warning"], CODE)
                self.assertIsNone(obs["providers"][0]["connection_confirmed"])
                diagnosis = result["diagnosis"][0]
                self.assertEqual(diagnosis["confidence"], "possible")
                self.assertIn("ae2:processing_pattern", diagnosis["evidence"])
                self.assertIn("Extended Molecular Assembler", diagnosis["correction"])
                self.assertIsNone(result["autocraft"][0]["blocked_job"])
                self.assertIsNone(result["autocraft"][0]["result_returned"])
        self.assertEqual(data, original)

    def test_supported_and_lookalike_definitions_remain_distinct(self):
        for definition in (
            "ae2:crafting_pattern",
            "ae2:stonecutting_pattern",
            "ae2:smithing_table_pattern",
            "test:processing",
            "test:processing_pattern",
            "processing",
            None,
        ):
            data = frame()
            data["patterns"][0]["d"] = definition
            result = patterns.query(None, data, CELL, {}, "normal")
            self.assertNotIn(CODE, result["warnings_by_type"])
            if definition in ("test:processing", "processing"):
                self.assertEqual(result["observations"][0]["kind"], "unknown")

    def test_only_the_referenced_provider_on_an_authorized_grid_is_flagged(self):
        data = frame()
        data["providers"][1].update(m="gtceu:ev_assembler", n=1)
        data["patterns"][0]["pv"] = [1, 0]
        result = patterns.query(None, data, CELL, {}, "normal")
        first, second = result["observations"][0]["providers"]
        self.assertNotIn("warning", first)
        self.assertEqual(second["warning"], CODE)
        self.assertEqual(result["diagnosis"][0]["evidence"][0]["index"], 0)
        for edit in (
            lambda d: d["providers"][0].update(m="test:ex_molecular_assembler", nom=ICON),
            lambda d: d["providers"][0].update(m="gtceu:ev_assembler", nom=ICON),
            lambda d: d["providers"][0].update(b="test:unrelated_block"),
            lambda d: d["providers"][0].update(p=None),
            lambda d: d["providers"][0].update(g=9),
            lambda d: d["providers"][0].update(n=0),
            lambda d: d["patterns"][0].update(pv=[1]),
            lambda d: d["reseaux"][0].pop("node_authorized"),
        ):
            other = copy.deepcopy(data)
            edit(other)
            r = patterns.query(None, other, CELL, {}, "normal")
            self.assertNotIn(CODE, r["warnings_by_type"])

    def test_truncated_frame_retains_local_evidence_but_no_absence_or_task_verdict(self):
        data = frame()
        data.update(tronque=True, patterns_omis=2, stock_partiel=True)
        data["reseaux"][0]["cpus"][0]["sample_ms"] = now_ms()
        self.data["patterns_me"] = data
        save(self.directory, self.data)
        service = Service(self.reader, history=False)
        result = service.call("patterns", options(item=CELL, detail="summary"))
        self.assertEqual(result["warnings_by_type"][CODE], 1)
        self.assertEqual(result["patterns_omitted"], 2)
        self.assertTrue(result["survey_truncated"])
        request = result["autocraft"][0]
        self.assertFalse(request["coverage_complete"])
        self.assertEqual(request["cpu"]["matching_jobs"], 1)
        self.assertIsNone(request["blocked_job"])
        self.assertIsNone(request["result_returned"])
        self.assertEqual(request["first_gap"]["code"], "stock_unknown")
        missing = service.call("patterns", options(item="test:missing"))
        self.assertNotIn("pattern_not_seen", missing)
        self.assertEqual(missing["autocraft"][0]["first_gap"]["code"], "pattern_unseen")
        self.update("patterns_me", droits_indisponibles=True)
        denied = service.call("patterns", options(item=CELL))
        self.assertFalse(denied["diagnosis"])
        self.assertNotIn("autocraft", denied)
        self.assertNotIn(ICON, str(denied))


class ActiveJobs(Game):
    def setUp(self):
        super().setUp()
        self.data["monde"]["v"] = self.data["base"]["version_serveur"] = 16
        me = self.data["patterns_me"] = dict(
            frame(), version_serveur=16, tronque=True, patterns_omis=3, stock_partiel=True
        )
        self.cpus = me["reseaux"][0]["cpus"]
        first = self.cpus[0]
        first["sample_ms"] = now_ms()
        first["job"].update(total=2**31 - 1, progress=12345)
        self.cpus.append(
            dict(first, p=[1, 60, 8], cpu_epoch=8, job=dict(first["job"], job_epoch=12))
        )
        self.cpus.extend(
            dict(first, p=[x, 60, 8], cpu_epoch=20 + x, busy=False, job=None) for x in range(2, 10)
        )
        save(self.directory, self.data)
        self.svc = Service(self.reader, history=False)

    def status(self):
        return self.svc.call("game_status", options(detail="summary"))

    def test_omitted_patterns_do_not_hide_two_individually_identified_jobs(self):
        report = self.status()
        readiness = report["readiness"]
        self.assertEqual(readiness["identified_jobs_seen"], 2)
        self.assertFalse(readiness["cpu_coverage_complete"])
        self.assertIn("complete_me_survey", readiness["next_checks"])
        self.assertNotIn("second_sample_same_job", readiness["next_checks"])
        self.assertNotIn("job_epoch", str(report))
        self.assertNotIn("cpu_epoch", str(report))
        self.assertNotIn(CELL, str(report))
        # Le témoin ponctuel n'autorise jamais la conservation d'une série tronquée.
        h = history.History(self.directory, self.game)
        h.folder.mkdir(parents=True)
        with closing(sqlite3.connect(h.path)) as db:
            h.prepare(db)
            h.capture(db)
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM frames WHERE kind='cpu'").fetchone()[0], 0
            )
        self.update("patterns_me", tronque=False, stock_partiel=False, patterns_omis=0)
        complete = self.status()["readiness"]
        self.assertTrue(complete["cpu_coverage_complete"])
        self.assertIn("second_sample_same_job", complete["next_checks"])

    def test_no_partial_zero_no_missing_identity_no_conflict(self):
        self.cpus[0]["job"].pop("job_epoch")
        save(self.directory, self.data)
        self.assertEqual(self.status()["readiness"]["identified_jobs_seen"], 1)
        self.cpus[1]["job"].pop("job_epoch")
        save(self.directory, self.data)
        self.assertIsNone(self.status()["readiness"]["identified_jobs_seen"])
        self.cpus[0]["job"]["job_epoch"] = self.cpus[1]["job"]["job_epoch"] = 77
        save(self.directory, self.data)
        self.assertIsNone(self.status()["readiness"]["identified_jobs_seen"])

    def test_access_loss_or_expiry_during_read_hides_even_the_count(self):
        original = health.producers
        for edit in (
            {"droits_indisponibles": True},
            {"masques": 1},
            {"t": now_ms() - 361_000},
            {"version_serveur": 15},
        ):
            save(self.directory, self.data)

            def replace(s):
                result = original(s)
                if result["readiness"]["identified_jobs_seen"]:
                    self.update("patterns_me", **edit)
                return result

            with patch.object(health, "producers", side_effect=replace):
                r = self.status()["readiness"]
            self.assertIsNone(r["identified_jobs_seen"])
            self.assertNotIn("second_sample_same_job", r["next_checks"])

    def test_incomplete_cpu_scope_never_inherits_a_pattern_only_exception(self):
        for edit in (
            {"erreurs": ["cpu"]},
            {"reseaux": [dict(self.data["patterns_me"]["reseaux"][0], cpus_partial=True)]},
            {"reseaux": [dict(self.data["patterns_me"]["reseaux"][0], node_authorized=False)]},
        ):
            save(self.directory, self.data)
            self.update("patterns_me", **edit)
            self.assertIsNone(self.status()["readiness"]["identified_jobs_seen"])
