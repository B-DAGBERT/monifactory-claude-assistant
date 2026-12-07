"""Revisions used by stock monitoring and EMI search."""

import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from monifactory_assistant.application.game import GameController
from monifactory_assistant.game.emi_search import RecipeChestSearch, chest_search, recipe_chest_view
from monifactory_assistant.game.storage import Storage, StorageMonitor, known_chests
from monifactory_assistant.game.world import World
from monifactory_assistant.settings import SETTINGS
from monifactory_assistant.ui.views import build_mod_view


class StorageSnapshotTests(unittest.TestCase):
    def test_client_only_chest_follows_server_read_permissions_in_base_and_exports(self):
        dimension = "test:world"
        key = f"{dimension}|3|64|0"
        frame = {"dimension": dimension, "zone": [0, 0, 0, 0]}
        chest = {
            "cle": key,
            "v": 2,
            "bloc": "minecraft:barrel",
            "nom": "Barrel",
            "dimension": dimension,
            "x": 3,
            "y": 64,
            "z": 0,
            "t": 1000,
            "objets": [{"item": "test:private", "n": 7}],
        }
        witness = {
            **chest,
            "cle": f"{dimension}|5|64|0",
            "x": 5,
            "objets": [{"item": "test:allowed", "n": 2}],
        }
        unrelated = {"p": [9, 64, 0], "b": "test:machine", "m": {"s": "IDLE"}}
        confirmed = {"p": [3, 64, 0], "b": chest["bloc"], "o": [["test:private", 9]]}

        for flags in ({"blocs_masques": [[3, 64, 0]]}, {"droits_indisponibles": True}):
            allowed = witness
            if "droits_indisponibles" in flags:
                allowed = {**witness, "dimension": "test:other", "cle": "test:other|5|64|0"}
            for seed in ([], [unrelated]):
                with (
                    self.subTest(flags=flags, server_memory=bool(seed)),
                    tempfile.TemporaryDirectory() as directory,
                ):
                    root = Path(directory)
                    path = root / "stockage.json"
                    path.write_text(json.dumps({"conteneurs": [chest, allowed]}))
                    read = Mock(side_effect=lambda name: json.loads((root / name).read_text()))
                    world = World(root / "monde_memoire.json")
                    monitor = StorageMonitor()
                    app = GameController()
                    app.bridge = SimpleNamespace(
                        dir=root,
                        data_path=lambda name: root / name,
                        read=read,
                        script_outdated=lambda _: False,
                        publish_text=lambda name, text: (root / name).write_text(text) > 0,
                    )
                    app.world = world
                    app.game = None
                    app.visible = app.busy = False
                    app.status = ""
                    app.guide = app.message = app.info = app.search = None
                    app.settings = {name: default for name, (_, _, default) in SETTINGS.items()}
                    app.history = []

                    def refresh():
                        app.storage = monitor.refresh(app.bridge, world)
                        app.publish_known_chests(world)
                        return build_mod_view(app, have={}, now=1)["ecran"]["coffres"]

                    def exported():
                        return {
                            c["x"]: c
                            for c in json.loads((root / "coffres_connus.json").read_text())[
                                "conteneurs"
                            ]
                        }

                    self.assertTrue(world.update({**frame, "t": 1500, "blocs": seed}))
                    self.assertEqual(len(world.blocks), len(seed))
                    self.assertEqual(refresh(), 2)
                    self.assertEqual(exported(), {})

                    self.assertTrue(world.update({**frame, "t": 2000, "blocs": [], **flags}))
                    self.assertEqual(refresh(), 1)
                    self.assertEqual(app.storage.totals(), {"test:allowed": 2})
                    masked = next(c for c in app.storage.raw if c["cle"] == key)
                    self.assertEqual(masked["t"], 1000)
                    self.assertFalse(masked.get("absent"))
                    self.assertEqual(masked["objets"], [])
                    self.assertEqual(exported()[3]["objets"], [])
                    self.assertTrue(exported()[3]["lecture_masquee"])
                    self.assertNotIn("test:private", app.storage.as_text())

                    partial = {**frame, "blocs": []}
                    self.assertTrue(world.update({**partial, "t": 2500}))
                    self.assertEqual(refresh(), 1)
                    self.assertEqual(next(c for c in app.storage.raw if c["cle"] == key)["t"], 1000)
                    self.assertTrue(world.update({**frame, "t": 3000, "blocs": [confirmed]}))
                    self.assertEqual(refresh(), 2)
                    self.assertEqual(app.storage.totals(), {"test:private": 9, "test:allowed": 2})
                    self.assertEqual(exported()[3]["objets"], [{"item": "test:private", "n": 9}])
                    self.assertNotIn("lecture_masquee", exported()[3])

                    self.assertTrue(world.update({**partial, "t": 3500}))
                    self.assertEqual(refresh(), 2)
                    self.assertTrue(
                        world.update({**partial, "t": 4000, "chunks_complets": [[0, 0]]})
                    )
                    self.assertEqual(refresh(), 1)
                    self.assertTrue(next(c for c in app.storage.raw if c["cle"] == key)["absent"])
                    self.assertEqual(exported()[3]["objets"], [])
                    self.assertEqual(read.call_count, 1)

    def test_partial_write_keeps_previous_stock_and_atomic_replacement_is_seen(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "stockage.json"

            def read(_name):
                try:
                    return json.loads(path.read_text())
                except (OSError, ValueError):
                    return None

            bridge = SimpleNamespace(dir=path.parent, read=Mock(side_effect=read))
            world = SimpleNamespace(
                last_t=0, blocks={"server": True}, merged=Mock(side_effect=lambda s: s)
            )
            monitor = StorageMonitor()
            path.write_text('{"conteneurs":[]}')
            first = monitor.refresh(bridge, world)
            self.assertIs(monitor.refresh(bridge, world), first)
            self.assertEqual(bridge.read.call_count, 1)
            self.assertEqual(world.merged.call_count, 1)
            path.write_text('{"conteneurs":')
            self.assertIs(monitor.refresh(bridge, world), first)
            path.write_text('{"conteneurs":[]}')
            before = path.stat()
            second = monitor.refresh(bridge, world)
            new = path.with_suffix(".new")
            new.write_text(path.read_text())
            os.utime(new, ns=(before.st_atime_ns, before.st_mtime_ns))
            new.replace(path)
            self.assertIsNot(monitor.refresh(bridge, world), second)

    def test_unreadable_new_world_never_uses_previous_chests(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path_a, path_b = (root / name / "stockage.json" for name in ("a", "b"))
            path_a.parent.mkdir()
            path_b.parent.mkdir()
            path_a.write_text(
                json.dumps(
                    {"conteneurs": [{"v": 2, "objets": [{"item": "minecraft:redstone", "n": 5}]}]}
                )
            )
            path_b.write_text('{"conteneurs":')

            def read(_name):
                try:
                    return json.loads(bridge.path.read_text())
                except (OSError, ValueError):
                    return None

            bridge = SimpleNamespace(path=path_a, data_path=lambda _: bridge.path, read=read)
            world = SimpleNamespace(blocks={})
            monitor = StorageMonitor()
            self.assertEqual(monitor.refresh(bridge, world).totals(), {"minecraft:redstone": 5})
            bridge.path = path_b
            self.assertEqual(monitor.refresh(bridge, world).totals(), {})
            path_b.write_text('{"conteneurs":[]}')
            self.assertEqual(monitor.refresh(bridge, world).totals(), {})

    def test_stock_export_keeps_legacy_text_and_only_changes_at_the_next_minute(self):
        chest = {
            "x": 1,
            "y": 64,
            "z": 3,
            "dimension": "test:world",
            "bloc": "minecraft:chest",
            "nom": "Chest",
            "t": 1_790_000_040_000,
            "objets": [{"item": "test:plate", "n": 4}],
        }
        first = Storage([chest])
        same_minute = Storage([{**chest, "t": chest["t"] + 1000}])
        later = Storage([{**chest, "t": chest["t"] + 60_000}])
        date = datetime.fromtimestamp(chest["t"] / 1000).strftime("%d/%m %H:%M")
        self.assertEqual(
            first.as_text(),
            f"test:plate | 4 | 1 64 3 | test:world | minecraft:chest (Chest) | {date}\n",
        )
        self.assertEqual(same_minute.export_key(), first.export_key())
        self.assertNotEqual(later.export_key(), first.export_key())

    def test_emi_movement_resorts_and_replacement_invalidates_hits(self):
        with tempfile.TemporaryDirectory() as directory:
            request = {
                "actif": True,
                "n": 1,
                "fin": 600,
                "monde": "test",
                "dimension": "test:world",
                "objets": ["test:plate"],
            }
            path = Path(directory) / "recherche_emi.json"
            path.write_text(json.dumps(request))
            bridge = SimpleNamespace(dir=path.parent, read=lambda _: json.loads(path.read_text()))
            contents = [{"item": "test:plate", "n": 4}]
            a = {"dimension": "test:world", "x": 1, "y": 64, "z": 0, "objets": contents}
            b = {**a, "x": 10}
            storage = Storage([a, b])
            service = RecipeChestSearch()
            from monifactory_assistant.game.emi_search import _matching_chests

            with patch(
                "monifactory_assistant.game.emi_search._matching_chests", wraps=_matching_chests
            ) as scan:
                self.assertEqual(
                    recipe_chest_view(service.acquire(bridge, storage, a, 0))["coffres"][0]["x"], 1
                )
                self.assertEqual(
                    recipe_chest_view(service.acquire(bridge, storage, b, 1))["coffres"][0]["x"], 10
                )
                self.assertEqual(scan.call_count, 1)
                self.assertEqual(
                    recipe_chest_view(service.acquire(bridge, Storage([b]), a, 2))["coffres"][0][
                        "x"
                    ],
                    10,
                )
                self.assertEqual(scan.call_count, 2)
                self.assertIsNone(recipe_chest_view(service.acquire(bridge, storage, b, 601)))

    def test_search_ignores_heartbeat_only_after_choosing_the_newest_stock(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            request = {
                "actif": True,
                "n": 1,
                "fin": 600,
                "monde": "test",
                "dimension": "test:world",
                "objets": ["test:plate"],
            }
            (root / "recherche_emi.json").write_text(json.dumps(request), encoding="utf-8")
            bridge = SimpleNamespace(
                dir=root,
                read=lambda name: json.loads((root / name).read_text(encoding="utf-8")),
            )
            state = {"dimension": "test:world", "x": 0, "y": 64, "z": 0}
            chest = {
                **state,
                "bloc": "minecraft:barrel",
                "t": 2000,
                "objets": [{"item": "test:plate", "n": 2}],
            }
            client = Storage([chest])
            wire = {
                "dimension": "test:world",
                "zone": [0, 0, 0, 0],
                "blocs": [{"p": [0, 64, 0], "b": "minecraft:barrel", "o": [["test:plate", 7]]}],
            }
            search = RecipeChestSearch()
            from monifactory_assistant.game.emi_search import _matching_chests

            with (
                patch("monifactory_assistant.game.world.WORLD_FILE", root / "memory.json"),
                patch(
                    "monifactory_assistant.game.emi_search._matching_chests", wraps=_matching_chests
                ) as matching,
            ):
                world = World()
                for stamp, count in ((1000, 2), (3000, 7), (4000, 7)):
                    self.assertTrue(world.update({**wire, "t": stamp}))
                    view = recipe_chest_view(search.acquire(bridge, world.merged(client), state, 0))
                    self.assertEqual(view["coffres"][0]["n"], count)
                self.assertEqual(matching.call_count, 2)

                # Un même inventaire déplacé change ses contours et le coffre vide retire le précédent.
                moved = [
                    {"p": [0, 64, 0], "b": "minecraft:barrel", "o": []},
                    {"p": [2, 64, 0], "b": "minecraft:barrel", "o": [["test:plate", 7]]},
                ]
                self.assertTrue(world.update({**wire, "t": 5000, "blocs": moved}))
                view = recipe_chest_view(search.acquire(bridge, world.merged(client), state, 0))
                self.assertEqual([row["x"] for row in view["coffres"]], [2])
                self.assertEqual(matching.call_count, 3)

                # Un client ancien peut fournir plusieurs observations brutes au même emplacement.
                duplicate = {**chest, "t": 1900, "objets": [{"item": "test:plate", "n": 13}]}
                for t, count in ((1900, 2), (2100, 13)):
                    raw = [{**duplicate, "t": t}, chest]
                    view = recipe_chest_view(search.acquire(bridge, Storage(raw), state, 0))
                    self.assertEqual(view["coffres"][0]["n"], count)
                self.assertEqual(matching.call_count, 5)

    def test_emi_cache_freezes_counts_and_revalidates_invalid_items(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            request = {
                "actif": True,
                "n": 1,
                "fin": 600,
                "monde": "test",
                "dimension": "test:world",
                "objets": ["test:plate"],
            }
            (root / "recherche_emi.json").write_text(json.dumps(request), encoding="utf-8")
            bridge = SimpleNamespace(dir=root, read=lambda _: request)
            state = {"dimension": "test:world", "x": 0, "y": 64, "z": 0}
            stack = {"item": "test:plate", "n": 1}
            chest = {**state, "bloc": "minecraft:barrel", "objets": [stack]}
            search = RecipeChestSearch()
            self.assertEqual(
                recipe_chest_view(search.acquire(bridge, Storage([chest]), state, 0))["coffres"][0][
                    "n"
                ],
                1,
            )
            invalid = {**chest, "objets": [{**stack, "n": True}]}
            self.assertEqual(
                recipe_chest_view(search.acquire(bridge, Storage([invalid]), state, 0))["coffres"],
                [],
            )
            recipe_chest_view(search.acquire(bridge, Storage([chest]), state, 0))
            stack["n"] = 9
            self.assertEqual(
                recipe_chest_view(search.acquire(bridge, Storage([chest.copy()]), state, 0))[
                    "coffres"
                ][0]["n"],
                9,
            )

    def test_world_saves_unchanged_dates_periodically_and_recovers_atomic_write(self):
        from monifactory_assistant import persistence

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "world.json"
            frame = {
                "dimension": "test:world",
                "zone": [0, 0, 0, 0],
                "blocs": [
                    {"p": [0, 64, 0], "b": "minecraft:barrel", "o": [["test:plate", 1]]},
                    {"p": [1, 64, 0], "b": "gtceu:lv_bender", "m": {"s": "IDLE"}},
                ],
            }
            replace = persistence._replace_bytes
            writes = []

            def counted(target, raw, mode):
                writes.append(target.name)
                return replace(target, raw, mode)

            with patch("monifactory_assistant.game.world.WORLD_FILE", path):
                world = World()
                with patch.object(persistence, "_replace_bytes", side_effect=counted):
                    for i in range(200):
                        self.assertTrue(world.update({**frame, "t": 1000 + 3000 * i}))
                previous = world.blocks.copy()
                self.assertTrue(all(b["t"] == 598_000 for b in previous.values()))
                # Contenu à la première trame, puis des dates seules toutes les 30 s, sans copie.
                self.assertEqual(writes, ["world.json"] * 20)
                self.assertTrue(all(b["t"] == 571_000 for b in World().blocks.values()))
                world.invalidate_live()  # sortie du direct : les dates en attente sont enregistrées
                self.assertEqual(World().blocks, previous)
                self.assertNotIn(b"\n", path.read_bytes())

                changed = {
                    "p": [1, 64, 0],
                    "b": "gtceu:lv_bender",
                    "m": {"s": "WORKING", "pr": 1, "du": 2},
                }

                def fail_primary(target, raw, mode):
                    if target == path:
                        raise PermissionError("fichier ouvert par un autre programme")
                    return replace(target, raw, mode)

                # Enregistrement dû refusé : la mémoire vive suit, le fichier reste intact.
                with patch.object(persistence, "_replace_bytes", side_effect=fail_primary):
                    self.assertTrue(world.update({**frame, "t": 631_000, "blocs": [changed]}))
                self.assertEqual(world.machines()[0]["etat"]["s"], "WORKING")
                self.assertEqual(World().blocks, previous)

                # Un fichier temporaire interrompu reste ignoré. Une copie principale
                # incomplète peut être restaurée depuis la sauvegarde atomique.
                (path.parent / ".world.json-interrompu.tmp").write_text(
                    '{"blocs":', encoding="utf-8"
                )
                self.assertEqual(World().blocks, previous)
                path.write_text('{"blocs":', encoding="utf-8")
                self.assertEqual(World().blocks, previous)
                # La trame suivante réessaie l'enregistrement en attente.
                self.assertTrue(world.update({**frame, "t": 634_000, "blocs": [changed]}))
                self.assertEqual(World().machines()[0]["etat"]["s"], "WORKING")
                self.assertEqual(World().containers()[0]["t"], 598_000)

    def run_server_script(self, before, after):
        node = shutil.which("node")
        if not node:
            self.skipTest("Node.js requis pour exécuter le script KubeJS simulé")
        server = Path(__file__).resolve().parents[1] / "serveur/assistant_ia_serveur.js"
        result = subprocess.run(
            [node, "-"],
            input=before + server.read_text() + after,
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        )
        return json.loads(result.stdout)

    def scan_chest_frames(self):
        return self.run_server_script(
            """
        var Platform = {isLoaded: () => false};
        var Java = {loadClass: () => function () {}};
        var NetworkEvents = {dataReceived: function () {}};
        var ServerEvents = {tick: function () {}};
        """,
            """
        var stage = 0;
        var blocks = {};
        function place(x, id, count, type) {
            return blocks[x] = {
                x: x, y: 64, z: 0, pos: x, id: id,
                properties: new Map([['type', type], ['facing', 'north']]),
                entityData: {getString: () => '', contains: () => false},
                inventory: {getSlots: () => 1, getStackInSlot: () => ({
                    isEmpty: () => false, id: 'minecraft:iron_ingot', getCount: () => count
                })}
            };
        }
        place(0, 'minecraft:chest', 32, 'single');
        place(1, 'minecraft:chest', 32, 'single');
        ['oak_1', 'framed_1', 'framed_2', 'framed_4', 'framed_simple_compacting_drawer',
         'compacting_framed_drawer', 'framed_storage_controller',
         'framed_controller_extension'].forEach((id, i) => place(i+3, 'functionalstorage:'+id, 20));
        const left = place(15, 'minecraft:chest', 32, 'left');
        const right = place(16, 'minecraft:chest', 32, 'right');
        left.east = right; right.west = left;
        const frames = [];
        const level = {
            dimension: 'test:world', isLoaded: x => !(x === 16 && stage === 1),
            mayInteract: () => true, getChunkSource: () => ({getChunkNow: (cx, cz) => {
                if (cz !== 0 || cx !== 0 && cx !== 1 || cx === 1 && stage === 1) return null;
                return {getBlockEntitiesPos: () => Object.keys(blocks).map(Number).filter(
                    x => Math.floor(x / 16) === cx && (stage < 3 || x < 15)
                )};
            }}), getBlock: x => blocks[x]
        };
        for (stage = 0; stage < 4; stage++) {
            scannerPour({getName: () => ({getString: () => 'test'}), getX: () => 15,
                getZ: () => 0, level: level, sendData: (_, data) => frames.push(JSON.parse(data.p0))
            }, []);
        }
        console.log(JSON.stringify(frames));
        """,
        )

    def test_server_chest_identity_reaches_world_and_known_chests(self):
        frame = self.scan_chest_frames()[0]
        world = World(enabled=False)
        self.assertTrue(world.update(frame))
        rows = [r for r in world.containers() if r["bloc"] == "minecraft:chest"]
        self.assertEqual(sum(r["objets"][0]["n"] for r in rows), 96)
        exported = {r["x"]: r for r in known_chests(world.blocks.values())["conteneurs"]}
        for x in (0, 1):
            self.assertEqual(exported[x]["objets"], [{"item": "minecraft:iron_ingot", "n": 32}])
            self.assertEqual(exported[x]["jumeau"], [])
        for x in (15, 16):
            self.assertEqual(exported[x]["jumeau"], [31 - x, 0])
        self.assertEqual(sum(bool(exported[x]["objets"]) for x in (15, 16)), 1)
        result = chest_search(
            {
                "actif": True,
                "n": 1,
                "fin": 200,
                "monde": "test",
                "dimension": "test:world",
                "objets": ["minecraft:iron_ingot"],
            },
            world.merged(Storage([])).raw,
            {"dimension": "test:world"},
            100,
        )
        hits = {r["x"]: r for r in result["coffres"]}
        self.assertNotEqual(hits[0]["stock"], hits[1]["stock"])
        self.assertEqual(hits[0]["n"] + hits[1]["n"], 64)
        self.assertEqual(hits[15]["stock"], hits[16]["stock"])

        # Un ancien scanner transmet les inventaires sans type de coffre.
        for row in frame["blocs"]:
            row.pop("jumeau", None)
        self.assertTrue(world.update({**frame, "t": frame["t"] + 1000}))
        old = [r for r in world.containers() if r["bloc"] == "minecraft:chest"]
        self.assertEqual(sum(r["objets"][0]["n"] for r in old), 64)

    def test_unloaded_twin_keeps_previous_observation_until_confirmed_removal(self):
        world = World(enabled=False)
        for step, frame in enumerate(self.scan_chest_frames()):
            self.assertTrue(world.update({**frame, "t": 1000 + step}))
            for x in (15, 16):
                row = world.blocks[f"test:world|{x}|64|0"]
                with self.subTest(step=step, x=x):
                    self.assertEqual(bool(row.get("absent")), step == 3)
                    self.assertEqual(row["t"], 1000 if step == 1 else 1000 + step)
                    self.assertEqual(
                        row["objets"],
                        [] if step == 3 else [{"item": "minecraft:iron_ingot", "n": 32}],
                    )
            self.assertEqual([0, 0] in frame["chunks_complets"], step != 1)

    def test_server_reports_physical_framed_drawers(self):
        frame = self.scan_chest_frames()[0]
        drawers = {
            r["b"]: r["o"] for r in frame["blocs"] if r["b"].startswith("functionalstorage:")
        }
        self.assertEqual(
            drawers,
            {
                "functionalstorage:" + name: [["minecraft:iron_ingot", 20]]
                for name in (
                    "oak_1",
                    "framed_1",
                    "framed_2",
                    "framed_4",
                    "framed_simple_compacting_drawer",
                    "compacting_framed_drawer",
                )
            },
        )

    def test_server_spreads_simultaneous_players_and_ignores_disconnected_or_expired_players(self):
        result = self.run_server_script(
            """
        var Platform = {isLoaded: () => false};
        var Java = {loadClass: () => function () {}};
        var signal, ticks = [];
        var NetworkEvents = {dataReceived: (channel, fn) => { if (channel === 'assistant_ia_present') signal = fn; }};
        var ServerEvents = {tick: fn => { ticks.push(fn); }};
        function tick(event) { ticks.forEach(fn => fn(event)); }
        """,
            """
        var envois = [];
        var niveau = {
            dimension: 'test:world',
            mayInteract: () => true, getChunkSource: () => ({getChunkNow: () => null})
        };
        function joueur(nom) {
            return {
                getName: () => ({getString: () => nom}),
                getX: () => 0, getY: () => 64, getZ: () => 0,
                level: niveau, sendData: () => { envois.push([ticksServeur, nom]); }
            };
        }
        var a = joueur('a'), b = joueur('b'), c = joueur('c');
        var event = {server: {players: [a, b, c]}};
        [a, b, c].forEach(p => signal({player: p}));
        for (let i = 1; i <= 120; i++) {
            if (i % 10 === 0) signal({player: a});
            if (i === 90) event.server.players = [a, b];
            tick(event);
        }
        var initial = envois.slice();
        for (let i = 121; i <= 690; i++) {
            if (i % 10 === 0) signal({player: a});
            tick(event);
        }
        console.log(JSON.stringify({initial: initial, derniers: envois.filter(e => e[0] > 600)}));
        """,
        )
        self.assertEqual(result["initial"], [[1, "a"], [21, "b"], [41, "c"], [61, "a"], [81, "b"]])
        self.assertTrue(result["derniers"])
        self.assertEqual({name for _, name in result["derniers"]}, {"a"})

    def test_server_scans_only_authorized_physical_inventories(self):
        result = self.run_server_script(
            """
        var audience = '';
        var managerDisponible = true;
        var apiCassee = false;
        var zoneNonRevendiquee = false;
        var ftbPresent = true;
        var bloquees = [];
        var politique = {};
        var main = {};
        var manager = {
            getChunk: (_, pos) => null,
            shouldPreventInteraction: function (player, hand, pos, protection, entity) {
                if (hand !== main || protection !== politique || entity !== null) {
                    throw Error('mauvais appel FTB Chunks');
                }
                pos = Number(pos);
                bloquees.push(pos);
                return player.getName().getString() !== 'membre' && [1, 16, 18].includes(pos);
            }
        };
        var classes = {
            'dev.ftb.mods.ftbchunks.api.FTBChunksAPI': {
                api: () => ({
                    isManagerLoaded: () => managerDisponible,
                    getManager: () => manager
                })
            },
            'dev.ftb.mods.ftbchunks.FTBChunksWorldConfig': {
                DISABLE_PROTECTION: {get: () => false},
                noWilderness: () => zoneNonRevendiquee
            },
            'dev.ftb.mods.ftbchunks.api.Protection': {INTERACT_BLOCK: politique},
            'net.minecraft.world.InteractionHand': {MAIN_HAND: main},
            'dev.ftb.mods.ftblibrary.math.ChunkDimPos': function () {}
        };
        var Platform = {isLoaded: id => id === 'ftbchunks' && ftbPresent};
        var Java = {loadClass: function (name) {
            if (name === 'java.util.ArrayList') return function () {};
            if (apiCassee || !classes[name]) throw Error('API indisponible');
            return classes[name];
        }};
        var NetworkEvents = {dataReceived: function () {}};
        var ServerEvents = {tick: function () {}};
        """,
            """
        var lectures = {};
        var recuperations = {};
        var chests = {};
        function position(x) {
            return {getX: () => x, getY: () => 64, getZ: () => 0, valueOf: () => x};
        }
        function coffre(x, id, type, tags) {
            var bloc = {
                x: x, y: 64, z: 0, pos: position(x), id: id,
                properties: {get: key => key === 'type' ? type : 'north'},
                entityData: {
                    m_128461_: key => tags[key] || '',
                    m_128441_: key => tags[key] != null
                }
            };
            Object.defineProperty(bloc, 'inventory', {get: function () {
                lectures[audience].push(x);
                return {getSlots: () => 1, getStackInSlot: () => ({
                    isEmpty: () => false, id: 'test:objet_' + x, getCount: () => 5
                })};
            }});
            chests[x] = bloc;
            return bloc;
        }
        coffre(0, 'minecraft:chest', 'single', {});
        coffre(1, 'minecraft:chest', 'single', {});
        coffre(2, 'minecraft:chest', 'single', {Lock: 'secret'});
        coffre(3, 'minecraft:barrel', 'single', {LootTable: 'test:loot'});
        coffre(4, 'lootr:lootr_chest', 'single', {});
        coffre(5, 'enderchests:ender_chest', 'single', {});
        coffre(6, 'functionalstorage:framed_controller_extension', 'single', {});
        coffre(7, 'sophisticatedstorage:oak_storage_connector', 'single', {});
        coffre(8, 'functionalstorage:oak_1', 'single', {});
        coffre(9, 'sophisticatedstorage:chest', 'single', {});
        coffre(10, 'minecraft:ender_chest', 'single', {});
        var gauche = coffre(15, 'minecraft:chest', 'left', {});
        var droite = coffre(16, 'minecraft:chest', 'right', {});
        gauche.east = droite;
        droite.west = gauche;
        gauche = coffre(17, 'sophisticatedstorage:chest', 'left', {});
        droite = coffre(18, 'sophisticatedstorage:chest', 'right', {});
        gauche.east = droite;
        droite.west = gauche;
        gauche = coffre(19, 'minecraft:trapped_chest', 'left', {});
        droite = coffre(20, 'minecraft:trapped_chest', 'right', {Lock: 'cle'});
        gauche.east = droite;
        droite.west = gauche;

        var niveau = {
            dimension: 'test:world',
            mayInteract: () => true, getChunkSource: () => ({getChunkNow: function (x, z) {
                if (z !== 0 || (x !== 0 && x !== 1)) return null;
                return {getBlockEntitiesPos: () => Object.keys(chests).map(Number).filter(
                    pos => Math.floor(pos / 16) === x
                ).map(position)};
            }}),
            getBlock: function (x) { recuperations[audience].push(Number(x)); return chests[Number(x)]; },
            m_46749_: x => Number(x) !== 16 || audience !== 'voisin_decharge'
        };
        var trames = {};
        function scanner(nom, joueur) {
            audience = nom;
            lectures[nom] = [];
            recuperations[nom] = [];
            scannerPour({
                getName: () => ({getString: () => joueur}),
                getX: () => 0, getZ: () => 0,
                level: niveau, sendData: (_, data) => { trames[nom] = JSON.parse(data.p0); }
            }, []);
        }
        scanner('externe', 'externe');
        scanner('membre', 'membre');
        scanner('voisin_decharge', 'membre');
        managerDisponible = false;
        scanner('ftb_arret', 'membre');
        managerDisponible = true;
        scanner('ftb_retour', 'membre');
        delete chests[8];
        scanner('coffre_retire', 'membre');
        coffre(8, 'functionalstorage:oak_1', 'single', {});
        zoneNonRevendiquee = true;
        bloquees = [];
        scanner('zone_protegee', 'externe');
        var tentativesZoneProtegee = bloquees.length;
        zoneNonRevendiquee = false;
        ftbChunks = null;
        apiCassee = true;
        scanner('ftb_erreur', 'membre');
        ftbPresent = false;
        scanner('sans_ftb', 'externe');
        console.log(JSON.stringify({
            trames: trames, lectures: lectures, recuperations: recuperations,
            tentativesZoneProtegee: tentativesZoneProtegee
        }));
        """,
        )
        self.assertEqual(result["tentativesZoneProtegee"], 0)
        expected = {
            "externe": {0, 8, 9},
            "membre": {0, 1, 8, 9, 15, 16, 17, 18},
            "voisin_decharge": {0, 1, 8, 9, 16, 17, 18},
            "ftb_arret": set(),
            "ftb_retour": {0, 1, 8, 9, 15, 16, 17, 18},
            "coffre_retire": {0, 1, 9, 15, 16, 17, 18},
            "zone_protegee": set(),
            "ftb_erreur": set(),
            "sans_ftb": {0, 1, 8, 9, 15, 16, 17, 18},
        }
        for player, allowed in expected.items():
            with self.subTest(player=player):
                frame = result["trames"][player]
                self.assertEqual({entry["p"][0] for entry in frame["blocs"]}, allowed)
                self.assertEqual(set(result["lectures"][player]), allowed)
                self.assertEqual(
                    frame["chunks_complets"],
                    []
                    if player in {"ftb_arret", "ftb_erreur"}
                    else [[1, 0]]
                    if player == "voisin_decharge"
                    else [[0, 0], [1, 0]],
                )
        self.assertTrue({1, 16, 18}.isdisjoint(result["recuperations"]["externe"]))
        self.assertEqual(result["recuperations"]["ftb_erreur"], [])

        world = object.__new__(World)
        world.last_t, world.blocks = 0, {}
        old = {**result["trames"]["membre"], "t": 1000}
        new = {**result["trames"]["externe"], "t": 2000}
        with patch("monifactory_assistant.game.world.atomic_json"):
            self.assertTrue(world.update(old))
            self.assertTrue(world.update(new))
        self.assertEqual({chest["x"] for chest in world.containers()}, expected["externe"])

        for step, label in enumerate(("membre", "ftb_arret", "ftb_retour", "coffre_retire"), 3):
            self.assertTrue(world.update({**result["trames"][label], "t": step * 1000}))
            self.assertEqual(len(world.containers()), (6, 0, 6, 5)[step - 3])
            if label == "ftb_arret":
                observed = [b for b in world.blocks.values() if "lecture_masquee" in b]
                self.assertEqual(len(observed), 8)
                self.assertTrue(all(b["t"] == 3000 and b["objets"] for b in observed))
        self.assertTrue(world.blocks["test:world|8|64|0"]["absent"])

    def test_rights_outage_preserves_eight_observations_and_reinstates_six_containers(self):
        # A denied position and a temporarily unverifiable survey are distinct from absence.
        seed = self.scan_chest_frames()[0]
        blocks = [b for b in seed["blocs"] if b["p"][0] in {0, 1, 3, 4, 15, 16}]
        # Two extra observations form another double chest inside the first chunk.
        blocks.extend(
            {**blocks[0], "p": [x, 64, 0], "jumeau": [other, 0]}
            for x, other in ((12, 13), (13, 12))
        )
        seed = {**seed, "blocs": blocks, "t": 1000}
        world = World(enabled=False)
        self.assertTrue(world.update(seed))
        self.assertEqual((len(world.blocks), len(world.containers())), (8, 6))
        self.assertTrue(
            world.update(
                {
                    **seed,
                    "t": 2000,
                    "blocs": [],
                    "chunks_complets": [],
                    "droits_indisponibles": True,
                }
            )
        )
        self.assertFalse(world.containers())
        self.assertEqual(len(world.blocks), 8)
        self.assertTrue(
            all(
                b["t"] == 1000 and b["objets"] and not b.get("absent")
                for b in world.blocks.values()
            )
        )
        self.assertTrue(
            all(not b["objets"] for b in known_chests(world.blocks.values())["conteneurs"])
        )
        self.assertTrue(world.update({**seed, "t": 3000}))
        self.assertEqual(len(world.containers()), 6)
        without = [b for b in blocks if b["p"][0] != 3]
        self.assertTrue(
            world.update({**seed, "blocs": without, "t": 4000, "blocs_masques": [[3, 64, 0]]})
        )
        withheld = world.blocks["test:world|3|64|0"]
        self.assertEqual(withheld["t"], 3000)
        self.assertFalse(withheld.get("absent"))
        self.assertEqual(len(world.containers()), 5)
        self.assertTrue(world.update({**seed, "blocs": without, "t": 5000}))
        self.assertTrue(world.blocks["test:world|3|64|0"]["absent"])

    def test_gregtech_permissions_gate_both_machine_readers(self):
        frames = self.run_server_script(
            """
        var Java = {loadClass: name => name === 'java.util.ArrayList' ? function () {} : {
            canOpenOwnerMachine: () => {
                if (mode === 'indisponible') throw Error('décision indisponible');
                return mode === 'autorise';
            }
        }};
        var Platform = {isLoaded: () => false};
        var NetworkEvents = {dataReceived: () => {}}, ServerEvents = {tick: () => {}};
            """,
            """
        var mode, lectures;
        var pos = {getX: () => 1, getY: () => 64, getZ: () => 0};
        var machine = {isFormed: () => { lectures.push('etat'); return true; }};
        var block = {id: 'gtceu:lv_bender', entity: {metaMachine: machine}, pos: pos,
            x: 1, y: 64, z: 0, get inventory() { lectures.push('inventaire'); return null; }};
        var level = {
            dimension: 'test:world', mayInteract: () => mode !== 'monde',
            getChunkSource: () => ({getChunkNow: (x, z) => x || z ? null : {
                getBlockEntitiesPos: () => [pos]
            }}),
            getBlock: () => block
        };
        var resultat = {};
        ['autorise', 'refuse', 'indisponible', 'monde'].forEach(etape => {
            mode = etape; lectures = [];
            scannerPour({level: level, getName: () => ({getString: () => 'test'}),
                getX: () => 0, getZ: () => 0, sendData: (_, data) => {
                    resultat[etape] = [JSON.parse(data.p0), lectures];
                }
            }, []);
        });
        console.log(JSON.stringify(resultat));
            """,
        )
        world = World(enabled=False)
        for i, (label, (frame, reads)) in enumerate(frames.items(), 1):
            with self.subTest(label=label):
                self.assertEqual(reads, ["etat", "inventaire"] if label == "autorise" else [])
                self.assertEqual(
                    frame["chunks_complets"], [] if label == "indisponible" else [[0, 0]]
                )
                self.assertTrue(world.update({**frame, "t": i * 1000}))
                self.assertEqual(len(world.machines()), int(label == "autorise"))
                self.assertEqual(world.blocks["test:world|1|64|0"]["t"], 1000)

    def test_server_truncation_invalidates_only_affected_chunks(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("Node.js requis pour exécuter le script KubeJS simulé")
        server = Path(__file__).resolve().parents[1] / "serveur/assistant_ia_serveur.js"
        source = server.read_text().replace("const TAILLE_MAX = 600000", "const TAILLE_MAX = 1100")
        harness = (
            """
        var Platform = {isLoaded: () => false};
        var Java = {loadClass: () => function () {}};
        var NetworkEvents = {dataReceived: function () {}};
        var ServerEvents = {tick: function () {}};
        """
            + source
            + """
        const p = {
            getName: () => ({getString: () => 'test'}), getX: () => 0, getZ: () => 0,
            server: {players: []},
            sendData: (_, data) => console.log(data.p0),
            level: {
                dimension: 'test:world',
                mayInteract: () => true, getChunkSource: () => ({
                    getChunkNow: (x, z) => {
                        if (z === 1 && x === 0) return {getBlockEntitiesPos: () => []};
                        if (z !== 0 || x < 0 || x > 1) return null;
                        return {getBlockEntitiesPos: () => [0, 1, 2, 3, 4, 5, 6, 7, 8, 9].map(i => x * 16 + i)};
                    }
                }),
                getBlock: x => ({
                    x: x, y: 64, z: 0, id: 'test:chest',
                    inventory: {getSlots: () => 1, getStackInSlot: () => ({
                        isEmpty: () => false, id: 'test:' + '堆'.repeat(35), getCount: () => 7
                    })}
                })
            }
        };
        scannerPour(p, []);
        """
        )
        run = subprocess.run(
            [node, "-"], input=harness, capture_output=True, text=True, timeout=10, check=True
        )
        result = json.loads(run.stdout)
        self.assertGreater(len(result["blocs"]), 0)
        self.assertLess(len(result["blocs"]), 20)
        self.assertLessEqual(len(run.stdout.strip().encode("utf-8")), 1100)
        self.assertEqual(result["chunks_complets"], [[0, 1]])

    def test_server_reports_empty_inventory_and_never_replaces_stock_with_partial_count(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("Node.js requis pour exécuter le script KubeJS simulé")
        server = Path(__file__).resolve().parents[1] / "serveur/assistant_ia_serveur.js"
        source = server.read_text()
        harness = (
            """
        var Platform = {isLoaded: () => false};
        var Java = {loadClass: () => function () {}};
        var NetworkEvents = {dataReceived: function () {}};
        var ServerEvents = {tick: function () {}};
        """
            + source
            + """
        const chunks = {
            '0,0': {m_5928_: () => [0]},
            '1,0': {m_5928_: () => [16]},
            '-1,0': {m_5928_: () => [-1]}
        };
        const invs = {
            0: {getSlots: () => 1, getStackInSlot: () => ({isEmpty: () => true})},
            16: {getSlots: () => 201, getStackInSlot: () => { throw Error('limite ignorée'); }},
            '-1': {getSlots: () => 2, getStackInSlot: (i) => {
                if (i === 1) throw Error('lecture interrompue');
                return {isEmpty: () => false, id: 'test:plate', getCount: () => 4};
            }}
        };
        let paquet = null;
        let charges = 0;
        const p = {
            getName: () => ({getString: () => 'test'}), getX: () => 0, getZ: () => 0,
            server: {players: []}, sendData: (_, data) => { paquet = data; },
            level: {
                dimension: 'test:world',
                getChunk: () => { charges++; throw Error('chargement forcé'); },
                m_7966_: () => true, m_7726_: () => ({m_7131_: (x, z) => chunks[x + ',' + z]}),
                getBlock: x => ({x: x, y: 64, z: 0, id: 'test:chest', inventory: invs[x]})
            }
        };
        scannerPour(p, []);
        console.log(JSON.stringify({paquet: paquet, charges: charges}));
        """
        )
        run = subprocess.run(
            [node, "-"], input=harness, capture_output=True, text=True, timeout=10, check=True
        )
        result = json.loads(run.stdout)
        frame = json.loads(result["paquet"]["p0"])
        self.assertEqual(result["charges"], 0)
        self.assertEqual(frame["chunks_complets"], [[0, 0]])
        self.assertEqual(frame["blocs"], [{"p": [0, 64, 0], "b": "test:chest", "o": []}])
        world = object.__new__(World)
        world.last_t, world.blocks = 0, {}
        with patch("monifactory_assistant.game.world.atomic_json"):
            self.assertTrue(world.update(frame))
        recent = frame["t"] - 1000
        known = [
            {
                "x": x,
                "y": 64,
                "z": 0,
                "dimension": "test:world",
                "t": recent,
                "objets": [{"item": "test:plate", "n": 32}],
                "bloc": "minecraft:chest",
            }
            for x in (0, 16, -1)
        ]
        self.assertEqual({c["x"] for c in world.merged(Storage(known)).containers}, {16, -1})

    def test_malformed_trame_cannot_clear_full_chunk(self):
        world = object.__new__(World)
        world.last_t, world.blocks = 0, {}
        chest = {"p": [0, 64, 0], "b": "minecraft:chest", "o": [["test:plate", 4]]}
        frame = {"dimension": "test:world", "zone": [0, 0, 0, 0], "chunks_complets": [[0, 0]]}
        with patch("monifactory_assistant.game.world.atomic_json") as save:
            self.assertTrue(world.update({**frame, "t": 1000, "blocs": [chest]}))
            self.assertFalse(world.update({**frame, "t": 2000}))
            self.assertFalse(
                world.update({**frame, "t": 2000, "blocs": [{**chest, "p": [17, 64, 0]}]})
            )
            self.assertFalse(
                world.update({**frame, "t": 2000, "blocs": [{**chest, "o": [["test:plate", -1]]}]})
            )
            self.assertEqual(world.last_t, 1000)
            self.assertEqual(save.call_count, 1)
            self.assertEqual(len(world.containers()), 1)

    def test_poll_uses_local_receive_time_and_rejects_old_or_other_dimension_frames(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "monde.json"
            world = object.__new__(World)
            world.last_t, world.blocks, world.snapshot_stamp = 0, {}, None
            bridge = SimpleNamespace(dir=path.parent, read=lambda _: json.loads(path.read_text()))
            frame = {
                "dimension": "test:world",
                "zone": [0, 0, 0, 0],
                "blocs": [{"p": [0, 64, 0], "b": "minecraft:chest", "o": [["test:plate", 3]]}],
            }
            received = int(time.time() * 1000) - 1000
            path.write_text(json.dumps({**frame, "t": received - 180000}))
            os.utime(path, ns=(received * 1_000_000, received * 1_000_000))
            with patch("monifactory_assistant.game.world.atomic_json"):
                self.assertFalse(world.poll(bridge, "test:nether"))
                self.assertTrue(world.poll(bridge, "test:world"))
                self.assertEqual(world.last_t, received)
                self.assertTrue(world.active)
                self.assertEqual(world.containers()[0]["t"], received)
                path.write_text(json.dumps({**frame, "t": received + 180000}))
                stale = (received - 60000) * 1_000_000
                os.utime(path, ns=(stale, stale))
                self.assertFalse(world.poll(bridge, "test:world"))
                self.assertEqual(world.last_t, received)

    def test_multibyte_packet_reaches_the_existing_client_receiver(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("Node.js requis pour exécuter le script KubeJS simulé")
        root = Path(__file__).resolve().parents[1]
        server = (root / "serveur/assistant_ia_serveur.js").read_text()
        client = (root / "jeu/assistant_ia.js").read_text()
        receiver = client[
            client.index("function lirePartie(") : client.index(
                "NetworkEvents.dataReceived('assistant_ia_monde'"
            )
        ]
        harness = (
            """
        var Platform = {isLoaded: () => false};
        var Java = {loadClass: () => function () {}};
        var NetworkEvents = {dataReceived: function () {}};
        var ServerEvents = {tick: function () {}};
        """
            + server
            + receiver
            + """
        var mondeRecu = 0;
        var contexte = {monde: '', session: '', dimension: ''};
        function contexteCourant() {return contexte;}
        function memeContexte(a, b) {return a === b;}
        var DOSSIER = '';
        function premiereValeur(lectures) { return lectures[0](); }
        function nombre(lectures) { return Number(lectures[0]()); }
        var releve = null;
        var JsonIO = {
            parseRaw: texte => ({getAsJsonObject: () => JSON.parse(texte)}),
            write: (_, valeur) => { releve = valeur; }
        };
        const item = 'test:' + '物'.repeat(22000);
        let tailles = [];
        scannerPour({
            getName: () => ({getString: () => 'test'}), getX: () => 0, getZ: () => 0,
            server: {players: []},
            sendData: (_, data) => {
                for (let i = 0; i < data.n; i++) {
                    let octets = 0;
                    let fragment = data['p' + i];
                    for (let j = 0; j < fragment.length; j++) {
                        let code = fragment.charCodeAt(j);
                        octets += code >= 1 && code <= 127 ? 1 : code <= 2047 ? 2 : 3;
                    }
                    tailles.push(octets);
                }
                recevoirMonde({data: {getInt: k => data[k], getString: k => data[k]}});
            },
            level: {
                dimension: 'test:world',
                mayInteract: () => true, getChunkSource: () => ({getChunkNow: (x, z) =>
                    x === 0 && z === 0 ? {getBlockEntitiesPos: () => [0]} : null}),
                getBlock: () => ({x: 0, y: 64, z: 0, id: 'test:chest',
                    inventory: {getSlots: () => 1, getStackInSlot: () => ({
                        isEmpty: () => false, id: item, getCount: () => 1
                    })}})
            }
        }, []);
        console.log(JSON.stringify({tailles: tailles, intact: releve.blocs[0].o[0][0] === item}));
        """
        )
        run = subprocess.run(
            [node, "-"], input=harness, capture_output=True, text=True, timeout=10, check=True
        )
        result = json.loads(run.stdout)
        self.assertGreater(len(result["tailles"]), 1)
        self.assertLessEqual(max(result["tailles"]), 65535)
        self.assertTrue(result["intact"])
