"""Lot H. Fixtures synthétiques au format des producteurs de stock, sans accès à une partie."""

from monifactory_assistant.mcp_server import chains, recipes, stock
from monifactory_assistant.mcp_server.snapshots import Snapshot, now_ms
from monifactory_assistant.production.analysis import analyse_observed
from monifactory_assistant.production.catalog import CatalogueView
from monifactory_assistant.production.recipes import Amount, Catalog, Resource
from tests.test_mcp_recipes import CIRCUIT, DUST, PE
from tests.test_mcp_server import Game, save
from tests.test_production_knowledge import IRON, NOW, block, chest, frame, source, storage, view

RAM = "gtceu:ram_chip"
RUBBER = "functionalstorage:rubber_1"
NEED = "test:assembly"


class DrawerTests(Game):
    def drawer_world(self, blocks, **extra):
        self.data["monde"].update(blocs=blocks, **extra)
        save(self.directory, self.data)
        return Snapshot(self.reader)

    def test_h_rubber_with_realistic_quantities(self):
        self.part["recettes"].append(
            f"gtceu:circuit_assembler | 8x {RAM} => {NEED} | test:assemble | 120t 480EU/t"
        )
        self.manifest["nombre"] += 1
        self.write()
        # Laisser aux trois Circuit Assemblers de la base leur position à z=0.
        drawers = [
            {"p": [i % 8, 60, 8 + i // 8], "b": RUBBER, "o": [[f"test:part_{i}", 1]]}
            for i in range(39)
        ]
        drawers[0]["o"] = [[RAM, 121418]]
        s = self.drawer_world(drawers)
        self.assertEqual(len(s.knowledge().select("storage")), 39)
        report = stock.query(s, RAM, quantity=8)
        self.assertEqual(report["planning_hint"], 121418)
        self.assertIsNone(report["production_observed"])
        self.assertIsNone(report["transferable"])
        self.assertIsNone(report["reserved"])
        self.assertEqual(report["unconfirmed"], 0)
        self.assertEqual(report["surplus_vs_request"], 121410)
        index = s.catalog()
        rows = recipes.query(
            index, NEED, 1, "stock", stock.indicative(s, index), s.surveys()[1], "normal"
        )["observations"]
        self.assertEqual(rows[0]["inputs"][0]["covered"], {RAM: 8})
        self.assertEqual(rows[0]["inputs"][0]["stock_seen"], 121418)
        self.assertEqual(rows[0]["missing_inputs"], 0)
        self.assertEqual(rows[0]["readiness"], "candidate")
        chain = chains.query(index, NEED, 1, stock.indicative(s, index), s.surveys()[1], "normal")
        self.assertEqual(chain["unconfirmed"], [])
        self.assertEqual(
            chain["observations"][0]["inputs"], [{"item": RAM, "amount": 8, "unit": "item"}]
        )

    def test_h_production_uses_only_authorized_drawers_and_countable_variants(self):
        resource = Resource("item", RAM, "item")
        for authorize, by_id, expected in ((True, True, 8), (False, True, 0), (True, False, 0)):
            observation = view(
                source("monde.json", frame(block(b=RUBBER, o=[[RAM, 120]])), authorized=authorize)
            )
            result = analyse_observed(
                CatalogueView("ready", "fixture", Catalog(1, ())),
                observation,
                Amount(resource, 8),
                id_countable=(resource,) if by_id else (),
            )
            self.assertEqual(sum(r.quantity for r in result.plan.allocations), expected)
            self.assertEqual(len(result.stock_proofs), int(expected > 0))

    def test_h_conflicting_native_halves_do_not_duplicate_stock(self):
        a = block(0, b="minecraft:chest", jumeau=[1, 0])
        for b in (
            block(1, b="minecraft:chest", jumeau=[]),
            block(1, b="minecraft:chest", jumeau=[0, 0], count=99),
        ):
            current = view(source("monde.json", frame(a, b)))
            self.assertFalse(current.availability())

    def test_h_newer_history_cannot_supply_a_live_half(self):
        a = block(0, b="minecraft:chest", jumeau=[1, 0])
        b = chest(1, block="minecraft:chest", count=99, date=NOW + 100, jumeau=[0, 0])
        current = view(storage(b), source("monde.json", frame(a)))
        self.assertEqual(current.availability(), {IRON: 10})

    def test_h_protected_half_and_unknown_rights_revoke_physical_knowledge(self):
        half = block(0, b="minecraft:chest", jumeau=[1, 0])
        for flags in ({"blocs_masques": [[1, 64, 0]]}, {"droits_indisponibles": True}):
            with self.subTest(flags=flags):
                result = view(storage(chest()), source("monde.json", frame(half, **flags)))
                self.assertFalse(result.availability())
                self.assertFalse(result.select("storage"))

    def test_h_typed_me_and_old_unknown_units(self):
        data = self.data["patterns_me"]
        data["reseaux"] = [{"node_authorized": True, "stock": {PE: 144}, "stock_fluides": [PE]}]
        s = self.drawer_world([])
        self.assertEqual(stock.indicative(s, self.index)[PE], 144)
        self.assertEqual(stock.query(s, PE, quantity=150)["unconfirmed"], 6)
        for flags in ({"stock_partiel": True}, {"tronque": True}):
            self.update("patterns_me", **{**data, **flags})
            self.assertNotIn(PE, stock.indicative(Snapshot(self.reader), self.index))
        data["reseaux"][0].pop("stock_fluides")
        self.assertNotIn(PE, stock.indicative(self.drawer_world([]), self.index))

    def test_h_physical_registry_and_pack_addons(self):
        tiers = ["", "copper_", "iron_", "gold_", "diamond_", "netherite_"]
        ids = [
            "functionalstorage:compacting_drawer",
            "functionalstorage:compacting_framed_drawer",
            "functionalstorage:simple_compacting_drawer",
            "functionalstorage:framed_simple_compacting_drawer",
            "minecraft:red_shulker_box",
            "minecraft:trapped_chest",
            "minecraft:barrel",
        ]
        for wood in (
            "oak",
            "spruce",
            "birch",
            "jungle",
            "acacia",
            "dark_oak",
            "mangrove",
            "cherry",
            "crimson",
            "warped",
            "framed",
            "rubber",
            "rubberwood",
            "treated",
        ):
            ids.extend(f"functionalstorage:{wood}_{n}" for n in (1, 2, 4))
        for tier in tiers:
            ids.extend(
                f"sophisticatedstorage:{tier}{s}" for s in ("chest", "barrel", "shulker_box")
            )
            ids.extend(f"sophisticatedstorage:limited_{tier}barrel_{n}" for n in range(1, 5))
            ids.append(f"sophisticatedbackpacks:{tier}backpack")
        for identifier in ids:
            with self.subTest(block=identifier):
                v = view(source("monde.json", frame(block(b=identifier))))
                self.assertEqual(v.availability(), {IRON: 10})
        for identifier in (
            "functionalstorage:fluid_1",
            "functionalstorage:future_1",
            "functionalstorage:rubber_3",
            "functionalstorage:storage_controller",
            "functionalstorage:framed_controller_extension",
            "functionalstorage:ender_drawer",
            "sophisticatedstorage:controller",
            "sophisticatedstorage:oak_storage_connector",
            "sophisticatedstorage:storage_io",
            "sophisticatedstorage:storage_link",
            "minecraft:ender_chest",
            "gtceu:hv_input_bus",
            "ae2:chest",
        ):
            with self.subTest(block=identifier):
                v = view(source("monde.json", frame(block(b=identifier))))
                self.assertEqual(v.availability(), {})

    def test_h_controllers_overlap_and_backpack(self):
        s = self.drawer_world(
            [
                {"p": [0, 60, 0], "b": RUBBER, "o": [[DUST, 3000]]},
                {"p": [1, 60, 0], "b": "functionalstorage:framed_4", "o": [[DUST, 400]]},
                {"p": [2, 60, 0], "b": "functionalstorage:storage_controller", "o": [[DUST, 9000]]},
            ]
        )
        result = stock.query(s, DUST, quantity=3420)
        self.assertEqual(result["planning_hint"], 3400)
        self.assertEqual(result["production_observed"], 10)
        self.assertTrue(result["potential_overlap"])
        self.assertEqual(result["unconfirmed"], 20)
        self.assertEqual(
            result["observed_by_source"], {"personal": 10, "container": 3400, "me_max": 3328}
        )
        self.assertEqual(len(stock.query(s, DUST, source="container")["observations"]), 2)
        self.assertEqual(
            stock.query(s, DUST, source="personal")["observations"][0]["backpack_included"], 3
        )

    def test_h_double_chest_retrievable_on_both_halves_and_exclusion_propagates(self):
        chests = self.data["monde"]["blocs"][1:]
        s = self.drawer_world(chests)
        for pos in ((1, 60, 1), (2, 60, 1)):
            rows = stock.query(s, DUST, pos, "container")["observations"]
            self.assertEqual(len(rows), 1)
            self.assertEqual(set(rows[0]["positions"]), {(1, 60, 1), (2, 60, 1)})
        chests[1]["exclu"] = True
        s = self.drawer_world(chests)
        self.assertEqual(stock.indicative(s)[DUST], 10)
        self.assertEqual(
            stock.query(s, DUST, source="container")["observations"][0]["excluded"], True
        )

    def test_h_aliases_and_partial_stock_do_not_fund_manufacture(self):
        for fields in ({"items_partial": True}, {"exclu": True}):
            s = self.drawer_world([{"p": [0, 60, 0], "b": RUBBER, "o": [[RAM, 100]], **fields}])
            self.assertNotIn(RAM, stock.indicative(s))
        s = self.drawer_world(
            [
                {
                    "p": [0, 60, 0],
                    "b": "functionalstorage:compacting_drawer",
                    "o": [[IRON, 9], ["minecraft:iron_block", 1]],
                }
            ]
        )
        self.assertNotIn(IRON, stock.indicative(s))
        self.assertNotIn("minecraft:iron_block", stock.indicative(s))
        self.assertEqual(stock.query(s, IRON)["observations"][0]["ineligible"], "shared_forms")

    def test_h_no_personal_fallback_to_truncated_world(self):
        self.data.pop("inventaire_joueur")
        (self.directory / "inventaire_joueur.json").unlink()
        del self.data["etat"]["inventaire"]
        s = self.drawer_world([{"p": [0, 60, 0], "b": RUBBER, "o": [[RAM, 100]]}], tronque=True)
        self.assertNotIn(RAM, stock.indicative(s))
        self.assertNotIn(RAM, s.knowledge().availability())

    def test_h_age_denial_conflict_and_reconnection(self):
        for change in (
            {"t": now_ms() - 16000},
            {"blocs_masques": [[0, 60, 0]]},
            {"droits_indisponibles": True},
            {"session_monde": "9" * 32},
            {"dimension": "test:elsewhere"},
            {"tronque": True},
        ):
            with self.subTest(change=change):
                self.drawer_world([{"p": [0, 60, 0], "b": RUBBER, "o": [[RAM, 100]]}])
                self.update("monde", **change)
                self.assertNotIn(RAM, stock.indicative(Snapshot(self.reader)))

    def test_h_tag_and_alternatives_keep_distinct_resources(self):
        s = self.drawer_world(
            [
                {
                    "p": [0, 60, 8],
                    "b": "functionalstorage:rubber_4",
                    "o": [[CIRCUIT, 7], ["gtceu:nano_processor", 3], [RAM, 99]],
                }
            ]
        )
        rows = stock.query(s, "#gtceu:circuits/hv")["observations"]
        self.assertEqual(
            {r["item"]: r["amount"] for r in rows if r["source"] == "container"},
            {CIRCUIT: 7, "gtceu:nano_processor": 3},
        )
        self.assertTrue(
            any(
                r["item"] == CIRCUIT and r["source"] == "machine" and r["amount"] == 1 for r in rows
            )
        )
        self.assertFalse(stock.query(s, "#test:absent")["observations"])
        self.assertFalse(stock.query(s, RAM, (1, 1, 1), "personal")["observations"])

    def test_h_fluid_units_and_me_proofs(self):
        self.data["patterns_me"]["reseaux"] = [
            {
                "node_authorized": True,
                "stock": {PE: 144, RAM: 8},
                "stock_ambigu": [RAM],
                "stock_fluides": [PE],
            }
        ]
        s = self.drawer_world([{"p": [0, 60, 0], "b": RUBBER, "o": [[PE, 9900]]}])
        self.assertEqual(stock.indicative(s, self.index)[PE], 144)
        self.assertNotIn(RAM, stock.indicative(s, self.index))
        self.assertEqual(stock.query(s, PE, source="me")["observations"][0]["unit"], "mB")
        self.assertNotIn(PE, stock.indicative(self.drawer_world([])))
        self.update("patterns_me", reseaux=[{"node_authorized": False, "stock": {PE: 144}}])
        self.assertNotIn(PE, stock.indicative(Snapshot(self.reader), self.index))


class InstalledRoutes(Game):
    def test_idle_station_wins_an_equal_match_without_hiding_conditions(self):
        busy = dict(self.ebf, s="WORKING", rc={"id": "test:other"})
        free = dict(self.ebf, s="IDLE", p=[9, 60, 3])
        self.assertEqual(self.compare(busy, free)[0]["best_machine"]["position"], free["p"])
        self.assertEqual(
            self.compare(busy, dict(free, on=0))[0]["best_machine"]["position"], busy["p"]
        )
        self.assertEqual(
            self.compare(dict(busy, rc={"id": "test:furnace"}), free)[0]["best_machine"][
                "position"
            ],
            busy["p"],
        )

    def setUp(self):
        super().setUp()
        self.part["recettes"].extend(
            [
                "gtceu:electric_blast_furnace | 8x gtceu:ram_chip => test:hot | test:furnace | 100t 1800EU/t",
                "gtceu:mixer | 8x gtceu:ram_chip => test:hot | test:mixer | 20t 120EU/t",
            ]
        )
        self.part["details"].update(
            {
                "test:furnace": {"temperature": 3000},
                "test:mixer": {"circuit": 3, "cleanroom": True},
            }
        )
        self.manifest["nombre"] += 2
        self.write()
        self.index = self.reader.catalog()
        self.ebf = {
            "b": "gtceu:electric_blast_furnace",
            "rt": ["gtceu:electric_blast_furnace"],
            "p": [0, 60, 0],
            "ev": 2048,
            "f": 1,
            "coil": ["test", 2800, 2],
            "ot": 5,
        }
        self.mixer = {"b": "gtceu:ev_mixer", "p": [0, 60, 1], "ci": 2, "clean": {"ready": False}}

    def compare(self, *stations, stock_seen=8):
        return recipes.query(
            self.index,
            "test:hot",
            1,
            "stock",
            {RAM: stock_seen},
            {"machines": list(stations)},
            "normal",
        )["observations"]

    def test_temperature_and_recipe_tier_use_native_voltage(self):
        row = self.compare(self.ebf, self.mixer)[0]
        self.assertEqual(row["recipe"], "test:furnace")
        self.assertEqual(row["readiness"], "candidate")
        self.assertEqual(row["best_machine"]["tier"], "EV")
        self.assertEqual(row["best_machine"]["max_recipe_kelvin"], 3000)
        self.ebf["ev"] = 512
        row = self.compare(self.ebf)[0]
        self.assertEqual(row["recipe"], "test:furnace")
        self.assertIn("tier", row["best_machine"]["blockers"])
        self.assertIn("temperature", row["best_machine"]["blockers"])
        self.assertEqual(row["machines_seen"], 0)
        self.assertNotEqual(row["readiness"], "candidate")
        self.ebf.pop("ev")
        row = self.compare(self.ebf)[0]
        self.assertIn("temperature", row["best_machine"]["unknown"])
        self.assertEqual(row["readiness"], "conditions")

    def test_cleanroom_circuit_formation_and_inputs_all_matter(self):
        row = next(r for r in self.compare(self.mixer) if r["recipe"] == "test:mixer")
        self.assertEqual(set(row["best_machine"]["blockers"]), {"circuit", "cleanroom"})
        self.mixer.update(ci=3, clean={"ready": True})
        self.ebf.update(f=0)
        rows = self.compare(self.ebf, self.mixer)
        self.assertEqual(rows[0]["recipe"], "test:mixer")
        self.assertEqual(rows[0]["readiness"], "candidate")
        self.assertIn("unformed", rows[1]["best_machine"]["blockers"])
        self.assertEqual(self.compare(self.mixer, stock_seen=7)[0]["readiness"], "missing_inputs")
        self.assertTrue(all(r["readiness"] == "machine_unconfirmed" for r in self.compare()))

    def test_wrong_fluid_cannot_be_replaced_by_same_named_item(self):
        m = {"b": "gtceu:ev_assembler", "ei": [[PE, 999]], "p": [0, 60, 0], "fi": []}
        result = recipes.diagnose(self.index, m, "ae2:cell_component_16k")
        row = next(r for r in result["observations"][0]["inputs"] if r["spec"] == PE)
        self.assertEqual(row["unconfirmed"], 144)
        m["fi"] = [[PE, 144, 1000]]
        result = recipes.diagnose(self.index, m, "ae2:cell_component_16k")
        row = next(r for r in result["observations"][0]["inputs"] if r["spec"] == PE)
        self.assertEqual(row["unconfirmed"], 0)

    def test_machine_cannot_count_a_tank_as_an_item(self):
        self.ebf.update(ei=[], fi=[[RAM, 8, 100]])
        row = recipes.diagnose(self.index, self.ebf, "test:furnace")["observations"][0]
        self.assertFalse(row["inputs_covered"])
        self.ebf.update(ei=[[RAM, 8]])
        row = recipes.diagnose(self.index, self.ebf, "test:furnace")["observations"][0]
        self.assertTrue(row["inputs_covered"])

    def test_only_observed_receivers_inherit_cleanroom_readiness(self):
        room = {
            "b": "gtceu:cleanroom",
            "f": 1,
            "p": [0, 60, 8],
            "clean": {"receivers": [self.mixer["p"]], "ready": True, "amount": 98},
        }
        self.mixer.pop("clean")
        self.mixer["ci"] = 3
        self.assertEqual(self.compare(room, self.mixer)[0]["readiness"], "candidate")
        self.assertNotIn("clean", self.mixer)
        room["clean"]["receivers"] = [[0, 60, 7]]
        self.assertIn("cleanroom", self.compare(room, self.mixer)[0]["best_machine"]["unknown"])
        room["clean"]["receivers"] = [self.mixer["p"]]
        room["clean"].update(amount=50)
        self.assertIn("cleanroom", self.compare(room, self.mixer)[0]["best_machine"]["unknown"])
        room["clean"].update(ready=False)
        self.assertIn("cleanroom", self.compare(room, self.mixer)[0]["best_machine"]["blockers"])
        room["f"] = 0
        self.assertIn("cleanroom", self.compare(room, self.mixer)[0]["best_machine"]["unknown"])

    def test_machine_and_recipe_agree_on_insufficient_temperature(self):
        self.ebf.update(ei=[[RAM, 8]], coil=["test", 2700, 1])
        diagnostic = recipes.diagnose(self.index, self.ebf, "test:furnace")
        self.assertIn("temperature", diagnostic["observations"][0]["blockers"])
        self.assertIn("Température", str(diagnostic["diagnosis"]))
        self.ebf.update(coil=["test", 2800, 1])
        diagnostic = recipes.diagnose(self.index, self.ebf, "test:furnace")
        self.assertFalse(diagnostic["observations"][0]["blockers"])

    def test_no_recycling_ahead_of_usable_chemical_synthesis(self):
        self.part["recettes"].append(
            "gtceu:extractor_recycling | test:scrap => test:hot | test:recover | 10t 24EU/t"
        )
        self.manifest["nombre"] += 1
        self.write()
        self.index = self.reader.catalog()
        rows = recipes.query(
            self.index,
            "test:hot",
            1,
            "stock",
            {"test:scrap": 1},
            {"machines": [self.ebf]},
            "normal",
        )["observations"]
        self.assertEqual(rows[0]["recipe"], "test:furnace")
        self.assertEqual(rows[0]["missing_inputs"], 1)

    def test_recycling_category_uses_proven_native_type_and_active_mode(self):
        for kind in ("macerator", "extractor", "arc_furnace"):
            mode = "gtceu:" + kind
            category = mode + "_recycling"
            block = "gtceu:mv_" + kind
            machine = {"b": block, "rt": [mode, "test:other"], "ra": 0, "p": [0, 60, 2]}
            line = f"{category} | test:plate => test:dust | {mode}/recover | 56t 8EU/t"
            recipe = recipes.parsed(line)
            self.index.machines[category] = [block]
            self.assertTrue(recipes.compatible(self.index, recipe, machine))
            self.assertFalse(recipes.machine_fit(recipe, {}, machine)["blockers"])
            self.assertIn("mode", recipes.machine_fit(recipe, {}, dict(machine, ra=1))["blockers"])
            self.assertFalse(
                recipes.compatible(self.index, recipe, dict(machine, rt=["test:other"]))
            )
            self.assertFalse(recipes.compatible(self.index, recipe, dict(machine, b="test:other")))
            self.assertFalse(
                recipes.compatible(
                    self.index,
                    recipes.parsed(line.replace(mode + "/recover", "test:unrelated")),
                    machine,
                )
            )

    def test_stock_prefers_matching_plate_to_consuming_a_mold(self):
        category = "gtceu:macerator_recycling"
        self.part["recettes"].extend(
            [
                f"{category} | test:casting_mold => 4x test:metal_dust | gtceu:macerator/a_mold | 40t 8EU/t",
                f"{category} | test:metal_plate => test:metal_dust | gtceu:macerator/b_plate | 56t 8EU/t",
            ]
        )
        self.manifest["nombre"] += 2
        self.write()
        index = self.reader.catalog()
        index.machines[category] = ["gtceu:mv_macerator"]
        base = {
            "machines": [{"b": "gtceu:mv_macerator", "p": [0, 60, 3], "rt": ["gtceu:macerator"]}]
        }
        for detail in ("normal", "summary"):
            r = recipes.query(
                index,
                "test:metal_dust",
                4,
                "stock",
                {"test:metal_plate": 4, "test:casting_mold": 1},
                base,
                detail,
            )
            a, b = r["observations"]
            self.assertTrue(a["recipe"].endswith("b_plate"))
            self.assertEqual(a["recycling_input"], "material_form")
            self.assertEqual(b["recycling_input"], "review")
            self.assertIn("recyclage", " ".join(r["limitations"]))
            only = recipes.query(
                index, "test:metal_dust", 4, "stock", {"test:casting_mold": 1}, base, detail
            )
            self.assertEqual(only["observations"][0]["recycling_input"], "review")

    def test_plate_is_candidate_only_with_material_and_recycling_station(self):
        category = "gtceu:macerator_recycling"
        line = f"{category} | test:plate => test:dust | gtceu:macerator/four_plates | 56t 8EU/t"
        self.part["recettes"].append(line)
        self.manifest["nombre"] += 1
        self.write()
        index = self.reader.catalog()
        index.machines[category] = ["gtceu:mv_macerator"]

        def result(n, mode):
            machine = {"b": "gtceu:mv_macerator", "p": [0, 60, 3], "rt": [mode]}
            return recipes.query(
                index, "test:dust", 4, "stock", {"test:plate": n}, {"machines": [machine]}, "normal"
            )["observations"][0]

        self.assertEqual(result(4, "gtceu:macerator")["readiness"], "candidate")
        self.assertEqual(result(3, "gtceu:macerator")["readiness"], "missing_inputs")
        self.assertEqual(result(4, "gtceu:mixer")["readiness"], "machine_unconfirmed")
