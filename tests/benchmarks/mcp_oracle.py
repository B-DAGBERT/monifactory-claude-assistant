"""Questions binaires synthétiques étiquetées d'après le montage, hors temps du modèle."""

from __future__ import annotations

import json
from collections import Counter

from monifactory_assistant.mcp_server import inspection, power, stock
from monifactory_assistant.mcp_server.snapshots import Snapshot
from tests.test_mcp_electricity import UP, cable, diode, station
from tests.test_mcp_server import Game, save


def evaluate():
    game = Game()
    game.setUp()
    outcomes = []

    def record(label, expected, present):
        outcomes.append((label, expected, bool(present)))

    try:
        # L'unique pile contient 12 pièces. Une quantité masquée ou exclue n'est pas utilisable.
        for block, flags, expected in [
            ("rubber_1", {}, True),
            ("spruce_2", {}, True),
            ("rubber_4", {}, True),
            ("spruce_1", {"exclu": True}, False),
            ("storage_controller", {}, False),
        ]:
            game.data["monde"]["blocs"] = [
                dict(b="functionalstorage:" + block, p=[1, 60, 1], o=[["test:chip", 12]], **flags)
            ]
            save(game.directory, game.data)
            record(
                "stock " + block,
                expected,
                stock.indicative(Snapshot(game.reader)).get("test:chip") == 12,
            )
        # Production en attente de sortie avec 99 % de réserve, ou entrée EU indisponible.
        for direction, expected in (("Outputs", False), ("Inputs", True)):
            game.data["base"].update(
                machines=[
                    {
                        "p": [0, 0, 0],
                        "b": "gtceu:hv_combustion",
                        "s": "WAITING",
                        "r": "Insufficient " + direction + ": GTCEu Energy",
                        "rc": {"gen": 1},
                        "en": [990, 1000, 0, 0, 512, 1],
                    }
                ],
                tuyaux=[],
            )
            save(game.directory, game.data)
            audit = inspection.audit(Snapshot(game.reader), "normal")
            record("alerte attente " + direction, expected, bool(audit["issues_by_cause"]))
        # Le fil du montage station longe la sortie EV sans l'accepter.
        data = station()

        def codes(d):
            return {r.get("code"): r for r in power.query(d)["diagnosis"]}

        report = codes(data)
        record("sortie isolee", True, "isolated_output" in report)
        record("32+4>32", True, "reconnection_overload" in report)
        data["types_tuyaux"][1]["a"] = 64
        record("32+4<=64", False, "reconnection_overload" in codes(data))
        for load in (True, False):
            data = diode(load)
            d = codes(data).get("unfed_diode", {})
            record("diode ouverte " + str(load), True, bool(d))
            record("diode impact " + str(load), load, d.get("priority") in ("P0", "P1", "P2"))
            data["tuyaux"][0][4] |= UP
            record("diode raccordee " + str(load), False, "unfed_diode" in codes(data))
        for amps in (4, 6):
            d = {
                "machines": [],
                "types_tuyaux": [cable(4)],
                "tuyaux": [[0, 0, 0, 0, 32, 0, -1, amps, 2048, 1]],
            }
            record("mesure " + str(amps), amps > 4, "measured_overcurrent" in codes(d))
    finally:
        game.doCleanups()
    return outcomes


def main():
    outcomes = evaluate()
    counts = Counter(
        ("T" if truth == found else "F") + ("P" if found else "N") for _, truth, found in outcomes
    )
    print(
        json.dumps({"n": len(outcomes), "counts": counts, "results": outcomes}, ensure_ascii=False)
    )


if __name__ == "__main__":
    main()
