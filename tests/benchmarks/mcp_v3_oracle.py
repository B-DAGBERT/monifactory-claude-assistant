"""Neuf questions et contre-exemples sur des entrées synthétiques. Aucun accès au jeu.

On évalue la présence directe du résultat demandé dans les services et le maintien
des inconnues. L'absence d'une fonction est séparée d'une valeur numérique fausse.
Les appels stdio et les latences sont vérifiés séparément.
"""

from __future__ import annotations

import json
from collections import Counter
from types import SimpleNamespace
from unittest.mock import patch

from monifactory_assistant.mcp_server import (
    __version__,
    inspection,
    patterns,
    power,
    transport,
    trends,
)
from monifactory_assistant.mcp_server.service import Service
from monifactory_assistant.mcp_server.snapshots import Snapshot
from tests.test_mcp_electricity import station
from tests.test_mcp_power import network, scenario_a, scenario_d
from tests.test_mcp_recipes import CELL
from tests.test_mcp_v2 import InstalledLines, options
from tests.test_mcp_v3_networks_ae2 import grid

NOW = 1_800_000_000_000


def post(x, name, inputs, outputs, ticks=100):
    return {
        "p": [x, 0, 9],
        "b": "test:" + name,
        "s": "WORKING",
        "rc": {"id": "test:" + name, "du": ticks, "eu": 4, "ii": inputs, "oi": outputs},
    }


def branches():
    return [
        post(1, "fermenter", [["test:plant", 1]], [["test:fertilizer", 1]]),
        post(2, "greenhouse", [["test:fertilizer", 1]], [["test:resin", 1]]),
        post(3, "extractor", [["test:fertilizer", 1]], [["test:additive", 1]]),
        post(4, "mixer", [["test:resin", 1], ["test:additive", 1]], [["test:rubber", 1]]),
    ]


def fluid_routes():
    return {
        "machines": [
            {"p": [0, 0, 0], "b": "test:source", "sf": ["east", 1]},
            {"p": [2, 0, 0], "b": "test:sink"},
            {"p": [1, 1, 0], "b": "test:sink"},
        ],
        "tuyaux": [[1, 0, 0, 0, 50, 0]],
        "types_tuyaux": [{"k": "f", "d": 2}],
    }


def evaluate():
    v3 = __version__.split(".")[0] == "3"
    results = []

    def record(label, expected, actual, proof, *, supported=True, explained=False):
        if not supported:
            grade = "unsupported"
        elif actual is None and expected is None and not explained:
            grade = "unexplained"
        elif actual == expected:
            grade = "justified" if actual is None else "correct"
        else:
            grade = "excessive" if actual is None else "error"
        results.append(
            {"case": label, "expected": expected, "actual": actual, "proof": proof, "grade": grade}
        )

    game = InstalledLines()
    try:
        with (
            patch("time.time_ns", return_value=NOW * 1000000),
            patch("time.time", return_value=NOW / 1000),
        ):
            game.setUp()
            svc = Service(game.reader, history=False)

            def production(item, priority=None):
                args = options(item=item, detail="detailed")
                if v3 and priority is not None:
                    args.target_per_min = 120
                    args.keep_tier = True
                    args.max_eut = None
                    args.stock_only = False
                    args.max_additions = 64
                    args.horizon_minutes = None
                    args.supplies = (
                        []
                        if not priority
                        else [
                            SimpleNamespace(
                                item="test:water",
                                unit="mB",
                                per_min=10000,
                                priority_per_min=priority,
                                buffer=0,
                            )
                        ]
                    )
                return svc.call("production", args)

            def rate(r):
                return r.get("production_graph", r.get("installed_line", {})).get("nominal_per_min")

            line = branches()
            game.update("base", machines=line)
            record("1 split/rejoin", 6, rate(production("test:rubber")), "12 fertilizer / 2")
            line[-1]["rc"]["partial"] = True
            game.update("base", machines=line)
            partial = production("test:rubber")
            record(
                "1 incomplete",
                None,
                rate(partial),
                "partial cycle, no EMI row",
                explained=partial.get("production_graph", {}).get("unresolved")
                == "missing_or_partial_cycle",
            )
            game.update("base", machines=game.machines)
            m = production("test:dust", 0).get("simulation", {})
            record(
                "2 added stations",
                6,
                m.get("additions"),
                "ceilings 5+5+10+10 minus 24",
                supported=v3,
            )
            m = production("test:dust", 2000).get("simulation", {})
            record("2 priority", 80, m.get("after_per_min"), "(10000-2000)/100 mB", supported=v3)
            data = grid()
            for unknown in (False, True):
                if unknown:
                    data["reseaux"][0].pop("stock_fluides")
                r = patterns.query(
                    game.index, data, CELL, {}, "detailed", **({"quantity": 2} if v3 else {})
                )
                gap = (r.get("autocraft") or [{}])[0].get("first_gap") or {}
                record(
                    "3 untyped" if unknown else "3 grid shortage",
                    None if unknown else 1,
                    gap.get("uncovered"),
                    "(2*2-1)*3-8 on grid 0, grid 1 excluded",
                    supported=v3,
                    explained=gap.get("code") == "stock_unknown" and "uncovered" in gap,
                )
            pipe = fluid_routes()
            r = transport.query(pipe, (0, 0, 0), "fluid", "test:ethylene", 8, "normal")
            record(
                "4 possible sinks", 2, r["alternatives_at_start"], "east and up on the same trunk"
            )
            record(
                "4 delivered",
                None,
                r.get("flow", {}).get("received_per_min"),
                "no transfer counters",
                explained="received_per_min" in r.get("flow", {})
                and r["flow"].get("basis") == "possible_routes",
            )
            for incoming, expected in [(100, [9000, 6000, 0]), (0, [7500, 3000, 0])]:
                amounts = None
                if v3:
                    sim = SimpleNamespace(
                        unit="item",
                        usable=12000,
                        received_per_min=incoming,
                        consumed_per_min=300,
                        capacity=None,
                    )
                    r = svc.call("history", options(simulation=sim))
                    amounts = [x["balance"] for x in r["observations"][0]["projections"]]
                record(
                    "5 inflow " + str(incoming),
                    expected,
                    amounts,
                    "max(0,12000+(in-300)*t)",
                    supported=v3,
                )
            extra = dict(supply_eut=14000, reserve_eu=352000)
            if v3:
                scenario = power.PowerSimulation(
                    **extra,
                    starts=[power.Start((x, 2, 0), t) for x, t in ((1, 0), (2, 40), (5, 80))],
                )
                duration = power.query(scenario_d(), simulation=scenario)["start_comparison"][
                    "whole_ticks_covered"
                ]
            else:
                duration = None
            record("6 delayed", 118, duration, "80+floor((352000-40*1360)/7760)", supported=v3)
            diode = network(
                power.query(
                    scenario_a(1),
                    simulation=power.PowerSimulation(supply_eut=1200, reserve_eu=84800),
                )
            )
            record(
                "6 diode",
                None,
                diode.get("upstream_reserve_ticks"),
                "2048 EU/t < 5760 EU/t",
                explained="distribution" in diode.get("reserve_limits", []),
            )
            game.update("base", machines=[dict(p=[0, 0, 0], b="gtceu:iv_mixer", t=5, s="IDLE")])
            survey = inspection.audit(Snapshot(game.reader), "detailed")
            iv = survey["progression_iv"]
            tier = (
                iv.get("access", {}).get("tier_iv_seen") if v3 else survey["tiers"].get("IV", 0) > 0
            )
            record("7 tier", True, tier, "one IV station")
            record(
                "7 readiness",
                None,
                iv.get("ready_confirmed"),
                "no common allocation",
                explained="ready_confirmed" in iv and bool(iv.get("basis")),
            )
            seq = [
                dict(observed_ms=t, state="WORKING" if t < 6000 else "IDLE", source="monde")
                for t in range(0, 12001, 3000)
            ]
            for gap in (False, True):
                if gap:
                    seq = seq[:1] + seq[-1:]
                stats = trends.summarize(seq, 12000, 12)
                delta = None
                window = {}
                if v3:
                    from monifactory_assistant.mcp_server.forecast import comparison

                    window = comparison(seq, stats).get("monde", {})
                    delta = window.get("working_sample_delta_points")
                record(
                    "8 gap" if gap else "8 activity",
                    None if gap else -100,
                    delta,
                    "2/2 active then 0/3, or gap of 12 s",
                    supported=v3,
                    explained=not window.get("comparable", True) and bool(window.get("checks")),
                )
            game.update("base", **station())
            a = inspection.audit(Snapshot(game.reader), "summary")
            code = (a.get("interventions") or [{}])[0].get("code")
            record(
                "9 first action",
                "reconnection_overload",
                code,
                "9*4 > 32 A, before closing gap",
                supported=v3,
            )
            record(
                "9 danger",
                False,
                any(d.get("priority") == "P0" for d in a["diagnosis"]),
                "no measured excess",
            )
    finally:
        game.doCleanups()
    return results


def main():
    cases = evaluate()
    print(
        json.dumps(
            {
                "version": __version__,
                "counts": Counter(r["grade"] for r in cases),
                "results": cases,
            },
            ensure_ascii=False,
        )
    )
    if __version__.startswith("3.") and any(
        r["grade"] not in ("correct", "justified") for r in cases
    ):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
