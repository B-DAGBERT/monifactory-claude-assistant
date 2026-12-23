"""Reprise hors jeu. Données de test temporaires, aucune identité réelle."""

import sqlite3
from contextlib import closing, contextmanager
from unittest.mock import patch

from monifactory_assistant.mcp_server.service import Service
from monifactory_assistant.mcp_server.snapshots import now_ms
from tests.mcp_client import connection
from tests.test_mcp_server import DUST, Game, save
from tests.test_mcp_v2 import options
from tests.test_mcp_v3_networks_ae2 import grid


class Measurement(Game):
    def call(self, name, **kwargs):
        return Service(self.reader, history=False).call(name, options(**kwargs))

    def test_existing_stock_precedes_a_missing_journal(self):
        (self.directory / "filons_mod.json").unlink()
        r = self.call("mining", item=DUST, intent="obtain")
        self.assertEqual(r["first_check"], "stock")
        self.assertGreater(r["stock_alternatives"][DUST], 0)
        self.assertIsNone(r["nearest_seen"])
        self.assertFalse(r["observations"])
        self.assertEqual(r["status"], "PARTIAL")
        self.assertEqual(self.call("mining", item=DUST)["status"], "UNKNOWN")

    def test_exact_ore_and_dust_keep_their_own_ids(self):
        for item in (DUST, "gtceu:deepslate_diamond_ore", "gtceu:crushed_diamond_ore"):
            r = self.call("mining", item=item, intent="mine")
            self.assertEqual(r["first_check"], "scan")
            self.assertEqual(r["observations"][0]["material"], "diamond")
            self.assertIn(DUST, r["stock_alternatives"])
        self.assertFalse(self.call("mining", item="test:diamond_dust")["stock_alternatives"])

    def test_version_without_fields_is_not_job_proof(self):
        self.update("monde", v=16)
        self.update("base", version_serveur=16)
        self.data["patterns_me"] = dict(grid(), version_serveur=16)
        self.data["patterns_me"]["reseaux"][0]["cpus"][0]["sample_ms"] = now_ms()
        self.update("patterns_me", **dict(self.data["patterns_me"], t=now_ms()))
        r = self.call("game_status", detail="summary")
        self.assertEqual(r["readiness"]["server_16"], "reported")
        self.assertEqual(r["readiness"]["identified_jobs_seen"], 1)
        self.assertEqual(r["coverage"]["station_identities"], 0)
        self.assertIsNone(r["coverage"]["delivery_counters"])
        self.update("patterns_me", droits_indisponibles=True)
        self.assertIsNone(self.call("game_status")["readiness"]["identified_jobs_seen"])
        self.update("monde", v=12)
        self.assertEqual(self.call("game_status")["readiness"]["server_16"], "conflict")
        self.update("base", version_serveur=12)
        self.assertEqual(self.call("game_status")["readiness"]["server_16"], "older")
        (self.directory / "identite_monde.json").unlink()
        self.assertEqual(self.call("game_status")["readiness"]["server_16"], "unknown")


@contextmanager
def instant(t):
    with (
        patch("time.time_ns", return_value=t * 1000000),
        patch("time.time", return_value=t / 1000),
        patch("tests.test_mcp_server.now_ms", return_value=t),
    ):
        yield


class Timelines(Game):
    def setUp(self):
        super().setUp()
        self.svc = Service(self.reader)
        self.addCleanup(self.svc.close)
        self.h = self.svc.history
        self.h.folder.mkdir(parents=True)
        self.enterContext(patch.object(self.h, "start"))
        self.db = self.enterContext(closing(sqlite3.connect(self.h.path)))
        self.h.prepare(self.db)
        self.now = now_ms()
        self.m = self.data["monde"]["blocs"][0]["m"]
        self.m.update(s="WORKING", machine_epoch=11, ci=2)
        self.drawer = {"b": "functionalstorage:rubber_1", "p": [5, 60, 1], "o": [["test:chip", 0]]}
        self.data["monde"]["blocs"].append(self.drawer)

    def series(self, t, steps=21):
        for i in range(steps):
            with instant(t + 3000 * i):
                self.drawer["o"][0][1] = 12200 - 10 * i
                save(self.directory, self.data)
                self.h.capture(self.db)

    def test_shortages_single_pass_and_action_with_proof(self):
        self.series(self.now - 60000)
        with instant(self.now):
            r = self.svc.call("history", options(mode="shortages", seconds=60))
            self.assertEqual(len(r["observations"]), 1)
            row = r["observations"][0]
            self.assertEqual(row["position"], [5, 60, 1])
            self.assertEqual(row["minutes_to_empty"], 60)
            self.assertIsNone(row["usable"])
            audit = self.svc.call("audit", options(actions=10, detail="detailed"))
            a = next(a for a in audit["interventions"] if a["code"] == "stock_draw")
            self.assertEqual(a["constraint"]["net_per_min"], -200)
            self.assertIsNone(a["gain_confirmed"])
            self.assertEqual(a["source"], "history")
            self.assertEqual(a["observed_ms"], self.now)
            self.assertTrue(a["revision"])
            self.data["monde"]["blocs"].pop()
            save(self.directory, self.data)
            self.assertFalse(
                self.svc.call("history", options(mode="shortages", seconds=60))["observations"]
            )

    def test_kubejs_decimal_timestamp_matches_sqlite_integer_times(self):
        self.series(self.now - 60000)
        with instant(self.now):
            self.update("monde", v=16.0, t=float(self.now))
            for args in (dict(mode="shortages"), dict(position=[5, 60, 1])):
                result = self.svc.call("history", options(seconds=60, **args))
                row = result.get("forecasts", result["observations"])[0]
                self.assertEqual(row["net_per_min"], -200)
                self.assertEqual([p["balance"] for p in row["projections"]], [9000, 6000, 0])
                self.assertIs(type(row["window_ms"][-1]), int)
            for target in (None, "gtceu:iv_macerator"):
                audit = self.svc.call(
                    "audit", options(actions=10, detail="detailed", iv_target=target)
                )
                action = next(a for a in audit["interventions"] if a["code"] == "stock_draw")
                self.assertEqual(action["constraint"]["net_per_min"], -200)
            self.update("monde", t=self.now - 0.5)
            self.assertFalse(
                self.svc.call("history", options(mode="shortages", seconds=60))["observations"]
            )

    def test_uncaptured_receipt_invalidates_forecast_and_unstable_rate(self):
        self.series(self.now - 60000)
        with instant(self.now + 3000):
            self.drawer["o"][0][1] += 1500
            save(self.directory, self.data)
            for args in (dict(mode="shortages"), dict(position=[5, 60, 1])):
                r = self.svc.call("history", options(seconds=63, **args))
                self.assertFalse(r.get("forecasts", r["observations"]))

    def test_shortages_and_yesterday_explain_a_gap_despite_recent_stock(self):
        self.series(self.now - 60000)
        with self.db:
            self.db.execute(
                "DELETE FROM frames WHERE kind='monde' AND t IN (?,?)",
                (self.now - 12000, self.now - 9000),
            )
        with instant(self.now):
            for mode in ("shortages", "yesterday"):
                r = self.svc.call("history", options(mode=mode, seconds=60))
                self.assertFalse(r["observations"])
                self.assertEqual(r["window"]["gaps"], 1)
                self.assertEqual(r["window"]["largest_gap_ms"], 9000)
                self.assertIn("9 000 ms", r["summary"])
            audit = self.svc.call("audit", options(detail="detailed"))
            self.assertEqual(audit["local_shortages"]["gaps"], 1)
            self.assertNotIn("stock_draw", [a["code"] for a in audit["interventions"]])

    def test_yesterday_equal_windows_different_sessions_not_production(self):
        yesterday = self.now - 86400000
        self.series(yesterday - 60000)
        self.switch_session()
        self.m.update(s="IDLE", machine_epoch=45)
        self.series(self.now - 60000)
        with instant(self.now):
            r = self.svc.call("history", options(mode="yesterday", seconds=60))
            row = r["observations"][0]
            self.assertEqual(row["working_sample_delta_points"], -100)
            self.assertFalse(row["same_session"])
            self.assertIsNone(row["same_device_confirmed"])
            self.assertIsNone(row["production_delta"])
            self.assertEqual(row["current"]["last_ms"], self.now)
            self.assertEqual(row["previous"]["last_ms"], yesterday)
            summary = self.svc.call("history", options(position=[0, 60, 0], seconds=60))
            self.assertTrue(summary["window"]["yesterday_available"])
            self.assertEqual(len(summary["observations"]), 12)
            self.assertGreaterEqual(summary["window"]["first_ms"], self.now - 60000)
            self.assertNotIn("gtceu", repr(self.db.execute("SELECT * FROM activity").fetchall()))
            self.update("monde", droits_indisponibles=True)
            self.h.capture(self.db)
            self.assertFalse(self.db.execute("SELECT * FROM activity").fetchall())
            self.assertFalse(
                self.svc.call("history", options(mode="yesterday", seconds=60))["observations"]
            )

    def switch_session(self):
        value = "8" * 32
        self.data["identite_monde"]["session"] = value
        for key, d in self.data.items():
            if key != "identite_monde":
                d["session_monde"] = value

    def test_coverage_counter_reset_and_replacement_are_not_regressions(self):
        self.series(self.now - 86460000)
        self.m["machine_epoch"] = 13
        self.series(self.now - 60000)
        with instant(self.now):
            r = self.svc.call("history", options(mode="yesterday", seconds=60))
            self.assertIn("replacement", r["observations"][0]["checks"])
            self.assertIsNone(r["observations"][0]["working_sample_delta_points"])
            self.update("monde", blocs=[])
            self.assertFalse(
                self.svc.call("history", options(mode="yesterday", seconds=60))["observations"]
            )

    def test_out_of_order_cannot_hide_a_later_replenishment(self):
        self.series(self.now - 60000)
        with instant(self.now):
            self.update("monde", t=self.now - 3000)
            self.update("base", t=self.now - 3000)
            for args in (
                dict(position=[5, 60, 1]),
                dict(mode="shortages"),
                dict(mode="buffers", item="test:gas"),
            ):
                r = self.svc.call("history", options(seconds=60, **args))
                self.assertEqual(r["status"], "CONFLICT")
                self.assertFalse(r["observations"])

    def test_same_49_posts_permuted_cannot_change_the_selected_48(self):
        for i in range(1, 49):
            self.data["monde"]["blocs"].append(
                dict(p=[i, 60, 2], b="test:machine", m={"s": "IDLE"})
            )
        self.series(self.now - 86460000)
        self.data["monde"]["blocs"].reverse()
        self.series(self.now - 60000)
        with instant(self.now):
            r = self.svc.call("history", options(mode="yesterday", seconds=60))
            self.assertEqual(r["total"], 48)
            self.assertTrue(r["window"]["limit_reached"])
            self.assertTrue(
                self.svc.call("history", options(position=[0, 60, 0], seconds=60))["window"][
                    "yesterday_available"
                ]
            )

    def test_historical_ratio_is_not_a_validated_forecast(self):
        self.series(self.now - 9000, 3)
        with instant(self.now):
            save(self.directory, self.data)
            self.h.capture(self.db)
            r = self.svc.call("history", options(position=[5, 60, 1], seconds=60))
            line = r["stock_changes"][0]
            self.assertTrue(line["seconds_at_net_draw"])
            self.assertFalse(line["forecast_eligible"])
            self.assertFalse(r["forecasts"])

    def test_native_formation_is_boolean_and_invalidates_yesterday(self):
        self.m["f"] = True
        self.series(self.now - 86460000)
        self.m.update(s="IDLE", f=False)
        self.series(self.now - 60000)
        with instant(self.now):
            r = self.svc.call("history", options(mode="yesterday", seconds=60))
            self.assertIn("configuration", r["observations"][0]["checks"])
            self.assertIsNone(r["observations"][0]["working_sample_delta_points"])

    def test_bad_scan_in_a_six_second_interval_breaks_the_trend(self):
        self.series(self.now - 60000, 10)
        with instant(self.now - 30000):
            self.data["monde"]["tronque"] = True
            save(self.directory, self.data)
            self.h.capture(self.db)
        self.data["monde"]["tronque"] = False
        self.series(self.now - 27000, 10)
        with instant(self.now):
            self.assertFalse(
                self.svc.call("history", options(mode="shortages", seconds=60))["observations"]
            )

    def test_aggregate_cannot_cross_players_and_expires(self):
        self.series(self.now - 86460000)
        self.data["etat"]["joueur"] = "another"
        self.series(self.now - 60000)
        with instant(self.now):
            self.assertFalse(
                self.svc.call("history", options(mode="yesterday", seconds=60))["observations"]
            )
        with instant(self.now + 37 * 3600000):
            self.h.prepare(self.db)
            self.assertFalse(self.db.execute("SELECT * FROM activity").fetchall())

    def test_real_transport_rejects_mixed_modes(self):
        with connection(self.game) as c:
            for args in (
                dict(mode="shortages", position=[1, 1, 1]),
                dict(mode="yesterday", seconds=12),
                dict(mode="yesterday", item="test:a"),
                dict(
                    mode="shortages",
                    simulation=dict(usable=0, consumed_per_min=0, received_per_min=0, unit="item"),
                ),
            ):
                self.assertTrue(c.call("history", **args)["isError"])
            for mode in ("shortages", "yesterday"):
                self.assertFalse(c.call("history", mode=mode).get("isError"))


class Predictions(Game):
    def test_validation_on_unseen_receipts_gaps_and_replacements(self):
        from monifactory_assistant.mcp_server.forecast import Watch

        for interruption in ("", "gap", "replacement", "missing", "new_session"):
            with self.subTest(interruption):
                watch = Watch()
                now = now_ms()
                key = ((1, 2, 3), "test:storage", "test:chip")

                def sample(i, amount):
                    return {
                        "source": "monde",
                        "stock": {"test:chip": amount},
                        "observed_ms": now + 3000 * i,
                    }

                for i in range(-20, 1):
                    watch.observe("session", now + 3000 * i, {key: 13000 - 10 * i})
                watch.schedule(
                    now,
                    [
                        dict(
                            item=key[2],
                            position=key[0],
                            block=key[1],
                            start=13000,
                            net_per_min=-200,
                            window_ms=[now - 60000, now],
                            projections=[
                                dict(minutes=15, balance=10000),
                                dict(minutes=30, balance=7000),
                                dict(minutes=60, balance=1000),
                            ],
                        )
                    ],
                )
                outcomes = []
                for i in range(1, 1201):
                    if interruption == "gap" and i in (90, 91):
                        continue
                    k = (
                        (key[0], "test:replacement", key[2])
                        if interruption == "replacement" and i == 90
                        else key
                    )
                    data = (
                        {}
                        if interruption == "missing" and i == 90
                        else {
                            k: sample(i, 13000 - i * 10 + (500 if i >= 501 else 0))["stock"][
                                "test:chip"
                            ]
                        }
                    )
                    session = "other" if interruption == "new_session" and i == 90 else "session"
                    outcomes.extend(watch.observe(session, now + 3000 * i, data))
                if interruption:
                    self.assertFalse(outcomes)
                else:
                    self.assertEqual([x["minutes"] for x in outcomes], [15, 30, 60])
                    self.assertEqual([x["error"] for x in outcomes], [0, 500, 500])
                    self.assertEqual([x["actual"] for x in outcomes], [10000, 7500, 1500])
                    self.assertTrue(all(x["late_ms"] == 0 for x in outcomes))

    def test_validation_through_collector_loses_access_to_hidden_drawer(self):
        svc = Service(self.reader)
        self.addCleanup(svc.close)
        h = svc.history
        h.folder.mkdir(parents=True)
        now = now_ms()
        drawer = {"p": [5, 60, 1], "b": "functionalstorage:rubber_1", "o": [["test:chip", 0]]}
        self.data["monde"]["blocs"].append(drawer)
        with patch.object(h, "start"), closing(sqlite3.connect(h.path)) as db:
            h.prepare(db)
            for i in range(161):
                with instant(now + 6000 * i):
                    drawer["o"][0][1] = 12200 - 20 * i + (15 if i == 160 else 0)
                    save(self.directory, self.data)
                    h.capture(db)
            with instant(now + 960000):
                args = options(mode="validation", seconds=300, item="test:chip")
                result = svc.call("history", args)
                self.assertEqual(result["observations"][0]["error"], 15)
                self.assertEqual(result["observations"][0]["forecast"], 9000)
                self.assertEqual(result["score"]["15"]["mean_absolute_error"], 15)
                self.assertNotIn("30", result["score"])
                self.data["monde"]["blocs"].pop()
                save(self.directory, self.data)
                self.assertFalse(svc.call("history", args)["observations"])


class Buffers(Game):
    def test_compare_machine_buffers_on_one_pair_without_inferring_delivery(self):
        svc = Service(self.reader)
        self.addCleanup(svc.close)
        h = svc.history
        h.folder.mkdir(parents=True)
        now = now_ms()
        item = "test:gas"
        base = self.data["base"]
        emit, receive, replace, missing, solid = [
            dict(p=[12, i, 1], b="test:machine", s="WORKING", machine_epoch=i) for i in range(1, 6)
        ]
        for m in (emit, receive, replace, missing, solid):
            base["machines"].append(m)
        emit["fo"] = [[item, 100, 1000]]
        receive["fi"] = [[item, 300, 400], [item, 100, 200]]
        replace["fl"] = [[item, 500, 700]]
        missing["fi"] = [[item, 40, 200]]
        solid["ei"] = [[item, 5]]
        with patch.object(h, "start"), closing(sqlite3.connect(h.path)) as db:
            h.prepare(db)
            with instant(now - 180000):
                save(self.directory, self.data)
                h.capture(db)
            with instant(now):
                emit["fo"][0][1] = 200
                receive["fi"][0][1] = 200
                replace["machine_epoch"] += 1
                missing["fi"] = [["", 0, 200]]
                solid["ei"][0][1] = 10
                save(self.directory, self.data)
                r = svc.call("history", options(mode="buffers", item=item, seconds=300))
                rows = r["observations"]
                self.assertEqual(len(rows), 3)
                self.assertEqual(
                    sorted((v["unit"], v["delta"]) for v in rows),
                    [("item", 5), ("mB", -100), ("mB", 100)],
                )
                self.assertTrue(all(v["received_per_min"] is None for v in rows))
                self.assertEqual(r["window"]["span_ms"], 180000)
                self.assertIsNone(r["flow"]["unattributed_per_min"])
                self.assertEqual(r["excluded"]["replacement"], 1)
                self.update("monde", droits_indisponibles=True)
                self.assertFalse(
                    svc.call("history", options(mode="buffers", item=item, seconds=300))[
                        "observations"
                    ]
                )


class FirstMachine(Game):
    def test_allocation_hull_and_first_machine_use_same_wires_once(self):
        lines = [
            "gtceu:assembler | 2x test:wire => gtceu:iv_machine_hull | test:hull | 10t 2EU/t",
            "gtceu:assembler | gtceu:iv_machine_hull + 3x test:wire => gtceu:iv_probe | test:first | 10t 2EU/t",
        ]
        self.part["recettes"].extend(lines)
        self.manifest["nombre"] = len(self.part["recettes"])
        self.write()
        self.update("inventaire_joueur", inventaire={"test:wire": 3}, backpacks={})
        with connection(self.game) as c:
            args = dict(iv_target="gtceu:iv_probe", detail="detailed")
            r = c.call("audit", **args)["structuredContent"]["iv_project"]
            self.assertEqual(r["target"], args["iv_target"])
            self.assertEqual(r["gaps"], [{"item": "test:wire", "amount": 2, "unit": "item"}])
            self.assertEqual(r["selected_recipe"], "test:first")
            self.assertEqual([v["unit"] for v in r["direct_inputs"]], ["item", "item"])
            self.assertIsNone(r["first_craft_confirmed"])
            for kw in (dict(detail="normal"), dict(iv_target="test:wire")):
                self.assertTrue(c.call("audit", **(args | kw))["isError"])
            self.update(
                "inventaire_joueur", inventaire={"gtceu:iv_machine_hull": 1, "test:wire": 3}
            )
            r = c.call("audit", **args)["structuredContent"]["iv_project"]
            self.assertFalse(r["gaps"])
            self.assertIsNone(r["first_craft_confirmed"])
            r = c.call("audit", **dict(args, iv_target="gtceu:iv_unknown"))["structuredContent"][
                "iv_project"
            ]
            self.assertEqual(r["status"], "unknown_recipe")
            self.assertIsNone(r["gap_count"])


class Consistency(Game):
    def test_one_cpu_position_cannot_prove_two_jobs(self):
        from copy import deepcopy

        from monifactory_assistant.mcp_server import patterns
        from tests.test_mcp_recipes import CELL

        data = grid()
        cpu = deepcopy(data["reseaux"][0]["cpus"][0])
        cpu["cpu_epoch"] = 11
        cpu["job"]["job_epoch"] = 21
        data["reseaux"][1].update(grid_epoch=13, cpus=[cpu])
        for order in (data["reseaux"], list(reversed(data["reseaux"]))):
            report = patterns.query(None, dict(data, reseaux=order), CELL, {}, "normal")
            self.assertTrue(report["cpu_identity_conflict"])
            self.assertIsNone(report["cpus_matching"])
            self.assertTrue(all(g["cpu"]["matching_jobs"] is None for g in report["autocraft"]))

    def test_operating_point_cannot_exceed_the_proven_branch(self):
        from monifactory_assistant.mcp_server import capacity
        from tests.test_mcp_power import scenario_d

        data = scenario_d()
        data["machines"][2]["rc"].update(
            id="test:a", ii=[["test:a", 1]], oi=[["test:x", 1]], du=100
        )
        params = options(
            item="test:x",
            target_per_min=13,
            detail="detailed",
            supplies=[],
            max_additions=5,
            max_eut=None,
            horizon_minutes=None,
            stock_only=False,
            keep_tier=True,
        )
        for amps in (4, 32):
            data["types_tuyaux"][0]["a"] = amps
            r = capacity.analyse(self.reader.catalog(), data, {}, params, "test:world")[
                "simulation"
            ]
            if amps == 4:
                self.assertIn("branch", r["shortfalls"])
                self.assertIsNone(r["after_per_min"])
                self.assertNotIn("operating_point", r)
            else:
                self.assertEqual(r["operating_point"]["per_min"], 13)

    def test_graph_ignores_impossible_tanks_and_partial_outputs(self):
        for field, product, pair, flags in (
            ("fo", "of", ["test:gas", 500, 100], {}),
            ("eo", "oi", ["test:gas", 11], {"items_partial": True}),
        ):
            m = dict(
                p=[2, 10, 2],
                b="test:unit",
                s="WORKING",
                rc={
                    "id": "test:fill",
                    "ii": [["test:a", 1]],
                    product: [["test:gas", 1]],
                    "du": 100,
                    "eu": 10,
                },
                **flags,
            )
            m[field] = [pair]
            self.update("base", machines=[m], tuyaux=[])
            graph = Service(self.reader, history=False).call(
                "production", options(item="test:gas", detail="detailed")
            )["production_graph"]
            self.assertFalse(graph["buffers"])
            self.assertIsNone(graph["stages"][0]["output_buffers"]["test:gas"]["observed"])
