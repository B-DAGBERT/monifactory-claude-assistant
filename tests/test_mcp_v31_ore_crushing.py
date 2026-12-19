"""Contrôle du type natif et de la catégorie EMI de broyage des minerais."""

from monifactory_assistant.mcp_server import recipes
from tests.test_mcp_server import Game


class OreCrushing(Game):
    def test_native_macerator_crushing_with_catalog_and_machine_mode(self):
        category = "gtceu:ore_crushing"
        mode = "gtceu:macerator"
        machine = {"b": "gtceu:hv_macerator", "p": [2, 60, 3], "rt": [mode], "s": "IDLE"}
        line = f"{category} | test:ore => 2x test:crushed | {mode}/crush | 400t 2EU/t"
        self.part["recettes"].append(line)
        self.manifest["nombre"] += 1
        self.write()
        index = self.reader.catalog()
        index.machines[category] = [machine["b"]]
        recipe = recipes.parsed(line)

        def lookup(station):
            return recipes.query(
                index,
                "test:crushed",
                2,
                "stock",
                {"test:ore": 1},
                {"machines": [station]},
                "detailed",
            )["observations"][0]

        row = lookup(machine)
        self.assertEqual(row["machines_seen"], 1)
        self.assertEqual(row["readiness"], "candidate")
        self.assertEqual(row["idle_matches"], 1)
        self.assertEqual(lookup(dict(machine, rt=["gtceu:mixer"]))["machines_seen"], 0)
        self.assertEqual(lookup(dict(machine, b="test:other"))["machines_seen"], 0)
        other = recipes.parsed(line.replace(mode + "/crush", "test:macerator/crush"))
        self.assertFalse(recipes.compatible(index, other, machine))
        other = recipes.parsed(line.replace(category, "test:ore_crushing"))
        index.machines["test:ore_crushing"] = [machine["b"]]
        self.assertFalse(recipes.compatible(index, other, machine))
        switched = dict(machine, rt=[mode, "gtceu:mixer"], ra=1)
        self.assertIn("mode", recipes.machine_fit(recipe, {}, switched)["blockers"])
