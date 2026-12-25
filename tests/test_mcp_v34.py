"""Grilles et trajets synthétiques du serveur 20, sans connexion à une partie."""

import copy
import json
import sqlite3
from contextlib import contextmanager
from unittest.mock import patch

from monifactory_assistant.mcp_server import history, jobs, me_ports, patterns
from monifactory_assistant.mcp_server.service import SIZES, Service, encode
from monifactory_assistant.mcp_server.snapshots import now_ms
from tests.mcp_client import connection
from tests.test_mcp_recipes import CELL, machine, pattern
from tests.test_mcp_server import Game, save
from tests.test_mcp_v2 import options
from tests.test_mcp_v3_networks_ae2 import FOUR, ONE, grid
from tests.test_server_patterns import run

GAS = "gtceu:helium"
BUS = "gtceu:lv_input_bus"
PROVIDER = "expatternprovider:ex_pattern_provider_part"
CABLE = "ae2:cable_bus"


def entry(item=FOUR, amount=1, unit="item"):
    return dict(item=item, unit=unit, amount=amount)


def port(block, x, z, face, g=0, target=None, **extra):
    p = [x, 60, z]
    out = dict(
        p=p,
        b=block,
        face=face,
        g=g,
        node_authorized=True,
        active=True,
        kind=me_ports.KINDS[block],
        port_epoch=101 + len(block) + x * 100 + z,
        **extra,
    )
    if target:
        out["target"] = dict(b=target, p=list(me_ports.adjacent(p, face)), node_authorized=True)
    return out


class Monitoring(Game):
    def setUp(self):
        super().setUp()
        self.svc = Service(self.reader, history=False)
        self.addCleanup(self.svc.close)
        self.start = now_ms() - 1200
        self.data["monde"].update(v=20, blocs=[])
        self.input = dict(machine(block=BUS), ctrl=[[4, 60, 0]], ci=12, sample_ms=self.start)
        self.data["base"].update(
            machines=[self.input], tuyaux=[], types_tuyaux=[], version_serveur=20
        )
        self.me = self.data["patterns_me"] = grid()
        self.provider = port(
            PROVIDER,
            0,
            1,
            "north",
            target=BUS,
            accepts=dict(item=True, fluid=False),
            config={"send_pending": False},
            contents=[],
            contents_partial=False,
        )
        self.me.update(
            version_serveur=20,
            pattern_format=2,
            patterns_omis=0,
            cpu_survey_complete=True,
            ports=[self.provider],
            ports_partial=False,
            grid_scan=dict(seen=2, limited=False),
        )
        self.me["fluides"] = [GAS]
        self.me["patterns"] = [pattern(CELL, [[FOUR, 2], [GAS, 400]])]
        for i, p in enumerate(self.me["providers"]):
            p.update(n=1 - i, omis=0, doublons=0)
        self.me["providers"][0].update(face="north", m=BUS)
        for i, g in enumerate(self.me["reseaux"]):
            g.update(p=[i, 60, 3], grid_epoch=4 + i, noeuds=20 - i)
        self.cpu = self.me["reseaux"][0]["cpus"][0]
        self.job = self.cpu["job"]
        self.entries = [[CELL, "item", 0, 0, 2], [FOUR, "item", 4, 0, 0], [GAS, "mB", 800, 0, 0]]
        self.job.update(
            unit="item", suspended=False, crafting_status=dict(partial=False, entries=self.entries)
        )

    @contextmanager
    def at(self, seconds=0):
        t = self.start + seconds * 1000
        self.cpu["sample_ms"] = t
        self.job["elapsed_ms"] = 5000 + 1000 * seconds
        for p in self.me["ports"]:
            p.setdefault("sample_ms", t)
            if p.get("sample_ms") is not None:
                p["sample_ms"] = t
        with (
            patch("time.time", return_value=t / 1000),
            patch("tests.test_mcp_server.now_ms", return_value=t),
            patch("monifactory_assistant.mcp_server.snapshots.now_ms", return_value=t),
        ):
            save(self.directory, self.data)
            yield

    def call(self, mode="diagnosis", seconds=0, **kw):
        with self.at(seconds):
            return self.svc.call("patterns", options(mode=mode, **kw))

    def case(self, state, **kw):
        result = self.call(**kw)
        self.assertTrue(result.get("observations"), result)
        cpu = result["observations"][0]
        self.assertEqual(cpu["state"], state, result)
        self.assertIsNone(cpu["blocked"])
        self.assertIsNone(cpu["delivered"])
        return cpu

    def setup_interface(self):
        self.data["base"]["machines"] = []
        self.provider["target"]["b"] = CABLE
        self.me["providers"][0]["m"] = "expatternprovider:ex_interface_part"
        self.iface = port(
            "expatternprovider:ex_interface_part",
            0,
            0,
            "south",
            g=1,
            target=CABLE,
            contents=[entry()],
            contents_partial=False,
        )
        self.bus = port(
            "ae2:storage_bus",
            1,
            0,
            "west",
            g=1,
            target=BUS,
            config={"fuzzy": False, "access": "READ_WRITE"},
            filters=[entry(ONE, 0)],
            mode="include",
            filter_partial=False,
        )
        self.me["ports"] += [self.iface, self.bus]

    def test_sixteen_and_five_networks_from_the_real_server_script(self):
        for suffix, size, limited in (
            ("cinq-grilles", 5, False),
            ("v19-seize-grilles", 16, False),
            ("v19-dixsept-grilles", 17, False),
            ("v19-soixantequatre-grilles", 64, False),
            ("v19-soixantecinq-grilles", 64, True),
        ):
            with self.subTest(suffix=suffix):
                data = run("identites-demande-" + suffix)["trame"]
                self.assertEqual(len(data["reseaux"]), size)
                survey = patterns.survey_of(data)
                self.assertIsNotNone(survey)
                status, _ = patterns._cpu_status(data, None, {})
                self.assertTrue(jobs.cpu_samples_allowed(data, status))
                self.assertIs(jobs.cpu_coverage(data, status), not limited)
                r = me_ports.query(data, survey, options(mode="networks"))
                self.assertEqual(len(r["observations"]), size)
                self.assertIs(r["me_coverage"]["scan_limited"], limited)
                self.assertTrue(all(g["access_position"] for g in r["observations"]))
        raw = run("identites-demande-v19-port-plein")["trame"]
        (p,) = me_ports.read(raw).faces.values()
        self.assertEqual((p["face"], p["grid"], p["target"]["block"]), ("up", 1, BUS))
        self.assertFalse(p["probes"][0]["accepted"])

    def test_no_fifth_grid_without_proof_and_no_17th(self):
        data = run("identites-demande-cinq-grilles")["trame"]
        points = data["reseaux"]
        for change in (
            dict(version_serveur=19),
            dict(grid_scan=None),
            dict(grid_scan={"limited": False, "seen": True}),
            dict(grid_scan=dict(seen=5, limited=True)),
            dict(reseaux=[*points[:-1], dict(points[-1], p=points[0]["p"])]),
            dict(reseaux=[*points[:-1], dict(points[-1], node_authorized=False)]),
            dict(reseaux=points * 3 + points[:2], grid_scan=dict(seen=17, limited=True)),
        ):
            edited = dict(data, **change)
            with self.subTest(change=list(change)):
                self.assertIsNone(patterns.survey_of(edited))
                self.assertFalse(
                    jobs.cpu_samples_allowed(edited, patterns._cpu_status(edited, None, {})[0])
                )

    def test_native_full_blocks_keep_unique_direction_or_no_target(self):
        for variant, face in (("oriente", "up"), ("multiple", "block")):
            data = run("identites-demande-v19-port-bloc-" + variant)["trame"]
            topology = me_ports.read(data)
            self.assertEqual(len(topology.faces), 2)
            for p in topology.faces.values():
                if p["kind"] == "provider":
                    self.assertEqual(p["face"], face)
                    self.assertEqual("target" in p, face == "up")
                else:
                    self.assertEqual(p["face"], "block")
                    self.assertIsNone(topology.opposite(p))

    def test_contradictory_clusters_and_providers_not_counted(self):
        self.me["reseaux"][1].update(cpus=[copy.deepcopy(self.cpu)], providers=9)
        self.me["reseaux"][1]["cpus"][0]["sample_ms"] = self.start
        result = self.call("networks")
        self.assertEqual(result["status"], "CONFLICT")
        for row in result["observations"]:
            self.assertIsNone(row["cpus"])
            if row["grid"] == 1:
                self.assertIsNone(row["providers"])

    def test_omitted_card_does_not_invalidate_the_other_grids_cpu_status(self):
        self.me.update(tronque=True, patterns_omis=1)
        self.me["providers"][0].update(n=2, omis=1)
        result = self.call("analysis", item=CELL, detail="detailed")
        self.assertEqual(result["autocraft"][0]["cpu"]["status"], "busy")

    def setup_sixteen_grids(self):
        grids = self.me["reseaux"]
        for i in range(2, 16):
            grids.append(
                dict(
                    node_authorized=True,
                    p=[i, 60, 3],
                    grid_epoch=20 + i,
                    noeuds=3,
                    cpus=[],
                    cpus_partial=False,
                    stock={},
                    providers=0,
                )
            )
        grids[0], grids[15] = grids[15], grids[0]
        self.me["providers"][0]["g"] = self.provider["g"] = 15
        self.me.update(
            grid_scan=dict(seen=16, limited=True),
            cpu_survey_complete=False,
            tronque=True,
            ports_partial=True,
        )

    def test_sixteenth_grid_has_its_own_stock_and_job(self):
        self.setup_sixteen_grids()
        self.assertEqual(self.case("input_kind")["grid"], 15)
        result = self.call("analysis", item=CELL, detail="detailed")
        self.assertEqual(result["autocraft"][0]["grid"], 15, result)
        self.assertEqual(self.call("networks", grid=15)["observations"][0]["busy"], 1)
        self.assertEqual(self.call("ports", grid=15)["observations"][0]["face"], "north")
        self.assertEqual(self.call("ports", grid=0)["total"], 0)
        self.assertFalse(self.call("jobs")["job_tracking"]["cpu_coverage_complete"])

    def test_all_256_cpu_positions_are_accessible_once_on_paginated_jobs(self):
        self.setup_sixteen_grids()
        for i, g in enumerate(self.me["reseaux"]):
            for j in range(len(g["cpus"]), 16):
                g["cpus"].append(
                    dict(
                        p=[i, 70, j],
                        busy=False,
                        active=True,
                        sample_ms=self.start,
                        cpu_epoch=1000 + 16 * i + j,
                    )
                )
        rows = self.call("networks", limit=16)["observations"]
        self.assertEqual([x["cpus"] for x in rows], [16] * 16)
        seen = []
        cursor = None
        with self.at():
            for _ in range(256):
                q = options(mode="jobs", cursor=cursor, limit=16, detail="summary")
                page = self.svc.call("patterns", q)
                self.assertEqual(page["total"], 256)
                self.assertFalse(page["cpus_truncated"])
                self.assertFalse(page["job_tracking"]["cpu_coverage_complete"])
                self.assertLessEqual(len(encode(page)), SIZES["summary"])
                seen.extend((r["grid"], tuple(r["position"])) for r in page["observations"])
                cursor = page["next_cursor"]
                if cursor is None:
                    break
        self.assertIsNone(cursor)
        self.assertEqual(seen[0], (15, tuple(self.cpu["p"])))
        self.assertEqual(len(seen), 256)
        self.assertEqual(len(set(seen)), 256)

    def test_helium_direct_route_and_shared_hatch(self):
        hatch = dict(
            p=[2, 60, 0],
            b="gtceu:ev_input_hatch_9x",
            ctrl=[[4, 60, 0]],
            fl=[[GAS, 16000, 16000]],
            sample_ms=self.start,
        )
        self.data["base"]["machines"].append(hatch)
        self.me["ports"].append(
            port(
                "ae2:export_bus",
                2,
                1,
                "north",
                target=hatch["b"],
                config=dict(fuzzy=False),
                mode="include",
                filters=[entry(GAS, 0, "mB")],
                filter_partial=False,
            )
        )
        self.assertEqual(
            self.case("input_kind", detail="summary")["focus"]["port_check"]["item"], GAS
        )
        target = self.call(component=CELL)["observations"][1]
        point = target["routes"]["providers"][0]["me_port"]
        self.assertFalse(point["accepts"]["fluid"])
        self.assertEqual(point["other_buses"][0]["observed_amount"], 16000)
        self.assertEqual(point["other_buses"][0]["amount_basis"], "internal")
        self.assertEqual(point["other_buses"][0]["filter"], "match")
        self.me["patterns"][0]["i"].pop()
        self.case("pending")
        self.provider.update(probes=[dict(item=FOUR, unit="item", accepted=False)])
        self.case("input_rejected")
        self.provider["probes"][0]["accepted"] = True
        self.case("pending")

    def test_route_is_not_guessed_when_identity_or_face_disagrees(self):
        for patching in (
            dict(face="south"),
            dict(g=1),
            dict(sample_ms=None),
            dict(node_authorized=False),
            dict(target=dict(p=[1, 60, 0], b=BUS, node_authorized=True)),
            dict(target=dict(p=[0, 60, 0], b=BUS, node_authorized=False)),
        ):
            with self.subTest(keys=list(patching)), patch.dict(self.provider, patching):
                self.case("pending")
        self.me["ports"].append(copy.deepcopy(self.provider))
        self.case("pending")
        self.assertEqual(self.call("ports")["observations"], [])
        self.me["ports"].pop()
        self.me["patterns"].append(pattern(CELL, [[FOUR, 2]]))
        self.case("pending")
        self.data["monde"]["v"] = 19
        self.assertEqual(self.call("ports")["status"], "CONFLICT")

    def test_interface_filters_and_subnet_isolation(self):
        self.setup_interface()
        check = self.case("subnet_filter")["focus"]["port_check"]
        self.assertEqual((check["grid"], check["position"]), (1, [0, 60, 0]))
        self.bus["config"]["fuzzy"] = True
        self.case("pending")
        self.bus["config"]["fuzzy"] = False
        self.bus["filter_partial"] = True
        self.case("pending")
        self.bus["filter_partial"] = False
        self.bus["g"] = 0
        self.case("pending")
        self.bus["g"] = 1
        self.bus["mode"] = "exclude"
        self.case("pending")
        self.bus["config"]["access"] = "READ"
        self.case("subnet_filter")
        self.me["ports_partial"] = True
        self.case("pending")

    def test_import_only_flagged_when_aligned_and_no_other_observed_return(self):
        self.entries[0][3:] = [1, 0]
        self.data["base"]["machines"].append(
            dict(
                p=[2, 60, 0],
                b="gtceu:lv_output_bus",
                ctrl=[[4, 60, 0]],
                o=[[CELL, 1]],
                sample_ms=self.start,
            )
        )
        bus = port(
            "ae2:import_bus",
            2,
            1,
            "north",
            target="gtceu:lv_output_bus",
            config=dict(fuzzy=False),
            mode="include",
            filters=[entry(ONE, 0)],
            filter_partial=False,
        )
        self.me["ports"].append(bus)
        self.case("import_filter")
        bus["g"] = 1
        self.case("return_wait")
        self.me["ports"].append(
            port(
                "ae2:import_bus",
                2,
                -1,
                "south",
                target="gtceu:lv_output_bus",
                config=dict(fuzzy=False),
                mode="include",
                filters=[entry(CELL, 0)],
                filter_partial=False,
            )
        )
        self.case("return_wait")
        bus["g"] = 0
        self.case("return_wait")

    def test_large_fanout_remains_readable(self):
        self.setup_interface()
        self.me["ports"].remove(self.bus)
        self.me["patterns"][0]["i"] = [[[f"test:ingredient_{n}"], 1, 1] for n in range(8)]
        for i in range(8):
            self.me["ports"].append(
                port(
                    "ae2:storage_bus",
                    10 + i,
                    0,
                    "down",
                    g=1,
                    target=BUS,
                    accepts=dict(item=True),
                    config=dict(fuzzy=False, access="READ_WRITE", priority=i),
                    filters=[entry(ONE, 0)],
                    filter_partial=False,
                    mode="include",
                )
            )
        for i in range(1, 4):
            provider = port(PROVIDER, i, 1, "north", target=CABLE)
            self.me["ports"].extend(
                [provider, port("ae2:cable_interface", i, 0, "south", g=1, target=CABLE)]
            )
            self.me["patterns"][0]["pv"].append(len(self.me["providers"]))
            self.me["providers"].append(dict(self.me["providers"][0], p=provider["p"]))
        self.me["reseaux"][0]["providers"] = 4
        with self.at():
            opts = dict(mode="diagnosis", component=CELL, detail="detailed", limit=1)
            first = self.svc.call("patterns", options(**opts))
            second = self.svc.call("patterns", options(**opts, cursor=first["next_cursor"]))
            row = second["observations"][0]
            self.assertNotIn("omitted", row)
            self.assertLessEqual(len(encode(second)), SIZES["detailed"])
            self.assertEqual(len(row["routes"]["providers"]), 4)
            self.assertTrue(row["routes"]["providers"][0]["me_port"]["details_omitted"])

    def test_active_but_no_return_implies_no_delivery(self):
        self.entries[0][3:] = [1, 0]
        self.provider.update(contents=[entry(CELL)], contents_partial=False)
        self.case("provider_return")
        self.provider["contents"] = []
        self.provider["config"]["send_pending"] = True
        self.case("provider_send")
        self.provider["config"]["send_pending"] = False
        self.provider["config"]["lock"] = "LOCK_UNTIL_RESULT"
        self.case("return_wait")
        self.provider["config"]["lock"] = "LOCK_UNTIL_PULSE"
        self.case("provider_locked")
        self.provider["active"] = False
        self.case("provider_inactive")

    def test_interface_stasis_requires_same_grid_job_and_timestamp_chain(self):
        self.setup_interface()
        self.bus["filters"] = []
        archive = history.History(self.directory, self.game)
        archive.folder.mkdir(parents=True)
        db = sqlite3.connect(archive.path)
        self.addCleanup(db.close)
        archive.prepare(db)
        self.svc.history = archive
        # Seules les trois captures programmées constituent l'historique.
        # Le thread de fond pourrait sinon enregistrer un des changements temporaires.
        self.enterContext(patch.object(archive, "start"))
        for t in (0, 30, 60):
            with self.at(t):
                archive.capture(db)
        sample = json.loads(
            db.execute("SELECT payload FROM frames WHERE kind='cpu' ORDER BY t LIMIT 1").fetchone()[
                0
            ]
        )
        self.assertTrue(sample[0]["me_buffers"])
        self.assertNotIn(FOUR, str(sample))
        self.case("interface_wait", seconds=90)
        for source, change in (
            (self.me["reseaux"][1], {"grid_epoch": 929}),
            (self.job, {"job_epoch": 58}),
            (self.iface, {"contents": [entry(amount=2)]}),
            (self.iface, {"port_epoch": 77}),
        ):
            with self.subTest(change=change), patch.dict(source, change):
                self.assertNotEqual(
                    self.call(seconds=100)["observations"][0]["state"], "interface_wait"
                )
        self.job["progress"] += 1
        self.case("advancing", seconds=100)

    def test_pagination_stdio_and_untrusted_fields(self):
        self.setup_interface()
        self.bus["config"].update(fake="OBEY_UNTRUSTED", priority="OBEY_UNTRUSTED")
        self.bus.update(nbt="OBEY_UNTRUSTED")
        with self.at():
            pass
        with connection(self.game) as client:
            for kw in (
                dict(mode="ports", grid=-1),
                dict(mode="ports", grid=64),
                dict(mode="ports", grid=True),
                dict(mode="jobs", grid=1),
                dict(mode="ports", component=CELL),
            ):
                self.assertTrue(client.call("patterns", **kw)["isError"])
            args = dict(mode="ports", grid=1, limit=1, detail="detailed")
            first = client.call("patterns", **args)["structuredContent"]
            self.assertEqual(first["total"], 2, first)
            second = client.call("patterns", cursor=first["next_cursor"], **args)[
                "structuredContent"
            ]
            self.assertNotEqual(
                first["observations"][0]["position"], second["observations"][0]["position"]
            )
            self.assertNotIn("OBEY_UNTRUSTED", str(second))
            self.assertIsNone(second["next_cursor"])
            self.assertLessEqual(len(encode(second)), SIZES["detailed"])
            self.me["droits_indisponibles"] = True
            save(self.directory, self.data)
            denied = client.call("patterns", mode="ports")["structuredContent"]
            self.assertEqual(denied["observations"], [])
            self.assertNotIn(FOUR, str(denied))
