"""Grilles et ports de deux bases fictives, du script serveur au lecteur stdio."""

import statistics
import tempfile
import time
from pathlib import Path

from monifactory_assistant.mcp_server import __version__
from monifactory_assistant.mcp_server.service import SIZES, encode
from monifactory_assistant.mcp_server.snapshots import now_ms
from tests.mcp_client import connection
from tests.test_mcp_server import DIM, frames, save
from tests.test_server_patterns import run


def fixture(size):
    me = run("identites-demande-v19-charge-" + size)["trame"]
    assert me["version_serveur"] == 20
    print(size, len(encode(me)), "octets")
    # Conserver tous les décalages de l'horloge simulée du banc JavaScript.
    delta = now_ms() - 300 - me["t"]
    me.update(t=me["t"] + delta, dimension=DIM, joueur="player", debut=me["debut"] + delta)
    for port in me["ports"]:
        port["sample_ms"] += delta
    for grid in me["reseaux"]:
        for cpu in grid["cpus"]:
            cpu["sample_ms"] += delta
    data = frames()
    data["monde"].update(v=20, blocs=[])
    data["base"].update(machines=[], tuyaux=[], types_tuyaux=[], version_serveur=20)
    data["patterns_me"] = me
    return data


def visit(client, mode, size, count):
    rows = []
    cursor = None
    elapsed = []
    largest = 0
    for _ in range(max(16, count)):
        start = time.perf_counter_ns()
        response = client.call("patterns", mode=mode, detail="normal", limit=50, cursor=cursor)
        elapsed.append((time.perf_counter_ns() - start) / 1e6)
        assert not response.get("isError"), mode
        page = response["structuredContent"]
        largest = max(largest, len(encode(page)))
        assert largest <= SIZES["normal"]
        rows.extend(page["observations"])
        cursor = page["next_cursor"]
        if cursor is None:
            break
    assert cursor is None and page["total"] == len(rows) and rows, (mode, page["status"])
    if mode == "ports":
        keys = {(p["grid"], tuple(p["position"]), p["face"]) for p in rows}
        assert len(keys) == len(rows) == count
        assert page["me_coverage"]["ports_partial"] == (size == "grande")
    elif mode == "networks":
        assert len(rows) == 11 and sum(r["cpus"] for r in rows) == 10
    elif mode == "jobs":
        assert len(rows) == 10 and sum(r["busy"] for r in rows) == 1
    else:
        assert sum(s["type"] == "cpu" for s in rows) == 1
    return len(rows), elapsed, largest


def main():
    print("MCP", __version__, "temps par page, transport stdio inclus")
    for size, count in (("courante", 218), ("grande", 122)):
        with tempfile.TemporaryDirectory() as name:
            game = Path(name).resolve()
            folder = game / "kubejs/assistant"
            folder.mkdir(parents=True)
            data = fixture(size)
            with connection(game) as client:
                save(folder, data)
                for mode in ("networks", "ports", "jobs", "diagnosis"):
                    runs = [visit(client, mode, size, count) for _ in range(4)]
                    assert len({(n, len(times)) for n, times, _ in runs}) == 1
                    n, first, _ = runs[0]
                    ms = [t for _, times, _ in runs for t in times]
                    print(
                        size,
                        mode,
                        n,
                        "lignes",
                        len(first),
                        "pages",
                        "octets max",
                        max(length for _, _, length in runs),
                        "ms p50 et max",
                        round(statistics.median(ms), 2),
                        round(max(ms), 2),
                    )


if __name__ == "__main__":
    main()
