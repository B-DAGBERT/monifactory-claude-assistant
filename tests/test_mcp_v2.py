"""Contrats V2 sur trames fictives. Les producteurs de la partie ne sont jamais modifiés."""

import json
import sqlite3
from types import SimpleNamespace
from unittest.mock import patch

from monifactory_assistant.mcp_server import history, inspection, multiblocks, patterns, transport
from monifactory_assistant.mcp_server.service import Service
from monifactory_assistant.mcp_server.snapshots import Snapshot, Unavailable, now_ms
from monifactory_assistant.mcp_server.trends import period
from tests.test_mcp_recipes import CELL, pattern
from tests.test_mcp_server import Game, save


def options(**kwargs):
    # Ces tests portent sur les services, en aval de la validation SDK du client stdio.
    params = dict(
        limit=12,
        detail="normal",
        cursor=None,
        expected_proof=None,
        mode="target",
        position=None,
        search="",
        radius=24,
        item=None,
        quantity=1,
    )
    params.update(kwargs)
    if params.get("position"):
        params["position"] = tuple(params["position"])
    return SimpleNamespace(
        **params, model_dump=lambda exclude: {k: v for k, v in params.items() if k not in exclude}
    )


def generator(x, stored=990):
    return {
        "b": "gtceu:hv_combustion",
        "p": [x, 0, 6],
        "s": "WAITING",
        "r": "Insufficient Outputs: GTCEu Energy",
        "en": [stored, 1000, 0, 0, 512, 1],
        "rc": {"gen": 1, "id": "gtceu:generator/test"},
    }


class Diagnosis(Game):
    def call(self, name, **kwargs):
        return Service(self.reader, history=False).call(name, options(**kwargs))

    def test_waiting_output_without_base_is_an_observation(self):
        wait = generator(1)
        del wait["en"], wait["rc"]
        rows = [wait, dict(wait, p=[2, 0, 6], r="Insufficient Inputs: GTCEu Energy")]
        self.update("base", machines=rows, tuyaux=[])
        r = self.call("audit")
        self.assertEqual(r["issues_by_cause"], {"energy_input": 1})
        self.assertEqual(r["waiting_outputs"]["reserve_unknown"], 1)
        self.assertEqual(self.call("machines", mode="blocked")["total"], 1)
        self.assertEqual(inspection.advice(wait)[0]["priority"], "INFO")
        self.update("base", t=now_ms() - 500000)
        self.update(
            "monde", blocs=[{"p": wait["p"], "b": wait["b"], "m": {"r": wait["r"], "s": "WAITING"}}]
        )
        a = self.call("audit")
        self.assertEqual(a["coverage_scope"], "nearby")
        self.assertFalse(a["issues_by_cause"])
        self.assertEqual(a["waiting_outputs"]["near_full"], 0)
        self.assertEqual(a["status"], "PARTIAL")

    def test_iv_prefers_synthesis_unless_alternative_covered(self):
        self.part["recettes"].extend(
            [
                "gtceu:centrifuge | test:alloy => gtceu:tungsten_steel_dust | test:recover | 20t 4EU/t",
                "gtceu:mixer | test:steel + test:tungsten => 2x gtceu:tungsten_steel_dust | test:mix | 20t 4EU/t",
            ]
        )
        self.manifest["nombre"] = len(self.part["recettes"])
        self.write()
        index = Snapshot(self.reader).catalog()
        base = {
            "machines": [
                {"b": "gtceu:mv_" + b, "p": [x, 0, 0], "rt": ["gtceu:" + b], "t": 2}
                for x, b in enumerate(("mixer", "centrifuge"))
            ]
        }

        def route(stock):
            return inspection.iv_checks(index, base, stock)["checks"][0]["route"]

        self.assertEqual(route({}), "test:mix")
        self.assertEqual(route({"test:alloy": 1}), "test:recover")

    def test_i_demand_is_not_assumed(self):
        gens = [generator(x, 986 + x % 15) for x in range(54)]
        for m in gens[32:52]:
            m["b"] = "gtceu:hv_steam_turbine"
        for m in gens[-2:]:
            m["b"] = "gtceu:large_combustion_engine"
        self.update("base", machines=gens, tuyaux=[])
        r = self.call("audit")
        self.assertEqual(r["waiting_outputs"]["count"], 54)
        self.assertEqual(r["waiting_outputs"]["near_full"], 54)
        self.assertFalse(r["issues_by_cause"])
        self.assertEqual(self.call("machines", mode="blocked")["total"], 0)
        self.assertEqual(inspection.signal(generator(1, 100)), "energy_output")
        self.assertEqual(
            inspection.signal(dict(generator(4), reason_key="gtceu.recipe_logic.insufficient_out")),
            "energy_full",
        )
        self.assertEqual(
            inspection.signal(dict(generator(4), reason_key="gtceu.recipe_logic.insufficient_in")),
            "input",
        )
        self.assertEqual(
            inspection.signal(dict(generator(2), r="Insufficient Inputs: GTCEu Energy")),
            "energy_input",
        )
        self.assertEqual(inspection.signal(dict(generator(2), r="Energy")), "unclassified")
        self.assertEqual(inspection.signal(dict(generator(2), on=0)), "disabled")
        self.assertEqual(
            inspection.signal(dict(generator(2), r="Insufficient Outputs: Items")), "output"
        )
        self.assertEqual(inspection.signal(dict(generator(2), rc={})), "energy_output")
        self.assertEqual(
            inspection.signal(
                dict(
                    generator(2),
                    r="Texte libre",
                    reason_key="gtceu.recipe_logic.insufficient_out",
                    reason_capability="recipe.capability.eu.name",
                )
            ),
            "energy_full",
        )

    def test_health_is_scoped_and_sanitized(self):
        self.update("monde", v=12, erreurs=["Cannot find function m_43908_ private", "OBEY"])
        self.update("etat", version_script=23)
        r = self.call("game_status")
        self.assertEqual(r["compatibility"]["server"], 12)
        self.assertEqual(r["compatibility"]["status"], "legacy")
        self.assertIn("ingredient_api", r["collection_errors"]["monde"])
        self.assertNotIn("OBEY", json.dumps(r))
        self.update("monde", v=15, erreurs=[])
        for release in (90, 91, 92, 93):
            mod = f"1.0.0-shared.{release}"
            self.update("etat", version_script=24, version_mod=mod)
            compat = self.call("game_status")["compatibility"]
            self.assertEqual(compat["status"], "matched")
            self.assertIn(mod, compat["supported_mod"])
        self.update("etat", version_mod="1.0.0-shared.999")
        self.assertEqual(self.call("game_status")["compatibility"]["different"], ["mod"])
        self.update("monde", session_monde="a" * 32)
        r = self.call("game_status")
        self.assertIsNone(r["compatibility"]["server"])
        self.assertEqual(r["status"], "CONFLICT")

    def test_revocation_same_call_and_repeated_call(self):
        self.update("base", masques=1)
        s = Snapshot(self.reader)
        self.assertEqual(s.surveys(), ({}, {}))
        self.assertEqual(s.surveys(), ({}, {}))
        self.assertFalse(s.me())
        self.assertFalse(s.knowledge().select("storage"))
        self.update("base", masques=0)
        self.assertTrue(Snapshot(self.reader).surveys()[0])

    def test_mining_only_verified_current_dimension(self):
        r = self.call("mining", item="diamond")
        self.assertEqual(r["total"], 1)
        self.assertEqual(r["observations"][0]["remaining_at_scan"], 11)
        self.assertIsNone(r["observations"][0]["age_at_export_ms"])
        self.assertFalse(self.call("mining", item="graphite")["observations"])

    def test_machine_group_and_physical_evidence(self):
        m = self.data["base"]["machines"]
        next(a for a in m if a["p"] == [1, 60, 0]).update(s="WORKING")
        self.update("base", machines=m)
        r = self.call("machines", position=[0, 60, 0], item=CELL)
        self.assertEqual(r["peers"]["working"], 1)
        self.assertIn([1, 60, 0], r["peers"]["working_positions"])
        self.assertTrue(r["observations"][0]["candidates"])
        self.assertTrue(r["nearby_providers"])
        self.update("patterns_me", reseaux=[{"node_authorized": False}])
        self.assertNotIn("nearby_providers", self.call("machines", position=[0, 60, 0]))

    def test_structural_capacity_and_current_use(self):
        base = {
            "machines": [
                {
                    "p": [0, 1, 1],
                    "b": "gtceu:electric_blast_furnace",
                    "f": 1,
                    "parts": [[0, 1, 2]],
                    "s": "WORKING",
                    "rc": {"du": 10, "eu": 256, "par": 2},
                },
                {"p": [0, 1, 2], "b": "gtceu:ev_energy_input_hatch", "en": [0, 512, 2048, 2, 0, 0]},
            ]
        }
        r = multiblocks.query(base, None, "normal")["observations"][0]
        self.assertEqual(r["active_recipe_eut"], 256)
        self.assertEqual(r["nominal_load_pct"], 6.25)
        base["machines"][0].update(s="IDLE", parts_partial=True)
        r = multiblocks.query(base, None, "normal")["observations"][0]
        self.assertIsNone(r["active_recipe_eut"])
        self.assertNotIn("nominal_load_pct", r)

    def test_routes_report_missing_reciprocal_and_filter(self):
        base = {
            "types_tuyaux": [{"b": "gtceu:tin_item_pipe", "k": "i"}],
            "tuyaux": [[0, 0, 0, 0, 32], [1, 0, 0, 0, 32]],
            "machines": [{"p": [2, 0, 0], "b": "test:port"}],
        }

        def q():
            return transport.query(base, (0, 0, 0), "item", CELL, 8, "normal")

        self.assertEqual(q()["interruptions"][0]["reason"], "non_reciprocal")
        base["tuyaux"][1][4] = 48
        self.assertEqual(len(q()["observations"]), 1)
        base["covers_tuyaux"] = [
            {
                "p": [1, 0, 0],
                "cv": [
                    {
                        "i": "test:filter",
                        "f": "east",
                        "rule": {
                            "kind": "item",
                            "ids": [CELL],
                            "ignore_nbt": True,
                            "blacklist": True,
                        },
                    }
                ],
            }
        ]
        self.assertEqual(q()["interruptions"][0]["reason"], "cover_denied")
        self.assertFalse(q()["observations"])

    def test_same_grid_duplicates_and_empty_inputs(self):
        d = self.data["patterns_me"]
        d["patterns"][0]["i"][0][2] = 0
        d["patterns"].extend([pattern(), pattern(provider=1)])
        d["t"] = now_ms()
        r = patterns.query(self.index, d, CELL, self.data["base"], "normal")
        self.assertEqual(r["redundant_on_grid"], 1)
        self.assertTrue(any("possible_input_shortage" in a["warnings"] for a in r["observations"]))
        self.assertTrue(any(p.get("adjacent") for a in r["observations"] for p in a["providers"]))
        d["patterns"] = d["patterns"][:1]
        self.assertEqual(patterns.query(self.index, d, CELL, {}, "normal")["redundant_on_grid"], 0)


class InstalledLines(Game):
    def test_dimension_icon_is_not_fuel(self):
        from monifactory_assistant.mcp_server import recipes, throughput

        self.part["recettes"].extend(
            [
                "gtceu:gas_collector | telepastries:custom_cake => 10000x test:air | test:gas | 200t 16EU/t",
                "gtceu:mixer | telepastries:custom_cake => test:food | test:eat | 200t 16EU/t",
            ]
        )
        self.manifest["nombre"] = len(self.part["recettes"])
        self.write()
        index = Snapshot(self.reader).catalog()

        def row(item):
            return recipes.query(index, item, 1, "stock", {}, {}, "normal")["observations"][0]

        self.assertFalse(row("test:air")["inputs"])
        self.assertIn("dimension", row("test:air")["conditions_unverified"])
        self.assertEqual(row("test:food")["missing_inputs"], 1)
        for data in ({}, {"of": [["test:air", 10000]]}):
            self.assertIsNone(throughput._cycle(index, {"id": "test:gas", "du": 200, **data}))

    def setUp(self):
        super().setUp()
        # Four independently sized steps, including two with the same machine ID.
        steps = [
            ("mill", 4, 100, "test:ore", "test:crushed"),
            ("wash", 4, 50, "test:crushed", "test:pure"),
            ("heat", 8, 100, "test:pure", "test:refined"),
            ("mill", 8, 100, "test:refined", "test:dust"),
        ]
        machines = []
        for i, (machine, n, ticks, feed, out) in enumerate(steps):
            fluid = " + 100x test:water" if i == 1 else ""
            self.part["recettes"].append(
                f"gtceu:{machine} | {feed}{fluid} => {'2x ' if not i else ''}{out} | test:line{i} | 400t 2EU/t"
            )
            for x in range(n):
                machines.append(
                    {
                        "b": "test:" + machine,
                        "p": [x, 0, i],
                        "s": "WORKING",
                        "ei": [[feed, 1]],
                        "rc": {"du": ticks, "id": f"test:line{i}", "eu": 32},
                    }
                )
        self.part["details"]["test:line1"] = {"fluids": ["test:water"]}
        self.manifest["nombre"] = len(self.part["recettes"])
        self.write()
        self.machines = machines
        self.update("base", machines=machines, tuyaux=[])

    def report(self):
        return Service(self.reader, history=False).call(
            "production", options(item="test:dust", detail="detailed")
        )

    def test_m_balanced(self):
        line = self.report()["installed_line"]
        self.assertEqual([r["stations"] for r in line["stages"]], [4, 4, 8, 8])
        self.assertEqual(line["nominal_per_min"], 96)
        self.assertEqual(line["demand_per_min"], {"test:ore": 48, "test:water": 9600})
        self.assertEqual(line["extra_station_gain_per_min"], 0)
        self.assertEqual(len(line["limiting_recipes"]), 4)
        self.assertIsNone(line["measured_per_min"])

    def test_support_is_not_a_fifth_serial_stage(self):
        self.machines.append(
            {
                "p": [11, 0, 9],
                "b": "test:water",
                "s": "WORKING",
                "rc": {
                    "id": "test:distill",
                    "du": 40,
                    "if": [["minecraft:water", 500]],
                    "of": [["test:water", 520]],
                },
            }
        )
        self.update("base", machines=self.machines)
        line = self.report()["installed_line"]
        self.assertEqual(len(line["stages"]), 4)
        self.assertEqual(line["support_capacity_per_min"], {"test:water": 15600})
        self.assertEqual(line["nominal_per_min"], 96)
        self.machines[-1]["rc"]["of"][0][1] = 100
        self.update("base", machines=self.machines)
        line = self.report()["installed_line"]
        self.assertEqual(line["limiting_supplies"], ["test:water"])
        self.assertEqual(line["nominal_per_min"], 30)

    def test_m_limit_and_disabled(self):
        self.machines.pop(4)
        self.update("base", machines=self.machines)
        line = self.report()["installed_line"]
        self.assertEqual(line["nominal_per_min"], 72)
        self.assertEqual(line["extra_station_gain_per_min"], 24)
        self.assertEqual(line["limiting_recipes"], ["test:line1"])
        for m in self.machines:
            m.update(s="IDLE")
        self.update("base", machines=self.machines)
        self.assertNotIn("installed_line", self.report())

    def test_no_emulated_parallel_or_guaranteed_random_output(self):
        for m in self.machines:
            m["rc"]["par"] = 4
        self.update("base", machines=self.machines)
        self.assertNotIn("installed_line", self.report())
        self.assertNotIn(
            "installed_line",
            Service(self.reader, history=False).call("production", options(item="test:random")),
        )


class Timeline(Game):
    def test_short_samples_and_long_gap(self):
        rows = [
            {
                "observed_ms": t,
                "state": state,
                "stored_eu": val,
                "capacity_eu": 1000,
                "ci": ci,
                "source": "monde",
            }
            for t, state, val, ci in [
                (0, "WORKING", 900, 1),
                (3000, "WAITING", 800, 1),
                (6000, "WAITING", 700, 1),
                (9000, "WORKING", 600, 2),
                (100000, "WAITING", 500, 2),
            ]
        ]
        a = period(rows, 0, 100000)
        self.assertEqual(a["estimated_wait_ms"], 3000)
        self.assertEqual(a["known_wait_ms"], 0)
        self.assertEqual(a["unobserved_ms"], 91000)
        self.assertEqual(a["stops_seen"], 1)
        self.assertEqual(a["working_samples"], 2)
        self.assertEqual(a["stored_delta_eu"], -400)
        self.assertEqual(a["configuration_changes"], 1)
        self.assertNotIn("net_eu_per_second", a)
        self.assertEqual(period([], 0, 100000)["unobserved_ms"], 100000)

    def test_visible_storage_only(self):
        h = history.History(self.directory, self.game)
        h.folder.mkdir(parents=True)
        self.data["monde"]["blocs"].append(
            {"b": "functionalstorage:rubber_1", "p": [5, 60, 1], "o": [["test:dust", 130]]}
        )
        with sqlite3.connect(h.path) as db:
            h.prepare(db)
            initial = now_ms()
            with patch("tests.test_mcp_server.now_ms", return_value=initial):
                save(self.directory, self.data)
            h.capture(db)
            second = initial + 3000
            self.data["monde"]["blocs"][-1]["o"][0][1] = 100
            with (
                patch("time.time", return_value=second / 1000),
                patch("tests.test_mcp_server.now_ms", return_value=second),
                patch("monifactory_assistant.mcp_server.snapshots.now_ms", return_value=second),
            ):
                save(self.directory, self.data)
                h.capture(db)
                r = h.query(Snapshot(self.reader), (5, 60, 1), 60, "normal")
                self.assertEqual(r["stock_changes"][0]["net"], -30)
                self.assertEqual(r["stock_changes"][0]["net_per_min"], -600)
                self.assertEqual(r["stock_changes"][0]["seconds_at_net_draw"], 10)
                self.data["monde"]["blocs"].pop()
                save(self.directory, self.data)
                with self.assertRaises(Unavailable):
                    h.query(Snapshot(self.reader), (5, 60, 1), 60, "normal")
        db.close()


class CPUComparison(Game):
    def test_idle_active_and_stagnation(self):
        h = history.History(self.directory, self.game)
        h.folder.mkdir(parents=True)
        initial = now_ms()

        def cpu(timestamp, progress):
            return {
                "p": [0, 60, 8],
                "busy": True,
                "active": True,
                "sample_ms": timestamp,
                "job": {
                    "id": CELL,
                    "amount": 3,
                    "progress": progress,
                    "total": 30,
                    "elapsed_ms": timestamp - initial + 1000,
                },
            }

        grid = self.data["patterns_me"]["reseaux"][0]
        grid["cpus"] = [cpu(initial, 9)]
        self.data["patterns_me"]["reseaux"][1]["cpus"] = []
        save(self.directory, self.data)
        with sqlite3.connect(h.path) as db:
            h.prepare(db)
            h.capture(db)
            second = initial + 300000
            with (
                patch("time.time", return_value=second / 1000),
                patch("tests.test_mcp_server.now_ms", return_value=second),
                patch("monifactory_assistant.mcp_server.snapshots.now_ms", return_value=second),
            ):
                for progress, expected in [(9, "unchanged_samples"), (10, "advanced")]:
                    grid["cpus"] = [cpu(second, progress)]
                    save(self.directory, self.data)
                    s = Snapshot(self.reader)
                    r = patterns.query(self.index, s.me(), CELL, {}, "normal")
                    h.compare_jobs(s, r)
                    self.assertEqual(r["crafting_cpus"][0]["trend"]["status"], expected)
                grid["node_authorized"] = False
                save(self.directory, self.data)
                s = Snapshot(self.reader)
                r = patterns.query(self.index, s.me(), CELL, {}, "normal")
                h.compare_jobs(s, r)
                self.assertNotIn("crafting_cpus", r)
        db.close()


class Telemetry(Game):
    def test_o_all_tools_without_authority(self):
        for fault in (
            "session_monde",
            "dimension",
            "monde_actif",
            "joueur",
            "dropped",
            "old",
            "missing",
            "mask",
        ):
            with self.subTest(fault=fault):
                save(self.directory, self.data)
                if fault == "dropped":
                    self.update("identite_monde", session="d" * 32)
                else:
                    for name in ("monde", "base", "patterns_me"):
                        if fault == "old":
                            self.update(name, t=now_ms() - 400000)
                        elif fault == "missing":
                            (self.directory / (name + ".json")).unlink()
                        elif fault == "mask":
                            self.update(name, masques=1)
                        else:
                            self.update(name, **{fault: "other"})
                s = Snapshot(self.reader)
                self.assertEqual(s.surveys(), ({}, {}))
                self.assertFalse(s.me())
                if s.scope:
                    self.assertFalse(s.knowledge().select("storage"))
                for name, args in [
                    ("machines", {"mode": "blocked"}),
                    ("audit", {}),
                    ("power", {"simulation": None}),
                    ("multiblocks", {"simulation": None}),
                    ("patterns", {}),
                    ("transport", {"position": [0, 60, 0], "kind": "item", "depth": 12}),
                ]:
                    r = Service(self.reader, history=False).call(name, options(**args))
                    self.assertFalse(r["observations"], name)
                    self.assertNotIn("waiting_outputs", r)
                service = Service(self.reader, history=False)
                r = service.call("game_status", options())
                self.assertFalse((r.get("coverage") or {}).get("machines"))
                for name, args in [
                    ("stock", {"item": "gtceu:diamond_dust", "source": "container"}),
                    ("history", {"position": [0, 60, 0], "seconds": 300}),
                ]:
                    self.assertFalse(service.call(name, options(**args))["observations"])
                recipe = service.call("recipes", options(item=CELL, sort="stock"))
                self.assertTrue(recipe["observations"])
                self.assertFalse(any(row["machines_seen"] for row in recipe["observations"]))
                plan = service.call("production", options(item=CELL))
                self.assertFalse(plan.get("installed_line"))
                journal = service.call("mining", options(item="diamond"))
                if fault == "dropped":
                    self.assertFalse(journal["observations"])
                else:
                    # Les scans indépendants du bon monde restent consultables.
                    self.assertTrue(journal["observations"])

    def test_o_snapshot_not_replaced_by_reader_cache(self):
        previous = Snapshot(self.reader)
        previous.surveys()
        self.update("base", machines=[])
        current = Snapshot(self.reader)
        current.surveys()
        with self.assertRaises(Unavailable):
            previous.verify()
        current.verify()

    def test_o_aggregate_proof_and_partial_network(self):
        self.update("patterns_me", t=now_ms() - 400000)
        self.update("base", machines=[generator(7)], tuyaux=[])
        service = Service(self.reader, history=False)
        r = service.call("audit", options())
        self.assertEqual(r["status"], "PARTIAL")
        self.update("base", machines=[generator(7), generator(8)])
        with self.assertRaises(Unavailable):
            service.call("audit", options(expected_proof=r["proof"]))

    def test_o_version_and_expiry_rechecked(self):
        self.update("monde", v=15)
        self.update("base", version_serveur=14)
        s = Snapshot(self.reader)
        self.assertEqual(inspection.player(s)["compatibility"]["status"], "conflict")
        self.update("base", version_serveur=15)
        self.update("monde", t=now_ms() - 14800)
        s = Snapshot(self.reader)
        s.surveys()
        with patch(
            "monifactory_assistant.mcp_server.snapshots.now_ms", return_value=now_ms() + 400
        ):
            with self.assertRaises(Unavailable):
                s.verify()


class UnitBoundary(Game):
    def test_numeric_native_quantities_and_output_identity(self):
        from monifactory_assistant.mcp_server.throughput import installed_lines

        first = {
            "b": "test:mill",
            "s": "WORKING",
            "p": [0, 0, 0],
            "rc": {
                "id": "test:a",
                "ii": [["test:ore", 1.0]],
                "oi": [["test:crushed", 1.0]],
                "du": 100.0,
            },
        }
        other = {**first, "p": [0, 0, 1], "rc": dict(first["rc"], oi=[["test:unrelated", 1]])}
        last = {
            "b": "test:heat",
            "s": "WORKING",
            "p": [0, 1, 1],
            "rc": {"id": "test:b", "ii": [["test:crushed", 1]], "oi": [["test:dust", 1]], "du": 20},
        }
        line = installed_lines(self.index, [first, other, last], {}, "test:dust")
        self.assertEqual(line["nominal_per_min"], 12)
        last["rc"]["if"] = last["rc"].pop("ii")
        self.assertFalse(installed_lines(self.index, [first, last], {}, "test:dust"))

    def test_o_folded_grid_unknown_and_replacement(self):
        self.update(
            "patterns_me", reseaux=[{"node_authorized": True, "stock_ambigu": ["test:part"]}]
        )
        r = patterns.query(self.index, Snapshot(self.reader).me(), CELL, {}, "normal")
        self.assertTrue(all(i["seen_at_capture"] is None for i in r["observations"][0]["inputs"]))


class RevocationOrder(Game):
    def test_grid_refusal_does_not_change_physical_rights(self):
        from monifactory_assistant.mcp_server import stock
        from tests.test_mcp_recipes import DUST

        self.update("patterns_me", masques=1)
        s = Snapshot(self.reader)
        self.assertEqual([stock.indicative(s).get(DUST) for _ in range(2)], [3328, 3328])
        self.assertFalse(s.me())
        self.update("monde", droits_indisponibles=True)
        s = Snapshot(self.reader)
        self.assertEqual([stock.indicative(s).get(DUST) for _ in range(2)], [10, 10])
