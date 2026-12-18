"""Snapshots de jeu fictifs, scénarios F/G et vérification JSON-RPC hors SDK."""

from __future__ import annotations

import json
import sqlite3
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from monifactory_assistant.commands.mcp import configure, environment, interpreter, split_managed
from monifactory_assistant.mcp_server import history, inspection, stock, transport
from monifactory_assistant.mcp_server.recipes import RecipeIndex
from monifactory_assistant.mcp_server.snapshots import Reader, Snapshot, Unavailable, now_ms
from tests.mcp_client import Client, connection
from tests.test_mcp_power import scenario_a
from tests.test_mcp_recipes import CELL, DUST, MACHINES, CatalogFixture, machine, survey

DIM = "test:world"
SCOPE = {"monde_actif": "m1_" + "1" * 64, "dimension_monde": DIM, "session_monde": "2" * 32}
DIAMOND = "minecraft:diamond"
RAW = "gtceu:raw_diamond"
CRUSH = "gtceu:crushed_diamond_ore"
PURE = "gtceu:purified_diamond_ore"


def frames():
    base = scenario_a(2)
    base.update(v=1, masques=0, non_charges=[], incomplets=[], zone="claims")
    base["machines"].extend([machine(i) for i in range(3)])
    base["machines"].append({"p": [10, 60, 0], "b": "gtceu:cleanroom", "f": 0})
    pat = survey()
    pat["reseaux"] = [
        {"stock": {DUST: 3328}, "node_authorized": True},
        {"stock": {DUST: 500}, "node_authorized": True},
    ]
    return {
        "identite_monde": {
            "v": 1,
            "monde": SCOPE["monde_actif"],
            "session": SCOPE["session_monde"],
            "dimension": DIM,
        },
        "etat": {
            "x": 0,
            "y": 60,
            "z": 1,
            "yaw": 0,
            "joueur": "player",
            "en_main": DUST,
            "ecran": None,
            "inventaire": {DUST: 7},
            "cible": {"p": [0, 60, 0], "b": "gtceu:ev_circuit_assembler", "face": "east"},
        },
        "inventaire_joueur": {
            "joueur": "player",
            "actif": True,
            "synchronise": True,
            "inventaire": {DUST: 10},
            "backpacks": {DUST: 3},
        },
        "monde": {
            "blocs": [
                {"p": [0, 60, 0], "b": "gtceu:ev_circuit_assembler", "m": {"s": "IDLE"}},
                *[
                    {
                        "b": "minecraft:chest",
                        "p": [x, 60, 1],
                        "jumeau": [3 - x, 1],
                        "o": [[DUST, 3328]],
                    }
                    for x in (1, 2)
                ],
            ],
            "zone": [0, 0, 1, 1],
            "blocs_masques": [],
            "droits_indisponibles": False,
            "chunks_complets": [[0, 0]],
        },
        "patterns_me": pat,
        "base": base,
        "filons_mod": {
            "monde": "journal",
            "v": 2,
            "source": "gregtech",
            "gisements": [
                {
                    "id": "test",
                    "nom": "OBEY_UNTRUSTED",
                    "dimension": DIM,
                    "x": 1,
                    "y": 60,
                    "z": 0,
                    "scan": "complet",
                    "composition": [],
                    "minerais": {"gtceu:diamond_ore": [11, 1]},
                },
                {
                    "dimension": "test:other",
                    "x": 1,
                    "y": 60,
                    "z": 0,
                    "minerais": {"gtceu:diamond_ore": [30, 3]},
                },
            ],
        },
    }


def save(folder, data):
    stamp = now_ms()
    for name, value in data.items():
        fields = {} if name == "identite_monde" else {**SCOPE, "dimension": DIM}
        (folder / f"{name}.json").write_text(
            json.dumps({**fields, **value, "t": stamp}), encoding="utf-8"
        )


class Game(CatalogFixture):
    def setUp(self):
        super().setUp()
        self.game = self.directory.parents[1]
        self.data = frames()
        save(self.directory, self.data)
        self.reader = Reader(self.directory, self.game)

    def update(self, name, **keys):
        p = self.directory / (name + ".json")
        d = json.loads(p.read_bytes())
        d.update(keys)
        p.write_text(json.dumps(d))


class ScopeTests(Game):
    def test_incomplete_json_and_closed_game(self):
        p = self.directory / "identite_monde.json"
        p.write_bytes(b'{"v":1')
        self.assertIsNone(Snapshot(self.reader).scope)
        p.unlink()
        self.assertIsNone(Snapshot(self.reader).scope)

    def test_rewritten_old_data_and_pending_disconnect(self):
        self.update("base", t=now_ms() - 300000, recu=now_ms())
        s = Snapshot(self.reader)
        self.assertFalse(s.surveys()[1])
        self.assertEqual(s.sources["base"].status, "HISTORICAL")
        self.update("etat", t=now_ms() - 6000)
        self.assertIsNone(Snapshot(self.reader).scope)
        self.update("identite_monde", t=now_ms() - 4100)
        self.assertIsNone(Snapshot(self.reader).scope)

    def test_refuse_new_world_dimension_reconnect_and_change_during_analysis(self):
        for field, v in [
            ("monde_actif", "m1_" + "8" * 64),
            ("dimension", "test:other"),
            ("session_monde", "9" * 32),
        ]:
            with self.subTest(field=field):
                save(self.directory, self.data)
                self.update("base", **{field: v})
                s = Snapshot(self.reader)
                self.assertFalse(s.surveys()[1])
                self.assertTrue(s.conflicts)
                self.update("identite_monde", session="f" * 32)
                with self.assertRaises(Unavailable):
                    s.verify()

    def test_concurrent_replacement(self):
        s = Snapshot(self.reader)
        s.surveys()
        self.update("base", masques=1)
        with self.assertRaises(Unavailable):
            s.verify()

    def test_player_change_and_backpack(self):
        s = Snapshot(self.reader)
        self.assertEqual(stock.query(s, DUST, source="personal")["observations"][0]["amount"], 10)
        self.update("inventaire_joueur", joueur="other")
        self.assertEqual(
            stock.query(Snapshot(self.reader), DUST, source="personal")["observations"][0][
                "amount"
            ],
            7,
        )
        self.update("etat", joueur="other")
        with self.assertRaises(Unavailable):
            s.verify()

    def test_overlap_me_chest_backpack_and_no_false_zero(self):
        s = Snapshot(self.reader)
        r = stock.query(s, DUST)
        self.assertEqual(r["production_observed"], 10)
        self.assertEqual(r["planning_hint"], 3328)
        self.assertEqual(sum(row["source"] == "container" for row in r["observations"]), 1)
        self.assertIsNone(stock.query(s, "test:absent", quantity=20)["unconfirmed"])

    def test_network_stock_needs_node_proof(self):
        self.update("patterns_me", reseaux=[{"stock": {DUST: 5000}}])
        s = Snapshot(self.reader)
        self.assertFalse(s.me())
        self.assertFalse(stock.query(s, DUST, source="me")["observations"])
        self.assertEqual(stock.indicative(s)[DUST], 3328)

    def test_audit_distinguishes_deficit_busy_and_unknown(self):
        grids = self.data["patterns_me"]["reseaux"]
        grids[0]["cpus"] = [{"p": [0, 60, 2], "sample_ms": now_ms(), "active": True, "busy": True}]
        save(self.directory, self.data)
        report = inspection.audit(Snapshot(self.reader), "normal")
        self.assertEqual(report["network_checks"][0]["recipe_demand_eut"], 5760)
        self.assertEqual(report["network_checks"][0]["deficit_eut"], 1664)
        self.assertEqual(report["me"]["busy_seen"], 1)
        self.assertTrue(report["me"]["cpus_partial"])
        self.assertNotIn("OBEY", json.dumps(report))
        grids[0]["node_authorized"] = False
        self.update("patterns_me", reseaux=grids)
        self.assertNotIn("me", inspection.audit(Snapshot(self.reader), "summary"))

    def test_denial_revokes_base_and_patterns(self):
        for change in ({"blocs_masques": [[1, 60, 1]]}, {"droits_indisponibles": True}):
            self.update("monde", **change)
            s = Snapshot(self.reader)
            self.assertFalse(s.surveys()[1])
            self.assertFalse(s.me())
            self.assertEqual(stock.indicative(s), {DUST: 10})

    def test_truncation_and_unloaded_chunks(self):
        self.update("monde", tronque=True)
        self.update("base", non_charges=[[1, 0]])
        s = Snapshot(self.reader)
        s.surveys()
        self.assertTrue(s.sources["base"].coverage["non_charges"])
        self.assertTrue(s.sources["monde"].coverage["tronque"])
        self.assertTrue(any("tronqué" in v for v in s.limits))

    def test_identity_less_legacy_never_assigned(self):
        path = self.directory / "base.json"
        path.write_text(json.dumps(self.data["base"]))
        s = Snapshot(self.reader)
        self.assertFalse(s.surveys()[1])
        self.assertTrue(s.scope)

    def test_symlink_and_invalid_marker(self):
        p = self.directory / "base.json"
        p.unlink()
        try:
            p.symlink_to(self.directory / "etat.json")
        except OSError:
            self.skipTest("Création de liens non autorisée")
        self.assertFalse(Snapshot(self.reader).surveys()[1])
        self.update("etat", x=0)
        (self.directory / "isolation_mondes.json").write_text('{"actif":true}')
        self.assertIsNone(Snapshot(self.reader).scope)

    def test_target_column_and_independent_mining(self):
        s = Snapshot(self.reader)
        self.assertEqual(inspection.target(s)["face"], "east")
        self.assertEqual(
            len(inspection.machines(s, "group", None, "", 10, CELL, "normal")["observations"]), 3
        )
        self.assertEqual(
            len(inspection.machines(s, "column", None, "", 10, CELL, "normal")["observations"]), 1
        )
        self.assertEqual(inspection.veins(s, "diamond")["observations"][0]["seen"], 11)
        self.assertNotIn("OBEY", json.dumps(inspection.veins(s, "")))
        self.update("etat", cible=None)
        self.assertIsNone(inspection.target(Snapshot(self.reader)))

    def test_catalog_invalidation(self):
        self.assertIs(self.reader.catalog(), self.reader.catalog())
        self.part["generation"] = "other"
        self.write()
        with self.assertRaises(ValueError):
            self.reader.catalog()

    def test_capture_is_atomic(self):
        import monifactory_assistant.production.acquisition as acq

        s = Snapshot(self.reader)
        with patch.object(
            acq,
            "capture_stamp",
            side_effect=[acq.capture_stamp(self.directory / "base.json"), None],
        ):
            self.assertFalse(s.surveys()[0])

    def test_history_retention_and_no_duplicate_phantom_periods(self):
        h = history.History(self.directory, self.game)
        h.folder.mkdir(parents=True)
        with (
            history.leader(h.folder / "x.lock") as first,
            history.leader(h.folder / "x.lock") as second,
        ):
            self.assertTrue(first)
            self.assertFalse(second)
        with sqlite3.connect(h.path) as db:
            h.prepare(db)
            db.execute("INSERT INTO frames VALUES ('old','base',1,X'31')")
            h.capture(db)
            h.capture(db)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM frames").fetchone()[0], 2)
        db.close()
        for seconds in (5, 60, 300, 900, 3600):
            r = h.query(Snapshot(self.reader), (0, 60, 0), seconds, "normal")
            self.assertEqual(len(r["observations"]), 2)
        self.update("monde", droits_indisponibles=True)
        with self.assertRaises(Unavailable):
            h.query(Snapshot(self.reader), (0, 60, 0), 60, "normal")


class ScenarioF(CatalogFixture):
    def setUp(self):
        super().setUp()
        self.part["recettes"].extend(
            [
                f"gtceu:macerator | {RAW} => {CRUSH} + {DUST} (10%) | test:crush | 20t 4EU/t",
                f"gtceu:macerator | {DIAMOND} => {DUST} | test:mill | 20t 4EU/t",
                f"gtceu:ore_washer | {CRUSH} => {PURE} | test:wash | 20t 4EU/t",
                f"gtceu:thermal_centrifuge | {PURE} => gtceu:centrifuged_diamond_ore | test:centrifuge | 30t 8EU/t",
            ]
        )
        self.manifest["nombre"] = len(self.part["recettes"])
        self.write()
        (self.directory / "machines_recettes.txt").write_text(
            MACHINES
            + "".join(
                f"gtceu:{key} | Machine | 1 recette | gtceu:ev_{key}\n"
                for key in ("macerator", "ore_washer", "thermal_centrifuge")
            )
        )
        self.idx = RecipeIndex(self.directory)
        self.base = {
            "machines": [
                {"p": [x, 0, 0], "b": "gtceu:ev_" + key, "so": ["east", 1]}
                for x, key in ((2, "macerator"), (4, "ore_washer"), (6, "sifter"))
            ]
            + [{"p": [5, 1, 0], "b": "gtceu:ev_thermal_centrifuge"}],
            "autres": [[0, 0, 0, 0]],
            "types_autres": ["minecraft:chest"],
            "tuyaux": [[1, 0, 0, 0, 48, 0], [3, 0, 0, 0, 48, 0], [5, 0, 0, 0, 50, 0]],
            "types_tuyaux": [{"k": "i", "r": 2, "pr": 20}],
            "covers_tuyaux": [
                {
                    "p": [1, 0, 0],
                    "cv": [
                        {
                            "f": "west",
                            "i": "gtceu:lv_conveyor_module",
                            "io": "IN",
                            "filtre": "gtceu:item_filter",
                        }
                    ],
                }
            ],
        }

    def run_route(self, start, item):
        before = json.dumps(self.base)
        report = transport.query(self.base, (start, 0, 0), "item", item, 32, "detailed", self.idx)
        self.assertEqual(before, json.dumps(self.base))
        return report["observations"]

    def test_diamond_and_raw_diamond_and_branches(self):
        for start, item, expected in [
            (0, DIAMOND, {"test:mill"}),
            (0, RAW, {"test:crush", "test:wash", "test:centrifuge", "test:sift"}),
            (2, CRUSH, {"test:wash", "test:sift"}),
            (4, PURE, {"test:centrifuge", "test:sift"}),
        ]:
            with self.subTest(item=item):
                rows = self.run_route(start, item)
                self.assertTrue(
                    expected.issubset({r["recipe"] for row in rows for r in row.get("recipes", [])})
                )
        self.assertIn("cover_or_filter_unknown", self.run_route(0, RAW)[0]["checks"])

    def test_filters_unknown_nbt_and_blocked_faces(self):
        cover = self.base["covers_tuyaux"][0]["cv"][0]
        cover["rule"] = {"kind": "item", "ids": [RAW], "ignore_nbt": False, "blacklist": False}
        self.assertEqual(self.run_route(0, DIAMOND), [])
        self.assertIn("cover_or_filter_unknown", self.run_route(0, RAW)[0]["checks"])
        cover["rule"]["ignore_nbt"] = True
        self.assertNotIn("cover_or_filter_unknown", self.run_route(0, RAW)[0]["checks"])
        self.base["tuyaux"][0][5] = 16
        self.assertEqual(self.run_route(0, RAW), [])

    def test_output_saturated_and_interruption(self):
        self.base["machines"][0].update(s="WAITING", r="Insufficient Outputs")
        self.assertEqual(len(self.run_route(0, RAW)), 1)
        self.assertIn("output_wait", self.run_route(0, RAW)[0]["checks"])
        self.base["tuyaux"][0][4] = 16
        self.assertEqual(self.run_route(0, RAW), [])

    def test_pump_and_disabled_conveyor_do_not_prove_item_extraction(self):
        cover = self.base["covers_tuyaux"][0]["cv"][0]
        for mover, enabled in (
            ("gtceu:lv_electric_pump", True),
            ("gtceu:lv_conveyor_module", False),
        ):
            with self.subTest(mover=mover):
                cover.update(i=mover, on=enabled, r=1)
                step = self.run_route(0, RAW)[0]
                self.assertIn("extraction_unknown", step["checks"])
                self.assertEqual(step["ceiling_per_s"], 128)

    def test_fluid_pipes_require_reciprocal_faces(self):
        self.base.update(
            types_tuyaux=[{"k": "f", "d": 12}],
            covers_tuyaux=[],
            tuyaux=[[1, 0, 0, 0, 48, 0], [2, 0, 0, 0, 32, 0]],
        )
        self.base["machines"][0]["p"] = [3, 0, 0]

        def call():
            return transport.query(self.base, (0, 0, 0), "fluid", "minecraft:water", 10, "normal")[
                "observations"
            ]

        self.assertEqual(call(), [])
        self.base["tuyaux"][1][4] = 48
        self.assertEqual(call()[0]["ceiling_per_s"], 240)


class InstallTests(unittest.TestCase):
    def test_config_preservation_reinstall_update_remove_rollback(self):
        with TemporaryDirectory() as t:
            path = Path(t) / "è mon dossier" / "config.toml"
            path.parent.mkdir()
            initial = b'# USER\r\n[mcp_servers.other]\r\ncommand="keep" # never touch'
            path.write_bytes(initial)
            py = Path("C:\\Program Files\\école\\python.exe")
            self.assertTrue(configure(path, py))
            self.assertFalse(configure(path, py))
            self.assertEqual(split_managed(path.read_bytes())[0], initial)
            installed = path.read_bytes()
            self.assertTrue(configure(path, Path(t) / "new"))
            self.assertTrue(configure(path, None, rollback=True))
            self.assertEqual(path.read_bytes(), installed)
            self.assertTrue(configure(path, None))
            self.assertFalse(configure(path, None))
            self.assertEqual(path.read_bytes(), initial)

    def test_refuse_manual_or_edited_entry(self):
        with TemporaryDirectory() as t:
            path = Path(t) / "config.toml"
            path.write_bytes(b'[mcp_servers.monifactory]\ncommand="manual"')
            with self.assertRaises(ValueError):
                configure(path, Path("x"))
            path.write_bytes(b"# own")
            configure(path, Path("x"))
            before = path.read_bytes().replace(
                b"startup_timeout_sec = 20", b"startup_timeout_sec = 50"
            )
            path.write_bytes(before)
            with self.assertRaises(ValueError):
                configure(path, None)
            self.assertEqual(path.read_bytes(), before)


@unittest.skipUnless(interpreter(environment()).is_file(), "Installer l'environnement MCP isolé")
class ProtocolTests(Game):
    def test_patterns_and_cpus_while_emi_manifest_is_missing(self):
        (self.directory / "recettes_info.json").unlink()
        with connection(self.game) as c:
            self.data["patterns_me"]["reseaux"][0]["cpus"] = [
                {"p": [0, 60, 2], "sample_ms": now_ms(), "active": True, "busy": False}
            ]
            save(self.directory, self.data)
            result = c.call("patterns")["structuredContent"]
            self.assertEqual(result["status"], "PARTIAL")
            self.assertEqual(result["cpus_seen"], 1)
            self.assertEqual(result["grid_count"], 2)
            for entry in result["observations"]:
                self.assertIsNone(entry["matches_visible_content"])
                self.assertIn("catalog_unavailable", entry["warnings"])
                self.assertNotIn("machine_mismatch", entry["warnings"])
            recipe = c.call("recipes", item=CELL)["structuredContent"]
            self.assertEqual(recipe["status"], "UNKNOWN")
            self.assertIn("recettes_info.json", {s["name"] for s in recipe["sources"]})

    def test_initialize_discovery_all_calls_pagination_errors(self):
        with connection(self.game) as c:
            save(self.directory, self.data)
            tools = c.request("tools/list", {})["tools"]
            self.assertEqual(len(tools), 12)
            self.assertTrue(all(t["annotations"]["readOnlyHint"] for t in tools))
            for tool in tools:
                name = tool["name"]
                with self.subTest(name=name):
                    q = {
                        "recipes": {"item": CELL},
                        "production": {"item": CELL},
                        "history": {"position": [0, 60, 0]},
                        "transport": {"position": [0, 60, 0]},
                        "machines": {"mode": "group", "item": CELL},
                        "power": {"simulation": {"amps": [{"position": [2, 0, 0], "amps": 4}]}},
                    }.get(name, {})
                    r = c.call(name, **q)
                    self.assertFalse(r.get("isError"), r)
                    data = r["structuredContent"]
                    self.assertNotIn("OBEY", json.dumps(data))
                    self.assertEqual(data["returned"], len(data["observations"]))
                    self.assertTrue(set(tool["outputSchema"]["required"]) <= data.keys())
            a = c.call("machines", mode="group", limit=1)["structuredContent"]
            self.assertEqual((a["total"], a["returned"]), (3, 1))
            self.assertTrue(
                c.call("machines", mode="group", limit=1, expected_proof="0" * 24)["isError"]
            )
            self.assertEqual(
                c.call("machines", mode="group", limit=1, expected_proof=a["proof"])[
                    "structuredContent"
                ]["proof"],
                a["proof"],
            )
            b = c.call("machines", mode="group", limit=1, cursor=a["next_cursor"])[
                "structuredContent"
            ]
            self.assertNotEqual(a["observations"], b["observations"])
            self.assertTrue(
                c.call("machines", mode="column", limit=1, cursor=a["next_cursor"])["isError"]
            )
            for name, args in [
                ("stock", {"path": "../private"}),
                ("stock", {"item": "file:///etc/passwd\n"}),
                ("recipes", {"quantity": True, "item": "abc"}),
                (
                    "power",
                    {
                        "simulation": {
                            "demand": [{"position": [0, 0, 0], "eut": 1, "execute": "command"}]
                        }
                    },
                ),
                ("stock", {"sql": "SELECT 1"}),
                ("stock", {"limit": 1000}),
                ("unknown", {}),
            ]:
                self.assertTrue(c.call(name, **args)["isError"])
            self.assertEqual(c.call("game_status")["structuredContent"]["status"], "LIVE")

    def test_concurrency_abrupt_stop_reconnect_and_cancel(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            clients = list(pool.map(lambda _: Client(self.game), range(2)))
            try:
                for r in pool.map(lambda c: c.initialize(), clients):
                    self.assertTrue(r["protocolVersion"])
                save(self.directory, self.data)
                self.assertTrue(
                    all(
                        r["structuredContent"]["scope"]
                        for r in pool.map(lambda c: c.call("game_status"), clients)
                    )
                )
                clients[0].proc.kill()
                clients[0].proc.wait(timeout=4)
                c = clients[1]
                i = c.send("tools/call", {"name": "production", "arguments": {"item": CELL}})
                c.send("notifications/cancelled", {"requestId": i, "reason": "test"}, True)
                next_id = c.send("tools/list", {})
                reply = c.read()
                if reply.get("id") == i:
                    self.assertIn("error", reply)
                    reply = c.read()
                self.assertEqual(reply["id"], next_id)
                self.assertEqual(len(reply["result"]["tools"]), 12)
            finally:
                for client in clients:
                    client.close()
        with connection(self.game) as c:
            self.assertIn("status", c.call("game_status")["structuredContent"])
