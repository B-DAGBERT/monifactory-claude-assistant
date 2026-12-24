"""Relevés fictifs et parcours du paquet KubeJS jusqu'à la réponse stdio."""

import json
from copy import deepcopy

from monifactory_assistant.mcp_server.ports import DYES, paint
from monifactory_assistant.mcp_server.service import Service
from monifactory_assistant.mcp_server.snapshots import Snapshot, Unavailable, now_ms
from tests.mcp_client import connection
from tests.test_change_only_exports import JavaContract
from tests.test_kubejs_exports import PORT_SOURCES, PORT_STUBS, ROOT
from tests.test_mcp_server import Game, save
from tests.test_mcp_v2 import options

RED, BLUE = 0x993333, 0x334CB2
MOLD = "gtceu:ingot_casting_mold"
CENTRE = [3, 61, 3]
LEFT = [1, 61, 3]
BOTTOM = [3, 60, 3]
CTRL = [2, 60, 3]
OUT = [3, 61, 1]


def fixture(data):
    """Deux rangées de deux contrôleurs, sept entrées et trois sorties physiques."""
    data["etat"].update(version_mod="1.0.0-shared.91", versions_chargees={"gtceu": "7.5.3"})
    t = now_ms()
    machines, blocks, colors = [], [], []
    data["base"].update(machines=machines, tuyaux=[], version_serveur=16, recu=t)
    data["monde"].update(
        v=16, recu=t, zone=[-2, -2, 2, 2], blocs=blocks, peintures={"t": t, "lignes": colors}
    )

    def add(p, name, **details):
        i = len(machines)
        m = dict(p=p, b="gtceu:" + name, machine_epoch=i + 1, sample_ms=t, **details)
        machines.append(m)
        blocks.append(dict(p=p, b=m["b"], m=dict(f=True, machine_epoch=i + 1)))
        return m

    controllers = [
        add([x, y, 3], "vacuum_freezer", f=1, parts=[]) for x in (2, 4) for y in (60, 62)
    ]

    def part(p, name, rgb, mode=None, **details):
        links = [c for c in controllers if all(abs(a - b) <= 1 for a, b in zip(p[:2], c["p"][:2]))]
        for c in links:
            c["parts"].append(p)
        colors.append(dict(i=len(machines), rgb=rgb, ds=mode))
        add(p, name, ctrl=[c["p"] for c in links], **details)

    for y in (60, 62):
        part([3, y, 3], "lv_input_bus", RED, 0, o=[[MOLD, 1]], ci=0)
        part([3, y, 1], "hv_output_hatch", -1, fl=[["", 0, 64000]])
    for x in (1, 5):
        part([x, 61, 3], "lv_input_bus", BLUE, 1, ds=1)
    for x, color in ((2, RED), (4, BLUE)):
        part([x, 61, 3], "lv_input_hatch", color, fl=[["gtceu:liquid_helium", 500, 16000]])
    part(CENTRE, "ev_input_hatch_9x", -1, fl=[["", 0, 16000]] * 9)
    part(OUT, "hv_output_bus", RED)


class Ports(Game, JavaContract):
    def setUp(self):
        super().setUp()
        fixture(self.data)
        save(self.directory, self.data)

    def call(self, name="machines", p=BOTTOM, **args):
        return Service(self.reader, history=False).call(
            name, options(detail="detailed", position=p, simulation=None, **args)
        )

    def test_native_packet_to_serialized_mcp_and_change(self):
        output = self.compile_and_run(
            PORT_STUBS,
            [*PORT_SOURCES, str(ROOT / "tests/java/fr/assistantia/PeinturesGregTechTest.java")],
            "fr.assistantia.PeinturesGregTechTest",
        )
        frames = [json.loads(line) for line in output.splitlines() if line.startswith("{")]
        self.assertEqual(len(frames), 3)
        with connection(self.game) as client:
            for frame, rgb, mode, fluid in zip(
                frames, [RED, BLUE, None], [False, True, True], [RED, -1, 0]
            ):
                t = now_ms()
                self.data["monde"] = frame
                p, q = [b["p"] for b in frame["blocs"][:2]]
                parts = [
                    dict(
                        p=b["p"],
                        b=b["b"],
                        sample_ms=t,
                        ctrl=[CTRL],
                        machine_epoch=b["m"]["machine_epoch"],
                    )
                    for b in frame["blocs"][:2]
                ]
                self.data["base"].update(
                    recu=t,
                    machines=[
                        *parts,
                        dict(
                            b="gtceu:vacuum_freezer",
                            p=CTRL,
                            f=1,
                            machine_epoch=3,
                            parts=[p, q],
                            sample_ms=t,
                        ),
                    ],
                )
                save(self.directory, self.data)
                result = client.call("machines", position=p, detail="detailed")
                self.assertFalse(result.get("isError"), result)
                bus = result["structuredContent"]["observations"][0]
                self.assertEqual(bus["paint"].get("raw"), rgb)
                self.assertIs(bus["distinct"], mode)
                self.assertEqual(bus["handler_group"], "BUS_DISTINCT" if mode else "#993333")
                response = client.call("multiblocks", position=CTRL, detail="detailed")[
                    "structuredContent"
                ]
                self.assertFalse(response["truncated"])
                b, h = response["observations"][0]["parts"]
                self.assertEqual(b["paint"].get("raw"), rgb)
                self.assertEqual(h["paint"]["raw"], fluid)
                self.assertEqual(b["paint"]["source"], "monde.json")
                self.assertGreaterEqual(b["paint"]["age_ms"], 0)
                self.assertEqual(b["source"], "base.json")
                self.assertGreaterEqual(b["age_ms"], 0)
                self.assertEqual(b["ctrl"], [CTRL])
                self.assertEqual(b["paint"]["state"], "unknown" if rgb is None else "painted")

    def test_map_colors_and_sentinel(self):
        self.assertEqual(len(DYES), 16)
        self.assertEqual(paint(-1.0), {"state": "undyed", "raw": -1})
        self.assertEqual(paint(0), dict(state="painted", raw=0, rgb="#000000", dye=None))
        self.assertEqual(paint(0x191919)["dye"], "Black")
        self.assertEqual(paint(RED)["dye"], "Red")
        self.assertEqual(paint(BLUE)["dye"], "Blue")
        for n in (None, True, False, "0", -2, 0.5, 0x1000000, float("inf"), float("nan")):
            self.assertEqual(paint(n)["state"], "unknown")

    def test_groups_shared_molds_nonuple_and_outputs(self):
        response = self.call("multiblocks", CENTRE)
        self.assertEqual((response["total"], response["returned"]), (4, 4))
        self.assertEqual(
            response["physical_ports"],
            {
                "inputs": 7,
                "outputs": 3,
                "input_items_seen": {MOLD: 2},
                "input_fluids_mb_seen": {"gtceu:liquid_helium": 1000},
            },
        )
        physical = {}
        for row in response["observations"]:
            self.assertTrue(row["parts_complete"])
            self.assertEqual(len(row["parts"]), 6)
            for part in row["parts"]:
                self.assertIn(list(row["position"]), part["ctrl"])
                physical[tuple(part["position"])] = part
            groups = row["port_routing"]["groups"]
            (distinct,) = [r for r in groups if r["group"] == "BUS_DISTINCT"]
            self.assertEqual(len(distinct["inputs"]), 1)
            self.assertNotIn(OUT, distinct["outputs"])
            (red,) = [r for r in groups if r["group"] == "#993333"]
            self.assertIn(CENTRE, red["inputs"])
            self.assertIn(OUT, red["outputs"])
            x = row["position"][0]
            self.assertEqual([x, 61, 3] in red["inputs"], x == 2)
            if x == 4:
                (blue,) = [r for r in groups if r["group"] == "#334CB2"]
                self.assertNotIn(OUT, blue["outputs"])
                self.assertNotIn(BOTTOM, blue["inputs"])
        self.assertEqual(len(physical), 10)
        self.assertEqual(sum(m.get("o") == [[MOLD, 1]] for m in physical.values()), 2)
        self.assertEqual(physical[tuple(BOTTOM)]["circuit"], 0)
        self.assertEqual(len(physical[tuple(CENTRE)]["fl"]), 9)
        self.assertEqual(len(physical[tuple(CENTRE)]["ctrl"]), 4)
        for pos, part in physical.items():
            machine = self.call(p=pos)["observations"][0]
            self.assertEqual(machine["handler_group"], part["handler_group"])
            self.assertEqual(machine["paint"]["raw"], part["paint"]["raw"])

    def test_shared_92_and_93_accept_16_to_19_without_reusing_old_paint_evidence(self):
        for mod in ("1.0.0-shared.92", "1.0.0-shared.93", "1.0.0-shared.94"):
            self.update("etat", version_mod=mod)
            for version in (16, 17, 18, 19, 20):
                self.update("monde", v=version)
                self.update("base", version_serveur=version)
                self.assertEqual(self.call()["observations"][0]["paint"]["raw"], RED)
        self.update("etat", version_mod="1.0.0-shared.91")
        self.assertEqual(self.call()["observations"][0]["paint"]["reason"], "unsupported_client")

    def test_legacy_and_conflicting_distinct(self):
        self.update("etat", version_mod="1.0.0-shared.90")
        self.assertIs(self.call(p=LEFT)["observations"][0]["distinct"], True)
        old = self.call()["observations"][0]
        self.assertIsNone(old["distinct"])
        self.assertEqual(old["paint"]["reason"], "unsupported_client")
        self.update("monde", v=15)
        self.assertEqual(self.call()["observations"][0]["paint"]["reason"], "unsupported_server")
        self.data["base"]["machines"][4]["ds"] = 1
        save(self.directory, self.data)
        row = self.call()["observations"][0]
        self.assertTrue(row["distinct_conflict"])
        self.assertIsNone(row["handler_group"])

    def test_controller_proof_and_replaced_version(self):
        snapshot = Snapshot(self.reader)
        self.assertEqual(snapshot.port_details()[tuple(BOTTOM)]["paint"]["raw"], RED)
        self.update("etat", versions_chargees={"gtceu": "unknown"})
        with self.assertRaises(Unavailable):
            snapshot.verify()
        self.assertEqual(self.call()["observations"][0]["paint"]["reason"], "unsupported_gtceu")
        for case in ("parts", "epoch", "formed", "partial", "duplicate"):
            with self.subTest(case=case):
                data = deepcopy(self.data)
                ctrl = data["monde"]["blocs"][0]["m"]
                bus = data["base"]["machines"][4]
                if case == "parts":
                    data["base"]["machines"][0]["parts"].remove(BOTTOM)
                if case == "epoch":
                    ctrl.pop("machine_epoch")
                if case == "formed":
                    ctrl["f"] = False
                if case == "partial":
                    bus["ctrl_partial"] = True
                if case == "duplicate":
                    bus["ctrl"].append(CTRL)
                save(self.directory, data)
                part = self.call()["observations"][0]
                self.assertEqual(part["paint"]["reason"], "unverified_links")
                self.assertTrue(part["ctrl_partial"])

    def test_world_only_and_replaced_color(self):
        (self.directory / "base.json").unlink()
        before = self.call()["observations"][0]
        self.assertEqual(before["source"], "monde.json")
        self.assertNotIn("ctrl", before)
        self.assertEqual(before["paint"]["raw"], RED)
        samples = self.data["monde"]["peintures"]
        samples["lignes"][0]["rgb"] = BLUE
        self.update("monde", peintures=samples)
        self.assertEqual(self.call()["observations"][0]["paint"]["raw"], BLUE)
        self.update("monde", peintures=None)
        self.assertEqual(self.call()["observations"][0]["paint"]["state"], "unknown")

    def test_incomplete_or_incompatible_observations(self):
        for case in (
            "age",
            "session",
            "dimension",
            "world",
            "missing",
            "invalid",
            "duplicate",
            "chunk",
            "identity",
            "same_epoch",
            "different_epoch",
            "block",
            "version",
            "time",
        ):
            with self.subTest(case=case):
                data = deepcopy(self.data)
                w, b = data["monde"], data["base"]
                rows = w["peintures"]["lignes"]
                if case == "session":
                    w["session_monde"] = "3" * 32
                if case == "dimension":
                    w["dimension_monde"] = "test:other"
                if case == "world":
                    w["monde_actif"] = "m1_" + "4" * 64
                if case == "missing":
                    rows[0].pop("rgb")
                if case == "invalid":
                    rows[0]["rgb"] = False
                if case == "duplicate":
                    rows.append(rows[0])
                if case == "chunk":
                    w["chunks_complets"] = []
                if case == "identity":
                    b["machines"][4].pop("machine_epoch")
                if case == "same_epoch":
                    b["machines"][5]["machine_epoch"] = 5
                if case == "different_epoch":
                    b["machines"][4]["machine_epoch"] = 800
                if case == "block":
                    b["machines"][4]["b"] = "gtceu:hv_input_bus"
                if case == "version":
                    b["version_serveur"] = 15
                if case == "time":
                    w["peintures"]["t"] = w["recu"] - 1
                save(self.directory, data)
                if case == "age":
                    self.update("monde", t=now_ms() - 16000)
                result = self.call()
                for part in result["observations"]:
                    self.assertEqual(part["paint"]["state"], "unknown")
                self.assertNotIn("#993333", json.dumps(result))

    def test_revocation_reconnection_and_pagination(self):
        first = self.call("multiblocks", CENTRE, limit=1)
        second = self.call("multiblocks", CENTRE, limit=1, cursor=first["next_cursor"])
        self.assertNotEqual(
            first["observations"][0]["position"], second["observations"][0]["position"]
        )
        snap = Snapshot(self.reader)
        self.assertTrue(snap.port_details())
        self.update("monde", blocs_masques=[BOTTOM])
        with self.assertRaises(Unavailable):
            snap.verify()
        self.assertFalse(self.call()["observations"])
        self.assertFalse(self.call("multiblocks", CTRL)["observations"])
        self.update("monde", blocs_masques=[], droits_indisponibles=True)
        self.assertFalse(self.call()["observations"])
        save(self.directory, self.data)
        self.update("identite_monde", session="4" * 32)
        self.update("etat", session_monde="4" * 32)
        self.assertFalse(self.call()["observations"])
