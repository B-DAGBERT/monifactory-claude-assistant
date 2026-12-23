"""Relevés temporaires d'un fluide dans des tampons GT, sans hypothèse sur le réseau."""

import sqlite3
from contextlib import closing
from unittest.mock import patch

from monifactory_assistant.mcp_server import buffers, service
from monifactory_assistant.mcp_server.snapshots import Unavailable, now_ms
from tests.test_mcp_server import Game, save
from tests.test_mcp_v2 import options
from tests.test_mcp_v3_reprise import instant

GAS = "gtceu:ethylene"


def station(i, key, amount, **kwargs):
    pair = [GAS, amount, 1000] if key.startswith("f") else [GAS, amount]
    return dict(p=[12, i, 1], b="test:machine", machine_epoch=i, **{key: [pair]}) | kwargs


class Balances(Game):
    def setUp(self):
        super().setUp()
        # Le bilan des machines fonctionne aussi dans une base sans réseau ME.
        self.data.pop("patterns_me")
        (self.directory / "patterns_me.json").unlink()
        self.svc = service.Service(self.reader)
        self.addCleanup(self.svc.close)
        self.history = self.svc.history
        self.history.folder.mkdir(parents=True)
        self.enterContext(patch.object(self.history, "start"))
        self.db = self.enterContext(closing(sqlite3.connect(self.history.path)))
        self.history.prepare(self.db)
        self.now = now_ms()

    def frame(self, seconds_ago, *machines, **changes):
        stamp = self.now - 1000 * seconds_ago
        base = self.data["base"]
        base.update(machines=list(machines), tronque=False)
        base.update(changes)
        for machine in machines:
            machine.setdefault("sample_ms", stamp)
        with instant(stamp):
            save(self.directory, self.data)
            if seconds_ago:
                self.history.capture(self.db)

    def report(self, **kw):
        q = options(**(dict(mode="buffers", item=GAS, seconds=600) | kw))
        with instant(self.now):
            return self.svc.call("history", q)

    def test_return_to_initial_level_keeps_both_movements_without_crediting_a_route(self):
        for age, source, sink in [(120, 100, 110), (60, 180, 95), (0, 100, 110)]:
            self.frame(age, station(1, "fo", source), station(2, "fi", sink))
        r = self.report()
        self.assertEqual(r["window"]["span_ms"], 120000)
        self.assertEqual(r["window"]["samples"], 3)
        rows = {x["side"]: x for x in r["observations"]}
        self.assertEqual((rows["output"]["min_in"], rows["output"]["min_out"]), (80, 80))
        self.assertEqual((rows["input"]["min_in"], rows["input"]["min_out"]), (15, 15))
        for row in rows.values():
            self.assertEqual(row["net_per_min"], 0)
            self.assertEqual(row["delta"], 0)
            self.assertIsNone(row["received_per_min"])
            self.assertIsNone(row["transfer_confirmed"])
        for key in (
            "produced_per_min",
            "consumed_per_min",
            "received_per_min",
            "unattributed_per_min",
        ):
            self.assertIsNone(r["flow"][key])

    def test_simultaneous_signs_isolate_an_inspection_without_asserting_a_fault(self):
        for age, first, second in [(60, 100, 500), (0, 170, 440)]:
            self.frame(
                age, station(1, "fo", first), station(2, "fi", second), station(3, "fi", 150)
            )
        r = self.report()
        check = r["flow"]["check"]
        self.assertEqual((check["output"], check["input"]), ([12, 1, 1], [12, 2, 1]))
        self.assertEqual((check["output_delta"], check["input_delta"]), (70, -60))
        self.assertEqual(check["confidence"], "possible")
        groups = {g["side"]: g for g in r["flow"]["groups"]}
        self.assertEqual(groups["input"]["buffers"], 2)
        self.assertEqual(groups["input"]["delta"], -60)
        self.assertEqual(groups["output"]["delta"], 70)
        local = self.report(position=[12, 1, 1])
        self.assertNotIn("check", local["flow"])
        self.assertEqual(len(local["observations"]), 1)
        with instant(self.now):
            p = self.svc.call("production", options(item=GAS, detail="detailed"))
        self.assertEqual(p["buffer_changes"]["flow"], r["flow"])
        self.assertIsNone(p["production_graph"]["measured_per_min"])

    def test_hatch_shared_by_controllers_counts_once_and_fluids_stay_separate(self):
        for age, n in [(60, 10), (0, 60)]:
            self.frame(
                age,
                station(1, "fo", n, f=1, parts=[[12, 3, 1]]),
                station(2, "fo", n, f=1, parts=[[12, 3, 1]]),
                station(3, "fl", n, b="gtceu:hv_output_hatch", ctrl=[[12, 1, 1], [12, 2, 1]]),
                station(4, "ei", 70 - n),
            )
        r = self.report()
        groups = {(g["unit"], g["side"]): g for g in r["flow"]["groups"]}
        self.assertEqual(len(groups), 2)
        self.assertEqual(groups["mB", "output"]["min_in"], 50)
        self.assertEqual(groups["item", "input"]["min_out"], 50)
        self.assertNotIn("check", r["flow"])
        self.assertEqual(r["flow"]["local_only"], 2)

    def test_partial_frame_and_changed_identity_end_the_common_window(self):
        for age, n in [(210, 10), (150, 500), (90, 150), (30, 200), (0, 240)]:
            self.frame(
                age, station(1, "fo", n, machine_epoch=3 if age == 90 else 1), tronque=age == 150
            )
        r = self.report()
        self.assertEqual(r["window"]["samples"], 2)
        self.assertEqual(r["window"]["break_reason"], "replacement")
        self.assertEqual(r["observations"][0]["net_per_min"], 80)
        self.assertTrue(r["flow"]["partial"])

    def test_no_interpolation_through_unavailable_tank_or_gap(self):
        for age, amount in [(600, 100), (300, 90), (0, 40)]:
            self.frame(age, station(1, "fi", amount))
        r = self.report()
        self.assertEqual(r["window"]["break_reason"], "gap")
        self.assertFalse(r["observations"])
        self.frame(30, station(1, "fi", 80), tronque=True)
        self.frame(0, station(1, "fi", 30))
        r = self.report()
        self.assertFalse(r["observations"])
        self.assertEqual(r["window"]["break_reason"], "incomplete")
        self.frame(20, station(1, "fi", 10))
        self.frame(10, station(1, "fi", 12, fi=[["", 0, 1000]]))
        self.frame(0, station(1, "fi", 30))
        self.assertFalse(self.report()["observations"])

    def test_explicit_zero_and_unlabelled_empty_are_different(self):
        self.frame(90, station(1, "fi", 90), station(2, "fi", 40))
        self.frame(0, station(1, "fi", 0), station(2, "fi", 0, fi=[["", 0, 1000]]))
        r = self.report()
        (row,) = r["observations"]
        self.assertEqual((row["delta"], row["min_out"], row["net_per_min"]), (-90, 90, -60))
        self.assertTrue(r["flow"]["partial"])
        self.assertEqual(r["excluded"]["missing_current"], 1)

    def test_no_signal_across_distinct_intervals_or_same_station(self):
        for age, n, m in [(90, 10, 140), (30, 40, 140), (0, 40, 100)]:
            self.frame(age, station(1, "fo", n), station(2, "fi", m))
        r = self.report()
        self.assertNotIn("check", r["flow"])
        self.assertEqual(sum(v["delta"] for v in r["observations"]), -10)
        self.frame(15, station(1, "fo", 30, fi=[[GAS, 80, 1000]]))
        self.frame(0, station(1, "fo", 60, fi=[[GAS, 50, 1000]]))
        r = self.report()
        self.assertEqual(len(r["flow"]["groups"]), 2)
        self.assertNotIn("check", r["flow"])

    def test_legacy_sample_and_no_identity_allow_only_endpoint_delta(self):
        for age, n in [(90, 100), (0, 50)]:
            self.frame(
                age, station(1, "fi", n, machine_epoch=None), station(2, "fo", n, sample_ms=None)
            )
        r = self.report()
        self.assertEqual(len(r["observations"]), 2)
        self.assertEqual(r["flow"]["local_only"], 2)
        self.assertFalse(r["flow"]["groups"])
        for row in r["observations"]:
            self.assertEqual(row["delta"], -50)
            for name in ("min_in", "min_out", "net_per_min"):
                self.assertIsNone(row[name])

    def test_overlapping_views_and_reused_identity_are_not_summed(self):
        for age, n in [(100, 10), (0, 20)]:
            self.frame(
                age,
                station(1, "fi", n, fl=[[GAS, n, 150]]),
                station(2, "fo", n),
                station(3, "fi", n, machine_epoch=2),
            )
        r = self.report()
        self.assertEqual(r["excluded"]["duplicate_identity"], 2)
        self.assertFalse(r["flow"]["groups"])
        self.assertEqual(r["flow"]["local_only"], 2)
        self.assertTrue(all(not row["grouped"] for row in r["observations"]))
        self.assertFalse(self.report(position=(12, 2, 1))["observations"])

    def test_skew_in_middle_scan_rules_out_grouping(self):
        for age, n in [(90, 40), (45, 60), (0, 80)]:
            stamp = self.now - age * 1000
            self.frame(
                age,
                station(1, "fo", n),
                station(2, "fi", 100 - n, sample_ms=stamp - (20000 if age == 45 else 0)),
            )
        r = self.report()
        self.assertEqual(r["window"]["sample_skew_ms"], 20000)
        self.assertFalse(r["flow"]["groups"])
        self.assertNotIn("check", r["flow"])
        self.assertEqual(r["excluded"]["skew"], 2)
        self.assertEqual([x["min_out"] for x in r["observations"]], [0, 40])

    def test_same_sample_twice_is_not_a_measurement(self):
        for age, n in [(30, 10), (0, 50)]:
            self.frame(age, station(1, "fi", n, sample_ms=self.now - 30000))
        r = self.report()
        self.assertFalse(r["observations"])
        self.assertEqual(r["excluded"]["time"], 1)

    def test_truncation_masking_and_conflict_do_not_reveal_old_positions(self):
        self.frame(60, station(1, "fi", 100), station(2, "fi", 300))
        self.frame(0, station(1, "fi", 20), tronque=True)
        r = self.report()
        self.assertFalse(r["observations"])
        self.assertEqual(r["flow"], {"partial": True, "coverage": "truncated"})
        self.frame(0, station(1, "fi", 20), masques=1)
        r = self.report()
        self.assertFalse(r["observations"])
        self.assertEqual(r["flow"], {"partial": True, "coverage": "unavailable"})
        self.frame(0, station(1, "fi", 20), masques=0, incomplets=[[12, 4]])
        r = self.report()
        self.assertTrue(r["flow"]["partial"])
        self.assertEqual([x["position"] for x in r["observations"]], [[12, 1, 1]])
        self.assertNotIn("missing_current", r["excluded"])
        self.update("monde", blocs=[dict(p=[12, 1, 1], b="test:replaced")])
        r = self.report()
        self.assertEqual(r["status"], "CONFLICT")
        self.assertFalse(r["observations"])

    def test_corrupt_or_duplicate_archive_stops_before_older_sample(self):
        self.frame(90, station(1, "fi", 100))
        self.frame(45, station(1, "fi", 80))
        self.frame(0, station(1, "fi", 60))
        sample = b'[[12,1,1],"test:machine",{"machine_epoch":1}]'
        for raw in (b"invalide", b"[" + sample + b"," + sample + b"]", None):
            with self.subTest(payload=raw), self.db:
                self.db.execute(
                    "UPDATE frames SET payload=? WHERE t=? AND kind='base'", (raw, self.now - 45000)
                )
                self.db.commit()
                r = self.report()
                self.assertFalse(r["observations"])
                self.assertEqual(r["window"]["break_reason"], "incomplete")

    def test_measurement_uses_local_sample_time_and_respects_the_requested_floor(self):
        self.frame(60, station(1, "fi", 120, sample_ms=self.now - 65000))
        self.frame(0, station(1, "fi", 10, sample_ms=self.now - 10000))
        r = self.report(seconds=65)
        self.assertEqual(r["window"]["requested_ms"], 65000)
        self.assertEqual(r["window"]["span_ms"], 60000)
        self.assertEqual(r["observations"][0]["net_per_min"], -120)
        r = self.report(seconds=60)
        self.assertFalse(r["observations"])
        self.assertEqual(r["excluded"]["time"], 1)

    def test_pagination_carries_all_groups_and_proves_every_step(self):
        fields = ("fi", "fo", "fl", "ei", "eo", "o")
        for age, n in [(90, 10), (60, 20), (30, 40), (0, 100)]:
            self.frame(
                age,
                *(
                    station(i + 1, fields[i % 6], n if i % 2 else 120 - n)
                    for i in reversed(range(36))
                ),
            )
        first = self.report(detail="summary")
        self.assertTrue(first["next_cursor"])
        page = first
        covered = []
        while True:
            self.assertEqual(page["window"]["samples"], 4)
            self.assertLessEqual(len(service.encode(page)), service.SIZES["summary"])
            self.assertEqual(page["flow"], first["flow"])
            self.assertEqual(len(page["flow"]["groups"]), 6)
            covered.extend(tuple(row["position"]) for row in page["observations"])
            if not page["next_cursor"]:
                break
            page = self.report(detail="summary", cursor=page["next_cursor"])
        self.assertEqual(len(covered), 36)
        self.assertEqual(len(set(covered)), 36)
        # Le solde n'a pas changé, mais la preuve repose sur un scan de moins.
        with self.db:
            self.db.execute("DELETE FROM frames WHERE t=? AND kind='base'", (self.now - 60000,))
        with self.assertRaisesRegex(Unavailable, "Page périmée"):
            self.report(detail="summary", cursor=first["next_cursor"])

    def test_bound_and_order_are_deterministic(self):
        for i in reversed(range(buffers.MAX_SCANS + 2)):
            self.frame(i * 15, station(1, "fi", 100 + i), station(2, "fo", 100 - i))
        r = self.report()
        self.assertEqual(r["window"]["samples"], buffers.MAX_SCANS)
        self.assertEqual(r["window"]["break_reason"], "limit")
        self.assertTrue(r["flow"]["partial"])
        self.assertEqual(r["observations"][0]["min_out"], buffers.MAX_SCANS - 1)
        self.frame(0, station(2, "fo", 100), station(1, "fi", 100))
        self.assertEqual(self.report()["observations"], r["observations"])
