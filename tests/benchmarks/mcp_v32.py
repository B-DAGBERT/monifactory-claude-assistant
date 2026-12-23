"""Coût du lecteur AE2 sur une même grille synthétique. Aucun accès à une instance."""

from __future__ import annotations

import math
import statistics
import time
from unittest.mock import patch

from monifactory_assistant.mcp_server import __version__
from monifactory_assistant.mcp_server.service import Service, encode
from monifactory_assistant.mcp_server.snapshots import now_ms
from tests.test_mcp_recipes import pattern
from tests.test_mcp_server import Game, save
from tests.test_mcp_v2 import options
from tests.test_mcp_v3_networks_ae2 import cpu, grid


def inputs():
    me = grid()
    me.update(version_serveur=16, patterns_omis=23, tronque=True, stock_partiel=True)
    providers = []
    me["patterns"] = []
    for i in range(100):
        extra = [10, 4, 3, 3, 2, 1][i] if i < 6 else 0
        providers.append({"n": 10 + extra, "g": 0, "p": [i, 64, 3], "b": "ae2:pattern_provider"})
        for j in range(10):
            me["patterns"].append(pattern(f"example:p_{i}_{j}", [["minecraft:stone", 1]], i))
    cpus = []
    for i in range(10):
        row = cpu()
        row.update(p=[i, 60, 8], cpu_epoch=100 + i, sample_ms=now_ms())
        row["job"].update(id=f"example:p_{i}_0", job_epoch=200 + i)
        cpus.append(row)
    me["providers"] = providers
    me["reseaux"] = me["reseaux"][:1]
    me["reseaux"][0].update(providers=100, cpus=cpus)
    return me


def measure():
    game = Game()
    game.setUp()
    service = Service(game.reader, history=False)
    try:
        game.data["monde"]["v"] = game.data["base"]["version_serveur"] = 16
        me = inputs()
        game.data["patterns_me"] = me
        print("version", __version__, "octets", len(encode(me)))
        for mode, expected in [("analysis", 1000), ("coverage", 100), ("jobs", 10)]:
            if __version__ == "3.1" and mode != "analysis":
                continue
            q = options(mode=mode)
            ms = []
            with patch.object(game.reader, "catalog", wraps=game.reader.catalog) as catalog:
                for _ in range(21):
                    save(game.directory, game.data)
                    start = time.perf_counter_ns()
                    report = service.call("patterns", q)
                    ms.append((time.perf_counter_ns() - start) / 1e6)
                    assert report.get("total") == expected, report.get("summary")
                    if mode == "coverage":
                        assert report["pattern_coverage"]["gap"] == 23
                if mode != "analysis":
                    assert not catalog.called
                times = sorted(ms[1:])
                print(
                    mode,
                    "first",
                    round(ms[0], 2),
                    "n",
                    len(times),
                    "median",
                    round(statistics.median(times), 2),
                    "p95",
                    round(times[math.ceil(0.95 * len(times)) - 1], 2),
                    "catalog",
                    catalog.call_count,
                    "bytes",
                    len(encode(report)),
                )
    finally:
        service.close()
        game.doCleanups()


if __name__ == "__main__":
    measure()
