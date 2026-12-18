"""Relevés synthétiques au format base.json. Aucun monde, aucun accès disque."""

from __future__ import annotations

import copy
import unittest

from monifactory_assistant.mcp_server import multiblocks, power
from monifactory_assistant.mcp_server.multiblocks import Hatch, MultiblockSimulation
from monifactory_assistant.mcp_server.power import AmpChange, Load, PowerSimulation

DOWN, UP, WEST, EAST = 1, 2, 16, 32


def emitter(amps=32):
    return {
        "p": [0, 0, 0],
        "b": "example:ev_source",
        "fa": "east",
        "out_faces": EAST,
        "en": [1024, 131072, 0, 0, 2048, amps],
    }


def cable(amps, voltage=2048, loss=0):
    return {
        "k": "e",
        "b": "gtceu:example_wire",
        "v": voltage,
        "a": amps,
        "perte": loss,
        "sc": not loss,
    }


def load(x, cost=1920):
    return {
        "p": [x, 1, 0],
        "b": "gtceu:ev_circuit_assembler",
        "in_faces": DOWN,
        "s": "WORKING",
        "rc": {"eu": cost, "du": 100},
        "en": [32000, 131072, 2048, 1, 0, 1],
    }


def scenario_a(amps):
    diode = {"b": "gtceu:ev_diode", "p": [2, 0, 0], "fa": "east"}
    if amps is not None:
        diode["amps"] = amps
    return {
        "machines": [emitter(), diode, *[load(x) for x in range(3, 6)]],
        "tuyaux": [
            [1, 0, 0, 0, WEST | EAST],
            [3, 0, 0, 1, WEST | EAST | UP],
            [4, 0, 0, 1, WEST | EAST | UP],
            [5, 0, 0, 1, WEST | UP],
        ],
        "types_tuyaux": [cable(32), cable(16)],
    }


def scenario_c():
    return {
        "machines": [
            {
                "b": "gtceu:cleanroom",
                "p": [0, 0, 0],
                "f": 1,
                "ev": 8192,
                "ot": 5,
                "parts": [[0, 1, 0], [0, 2, 0], [0, 3, 0]],
                "clean": {
                    "ready": False,
                    "tier": 5,
                    "progress": 45,
                    "duration": 954,
                    "receivers": [[3, 1, 0], [99, 99, 99]],
                },
            },
            {
                "b": "gtceu:ev_energy_input_hatch_4a",
                "p": [0, 1, 0],
                "en": [2000, 131072, 2048, 4, 0, 0],
            },
            {
                "b": "gtceu:ev_diode",
                "p": [0, 2, 0],
                "amps": 16,
                "en": [2000, 131072, 2048, 16, 2048, 16],
            },
            {"b": "gtceu:maintenance_hatch", "p": [0, 3, 0], "maintenance": 0},
            load(3),
        ]
    }


def scenario_d():
    ms = [emitter()]
    pipes = []
    for x in range(1, 9):
        pipes.append([x, 0, 0, 0, WEST | UP | (EAST if x < 8 else 0)])
        ms.append(
            {
                "p": [x, 1, 0],
                "b": "gtceu:ev_energy_input_hatch_4a",
                "fa": "down",
                "en": [64000, 131072, 2048, 4, 0, 0],
            }
        )
        ms.append(
            {
                "p": [x, 2, 0],
                "b": multiblocks.EBF if x <= 4 else multiblocks.FREEZER,
                "f": 1,
                "ot": 4,
                "ev": 2048,
                "parts": [[x, 1, 0]],
                "s": "IDLE",
                "en": [64000, 131072, 8192, 1, 0, 0],
                "coil": ["test", 2700, 2],
                "rc": {"eu": 7680 if x <= 4 else 6400, "du": 64},
            }
        )
    return {"machines": ms, "tuyaux": pipes, "types_tuyaux": [cable(32)]}


def network(result):
    return next(r for r in result["observations"] if r["type"] == "network")


class CircuitAssemblers(unittest.TestCase):
    def test_substation_bank_is_not_an_extra_generator(self):
        base = scenario_a(4)
        base["machines"][0].update(
            b="gtceu:ev_energy_output_hatch_16a", en=[1000, 65536, 0, 0, 2048, 16]
        )
        base["machines"].append(
            {
                "b": "gtceu:power_substation",
                "p": [0, 1, 0],
                "f": 1,
                "parts": [[0, 0, 0]],
                "bank": ["100000000000000000000", "200000000000000000000"],
            }
        )
        report = power.query(base, (3, 1, 0), "detailed")
        self.assertEqual(network(report)["sources"], 1)
        self.assertEqual(network(report)["internal_loaded_eu"], 96000)
        bank = next(r for r in report["observations"] if r.get("position") == (0, 1, 0))
        self.assertEqual(bank["bank_stored_eu"], "100000000000000000000")

    def test_machine_hull_and_battery_buffer_have_distinct_roles(self):
        base = scenario_a(4)
        base["machines"][1]["b"] = "gtceu:ev_machine_hull"
        base["machines"][0].update(
            b="gtceu:ev_battery_buffer_16x", en=[1000, 65536, 2048, 32, 2048, 16]
        )
        result = power.query(base, (4, 1, 0))
        self.assertEqual(network(result)["deficit_eut"], 3712)
        self.assertEqual(network(result)["internal_loaded_eu"], 96000)
        self.assertEqual(network(result)["nominal_ceiling_eut"], 2048)
        self.assertNotIn("continuous_deficit_eut", network(result))

    def test_direct_contact_respects_voltage_and_face(self):
        m = load(1)
        m.update(p=[1, 0, 0], in_faces=WEST, en=[64000, 131072, 512, 1, 0, 1])
        base = {"machines": [emitter(), m]}
        result = power.query(base, (1, 0, 0))
        self.assertIn("surtension", str(result["diagnosis"]))
        self.assertNotIn("extra_at_branch_eut", network(result))

    def test_a_recharge_may_overload_even_if_recipe_fits(self):
        base = scenario_a(1)
        base["types_tuyaux"][1] = cable(2)
        for machine in base["machines"][2:]:
            machine["rc"]["eu"] = 480
        sim = PowerSimulation(amps=[AmpChange((2, 0, 0), 16)])
        result = power.query(base, (3, 1, 0), simulation=sim)
        self.assertEqual(network(result)["deficit_eut"], 0)
        self.assertEqual(network(result)["empty_buffers_peak_eut"], 6144)
        self.assertIn("recharge simultanée", str(result["diagnosis"]))

    def test_a_zero_buffers_and_actual_distance_losses(self):
        for amps in (1, 2, 4, 16):
            with self.subTest(amps=amps):
                base = scenario_a(amps)
                base["types_tuyaux"][1] = cable(16, 2048, 3)
                for machine in base["machines"][2:]:
                    machine["en"][0] = 0
                row = network(power.query(base, (4, 1, 0)))
                self.assertEqual(row["internal_loaded_eu"], 0)
                self.assertNotIn("extra_at_branch_eut", row)
                losses = row["radial_losses"]
                # Chaque destinataire paie les pertes des seuls câbles qu'il traverse.
                amps_required = sum(1920 / (2048 - loss) for loss in (3, 6, 9))
                self.assertAlmostEqual(
                    losses["source_required_eut"], 2048 * amps_required, places=3
                )
                self.assertAlmostEqual(losses["full_load_loss_eut"], 16.933, places=3)
                if amps <= 2:
                    self.assertGreater(losses["uniform_shortfall_eut"], row["deficit_eut"])
                    self.assertEqual(row["buffer_upper_ticks"], 0)
                else:
                    self.assertEqual(losses["uniform_shortfall_eut"], 0)
                    self.assertNotIn("buffer_upper_ticks", row)

    def test_a_conflicting_diode_data_suspends_calculation(self):
        base = scenario_a(4)
        base["machines"][1]["en"] = [16, 32768, 2048, 2, 2048, 2]
        result = power.query(base, (4, 1, 0))
        self.assertIn("CONFLICT", str(result["limitations"]))
        self.assertIsNone(network(result)["deficit_eut"])

    def test_a_meters_exclude_relays_and_missing_counters(self):
        base = scenario_a(4)
        base["machines"][1]["out_per_sec"] = 16000
        base["machines"][2]["out_per_sec"] = 38400
        base["machines"][3]["out_per_sec"] = 0
        row = network(power.query(base, (4, 1, 0)))
        self.assertEqual(
            row["meters"]["consumers"], {"observed": 2, "total": 3, "sum_buffer_draw_eut_20t": 1920}
        )
        self.assertNotIn("generators", row["meters"])

    def test_no_direct_contact_without_matching_face_data(self):
        m = load(1)
        m.update(p=[1, 0, 0], in_faces=WEST)
        base = {"machines": [emitter(), m]}
        self.assertEqual(network(power.query(base, (1, 0, 0)))["deficit_eut"], 0)
        del m["in_faces"]
        self.assertIsNone(network(power.query(base, (1, 0, 0)))["deficit_eut"])

    def test_excessive_depth_and_disconnected_simulation(self):
        base = scenario_a(4)
        base["machines"][2] = load(300)
        base["tuyaux"] = [[x, 0, 0, 0, WEST | EAST] for x in range(1, 300)]
        base["tuyaux"].append([300, 0, 0, 0, WEST | UP])
        base["machines"] = [base["machines"][0], base["machines"][2], load(500)]
        report = power.query(base, (300, 1, 0))
        self.assertIsNone(network(report)["deficit_eut"])
        self.assertIn("profondeur", str(report["limitations"]))
        with self.assertRaises(ValueError):
            power.query(
                base, (300, 1, 0), simulation=PowerSimulation(demand=[Load((500, 1, 0), 100)])
            )

    def test_a_32a_line_diode_shared_cable_and_three_internal_buffers(self):
        for amps, deficit in ((1, 3712), (2, 1664), (4, 0), (16, 0)):
            with self.subTest(amps=amps):
                base = scenario_a(amps)
                result = power.query(
                    base, (3, 1, 0), simulation=PowerSimulation(extra_machine_eut=1920)
                )
                row = network(result)
                self.assertEqual(row["consumers"], 3)
                self.assertEqual(row["recipe_demand_eut"], 5760)
                self.assertEqual(row["nominal_ceiling_eut"], amps * 2048)
                self.assertEqual(row["deficit_eut"], deficit)
                self.assertEqual(row["internal_loaded_eu"], 96000)
                self.assertIsNone(row["observed_instant_eut"])
                if deficit:
                    self.assertIn("gtceu:ev_diode", result["diagnosis"][0]["evidence"])
                    self.assertAlmostEqual(row["buffer_upper_ticks"], 96000 / deficit, places=2)
                else:
                    self.assertNotIn("buffer_upper_ticks", row)
                    self.assertEqual(row["additional_machines_upper"], (amps * 2048 - 5760) // 1920)

    def test_a_unknown_never_defaults_to_one(self):
        base = scenario_a(None)
        row = network(power.query(base))
        self.assertIsNone(row["nominal_ceiling_eut"])
        self.assertIsNone(row["deficit_eut"])
        original = copy.deepcopy(base)
        result = power.query(
            base, (2, 0, 0), simulation=PowerSimulation(amps=[AmpChange((2, 0, 0), 2)])
        )
        self.assertEqual(network(result)["deficit_eut"], 1664)
        self.assertIsNone(
            next(r for r in result["observations"] if r["type"] == "diode")["observed_amps"]
        )
        self.assertEqual(base, original)

    def test_local_branch_excludes_upstream_consumer(self):
        base = scenario_a(2)
        base["machines"].append(load(1))
        base["tuyaux"][0][4] |= UP
        result = power.query(base, (3, 1, 0))
        branch = result["observations"][0]
        self.assertEqual((branch["type"], branch["recipe_demand_eut"]), ("branch", 5760))
        self.assertEqual(network(result)["recipe_demand_eut"], 7680)
        self.assertEqual(network(result)["deficit_eut"], 1664)

    def test_disconnected_reciprocal_mask_required_and_no_bridge_on_adjacency(self):
        for field in ("mask", "blocked", "face", "diode"):
            with self.subTest(field=field):
                base = scenario_a(2)
                if field == "mask":
                    base["tuyaux"][1][4] &= ~WEST
                elif field == "blocked":
                    base["tuyaux"][1].append(WEST)
                elif field == "face":
                    base["machines"][1]["out_faces"] = 0
                else:
                    base["machines"][1]["fa"] = "west"
                row = network(power.query(base, (3, 1, 0)))
                self.assertIsNone(row["deficit_eut"])
                self.assertIsNone(row["nominal_ceiling_eut"])

    def test_transformer_preserves_power_and_changes_current(self):
        base = scenario_a(1)
        base["machines"][1] = {
            "p": [2, 0, 0],
            "b": "gtceu:hv_transformer_4a",
            "fa": "west",
            "en": [1024, 4096, 2048, 4, 512, 16],
        }
        base["types_tuyaux"][1] = cable(16, 512)
        for m in base["machines"][2:]:
            m["rc"]["eu"] = 480
            m["en"][2] = 512
        result = power.query(base, (3, 1, 0))
        row = network(result)
        self.assertEqual(row["nominal_ceiling_eut"], 8192)
        self.assertEqual(row["recipe_demand_eut"], 1440)
        self.assertEqual(row["extra_average_amps_at_voltage"], {"voltage": 512, "amps": 13.188})
        self.assertNotIn("surtension", str(result))

    def test_parallel_branches_share_the_join_without_duplicate_source(self):
        machine = load(3, 3840)
        machine.update(p=[3, 0, 0], in_faces=WEST, en=[64000, 131072, 2048, 4, 0, 1])
        base = {
            "machines": [emitter(4), machine],
            "types_tuyaux": [cable(4), cable(1)],
            "tuyaux": [
                [1, 0, 0, 0, WEST | UP | DOWN],
                [1, 1, 0, 1, DOWN | EAST],
                [1, -1, 0, 1, UP | EAST],
                [2, 0, 0, 0, EAST | UP | DOWN],
                [2, 1, 0, 1, DOWN | WEST],
                [2, -1, 0, 1, UP | WEST],
            ],
        }
        row = network(power.query(base))
        self.assertEqual(row["nominal_ceiling_eut"], 4096)
        self.assertEqual(row["deficit_eut"], 0)
        base["tuyaux"][1][4] &= ~EAST
        row = network(power.query(base))
        self.assertEqual(row["nominal_ceiling_eut"], 2048)
        self.assertEqual(row["deficit_eut"], 1792)

    def test_measurements_are_local_and_loss_is_per_path(self):
        base = scenario_a(4)
        base["types_tuyaux"][1] = cable(2, 2048, 3)
        base["tuyaux"][1].extend([0, -1, 2.4, 2048, 2000])
        base["machines"][2].update(in_per_sec=20000, out_per_sec=30000, sample_ms=4000)
        result = power.query(base, (5, 1, 0), "detailed")
        path = next(r for r in result["observations"] if r["type"] == "path")
        self.assertEqual(path["route"][-2]["loss_eu_per_amp"], 9)
        self.assertEqual(path["route"][-2]["delivery_v_without_overvoltage"], 2039)
        self.assertIn("Surintensité moyenne", str(result["diagnosis"]))
        self.assertIn("non simultanées", str(result["limitations"]))
        machine = next(r for r in result["observations"] if r.get("position") == (3, 1, 0))
        self.assertEqual(machine["buffer_draw_eut_20t"], 1500)
        self.assertEqual(machine["buffer_gain_eut_20t"], 1000)
        self.assertNotEqual(machine["recipe_demand_eut"], machine["buffer_draw_eut_20t"])

    def test_overvoltage_warning(self):
        base = scenario_a(1)
        base["types_tuyaux"][1] = cable(16, 512)
        self.assertIn("surtension", str(power.query(base)["diagnosis"]))

    def test_no_current_recipe_stays_unknown(self):
        base = scenario_a(4)
        for m in base["machines"][2:]:
            m["s"] = "IDLE"
        self.assertIsNone(network(power.query(base))["recipe_demand_eut"])
        modeled = power.query(base, simulation=PowerSimulation(simultaneous=True))
        self.assertEqual(network(modeled)["recipe_demand_eut"], 5760)

    def test_stale_machine_cannot_rejoin_the_graph(self):
        base = scenario_a(4)
        base["machines"][1]["anc"] = 42
        self.assertIsNone(network(power.query(base, (3, 1, 0)))["nominal_ceiling_eut"])


class Cleanroom(unittest.TestCase):
    def test_native_amount_and_ready_status(self):
        base = scenario_c()
        data = base["machines"][0]["clean"]
        data.update(ready=False, amount=80)
        clean = multiblocks.query(base)["observations"][0]["cleanroom"]
        self.assertEqual(clean["estimated"]["eta_ticks"], 910)
        self.assertEqual(clean["estimated"]["cleaning_cost_eu"], 910 * 7680)
        data.update(ready=True, amount=95)
        clean = multiblocks.query(base)["observations"][0]["cleanroom"]
        self.assertEqual(clean["estimated"]["eta_ticks"], 0)

    def test_comparison_without_a_survey_is_only_a_model(self):
        sim = MultiblockSimulation(compare_cleanroom=True, size=(5, 5, 5))
        row = multiblocks.query({}, simulation=sim)["observations"][0]
        self.assertEqual(row["type"], "cleanroom_model")
        self.assertIsNone(row["formed"])
        self.assertEqual(row["simulation"][0]["eta_ticks"], 707)
        self.assertFalse(multiblocks.query({}, (1, 1, 0), simulation=sim)["observations"])

    def test_c_hatch_alternatives_and_energy_cost_to_95(self):
        result = multiblocks.query(
            scenario_c(), simulation=MultiblockSimulation(compare_cleanroom=True)
        )
        room = result["observations"][0]
        self.assertTrue(room["formed"])
        self.assertEqual(room["estimated"]["input_amps_by_voltage"], {"2048": 4})
        self.assertEqual(room["cleanroom"]["receivers"], [(3, 1, 0)])
        self.assertTrue(room["cleanroom"]["receivers_partial"])
        self.assertEqual(room["cleanroom"]["progress"], 45)
        self.assertIsNone(room["cleanroom"]["cleanliness"])
        self.assertIsNone(room["cleanroom"]["estimated"]["eta_ticks"])
        rows = room["simulation"]
        self.assertTrue(all(r["hatch_count_allowed"] for r in rows))
        self.assertEqual([r["recipe_tier"] for r in rows], ["EV", "IV", "IV", "LuV"])
        self.assertEqual([r["cycles_to_threshold"] for r in rows], [7, 6, 6, 5])
        self.assertEqual([r["gain_per_cycle"] for r in rows], [14, 17, 17, 20])
        self.assertEqual([r["maintenance_eut"] for r in rows], [384, 1536, 1536, 6144])
        self.assertEqual([r["cleaning_eut"] for r in rows], [1920, 7680, 7680, 30720])
        self.assertEqual([r["eta_ticks"] for r in rows], [6685, 5730, 5730, 4775])
        self.assertEqual(
            [r["cleaning_cost_eu"] for r in rows], [12835200, 44006400, 44006400, 146688000]
        )

    def test_progress_maintenance_and_minimum_duration(self):
        sim = MultiblockSimulation(size=(5, 5, 5), progress=10, cleanliness=79, maintenance=1)
        row = multiblocks.query(scenario_c(), (0, 1, 0), simulation=sim)["observations"][0][
            "simulation"
        ][0]
        self.assertEqual(row["eta_ticks"], 91)
        self.assertEqual(row["gain_per_cycle"], 16)
        halted = MultiblockSimulation(maintenance=6)
        row = multiblocks.query(scenario_c(), simulation=halted)["observations"][0]["simulation"][0]
        self.assertIsNone(row["eta_ticks"])

    def test_native_authority_and_contradiction(self):
        base = scenario_c()
        base["machines"][0]["clean"]["amount"] = 98
        self.assertIn("CONFLICT", str(multiblocks.query(base)["limitations"]))
        base["machines"][0]["f"] = 0
        result = multiblocks.query(base)
        self.assertIn("non formée", str(result["diagnosis"]))
        self.assertNotIn("estimated", result["observations"][0])

    def test_missing_part_never_confirms_voltage_profile(self):
        for mode in ("missing", "partial"):
            base = scenario_c()
            if mode == "partial":
                base["machines"][0]["parts_partial"] = True
            else:
                base["machines"].pop(2)
            result = multiblocks.query(base)
            self.assertNotIn("estimated", result["observations"][0])


class MultiblockUpgrade(unittest.TestCase):
    def test_d_shared_32a_and_different_recipes(self):
        base = scenario_d()
        for count, demand in ((0, 56320), (1, 79360), (2, 102400), (8, 225280)):
            with self.subTest(hatches=count):
                sim = PowerSimulation(
                    amps=[AmpChange((x, 1, 0), 16) for x in range(1, count + 1)], simultaneous=True
                )
                result = power.query(base, (1, 2, 0), simulation=sim)
                row = network(result)
                self.assertEqual(row["nominal_ceiling_eut"], 65536)
                self.assertEqual(row["recipe_demand_eut"], demand)
                self.assertEqual(row["deficit_eut"], max(0, demand - 65536))
                self.assertEqual(row["internal_loaded_eu"], 8 * 64000)
                changes = [r["simulation"] for r in result["observations"] if "simulation" in r]
                self.assertEqual(len(changes), count)
                for change in changes:
                    self.assertEqual(change["before"]["recipe_tier"], "EV")
                    self.assertEqual(change["before"]["overclock_tier"], "IV")
                    self.assertEqual(change["after"]["recipe_tier"], "EV")
                    self.assertEqual(change["after"]["overclock_tier"], "LuV")
                    self.assertEqual(change["after"]["input_amps_by_voltage"], {"2048": 16})

    def test_d_supply_and_storage_are_not_line_ratings(self):
        sim = PowerSimulation(simultaneous=True, supply_eut=48000, reserve_eu=832000)
        row = network(power.query(scenario_d(), simulation=sim))
        self.assertEqual(row["deficit_eut"], 0)
        self.assertEqual(row["continuous_deficit_eut"], 8320)
        self.assertEqual(row["upstream_reserve_ticks"], 100)

    def test_d_subtick_is_not_extrapolated_and_manual_load_wins(self):
        base = scenario_d()
        base["machines"][2]["rc"]["du"] = 1
        sim = PowerSimulation(amps=[AmpChange((1, 1, 0), 16)], simultaneous=True)
        self.assertEqual(network(power.query(base, simulation=sim))["unknown_loads"], 1)
        manual = PowerSimulation(amps=sim.amps, simultaneous=True, demand=[Load((1, 2, 0), 20000)])
        row = network(power.query(base, simulation=manual))
        self.assertEqual(row["unknown_loads"], 0)
        self.assertEqual(row["recipe_demand_eut"], 68640)

    def test_d_temperature_and_two_hatches_change_recipe_tier(self):
        sim = MultiblockSimulation(hatches=[Hatch(2048, 4)] * 2)
        row = multiblocks.query(scenario_d(), (1, 2, 0), simulation=sim)["observations"][0]
        self.assertEqual(row["estimated"]["max_recipe_kelvin"], 2900)
        self.assertEqual(row["simulation"][0]["recipe_tier"], "IV")

    def test_malformed_overrides_are_rejected(self):
        for fn in (
            lambda: Hatch(512, 4),
            lambda: Hatch(2048, 8),
            lambda: AmpChange((0, 0, 0), 3),
            lambda: Load((0, 0, 0), True),
            lambda: MultiblockSimulation(cleanliness=101),
            lambda: PowerSimulation(demand=[Load((0, 0, 0), 1)] * 2),
            lambda: PowerSimulation(reserve_eu=-1),
            lambda: power.query(
                scenario_d(), simulation=PowerSimulation(amps=[AmpChange((0, 0, 0), 2)])
            ),
        ):
            with self.assertRaises(ValueError):
                fn()


if __name__ == "__main__":
    unittest.main()
