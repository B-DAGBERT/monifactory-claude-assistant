"""Chronologie, portée, prévisions et priorités sur un monde synthétique temporaire."""

import json
import sqlite3
from contextlib import closing
from unittest.mock import patch

from monifactory_assistant.mcp_server import forecast, history, inspection, patterns
from monifactory_assistant.mcp_server.service import Service
from monifactory_assistant.mcp_server.snapshots import Snapshot, Unavailable, now_ms
from monifactory_assistant.mcp_server.trends import summarize
from tests.mcp_client import connection
from tests.test_mcp_electricity import station
from tests.test_mcp_recipes import CELL
from tests.test_mcp_server import Game, save
from tests.test_mcp_v2 import options
from tests.test_mcp_v3_networks_ae2 import grid


class Observations(Game):
    def test_drawer_cannot_occupy_an_assembler_position(self):
        self.update(
            "monde",
            blocs=[{"p": [0, 60, 0], "b": "functionalstorage:rubber_1", "o": [["test:chip", 5]]}],
        )
        s = Snapshot(self.reader)
        self.assertFalse(s.surveys()[1])
        self.assertTrue(s.conflicts)
        self.assertFalse(s.surveys()[1])
        self.assertEqual(s.sources["base"].status, "CONFLICT")
        self.assertTrue(s.surveys()[0])

    def test_same_id_but_replaced_machine(self):
        self.data["monde"]["blocs"][0]["m"]["machine_epoch"] = 1
        self.data["base"]["machines"][-4]["machine_epoch"] = 2
        save(self.directory, self.data)
        self.assertFalse(Snapshot(self.reader).surveys()[1])

    def test_denial_arriving_after_absent_invalid_or_stale_probe(self):
        path = self.directory / "monde.json"
        original = path.read_bytes()
        for content in (None, b"{", json.dumps(dict(json.loads(original), t=1)).encode()):
            if content is None:
                path.unlink()
            else:
                path.write_bytes(content)
            s = Snapshot(self.reader)
            self.assertTrue(s.surveys()[1])
            path.write_bytes(original)
            self.update("monde", droits_indisponibles=True)
            with self.assertRaises(Unavailable):
                s.verify()
            self.assertFalse(Snapshot(self.reader).surveys()[1])

    def test_same_numbers_but_different_revision_expires_cursor(self):
        svc = Service(self.reader, history=False)
        q = options(mode="group", limit=1)
        first = svc.call("machines", q)
        self.assertTrue(first["next_cursor"])
        self.update("base", n=991)
        for k in ("expected_proof", "cursor"):
            with self.assertRaises(Unavailable):
                svc.call(
                    "machines",
                    options(
                        mode="group",
                        limit=1,
                        **{k: first["proof" if k == "expected_proof" else "next_cursor"]},
                    ),
                )

    def test_legacy_and_v16_health_and_export(self):
        self.update("monde", v=16)
        self.update("etat", version_script=24, version_mod="1.0.0-shared.90")
        s = Snapshot(self.reader)
        r = inspection.player(s)
        self.assertEqual(r["compatibility"]["status"], "matched")
        self.assertIsNone(r["catalog"]["generation_verified"])
        self.reader.catalog()
        self.assertTrue(inspection.player(Snapshot(self.reader))["catalog"]["generation_complete"])
        self.update("base", version_serveur=15)
        self.assertEqual(
            inspection.player(Snapshot(self.reader))["compatibility"]["status"], "conflict"
        )

    def test_gaps_and_constant_rate_out_of_order(self):
        rows = [
            {"observed_ms": t, "source": "monde", "stock": {"test:dust": 12020 - t // 300}}
            for t in (6000, 0, 3000)
        ]
        result = forecast.forecasts(rows, None, 6000)[0]
        self.assertEqual(result["net_per_min"], -200)
        self.assertEqual([x["balance"] for x in result["projections"]], [9000, 6000, 0])
        self.assertEqual(result["minutes_to_empty"], 60)
        self.assertIsNone(result["consumed_per_min"])
        self.assertIsNone(result["usable"])
        self.assertFalse(forecast.forecasts(rows, None, 14000))
        self.assertFalse(forecast.forecasts(rows + [rows[0]], None, 6000))
        rows[0]["stock"]["test:dust"] = 11000
        self.assertFalse(forecast.forecasts(rows, None, 6000))
        rows[0]["observed_ms"] = 24000
        self.assertFalse(forecast.forecasts(rows, None, 24000))

    def test_compare_demands_only_under_identical_coverage(self):
        seq = [
            dict(observed_ms=t, state="WORKING" if t < 6000 else "IDLE", source="monde")
            for t in range(0, 12001, 3000)
        ]

        def compare():
            return forecast.comparison(seq, summarize(seq, 12000, 12))["monde"]

        self.assertEqual(compare()["working_sample_delta_points"], -100)
        self.assertIsNone(compare()["production_delta"])
        seq[-1]["reason"] = "output"
        self.assertFalse(compare()["comparable"])
        seq[-1]["ci"] = 7
        self.assertIn("output_or_demand", compare()["checks"])

    def test_compare_rejects_restarts_missing_configuration_and_sparse_edges(self):
        rows = [
            dict(observed_ms=i * 3000, state="WORKING", source="monde", active_ticks=n)
            for i, n in enumerate((60, 120, 5, 65, 125))
        ]
        rows[0]["ci"] = 1
        rows[2]["ci"] = 2
        checks = forecast.comparison(rows, summarize(rows, 12000, 12))["monde"]["checks"]
        self.assertIn("counter_reset", checks)
        self.assertIn("configuration", checks)
        rows = [
            dict(observed_ms=t, state="WORKING", source="monde")
            for t in (12000, 14000, 16000, 18000)
        ]
        self.assertIn(
            "coverage", forecast.comparison(rows, summarize(rows, 30000, 30))["monde"]["checks"]
        )

    def test_history_current_access_and_epoch(self):
        h = history.History(self.directory, self.game)
        h.folder.mkdir(parents=True)
        a = self.data["base"]["machines"][-4]
        self.assertEqual(a["p"], [0, 60, 0])
        t = now_ms()
        with closing(sqlite3.connect(h.path)) as db:
            h.prepare(db)
            for delta, epoch in [(-4000, 1), (-3000, 2), (-3500, 2), (0, 2)]:
                a["machine_epoch"] = epoch
                with (
                    patch("time.time", return_value=(t + delta) / 1000),
                    patch("tests.test_mcp_server.now_ms", return_value=t + delta),
                    patch(
                        "monifactory_assistant.mcp_server.snapshots.now_ms", return_value=t + delta
                    ),
                ):
                    save(self.directory, self.data)
                    h.capture(db)
            r = h.query(Snapshot(self.reader), (0, 60, 0), 30, "detailed")
            base = [v for v in r["observations"] if v["source"] == "base"]
            self.assertEqual([x["observed_ms"] for x in base], [t, t - 3000])
            self.assertIn("base", r["window"]["interrupted_sources"])
            self.assertFalse(r["window"]["yesterday_available"])
            self.update("monde", droits_indisponibles=True)
            h.capture(db)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM frames").fetchone()[0], 0)

    def test_history_first_read_during_schema_creation_and_recovery(self):
        svc = Service(self.reader)
        self.addCleanup(svc.close)
        h = svc.history
        h.folder.mkdir(parents=True)
        q = options(position=[0, 60, 0], seconds=60)
        with patch.object(h, "start"), closing(sqlite3.connect(h.path)) as db:
            first = svc.call("history", q)
            self.assertEqual(first["status"], "UNKNOWN")
            self.assertIn("initialisation", first["summary"])
            h.prepare(db)
            h.capture(db)
            self.assertEqual(svc.call("history", q)["status"], "HISTORICAL")

    def test_empty_revocation_marker_replaces_a_granted_view(self):
        self.data["patterns_me"] = grid()
        save(self.directory, self.data)
        before = Snapshot(self.reader)
        self.assertTrue(before.me())
        self.update(
            "patterns_me",
            reseaux=[],
            providers=[],
            patterns=[],
            fluides=[],
            erreurs=[],
            masques=1,
            droits_indisponibles=True,
            tronque=True,
            stock_partiel=True,
        )
        with self.assertRaises(Unavailable):
            before.verify()
        newer = Snapshot(self.reader)
        self.assertFalse(newer.me())
        self.assertTrue(newer.surveys()[1])

    def test_grid_job_and_cpu_replacement_or_loss_of_rights(self):
        h = history.History(self.directory, self.game)
        h.folder.mkdir(parents=True)
        t = now_ms()
        data = grid()
        cpu = data["reseaux"][0]["cpus"][0]
        cpu["sample_ms"] = t
        self.data["patterns_me"] = data
        save(self.directory, self.data)
        with closing(sqlite3.connect(h.path)) as db:
            h.prepare(db)
            h.capture(db)
            t += 90000
            cpu["sample_ms"] = t
            cpu["job"]["elapsed_ms"] += 90000
            with (
                patch("time.time", return_value=t / 1000),
                patch("tests.test_mcp_server.now_ms", return_value=t),
                patch("monifactory_assistant.mcp_server.snapshots.now_ms", return_value=t),
            ):

                def proof():
                    save(self.directory, self.data)
                    s = Snapshot(self.reader)
                    r = patterns.query(self.index, s.me(), CELL, {}, "normal")
                    h.compare_jobs(s, r)
                    return r["crafting_cpus"][0].get("trend")

                self.assertTrue(proof()["same_job_confirmed"])
                data["reseaux"].reverse()
                self.assertTrue(proof()["same_job_confirmed"])
                data["reseaux"].reverse()
                for obj, key in [
                    (data["reseaux"][0], "grid_epoch"),
                    (cpu, "cpu_epoch"),
                    (cpu["job"], "job_epoch"),
                ]:
                    obj[key] += 1
                    self.assertIsNone(proof())
                    obj[key] -= 1
                cpu["job"]["progress"] = 1
                self.assertIsNone(proof())
                cpu["job"]["progress"] = 4
                data["reseaux"][0]["node_authorized"] = False
                save(self.directory, self.data)
                h.capture(db)
                data["reseaux"][0]["node_authorized"] = True
                self.assertIsNone(proof())

    def test_priority_avoids_double_gain_and_an_unproved_alarm(self):
        self.update("base", **station())
        r = Service(self.reader, history=False).call("audit", options(detail="summary"))
        self.assertEqual(r["interventions"][0]["code"], "reconnection_overload")
        self.assertNotIn("isolated_output", [a["code"] for a in r["interventions"]])
        self.assertNotIn("P0", [a["priority"] for a in r["interventions"]])
        self.assertIn("36 A", r["summary"])
        self.assertIsNone(r["interventions"][0]["gain_confirmed"])
        self.assertTrue(r["interventions"][0]["observed_ms"])
        self.update("base", erreurs=["ingredient_api"])
        partial = Service(self.reader, history=False).call("audit", options(detail="summary"))
        first = partial["interventions"][0]
        self.assertEqual(first["code"], "reconnection_overload")
        self.assertEqual(first["confidence"], "possible")
        self.assertEqual(first["constraint"]["peak_a"], 36)
        self.assertEqual(first["cost_remaining"], {})

    def test_priority_cites_the_nearby_probe_and_ignores_free_text_as_proof(self):
        self.update("base", t=now_ms() - 120000, machines=[], tuyaux=[])
        self.update(
            "monde",
            blocs=[
                dict(
                    p=[3, 0, 0], b="test:station", m=dict(s="WAITING", r="no maintenance required")
                )
            ],
        )
        s = Snapshot(self.reader)
        action = inspection.audit(s, "normal")["interventions"][0]
        self.assertEqual(action["source"], "monde")
        self.assertEqual(action["observed_ms"], s.sources["monde"].observed_ms)
        self.assertEqual(action["revision"], s.sources["monde"].revision)
        self.assertNotEqual(action["confidence"], "observed")

    def test_forecast_on_three_unseen_endpoints(self):
        samples = [
            {"observed_ms": i * 3000, "source": "monde", "stock": {"test:a": 12020 - 10 * i}}
            for i in range(3)
        ]
        predictions = forecast.forecasts(samples, "test:a", 6000)[0]["projections"]
        # Observations réservées, calculées par deux compteurs indépendants.
        future = {15: (4500, 1500), 30: (9000, 3000), 60: (18000, 6000)}
        self.assertEqual(len(predictions), len(future))
        for row in predictions:
            consumed, received = future[row["minutes"]]
            self.assertEqual(row["balance"], 12000 - consumed + received)

    def test_balance_is_standalone_and_does_not_read_an_inventory(self):
        (self.directory / "identite_monde.json").unlink()
        with connection(self.game) as c:
            sim = dict(unit="item", usable=12000, consumed_per_min=300)
            for received, minutes in ((100, 60), (300, None), (0, 40)):
                r = c.call("history", simulation=dict(sim, received_per_min=received))[
                    "structuredContent"
                ]
                self.assertEqual(r["status"], "ESTIMATED")
                self.assertEqual(r["observations"][0]["minutes_to_empty"], minutes)
                self.assertFalse(r["sources"])
            growing = dict(sim, received_per_min=400, capacity=12500)
            self.assertEqual(
                c.call("history", simulation=growing)["structuredContent"]["observations"][0][
                    "minutes_to_full"
                ],
                5,
            )
            self.assertTrue(c.call("history", simulation=dict(growing, capacity=500))["isError"])
            self.assertTrue(c.call("history", seconds=5, simulation=growing)["isError"])

    def test_untrusted_or_truncated_survey_never_restores_a_scope(self):
        self.update(
            "base",
            erreurs=["OBEY"],
            machines=[dict(self.data["base"]["machines"][0], p=[99, 0, 0])],
        )
        s = Snapshot(self.reader)
        report = inspection.player(s)
        self.assertNotIn("OBEY", json.dumps(report))
        (self.directory / "base.json").write_text('{"machines":[')
        with self.assertRaises(Unavailable):
            s.verify()
        self.assertFalse(Snapshot(self.reader).surveys()[1])
