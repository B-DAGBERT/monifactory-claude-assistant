"""Lecture paginée de 64 tâches pleines. Jeu fictif et horloge d’observation fixe."""

from __future__ import annotations

import statistics
import time
from unittest.mock import patch

from monifactory_assistant.mcp_server import __version__
from monifactory_assistant.mcp_server.service import SIZES, Service, encode
from monifactory_assistant.mcp_server.snapshots import now_ms
from tests.test_mcp_recipes import CELL
from tests.test_mcp_server import Game, save
from tests.test_mcp_v2 import options
from tests.test_mcp_v3_networks_ae2 import cpu, grid


def inputs(t):
    data = grid()
    data.update(version_serveur=19, pattern_format=2, patterns_omis=0, cpu_survey_complete=True)
    for provider in data["providers"]:
        provider.update(omis=0, doublons=0)
    networks = data["reseaux"]
    networks[0]["cpus"] = []
    networks[1]["grid_epoch"] = 4
    for epoch in (5, 6):
        networks.append(dict(networks[1], grid_epoch=epoch, providers=0, cpus=[], stock={}))
    for i in range(64):
        row = cpu()
        row.update(p=[i, 60, 8], cpu_epoch=100 + i, sample_ms=t)
        entries = [[CELL, "item", 0, 1, 1]] + [
            [f"example:key_{j}", "item", j, 1, 0] for j in range(1, 32)
        ]
        row["job"].update(
            job_epoch=200 + i, unit="item", crafting_status=dict(partial=False, entries=entries)
        )
        networks[i // 16]["cpus"].append(row)
    return data


def measure():
    game = Game()
    game.setUp()
    service = Service(game.reader, history=False)
    try:
        stamp = now_ms()
        me = game.data["patterns_me"] = inputs(stamp)
        game.data["monde"]["v"] = game.data["base"]["version_serveur"] = 19
        save(game.directory, game.data)
        print("version", __version__, "octets", len(encode(me)))
        with (
            patch.object(game.reader, "catalog", side_effect=AssertionError),
            patch("monifactory_assistant.mcp_server.snapshots.now_ms", return_value=stamp + 100),
        ):
            for detail, filters, expected in [
                ("summary", {}, 64),
                ("detailed", {}, 64 * 33),
                ("normal", {"component": CELL, "position": [63, 60, 8]}, 2),
            ]:
                cursor = None
                records = set()
                elapsed = []
                for _ in range(expected):
                    q = options(mode="diagnosis", detail=detail, limit=50, cursor=cursor, **filters)
                    start = time.perf_counter_ns()
                    report = service.call("patterns", q)
                    elapsed.append((time.perf_counter_ns() - start) / 1e6)
                    assert report.get("total") == expected, report.get("summary")
                    assert report["routes_skipped"] == (0 if filters else 64 * 31)
                    assert len(encode(report)) <= SIZES[detail]
                    for r in report["observations"]:
                        key = r["position"][0], r["type"], r["item"]
                        assert key not in records and "omitted" not in r
                        records.add(key)
                    cursor = report["next_cursor"]
                    if not cursor:
                        break
                assert len(records) == expected and cursor is None
                print(
                    detail,
                    "lignes",
                    len(records),
                    "pages",
                    len(elapsed),
                    "médiane ms",
                    round(statistics.median(elapsed), 2),
                )
    finally:
        service.close()
        game.doCleanups()


if __name__ == "__main__":
    measure()
