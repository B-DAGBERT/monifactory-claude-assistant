"""Boucles, stocks et variantes de plan. Montages synthétiques à horloge locale."""

from itertools import product
from types import SimpleNamespace

from monifactory_assistant.mcp_server import capacity, service
from tests.mcp_client import connection
from tests.test_mcp_power import scenario_d
from tests.test_mcp_server import Game
from tests.test_mcp_v2 import options
from tests.test_mcp_v3_holdout import line, station


def circulation(seed, *, batch=1, returned=1):
    a = station(
        0,
        "ex:fill",
        80,
        [["ex:empty", batch]],
        [["ex:full", batch]],
        fluids=[["ex:sap", 75]],
    )
    a["ei"] = [["ex:empty", seed]]
    b = station(
        1,
        "ex:drain",
        60,
        [["ex:full", batch]],
        [["ex:resin", 1], ["ex:empty", returned]],
        fluids=[],
    )
    return [a, b]


def simulated_rate(durations, counts, carriers):
    """Horloge indépendante. Chaque support attend le premier poste libre."""
    events = [(0, 0)] * carriers
    ready = [[0] * n for n in counts]
    departures = []
    while len(departures) < 121:
        time, step = min(events)
        events.remove((time, step))
        station = min(ready[step])
        ready[step].remove(station)
        end = max(time, station) + durations[step]
        ready[step].append(end)
        events.append((end, 1 - step))
        if step == 1:
            departures.append(end)
    return 1200 * 60 / (departures[120] - departures[60])


class Recycling(Game):
    def report(self, rows, target=12, item="ex:resin", **options_):
        self.update("base", machines=rows, tuyaux=[])
        params = dict(
            item=item,
            target_per_min=target,
            detail="detailed",
            supplies=[],
            max_additions=12,
            max_eut=None,
            horizon_minutes=None,
            stock_only=False,
            keep_tier=True,
        )
        return service.Service(self.reader, history=False).call(
            "production", options(**(params | options_))
        )

    def test_one_carrier_cannot_be_in_two_machines_at_once(self):
        # Sur 7 minutes, 8 400 ticks contiennent 60 tours de 80 + 60 ticks.
        for reverse in (False, True):
            rows = circulation(1)
            report = self.report(rows[::-1] if reverse else rows)
            graph, plan = report["production_graph"], report["simulation"]
            self.assertAlmostEqual(graph["nominal_per_min"], 60 / 7, places=5)
            self.assertAlmostEqual(plan["after_per_min"], 60 / 7, places=5)
            self.assertEqual(plan["additions"], 0)
            self.assertFalse(plan["target_met"])
            (loop,) = graph["recycling"]
            self.assertEqual(loop["round_trip_ticks"], 140)
            self.assertEqual(loop["seed_seen"], 1)
            self.assertEqual(loop["required_at_target"], 2)
            self.assertEqual(loop["makeup_per_cycle"], {})
            self.assertIsNone(graph["delivery_confirmed"])
            self.assertEqual(plan["requirements_per_min"], {"ex:sap": round(4500 / 7, 6)})

    def test_discrete_schedule_compared_to_96_permutations(self):
        index = self.reader.catalog()
        matrix = product((50, 80, 120), (60, 120), (1, 2), (1, 2), range(1, 5))
        for a, b, p, q, seed in matrix:
            with self.subTest(durations=(a, b), stations=(p, q), seed=seed):
                fill, drain = circulation(seed)
                fill["rc"]["du"] = a
                drain["rc"]["du"] = b
                rows = [fill, drain]
                if p > 1:
                    rows.append(dict(fill, p=[2, 42, 3], ei=[]))
                if q > 1:
                    rows.append(dict(drain, p=[3, 42, 3]))
                result = capacity.analyse(
                    index, {"machines": rows}, {}, options(item="ex:resin"), "test:world"
                )
                oracle = simulated_rate((a, b), (p, q), seed)
                self.assertAlmostEqual(result["production_graph"]["nominal_per_min"], oracle, 5)

    def test_fluid_carrier_has_no_credit_from_an_incoherent_tank(self):
        hot = [["ex:hot", 100]]
        cold = [["ex:cold", 100]]
        a = station(0, "ex:heat", 80, [["ex:ore", 1]], [], fluids=cold, of=hot)
        b = station(1, "ex:cool", 60, [], [["ex:resin", 1]], fluids=hot, of=cold)
        for n in (99, 201):
            a["fi"] = [["ex:cold", n, 200]]
            r = self.report([a, b])["production_graph"]
            self.assertEqual(r["unresolved"], "cycle")
            self.assertEqual(
                (r["required_seed"]["amount"], r["required_seed"]["unit"]), (100, "mB")
            )
        a["fi"] = [["ex:cold", 200, 200]]
        r = self.report([a, b])
        self.assertEqual(r["production_graph"]["recycling"][0]["unit"], "mB")
        self.assertEqual(r["simulation"]["requirements_per_min"], {"ex:ore": 15})

    def test_station_and_carrier_limits_use_net_external_feed(self):
        # Deux lots complets. La remplisseuse travaille 15 fois par minute.
        # Chaque tour perd un des trois récipients et utilise 75 mB de sève.
        rows = circulation(6, batch=3, returned=2)
        report = self.report(rows, 20)
        s = report["simulation"]
        self.assertEqual(s["before_per_min"], 15)
        self.assertAlmostEqual(s["after_per_min"], 120 / 7, places=5)
        self.assertEqual(s["additions"], 1)
        (loop,) = report["production_graph"]["recycling"]
        self.assertEqual(loop["makeup_per_cycle"], {"ex:empty": 1})
        self.assertEqual(loop["required_at_target"], 9)
        supply = SimpleNamespace(
            item="ex:empty", unit="item", per_min=11, priority_per_min=1, buffer=0
        )
        s = self.report(rows, supplies=[supply])["simulation"]
        self.assertEqual(s["after_per_min"], 10)
        self.assertEqual(s["requirements_per_min"], {"ex:empty": 10, "ex:sap": 750})
        self.assertEqual(s["power"]["line_average_eut"], round(10 * 140 * 32 / 1200, 6))

    def test_three_stages_and_two_sinks_share_a_single_round(self):
        fill, drain = circulation(4)
        middle = station(2, "ex:warm", 100, [["ex:full", 1]], [["ex:hot", 1]])
        drain["rc"]["ii"] = [["ex:hot", 1]]
        drain["rc"]["oi"].append(["ex:chip", 2])
        merge = station(
            3,
            "ex:merge",
            30,
            [["ex:resin", 2], ["ex:chip", 3]],
            [["ex:box", 1]],
        )
        # Deux tours de 240 ticks pour une boîte. Quatre lots, 10 boîtes/min.
        for rows in ([fill, middle, drain, merge], [merge, drain, fill, middle]):
            report = self.report(rows, 10, item="ex:box")
            s = report["simulation"]
            self.assertEqual((s["after_per_min"], s["additions"]), (10, 2))
            self.assertEqual(s["requirements_per_min"], {"ex:sap": 1500})
            self.assertEqual(s["power"]["line_average_eut"], 136)
            self.assertEqual(report["production_graph"]["recycling"][0]["round_trip_ticks"], 240)

    def test_ambiguous_or_unproved_cycles_stay_unresolved(self):
        no_supply = circulation(3)
        no_supply[0]["rc"]["if"] = []
        tap = circulation(3)
        tap.append(station(2, "ex:tap", 100, [["ex:full", 1], ["ex:resin", 1]], [["ex:box", 1]]))
        malformed = circulation(3)
        malformed[0]["ei"] *= 2
        duplicate = circulation(1)
        duplicate[0]["rc"]["ii"].append(["ex:empty", 1, 0])
        for name, rows, target in (
            ("empty", circulation(0), "ex:resin"),
            ("too_few", circulation(2, batch=3, returned=3), "ex:resin"),
            ("growth", circulation(1, returned=2), "ex:resin"),
            ("free_output", no_supply, "ex:resin"),
            ("diversion", tap, "ex:box"),
            ("malformed", malformed, "ex:resin"),
            ("two_roles", duplicate, "ex:resin"),
            ("carrier_as_goal", circulation(2), "ex:empty"),
        ):
            with self.subTest(name=name):
                r = self.report(rows, item=target)
                self.assertEqual(r["production_graph"]["unresolved"], "cycle")
                self.assertIsNone(r["simulation"]["target_met"])

    def test_startup_is_not_available_for_the_same_investment(self):
        # La pièce est à la fois un outil réutilisable et l'ingrédient du poste à acheter.
        self.part["recettes"].append("minecraft:crafting | ex:die => ex:press_unit | ex:build")
        self.manifest["nombre"] = len(self.part["recettes"])
        self.write()
        self.update("inventaire_joueur", inventaire={"ex:die": 2}, backpacks={})
        rows = [station(0, "ex:press", 120, [["ex:ore", 1], ["ex:die", 1, 0]], [["ex:resin", 1]])]
        s = self.report(rows, 20)["simulation"]
        self.assertEqual(s["startup"], {"ex:die": 2})
        self.assertEqual(
            s["cost"]["unconfirmed"], [{"item": "ex:die", "amount": 1, "unit": "item"}]
        )
        self.assertTrue(s["cost"]["partial"])

    def test_stock_only_prices_idle_startup_before_a_clone(self):
        rows = [
            station(i, "ex:press", 120, [["ex:ore", 1], ["ex:die", 1, 0]], [["ex:resin", 1]])
            for i in range(2)
        ]
        rows[1]["s"] = "IDLE"
        for dies, expected in ((1, 10), (2, 20), (3, 30)):
            self.update(
                "inventaire_joueur", inventaire={"ex:die": dies, "ex:press_unit": 1}, backpacks={}
            )
            s = self.report(rows, 30, stock_only=True)["simulation"]
            self.assertEqual(s["after_per_min"], expected)
            self.assertEqual(s["target_met"], expected == 30)

    def test_constrained_stock_and_power_of_the_smaller_plan(self):
        rows = line("ex:", (4, 4, 8, 8))
        s = self.report(rows, 120, item="ex:dust")["simulation"]
        cheaper = s["fewer_stations"]
        self.assertEqual((cheaper["additions"], cheaper["after_per_min"]), (4, 108))
        self.assertEqual(cheaper["power"]["extra_peak_eut"], 128)
        self.assertEqual(cheaper["cost"]["gross"], {"ex:mill": 2, "ex:wash": 1, "ex:heat": 1})
        self.assertEqual(cheaper["requirements_per_min"], {"ex:ore": 54, "ex:brine": 10800})
        self.assertFalse(cheaper["target_met"])
        self.assertFalse(cheaper["feasible_confirmed"])

    def test_long_plan_keeps_a_replayable_smaller_budget(self):
        prefix = "ex:" + "long_id_" * 21
        rows = [
            station(
                i,
                prefix + str(i),
                120,
                [[prefix + "part" + str(i), 1]],
                [[prefix + "part" + str(i + 1), 1]],
            )
            for i in range(32)
        ]
        result = self.report(rows, 30, item=prefix + "part32", max_additions=64)
        self.assertLessEqual(len(service.encode(result)), service.SIZES["detailed"])
        smaller = result["simulation"]["fewer_stations"]
        self.assertTrue(smaller["details_limited"])
        self.assertEqual((smaller["after_per_min"], smaller["max_additions"]), (20, 63))

    def test_idle_controller_cloned_at_the_same_anchor(self):
        data = scenario_d()
        controller = next(m for m in data["machines"] if m["p"] == [1, 2, 0])
        controller["rc"].update(id="ex:heat", ii=[["ex:ore", 1]], oi=[["ex:dust", 1]])
        params = options(
            item="ex:dust",
            target_per_min=37.5,
            detail="detailed",
            supplies=[],
            max_additions=1,
            max_eut=None,
            horizon_minutes=None,
            stock_only=False,
            keep_tier=True,
        )
        index = self.reader.catalog()
        for amps in (32, 6, 3):
            data["types_tuyaux"][0]["a"] = amps
            s = capacity.analyse(index, data, {}, params, "test:world")["simulation"]
            self.assertEqual((s["reactivations"], s["additions"]), (1, 1))
            self.assertEqual(s["power"]["shortfall_eut"], max(0, 15360 - amps * 2048))
            self.assertEqual(s["target_met"], amps == 32)
            self.assertEqual(s["after_per_min"], 37.5 if amps == 32 else None)
            self.assertEqual(s["without_build_per_min"], 18.75 if amps >= 6 else None)
            self.assertEqual(s["best_single_gain_per_min"], 18.75 if amps >= 6 else None)

    def test_stdio_preserves_the_conditional_result_and_rejects_a_closed_feed(self):
        self.update("base", machines=circulation(2), tuyaux=[])
        args = dict(item="ex:resin", target_per_min=12)
        with connection(self.game) as client:
            for detail in service.SIZES:
                r = client.call("production", **args, detail=detail)
                self.assertFalse(r["isError"], r)
                body = r["structuredContent"]
                self.assertEqual(body["simulation"]["after_per_min"], 15)
                self.assertLessEqual(len(service.encode(body)), service.SIZES[detail])
            r = client.call(
                "production", **args, supplies=[dict(item="ex:empty", unit="item", per_min=3)]
            )
            self.assertTrue(r["isError"])
