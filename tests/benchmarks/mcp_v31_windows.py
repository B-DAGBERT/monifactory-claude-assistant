"""Rejeu local de 61 minutes sur des séries synthétiques. Aucun accès à une partie."""

from __future__ import annotations

import json
import math
import sqlite3
import time
from contextlib import closing
from statistics import median
from unittest.mock import patch

from monifactory_assistant.mcp_server.service import Service
from monifactory_assistant.mcp_server.snapshots import now_ms
from tests.test_mcp_server import Game, save
from tests.test_mcp_v2 import options
from tests.test_mcp_v3_reprise import instant


def measure():
    game = Game()
    game.setUp()
    service = Service(game.reader)
    history = service.history
    history.folder.mkdir(parents=True)
    end = now_ms()
    step = 3000
    start = end - 3660000
    drawer = {
        "b": "functionalstorage:rubber_4",
        "p": [6, 60, 2],
        "o": [],
    }
    game.data["monde"]["blocs"].append(drawer)
    elapsed = []
    first = start + 60000
    try:
        with closing(sqlite3.connect(history.path)) as db, patch.object(history, "start"):
            history.prepare(db)
            for i in range(1221):
                t = start + step * i
                with instant(t):
                    # Solde de -200/min. Réception imprévue après 25 min et perte
                    # de visibilité de la troisième référence pendant 3 s.
                    n = 15200 - 10 * i
                    drawer["o"] = [["test:stable", n], ["test:receipt", n + 500 * (i >= 510)]]
                    if i != 145:
                        drawer["o"].append(["test:interrupted", n])
                    save(game.directory, game.data)
                    before = time.perf_counter_ns()
                    history.capture(db)
                    elapsed.append((time.perf_counter_ns() - before) / 1e6)
            with instant(end):
                outcomes = {}
                for item, expected in (
                    ("stable", [0, 0, 0]),
                    ("receipt", [0, 500, 500]),
                    ("interrupted", []),
                ):
                    rows = []
                    params = dict(
                        mode="validation",
                        item="test:" + item,
                        seconds=3600,
                        limit=50,
                        detail="detailed",
                    )
                    while True:
                        page = service.call("history", options(**params))
                        assert page["status"] == "HISTORICAL"
                        rows.extend(page["observations"])
                        if not page["next_cursor"]:
                            break
                        params.update(cursor=page["next_cursor"], expected_proof=page["proof"])
                    assert len(rows) == page["total"]
                    probes = sorted(
                        (r for r in rows if r["predicted_ms"] == first), key=lambda r: r["minutes"]
                    )
                    assert [r["error"] for r in probes] == expected
                    if expected:
                        assert [r["forecast"] for r in probes] == [12000, 9000, 3000]
                        assert all(r["late_ms"] == 0 for r in probes)
                    outcomes[item] = {"first_errors": expected, "scores": page["score"]}
                stored = dict(db.execute("SELECT kind,COUNT(*) FROM frames GROUP BY kind"))
                return {
                    "source": "synthetic",
                    "captures": len(elapsed),
                    "samples_kept": stored,
                    "db_bytes": history.path.stat().st_size,
                    "capture_ms": {
                        "median": round(median(elapsed), 3),
                        "p95": round(sorted(elapsed)[math.ceil(0.95 * len(elapsed)) - 1], 3),
                    },
                    "outcomes": outcomes,
                }
    finally:
        service.close()
        game.doCleanups()


if __name__ == "__main__":
    print(json.dumps(measure(), ensure_ascii=False))
