"""Chronologie des tâches AE2. Contrats synthétiques et captures SQLite temporaires."""

import json
import sqlite3
import unittest
from contextlib import contextmanager
from copy import deepcopy
from unittest.mock import patch

from monifactory_assistant.mcp_server import history, jobs, patterns
from monifactory_assistant.mcp_server.service import Service
from monifactory_assistant.mcp_server.snapshots import Snapshot, now_ms
from tests.test_mcp_recipes import CELL, PE
from tests.test_mcp_server import Game, save
from tests.test_mcp_v2 import options
from tests.test_mcp_v3_networks_ae2 import FOUR, ONE, grid


def cpu(t, *, progress=3, suspended=False, partial=True, **counters):
    status = [
        dict(dict(item=PE, unit="mB", stored=1250, active=500, pending=250), **counters),
        dict(item=FOUR, unit="item", stored=2, active=1, pending=4),
    ]
    return dict(
        position=[0, 60, 3],
        grid=0,
        grid_epoch=8,
        cpu_epoch=9,
        sample_ms=1_000_000 + t * 1000,
        active=True,
        busy=True,
        job=dict(
            item=CELL,
            amount=8,
            unit="item",
            job_epoch=17,
            total=200,
            progress=progress,
            elapsed_ms=5000 + t * 1000,
            suspended=suspended,
            crafting_status=dict(partial=partial, entries=status),
        ),
    )


def compare(*rows):
    report = {"crafting_cpus": [rows[-1]], "limitations": [], "diagnosis": []}
    frames = [jobs.by_position(jobs.sample([row]), row["sample_ms"]) for row in reversed(rows[:-1])]
    jobs.compare(report, frames)
    return rows[-1].get("trend"), report["diagnosis"]


class CraftingTimeline(unittest.TestCase):
    def test_components_can_advance_while_the_progress_counter_is_static(self):
        for field in ("stored", "active", "pending"):
            with self.subTest(field=field):
                last = cpu(60, **{field: 1})
                trend, alerts = compare(cpu(0), cpu(30), last)
                self.assertEqual(trend["unchanged_ms"], 60_000)
                self.assertTrue(trend["components_changed"])
                self.assertEqual(trend["components_unchanged_ms"], 0)
                self.assertEqual(trend["plateau_ms"], 0)
                self.assertEqual(trend["episodes"][-1]["state"], "components_changed")
                self.assertFalse(alerts)
                self.assertEqual(jobs.return_unchanged_ms(last, FOUR, "item", 1), 60_000)

    def test_component_order_is_immaterial_and_only_current_positive_returns_get_durations(self):
        middle, last = cpu(30), cpu(60)
        middle["job"]["crafting_status"]["entries"].reverse()
        trend, alerts = compare(cpu(0), middle, last)
        self.assertIs(trend["components_changed"], False)
        self.assertEqual(trend["components_unchanged_ms"], 60_000)
        self.assertEqual(trend["plateau_ms"], 60_000)
        self.assertEqual(len(alerts), 1)
        self.assertEqual(jobs.return_unchanged_ms(last, PE, "mB", 500), 60_000)
        self.assertIsNone(jobs.return_unchanged_ms(last, PE, "mB", 499))
        self.assertIsNone(jobs.return_unchanged_ms(last, PE, "item", 500))
        self.assertIsNone(jobs.return_unchanged_ms(last, ONE, "item", 1))

    def test_partial_key_disappearing_is_not_consumption_and_cuts_the_return_suffix(self):
        middle, last = cpu(30), cpu(60)
        middle["job"]["crafting_status"]["entries"].pop(0)
        trend, alerts = compare(cpu(0), middle, last)
        self.assertIsNone(trend.get("components_changed"))
        self.assertEqual(trend["plateau_ms"], 0)
        self.assertFalse(alerts)
        self.assertIsNone(jobs.return_unchanged_ms(last, PE, "mB", 500))
        self.assertEqual(jobs.return_unchanged_ms(last, FOUR, "item", 1), 60_000)
        trend, _ = compare(cpu(0, stored=None), cpu(60))
        self.assertIsNone(trend.get("components_changed"))
        self.assertEqual(trend["plateau_ms"], 0)

    def test_same_progress_and_pause_breaks_do_not_produce_a_blockage(self):
        last = cpu(120)
        trend, alerts = compare(cpu(0), cpu(30, suspended=True), cpu(90), last)
        self.assertEqual(trend["unchanged_ms"], 120_000)
        self.assertEqual(trend["plateau_ms"], 30_000)
        self.assertFalse(alerts)
        self.assertEqual(
            [(e["state"], e["span_ms"]) for e in trend["episodes"]],
            [("suspended", 30_000), ("resumed", 60_000), ("unchanged", 30_000)],
        )
        self.assertEqual(jobs.return_unchanged_ms(last, PE, "mB", 500), 30_000)

    def test_only_a_proven_pause_or_pending_only_plan_can_have_a_frozen_clock(self):
        first, last = cpu(0, suspended=True), cpu(60, suspended=True)
        last["job"]["elapsed_ms"] = 5000
        trend, alerts = compare(first, last)
        self.assertTrue(trend["elapsed_frozen"])
        self.assertFalse(alerts)
        for before in (False, True):
            first = cpu(0, suspended=before)
            last = cpu(60, suspended=not before)
            last["job"]["elapsed_ms"] = 5000
            self.assertIsNone(compare(first, last)[0])
        first = cpu(0, partial=False, active=0)
        first["job"]["crafting_status"]["entries"].pop()
        last = deepcopy(first)
        last["sample_ms"] += 60_000
        for row in (first, last):
            for change in ({"active": 1}, {"stored": None}, {"pending": 0}):
                with patch.dict(row["job"]["crafting_status"]["entries"][0], change):
                    self.assertIsNone(compare(first, last)[0])
            with patch.dict(row["job"]["crafting_status"], partial=True):
                self.assertIsNone(compare(first, last)[0])
        for change in ({"progress": 4}, {"elapsed_ms": 4999}, {"elapsed_ms": 5001}):
            with patch.dict(last["job"], change):
                self.assertIsNone(compare(first, last)[0])
        trend, _ = compare(first, last)
        self.assertTrue(trend["elapsed_frozen"])

    def test_old_frames_do_not_create_component_proof_and_episodes_are_bounded(self):
        first = cpu(0)
        first["job"].pop("crafting_status")
        trend, alerts = compare(first, cpu(60))
        self.assertIsNone(trend.get("components_changed"))
        self.assertFalse(alerts)
        trend, _ = compare(*(cpu(10 * i, progress=i // 2) for i in range(12)))
        self.assertTrue(trend["episodes_truncated"])
        self.assertEqual(len(trend["episodes"]), 4)
        self.assertEqual(sum(r["span_ms"] for r in trend["episodes"]), 40_000)

    def test_return_timer_restarts_after_a_new_quantity_or_task(self):
        current = cpu(90)
        trend, alerts = compare(cpu(0), cpu(30, active=251), cpu(60), current)
        self.assertEqual(trend["plateau_ms"], 30_000)
        self.assertEqual(jobs.return_unchanged_ms(current, PE, "mB", 500), 30_000)
        self.assertFalse(alerts)
        other = cpu(60)
        other["job"]["job_epoch"] += 1
        self.assertIsNone(compare(other, current)[0])
        self.assertIsNone(jobs.return_unchanged_ms(current, PE, "mB", 500))

    def test_invalid_fingerprints_are_not_used_as_historical_samples(self):
        for invalid in ("not-a-list", [[]], ["invalid"], ["0" * 24] * 2):
            payload = jobs.sample([cpu(0)])
            payload[0]["job"]["returns"] = invalid
            self.assertFalse(jobs.by_position(payload, 1_000_000))

    def test_history_contains_neither_cpu_inventory_nor_expected_returns(self):
        current = cpu(0, stored=87654321)
        current["job"]["waiting"] = [dict(item=ONE, unit="item", amount=32456789)]
        raw = json.dumps(jobs.sample([current]))
        for secret in (PE, FOUR, ONE, "87654321", "32456789", "waiting", "stored", "entries"):
            self.assertNotIn(secret, raw)
        self.assertNotIn(PE, json.dumps(compare(current, cpu(30))[0]))


class FilteredHistory(Game):
    def setUp(self):
        super().setUp()
        me = self.data["patterns_me"] = grid()
        me.update(version_serveur=19, cpu_survey_complete=True, pattern_format=2)
        self.first = me["reseaux"][0]["cpus"][0]
        self.start = now_ms()
        self.history = history.History(self.directory, self.game)
        self.history.folder.mkdir(parents=True)
        self.db = sqlite3.connect(self.history.path)
        self.addCleanup(self.db.close)
        self.history.prepare(self.db)

    @contextmanager
    def at(self, seconds):
        stamp = self.start + seconds * 1000
        me = self.data["patterns_me"]
        self.data["monde"]["v"] = self.data["base"]["version_serveur"] = me["version_serveur"]
        for current in me["reseaux"][0]["cpus"]:
            current["sample_ms"] = stamp
            current["job"]["elapsed_ms"] = 5000 + seconds * 1000
        with (
            patch("time.time", return_value=stamp / 1000),
            patch("tests.test_mcp_server.now_ms", return_value=stamp),
            patch("monifactory_assistant.mcp_server.snapshots.now_ms", return_value=stamp),
            patch.object(self.history, "start"),
        ):
            save(self.directory, self.data)
            yield

    def test_diagnosis_shows_component_activity_then_plateau_and_resume(self):
        data = self.first["job"]
        entries = [[PE, "mB", 87654321, 100, None]]
        data.update(unit="item", crafting_status={"partial": True, "entries": entries})
        service = Service(self.reader, history=False)
        service.history = self.history
        with self.at(0):
            self.history.capture(self.db)
        entries[0][2] -= 50
        for t, state, plateau in (
            (60, "components_changed", 0),
            (120, "plateau", 60_000),
            (150, "advancing", 0),
        ):
            if t == 150:
                data["progress"] += 1
            with self.at(t):
                result = service.call(
                    "patterns",
                    options(
                        mode="diagnosis",
                        item=CELL,
                        position=self.first["p"],
                        component=PE,
                        detail="detailed",
                    ),
                )
                summary = result["observations"][0]
                self.assertEqual(summary["state"], state)
                self.assertEqual(summary["plateau_ms"], plateau)
                self.assertEqual(summary["focus"]["return_unchanged_ms"], t * 1000)
                self.assertIsNone(summary["blocked"])
                self.assertIsNone(summary["delivered"])
                self.assertEqual(bool(result["diagnosis"]), state == "plateau")
                if t == 150:
                    self.assertEqual(summary["trend"]["episodes"][-1]["state"], "resumed")
                self.history.capture(self.db)
        for (payload,) in self.db.execute("SELECT payload FROM frames WHERE kind='cpu'"):
            for key in ("crafting_status", PE, "87654321"):
                self.assertNotIn(key, payload.decode())

    def test_filter_does_not_mix_cpus_and_legacy_returns_do_not_leak_into_sqlite(self):
        me = self.data["patterns_me"]
        me.update(version_serveur=18)
        first = self.first
        second = deepcopy(first)
        second.update(p=[1, 60, 8], cpu_epoch=32)
        second["job"].update(id=ONE, job_epoch=33)
        me["reseaux"][0]["cpus"].append(second)
        first["job"].update(waiting=[[PE, 123456, "mB"]])
        second["job"].update(waiting=[[PE, 100000, "mB"]])
        for t in (0, 30):
            with self.at(t):
                self.history.capture(self.db)
            second["job"]["progress"] += 1
        with self.at(60):
            s = Snapshot(self.reader)
            for item, amount, expected in ((CELL, 123456, 60_000), (ONE, 100000, 0)):
                report, _ = patterns._cpu_status(s.me(), item, {})
                report.update(diagnosis=[], limitations=[])
                self.history.compare_jobs(s, report)
                (row,) = report["crafting_cpus"]
                self.assertEqual(row["trend"]["plateau_ms"], expected)
                self.assertEqual(jobs.return_unchanged_ms(row, PE, "mB", amount), 60_000)
                self.assertIsNone(jobs.return_unchanged_ms(row, PE, "mB", 1))
            s.verify()
        for (payload,) in self.db.execute("SELECT payload FROM frames WHERE kind='cpu'"):
            for key in ("waiting", PE, "123456"):
                self.assertNotIn(key, payload.decode())

    def test_return_has_a_previous_working_neighbor_only_for_contiguous_same_machine(self):
        self.first["job"].update(unit="item", waiting=[[CELL, 1, "item"]])
        m = dict(s="WORKING", machine_epoch=18)
        self.data["monde"]["blocs"] = [dict(m=m, p=[0, 60, 0], b="gtceu:ev_circuit_assembler")]
        self.data["base"].update(machines=[], tuyaux=[], types_tuyaux=[])
        service = Service(self.reader, history=False)
        service.history = self.history
        for t in (0, 24, 27):
            with self.at(t):
                self.history.capture(self.db)
        m["s"] = "IDLE"
        for t, epoch, expected in [
            (30, 18, True),
            (30, 19, False),
            (30, None, False),
            (36, 18, False),
        ]:
            m["machine_epoch"] = epoch
            with self.subTest(t=t, epoch=epoch), self.at(t):
                result = service.call("patterns", options(mode="diagnosis"))
                cpu, component = result["observations"]
                self.assertEqual(cpu["focus"]["return_unchanged_ms"], t * 1000)
                neighbor = component["routes"]["providers"][0]["machines"][0]
                self.assertEqual(cpu["state"] == "machine_stopped", expected)
                if expected:
                    active = neighbor["recent_activity"]
                    self.assertTrue(active["stopped_seen"])
                    self.assertEqual(
                        (active["samples"], active["working_samples"], active["span_ms"]),
                        (3, 2, 6000),
                    )
                else:
                    self.assertNotIn("recent_activity", neighbor)
