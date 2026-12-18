"""Chronométrage aller-retour JSON-RPC, hors inférence. Exécuter avec python -m tests.benchmarks.mcp."""

import json
import math
import statistics
import tempfile
import time
from collections import defaultdict
from pathlib import Path

from monifactory_assistant.config import minecraft_dir
from monifactory_assistant.game.base import BaseModel, overview
from tests.mcp_client import Client
from tests.test_mcp_power import scenario_a
from tests.test_mcp_server import CELL, frames, save


def scale(n=100):
    data = frames()
    base = data["base"]
    for i in range(1, n):
        branch = scenario_a(2)
        for m in branch["machines"]:
            m["p"][2] += i * 3
        for line in branch["tuyaux"]:
            line[2] += i * 3
        for key in ("machines", "tuyaux"):
            base[key].extend(branch[key])
    return data


def main():
    timings = defaultdict(list)
    sizes = defaultdict(list)

    def bench(label, fun):
        start = time.perf_counter_ns()
        value = fun()
        ms = (time.perf_counter_ns() - start) / 1e6
        if isinstance(value, dict) and value.get("isError"):
            raise ValueError(f"{label} indisponible")
        timings[label].append(ms)
        sizes[label].append(
            len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode())
        )
        return value

    with tempfile.TemporaryDirectory() as tmp:
        game = Path(tmp).resolve()
        folder = game / "kubejs/assistant"
        folder.mkdir(parents=True)
        data = scale()
        print("synthetic", len(data["base"]["machines"]), len(data["base"]["tuyaux"]))
        for i in range(10):
            save(folder, data)
            start = time.perf_counter_ns()
            c = Client(game)
            try:
                c.initialize()
                timings["init"].append((time.perf_counter_ns() - start) / 1e6)
                sizes["init"].append(0)
                tools = bench("tools/list", lambda: c.request("tools/list", {}))
                if i == 0:
                    print("description chars", sum(len(t["description"]) for t in tools["tools"]))
                actions = [
                    ("game_status", {}),
                    ("machines", {"position": [2, 0, 0]}),
                    ("power", {"position": [3, 1, 0]}),
                    ("audit", {}),
                    ("stock", {"source": "personal"}),
                ]
                for phase, count in (("cold", 1), ("warm", 5)):
                    for _ in range(count):
                        if (
                            time.time() * 1000
                            - json.loads((folder / "etat.json").read_bytes())["t"]
                            > 1800
                        ):
                            save(folder, data)
                        for name, args in actions:
                            payload = bench(phase + " " + name, lambda: c.call(name, **args))[
                                "structuredContent"
                            ]
                            if not payload.get("scope") or payload["status"] == "UNKNOWN":
                                raise ValueError("Mesure non représentative " + name)
                        bench(
                            "discussion overview",
                            lambda: overview(
                                BaseModel(
                                    {
                                        **data["base"],
                                        "dimension": "test:world",
                                        "t": time.time_ns() // 1000000,
                                    }
                                )
                            ),
                        )
            finally:
                c.close()
    game = minecraft_dir()
    catalog = game / "kubejs/assistant/recettes_info.json"
    if catalog.is_file():
        print("catalog", json.loads(catalog.read_bytes()).get("nombre"))
        for _ in range(10):
            c = Client(game)
            try:
                c.initialize()
                for run in range(6):
                    d = bench(
                        ("warm" if run else "cold") + " recipes",
                        lambda: c.call("recipes", item=CELL),
                    )
                    assert d["structuredContent"]["returned"] > 0
            finally:
                c.close()
    for key, values in timings.items():
        p95 = sorted(values)[math.ceil(0.95 * len(values)) - 1]
        print(
            key,
            "n",
            len(values),
            "p50/p95",
            round(statistics.median(values), 2),
            round(p95, 2),
            "bytes",
            int(statistics.median(sizes[key])),
        )


if __name__ == "__main__":
    main()
