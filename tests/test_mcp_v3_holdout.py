"""Cas réservés à la qualification finale. Trames synthétiques, sans accès à une partie."""

from itertools import product
from types import SimpleNamespace

from monifactory_assistant.mcp_server.service import Service
from tests.test_mcp_server import Game
from tests.test_mcp_v2 import options


def station(x, recipe, ticks, inputs, outputs, *, block=None, fluids=(), **extra):
    return {
        "p": [x, 42, 3],
        "b": block or recipe + "_unit",
        "s": "WORKING",
        "rc": {
            "id": recipe,
            "du": ticks,
            "eu": 32,
            "ii": inputs,
            "oi": outputs,
            "if": fluids,
            **extra,
        },
    }


def line(ns, sizes):
    rows = []
    materials = [ns + k for k in ("ore", "grit", "clean", "grain", "dust")]
    for i, count in enumerate(sizes):
        for _ in range(count):
            rows.append(
                station(
                    len(rows),
                    f"{ns}route/{i}",
                    (100, 50, 100, 100)[i],
                    [[materials[i], 1]],
                    [[materials[i + 1], 2 if i == 0 else 1]],
                    block=ns + ("mill", "wash", "heat", "mill")[i],
                    fluids=[[ns + "brine", 100]] if i == 1 else [],
                )
            )
    return rows


def enumerate_plan(sizes, target, budget):
    # 1 200 ticks/min. Le premier poste livre deux pièces par cycle, les autres une.
    # Maximiser la part de la cible couverte, puis minimiser les achats.
    candidates = []
    for delta in product(range(budget + 1), repeat=4):
        if sum(delta) > budget:
            continue
        a, b, c, d = (n + k for n, k in zip(sizes, delta))
        ceiling = min(24 * a, 24 * b, 12 * c, 12 * d)
        candidates.append((-min(target, ceiling), sum(delta), delta, ceiling))
    return min(candidates)


class ProductionHoldout(Game):
    def report(self, rows, item, target, **overrides):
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
        return Service(self.reader, history=False).call(
            "production", options(**(params | overrides))
        )

    def test_integer_plans_with_renamed_shuffled_stations(self):
        for ns, sizes, target, budget in (
            ("quartz:", (4, 4, 8, 8), 133.75, 12),
            ("zircon:", (4, 4, 8, 8), 133.75, 11),
            ("opal:", (2, 3, 7, 5), 87.625, 7),
        ):
            _, additions, delta, ceiling = enumerate_plan(sizes, target, budget)
            before = enumerate_plan(sizes, target, 0)[3]
            rows = line(ns, sizes)
            for reverse in (False, True):
                with self.subTest(ns=ns, reverse=reverse):
                    report = self.report(
                        rows[::-1] if reverse else rows, ns + "dust", target, max_additions=budget
                    )
                    s = report["simulation"]
                    self.assertEqual((s["before_per_min"], s["after_per_min"]), (before, ceiling))
                    self.assertIs(s["target_met"], ceiling >= target)
                    self.assertEqual(s["additions"], additions)
                    self.assertEqual(
                        {x["recipe"]: x["add"] for x in s["changes"]},
                        {f"{ns}route/{i}": n for i, n in enumerate(delta) if n},
                    )
                    self.assertEqual(s["cost"]["gross"][ns + "mill"], delta[0] + delta[3])
                    self.assertEqual(
                        s["requirements_per_min"],
                        {ns + "ore": ceiling / 2, ns + "brine": ceiling * 100},
                    )
                    self.assertEqual(s["power"]["line_average_eut"], 8 * ceiling)
                    if ceiling > target:
                        point = s["operating_point"]
                        self.assertEqual(
                            (point["per_min"], point["average_eut"]), (target, 8 * target)
                        )
                        self.assertEqual(
                            point["requirements_per_min"],
                            {ns + "ore": target / 2, ns + "brine": target * 100},
                        )
                    self.assertIsNone(report["production_graph"]["measured_per_min"])
                    self.assertIs(s["feasible_confirmed"], False)

    def test_power_and_finite_buffer(self):
        rows = line("salt:", (4, 4, 8, 8))
        # 300 ticks de poste par unité, à 32 EU/t. 960 EU/t permettent 30 postes à la fois.
        for power, ceiling, additions in ((31, 0, 0), (960, 120, 6)):
            with self.subTest(power=power):
                s = self.report(rows, "salt:dust", 133.75, max_eut=power)["simulation"]
                self.assertEqual((s["after_per_min"], s["additions"]), (ceiling, additions))
                self.assertIn("power", s["shortfalls"])
                self.assertIs(s["target_met"], False)
        # 11 875 mB/min libres. Déficit de 1 500 mB/min à la cible, 500 mB/min sur neuf minutes.
        supply = SimpleNamespace(
            item="salt:brine", unit="mB", per_min=13775, priority_per_min=1900, buffer=4500
        )
        s = self.report(rows, "salt:dust", 133.75, supplies=[supply], horizon_minutes=9)[
            "simulation"
        ]
        self.assertEqual(s["after_per_min"], 118.75)
        self.assertEqual(s["buffer_minutes_at_target"], 3)
        self.assertEqual(s["horizon_ceiling_per_min"], 123.75)
        self.assertIs(s["target_met"], False)

    def test_returned_containers_loss_and_reusable_tool(self):
        inputs = [["lab:ore", 2], ["lab:barrel", 3], ["lab:die", 1, 0]]
        outputs = [["lab:sheet", 4], ["lab:barrel", 2]]
        rows = [station(i, "lab:press", 150, inputs, outputs) for i in range(2)]
        s = self.report(rows, "lab:sheet", 68)["simulation"]
        self.assertEqual((s["before_per_min"], s["after_per_min"]), (64, 96))
        self.assertEqual(s["startup"], {"lab:barrel": 9, "lab:die": 3})
        self.assertEqual(s["requirements_per_min"], {"lab:ore": 48, "lab:barrel": 24})
        self.assertEqual(
            s["operating_point"]["requirements_per_min"], {"lab:ore": 34, "lab:barrel": 17}
        )

    def test_split_merge_charges_common_fluid_and_ore_once(self):
        # Un cycle de séparation fournit les deux branches. Il reste un B par assemblage.
        rows = [
            station(3, "lab:join", 120, [["lab:l", 2], ["lab:r", 1]], [["lab:unit", 1]]),
            station(1, "lab:left", 60, [["lab:a", 1]], [["lab:l", 1]], fluids=[["lab:oil", 25]]),
            station(0, "lab:split", 120, [["lab:ore", 1]], [["lab:a", 2], ["lab:b", 3]]),
            station(2, "lab:right", 120, [["lab:b", 2]], [["lab:r", 1]], fluids=[["lab:oil", 40]]),
        ]
        report = self.report(rows, "lab:unit", 20)
        graph, s = report["production_graph"], report["simulation"]
        self.assertEqual(graph["external_per_min"], {"lab:ore": 10, "lab:oil": 900})
        self.assertEqual(graph["units"]["lab:oil"], "mB")
        self.assertEqual((s["before_per_min"], s["after_per_min"], s["additions"]), (10, 20, 4))
        self.assertEqual(s["requirements_per_min"], {"lab:ore": 20, "lab:oil": 1800})
        self.assertIsNone(graph["delivery_confirmed"])
        self.assertTrue(graph["links"])
        for link in graph["links"]:
            self.assertIsNone(link["delivered_per_min"])

    def test_unprimed_loop_cannot_prove_production(self):
        full, empty = ["lab:full", 1], ["lab:empty", 1]
        rows = [
            station(0, "lab:fill", 80, [empty], [full], fluids=[["lab:sap", 75]]),
            station(1, "lab:drain", 60, [full], [["lab:resin", 1], empty]),
        ]
        report = self.report(rows, "lab:resin", 12)
        self.assertEqual(report["production_graph"]["unresolved"], "cycle")
        self.assertIsNone(report["simulation"]["target_met"])
        self.assertIsNone(report["simulation"].get("after_per_min"))

    def test_guaranteed_output_is_independent_of_bonus_order(self):
        guaranteed, bonus = ["lab:flake", 2], ["lab:bonus", 5, 0.5]
        for outputs in ([guaranteed, bonus], [bonus, guaranteed]):
            with self.subTest(outputs=outputs):
                rows = [station(0, "lab:flake_press", 120, [["lab:pellet", 1]], outputs)]
                graph = self.report(rows, "lab:flake", 20)["production_graph"]
                self.assertEqual(graph.get("nominal_per_min"), 20)
                self.assertEqual(graph["external_per_min"], {"lab:pellet": 10})
                self.assertEqual(graph["stages"][0]["outputs"], {"lab:flake": 2})

    def test_partial_cycle_requires_emi_consistency(self):
        self.part["recettes"].append(
            "gtceu:mixer | lab:powder => 2x lab:flake + 3x lab:slurry | lab:emulsify | 120t 32EU/t"
        )
        self.manifest["nombre"] = len(self.part["recettes"])
        self.write()
        powder, flake, slurry = ["lab:powder", 1], ["lab:flake", 2], ["lab:slurry", 3]

        def partial(inputs, outputs):
            rows = [station(0, "lab:emulsify", 120, inputs, outputs, partial=True)]
            return self.report(rows, "lab:slurry", 30)

        # La seule absence du coproduit dans une trame tronquée permet le complément EMI.
        graph = partial([powder], [flake])["production_graph"]
        self.assertEqual(graph["nominal_per_min"], 30)
        self.assertEqual(graph["stages"][0]["basis"], "emi_exact_id")
        for inputs, outputs in (
            ([powder], [flake, ["lab:slurry", 3, 0.5]]),
            ([powder], [flake, ["lab:slurry", 1]]),
            ([powder, ["lab:die", 1, 0]], [flake, slurry]),
            ([powder, ["lab:acid", 1, 0.5]], [flake, slurry]),
        ):
            with self.subTest(inputs=inputs, outputs=outputs):
                report = partial(inputs, outputs)
                self.assertIsNone(report["simulation"]["target_met"])
                self.assertIsNone(report["production_graph"].get("nominal_per_min"))
