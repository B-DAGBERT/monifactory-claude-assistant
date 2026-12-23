"""Vérification prospective sur un tiroir fictif. Le temps simulé reste local aux tests."""

import sqlite3
from contextlib import closing
from unittest.mock import patch

from monifactory_assistant.mcp_server import forecast, service
from monifactory_assistant.mcp_server.snapshots import now_ms
from tests.test_mcp_server import Game, save
from tests.test_mcp_v2 import options
from tests.test_mcp_v3_reprise import instant

ITEM = "test:chip"
POS = [5, 60, 1]


class Validation(Game):
    def setUp(self):
        super().setUp()
        self.svc = service.Service(self.reader)
        self.addCleanup(self.svc.close)
        self.h = self.svc.history
        self.h.folder.mkdir(parents=True)
        self.enterContext(patch.object(self.h, "start"))
        self.db = self.enterContext(closing(sqlite3.connect(self.h.path)))
        self.h.prepare(self.db)
        self.start = now_ms()
        self.drawer = {"p": POS, "b": "functionalstorage:rubber_1", "o": [[ITEM, 1]]}
        self.data["monde"]["blocs"].append(self.drawer)

    def capture(self, i, amount):
        self.now = self.start + 6000 * i
        self.drawer["o"] = [[ITEM, amount]]
        with instant(self.now):
            save(self.directory, self.data)
            self.h.capture(self.db)

    def report(self, **kw):
        args = dict(mode="validation", seconds=3600, item=ITEM)
        with instant(self.now):
            return self.svc.call("history", options(**(args | kw)))

    def test_deadlines_are_conditional_on_the_current_storage_and_collector(self):
        self.capture(0, 12200)
        r = self.report()
        self.assertEqual(r["tracking"]["state"], "collecting")
        self.assertFalse(r["score"])
        for i in range(1, 11):
            self.capture(i, 12200 - i * 20)
        r = self.report()
        self.assertEqual(r["tracking"]["state"], "pending")
        for horizon in (15, 30, 60):
            due = r["tracking"]["horizons"][str(horizon)]
            self.assertEqual(due, {"pending": 1, "next_due_ms": self.now + horizon * 60000})
        self.assertEqual(r["tracking"]["next_due_ms"], self.now + 900000)
        self.assertFalse(r["observations"])
        for kw in (dict(item="test:other"), dict(position=[5, 60, 2])):
            self.assertEqual(self.report(**kw)["tracking"], {"state": "no_visible_stock"})
        with patch.object(self.h, "watch", forecast.Watch()):
            self.assertEqual(self.report()["tracking"], {"state": "unknown_collector"})
        with instant(self.now):
            self.update("monde", droits_indisponibles=True)
        self.assertEqual(self.report()["tracking"], {"state": "unavailable"})

    def test_two_visible_drawers_are_filtered_before_summarizing_pending_checks(self):
        extra = {"p": [6, 60, 1], "b": self.drawer["b"]}
        self.data["monde"]["blocs"].append(extra)
        for i in range(11):
            extra["o"] = [[ITEM, 8000 - 10 * i]]
            self.capture(i, 12200 - i * 20)
        both = self.report()["tracking"]["horizons"]
        self.assertTrue(all(v["pending"] == 2 for v in both.values()))
        own = self.report(position=POS)["tracking"]["horizons"]
        self.assertTrue(all(v["pending"] == 1 for v in own.values()))
        self.data["monde"]["blocs"].remove(extra)
        self.capture(11, 11980)
        self.assertEqual(self.report()["tracking"]["horizons"], own)
        self.assertEqual(
            self.report(position=extra["p"])["tracking"], {"state": "no_visible_stock"}
        )

    def test_incomplete_capture_and_missing_samples_hide_deadlines(self):
        for i in range(11):
            self.capture(i, 12200 - i * 20)
        for lag, expected in ((3000, "awaiting_capture"), (9000, "interrupted")):
            self.now = self.start + 60000 + lag
            with instant(self.now):
                save(self.directory, self.data)
            self.assertEqual(self.report()["tracking"], {"state": expected})

    def test_gap_cancels_pending_and_a_flat_stock_schedules_nothing(self):
        for i in range(11):
            self.capture(i, 12200 - i * 20)
        self.capture(12, 11800)
        r = self.report()
        self.assertEqual(r["tracking"]["state"], "interrupted")
        self.assertNotIn("next_due_ms", r["tracking"])
        for i in range(13, 23):
            self.capture(i, 11800)
        r = self.report()
        self.assertEqual(r["tracking"]["state"], "no_projection")
        self.assertFalse(r["score"])
        self.assertEqual(r["tracking"]["next_attempt_ms"], self.now + 60000)

    def test_projected_zero_with_replenishment_is_a_miss_not_a_shortage(self):
        for i in range(161):
            self.capture(i, 3200 - 20 * i + (500 if i >= 100 else 0))
        r = self.report()
        self.assertEqual(r["observations"][0]["forecast"], 0)
        self.assertEqual(r["observations"][0]["actual"], 500)
        score = r["score"]["15"]
        self.assertEqual(score["n"], 1)
        self.assertEqual(score["mean_absolute_error"], 500)
        self.assertEqual(score["predicted_empty"], 1)
        self.assertEqual(score["positive_after_predicted_empty"], 1)
        self.assertIsNone(self.report(item=None)["score"])
        with patch.object(self.h, "watch", forecast.Watch()):
            other = self.report()
            self.assertEqual(other["tracking"], {"state": "unknown_collector"})
            self.assertEqual(other["score"]["15"], score)
        self.capture(161, 0)
        r = self.report()
        self.assertFalse(r["observations"])
        self.assertFalse(r["score"])
        self.assertEqual(r["tracking"], {"state": "no_visible_stock"})
        self.capture(162, 100)
        self.assertNotIn("next_due_ms", self.report()["tracking"])

    def test_all_horizons_and_overlapping_samples_only_use_future_endpoints(self):
        for i in range(611):
            self.capture(i, 13200 - 20 * i + (500 if i >= 200 else 0))
        r = self.report(detail="summary")
        self.assertEqual(set(r["score"]), {"15", "30", "60"})
        self.assertEqual(r["score"]["60"]["n"], 1)
        self.assertEqual(r["score"]["60"]["mean_error"], 500)
        self.assertEqual(r["score"]["60"]["max_absolute_error"], 500)
        self.assertGreater(r["score"]["30"]["n"], 1)
        self.assertGreater(r["score"]["15"]["n"], r["score"]["30"]["n"])
        self.assertLessEqual(len(service.encode(r)), service.SIZES["summary"])
        self.assertEqual(r["tracking"]["state"], "pending")
        recent = self.report(seconds=20)
        self.assertTrue(all(v["n"] == 1 for v in recent["score"].values()))
        for row in recent["observations"]:
            self.assertEqual(row["observed_ms"] - row["predicted_ms"], row["minutes"] * 60000)
