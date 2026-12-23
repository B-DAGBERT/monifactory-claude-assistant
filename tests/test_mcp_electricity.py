"""Cas électriques synthétiques de la V2, dans le référentiel local du montage."""

import copy
import unittest

from monifactory_assistant.mcp_server import inspection, power
from monifactory_assistant.mcp_server.snapshots import Snapshot, now_ms
from tests.test_mcp_power import DOWN, EAST, UP, WEST, cable, emitter, load, network, scenario_a
from tests.test_mcp_server import Game, save

NORTH, SOUTH = 4, 8


def station():
    """Seize générateurs sur un bus HV, huit sorties EV vers l'entrée de la station."""
    machines = []
    pipes = []
    for x in range(8):
        pipes.append([x, 0, 0, 0, NORTH | SOUTH | EAST | (WEST if x else 0)])
        for z in (-1, 1):
            machines.append(
                {
                    "p": [x, 0, z],
                    "b": "gtceu:hv_combustion",
                    "en": [32600, 32768, 0, 0, 512, 1],
                    "fa": "south" if z < 0 else "north",
                    "s": "WAITING",
                    "r": "Insufficient Outputs: GTCEu Energy",
                    "rc": {"gen": 1, "eu": 512, "du": 50},
                }
            )
    pipes.extend([x, 0, 0, 0, EAST | WEST] for x in range(9, 16))
    machines.extend(
        [
            {
                "p": [8, 0, 0],
                "b": "gtceu:hv_battery_buffer_16x",
                "fa": "east",
                "en": [100000, 100000, 512, 32, 512, 16],
            },
            {
                "p": [16, 0, 0],
                "b": "gtceu:hv_transformer_4a",
                "fa": "east",
                "en": [65536, 65536, 512, 16, 2048, 4],
            },
            {
                "p": [17, 0, 5],
                "b": "gtceu:ev_substation_input_hatch_64a",
                "fa": "north",
                "en": [2097000, 2097152, 2048, 64, 0, 0],
            },
            {"p": [17, 0, 6], "b": "gtceu:power_substation", "parts": [[17, 0, 5]], "f": 1},
        ]
    )
    for z in range(-4, 5):
        pipes.append([17, 0, z, 1, (NORTH if z > -4 else 0) | SOUTH | (UP if z else 0)])
        if z:
            trafo = z < -2
            machines.append(
                {
                    "p": [17, 1, z],
                    "b": "gtceu:hv_transformer_4a" if trafo else "gtceu:ev_energy_output_hatch_4a",
                    "fa": "down",
                    "en": [65536, 65536, 512 if trafo else 0, 16 if trafo else 0, 2048, 4],
                }
            )
    return {"machines": machines, "tuyaux": pipes, "types_tuyaux": [cable(32, 512), cable(32)]}


def diode(loaded=False):
    data = {
        "machines": [emitter(), {"p": [1, 1, 0], "b": "gtceu:ev_diode", "fa": "up"}],
        "tuyaux": [[1, 0, 0, 0, WEST], [1, 2, 0, 0, DOWN | (UP if loaded else 0)]],
        "types_tuyaux": [cable(16)],
    }
    if loaded:
        data["machines"].append({**load(1), "p": [1, 3, 0]})
    return data


def diagnostics(report):
    return {entry.get("code"): entry for entry in report["diagnosis"]}


def charging(report):
    return next(row for row in report["observations"] if row["type"] == "charging")


class PowerV2(unittest.TestCase):
    def test_i_fifty_four_saturated_sources_are_not_missing_energy(self):
        machines = []
        cables = []
        for x in range(54):
            machines.append(
                {
                    "p": [x, 1, 0],
                    "b": "gtceu:hv_combustion" if x < 32 else "gtceu:hv_steam_turbine",
                    "s": "WAITING",
                    "r": "Insufficient Outputs: GTCEu Energy",
                    "fa": "down",
                    "rc": {"gen": 1, "eu": 512},
                    "en": [32400, 32768, 0, 0, 512, 1],
                }
            )
            cables.append([x, 0, 0, 0, UP | (WEST if x else 0) | (EAST if x < 53 else 0)])
        base = {"machines": machines, "tuyaux": cables, "types_tuyaux": [cable(32, 512)]}
        report = power.query(base)
        generation = network(report)["generation"]
        self.assertEqual(generation["waiting_outputs"]["near_full"], 54)
        self.assertIsNone(generation["active_recipe_eut"])
        self.assertFalse(any(d["priority"] != "INFO" for d in report["diagnosis"]))
        machines[0]["s"] = "WORKING"
        machines[1]["r"] = "Insufficient Inputs: GTCEu Energy"
        machines[2]["en"][0] = 100
        generation = network(power.query(base))["generation"]
        self.assertEqual(generation["active_recipe_eut"], 512)
        self.assertEqual(generation["waiting_outputs"]["near_full"], 51)

    def test_j_isolated_output_is_located_without_double_counting_the_battery(self):
        base = station()
        original = copy.deepcopy(base)
        report = power.query(base, (8, 0, 0))
        self.assertEqual(network(report)["nodes"], 33)
        alert = diagnostics(report)["isolated_output"]
        self.assertEqual(alert["priority"], "P2")
        evidence = alert["evidence"][0]
        self.assertEqual(evidence["generators"], 16)
        self.assertEqual(evidence["waiting_full"], 16)
        self.assertEqual(evidence["nominal_eut"], 8192)
        self.assertEqual(evidence["face"], "west")
        self.assertEqual(evidence["device"], (16, 0, 0))
        self.assertEqual(evidence["wire"], (17, 0, 0))
        self.assertEqual(evidence["last_link"], (15, 0, 0))
        self.assertEqual(evidence["battery_eu"], 100000)
        self.assertEqual(base, original)
        base["tuyaux"][19][4] |= WEST
        after = diagnostics(power.query(base))
        self.assertNotIn("isolated_output", after)
        self.assertIn("branch_overload", after)

    def test_k_peak_is_not_a_measurement_and_full_hatch_does_not_guarantee_safety(self):
        base = station()
        report = power.query(base)
        alert = diagnostics(report)["reconnection_overload"]
        self.assertEqual(alert["confidence"], "estimated")
        row = charging(report)
        self.assertEqual((row["nominal_before_a"], row["nominal_after_a"]), (32, 36))
        self.assertEqual(row["rated_a"], 32)
        self.assertEqual(row["hatch_a"], 64)
        self.assertEqual(row["voltage"], 2048)
        self.assertIsNone(row["measured_a"])
        self.assertEqual(row["profiles"]["no_drain_a"], 0)
        self.assertEqual(row["profiles"]["buffer_discharge_a"], 36)
        self.assertEqual(row["profiles"]["max_acceptance_a"], 36)
        self.assertEqual(row["at_risk_count"], 1)
        self.assertEqual(row["at_risk"], [[(17, 0, 4), 32, 36]])
        self.assertGreaterEqual(len(row["alternatives"]), 3)
        for m in base["machines"]:
            if m["p"][1] == 1:
                m["en"][0] = 0
        row = charging(power.query(base, (17, 0, 5)))
        self.assertEqual(row["profiles"]["buffer_discharge_a"], 4)
        self.assertEqual(row["profiles"]["max_acceptance_a"], 36)

    def test_k_parallel_arrival_can_route_the_peak_but_distribution_is_not_measured(self):
        base = station()
        base["tuyaux"][19][4] |= EAST
        base["machines"][18]["in_faces"] = NORTH | EAST
        base["tuyaux"].extend(
            [
                [18, 0, 0, 1, WEST | SOUTH],
                *[[18, 0, z, 1, NORTH | SOUTH] for z in range(1, 5)],
                [18, 0, 5, 1, NORTH | WEST],
            ]
        )
        report = power.query(base)
        row = charging(report)
        self.assertEqual(row["rated_a"], 36)
        self.assertIsNone(row["risk"])
        self.assertIsNone(row["at_risk_count"])
        self.assertNotIn("reconnection_overload", diagnostics(report))
        self.assertTrue(any(r.get("loops") for r in report["observations"]))
        self.assertIn("répartition", str(report["limitations"]))

    def test_k_a_safe_aggregate_can_hide_a_local_overload_before_reconnection(self):
        base = station()
        base["machines"][18]["en"][3] = 16
        base["types_tuyaux"].append(cable(2))
        base["tuyaux"][15][3] = 2
        for detail in ("summary", "normal"):
            report = power.query(base, detail=detail)
            row = charging(report)
            self.assertTrue(row["risk"])
            self.assertEqual(row["rated_a"], row["profiles"]["max_acceptance_a"])
            alert = diagnostics(report)["branch_overload"]
            self.assertEqual(alert["confidence"], "estimated")
            self.assertEqual(alert["evidence"][0]["at_risk"], [[(17, 0, -4), 2, 4]])
            self.assertNotIn("reconnection_overload", diagnostics(report))
        base["types_tuyaux"][-1] = cable(4)
        report = power.query(base)
        self.assertFalse(charging(report)["risk"])
        self.assertNotIn("branch_overload", diagnostics(report))

    def test_k_local_excess_only_after_reconnection_is_assigned_to_the_trial(self):
        base = station()
        base["machines"][18]["en"][3] = 32
        base["types_tuyaux"].append(cable(16))
        base["tuyaux"][19][3] = 2
        report = power.query(base, detail="detailed")
        prior, trial = [r for r in report["observations"] if r["type"] == "charging"]
        self.assertFalse(prior["risk"])
        self.assertTrue(trial["risk"])
        self.assertNotIn("branch_overload", diagnostics(report))
        evidence = diagnostics(report)["reconnection_overload"]["evidence"][0]
        self.assertEqual(evidence["rated_a"], evidence["peak_a"])
        self.assertEqual(evidence["at_risk"], [[(17, 0, 0), 16, 20]])

    def test_k_asymmetric_or_blocked_wire_cannot_justify_a_reconnection(self):
        base = station()
        base["tuyaux"][21][4] &= ~NORTH
        report = power.query(base)
        self.assertIn("asymmetric_wire", diagnostics(report))
        self.assertNotIn("reconnection_overload", diagnostics(report))
        # L'arête supplémentaire, asymétrique dans l'autre sens, pourrait être un retour.
        base = station()
        base["tuyaux"].append([18, 0, 3, 1, WEST])
        report = power.query(base)
        self.assertIn("asymmetric_wire", diagnostics(report))
        self.assertNotIn("reconnection_overload", diagnostics(report))
        base = station()
        base["tuyaux"][19].append(WEST)
        report = power.query(base)
        self.assertTrue(diagnostics(report)["isolated_output"]["evidence"][0]["blocked"])
        self.assertNotIn("reconnection_overload", diagnostics(report))

    def test_o_incomplete_network_suspends_simulated_overload_but_keeps_local_measurement(self):
        base = scenario_a(16)
        base["types_tuyaux"][1] = cable(2)
        sim = power.PowerSimulation(simultaneous=True)
        self.assertIn("recharge_overload", diagnostics(power.query(base, simulation=sim)))
        base["tronque"] = True
        report = power.query(base, simulation=sim)
        self.assertNotIn("recharge_overload", diagnostics(report))
        self.assertNotIn("distribution_limit", diagnostics(report))
        base["tuyaux"][1].extend([0, -1, 3, 2048])
        self.assertIn("measured_overcurrent", diagnostics(power.query(base, simulation=sim)))

    def test_k_limited_acceptance_or_higher_rating_removes_trunk_alert(self):
        for limiting in ("hatch", "wire"):
            base = station()
            if limiting == "hatch":
                base["machines"][18]["en"][3] = 16
            else:
                base["types_tuyaux"][1]["a"] = 64
            report = power.query(base)
            self.assertNotIn("reconnection_overload", diagnostics(report))
            self.assertIn("isolated_output", diagnostics(report))

    def test_l_missing_input_with_and_without_consumer_and_corrected(self):
        for loaded in (False, True):
            base = diode(loaded)
            report = power.query(base)
            alert = diagnostics(report)["unfed_diode"]
            self.assertEqual(alert["priority"], "P2" if loaded else "INFO")
            self.assertEqual(alert["evidence"][0]["face"], "up")
            self.assertEqual(alert["evidence"][0]["consumers"], int(loaded))
            base["tuyaux"][0][4] |= UP
            self.assertNotIn("unfed_diode", diagnostics(power.query(base)))

    def test_o_absent_truncated_unloaded_and_disabled_never_confirm_an_outage(self):
        for key, value in (("non_charges", [[0, 0]]), ("incomplets", [[0, 0]]), ("tronque", True)):
            base = diode(True)
            base[key] = value
            alert = diagnostics(power.query(base)).get("unfed_diode")
            if alert:
                self.assertEqual(alert["priority"], "INFO")
                self.assertEqual(alert["confidence"], "unknown")
            self.assertNotIn(
                "reconnection_overload", diagnostics(power.query({**station(), key: value}))
            )
        base = diode(True)
        base["machines"][1]["on"] = 0
        self.assertNotIn("unfed_diode", diagnostics(power.query(base)))
        base = diode(True)
        base["tuyaux"].pop(0)
        self.assertNotIn("unfed_diode", diagnostics(power.query(base)))

    def test_a_grouped_diode_and_measured_overcurrent_keep_different_priorities(self):
        base = scenario_a(1)
        report = power.query(base)
        self.assertEqual(diagnostics(report)["diode_limit"]["priority"], "P2")
        self.assertEqual(diagnostics(report)["diode_limit"]["consumers"], 3)
        base["tuyaux"][0].extend([0, -1, 35, 2048])
        report = power.query(base)
        self.assertEqual(report["diagnosis"][0]["code"], "measured_overcurrent")
        self.assertEqual(report["diagnosis"][0]["priority"], "P0")

    def test_transformer_proof_and_measurement_have_separate_priorities(self):
        base = scenario_a(4)
        base["machines"][1] = {
            "p": [2, 0, 0],
            "fa": "east",
            "b": "gtceu:hv_transformer_4a",
            "en": [65536, 65536, 512, 16, 2048, 4],
        }
        issues = diagnostics(power.query(base))
        self.assertEqual(issues["transformer_direction"]["priority"], "P2")
        self.assertNotIn("measured_overvoltage", issues)
        base["machines"][0]["en"][4] = 512
        self.assertNotIn("transformer_direction", diagnostics(power.query(base)))
        base["tuyaux"][0].extend([0, -1, 1, 3000])
        report = power.query(base, (3, 1, 0))
        self.assertEqual(report["diagnosis"][0]["code"], "measured_overvoltage")
        self.assertNotIn("extra_at_branch_eut", network(report))

    def test_direct_hatch_neighbor_without_native_masks_is_never_an_outage(self):
        base = {
            "machines": [
                {**emitter(), "out_faces": None},
                {
                    "p": [1, 0, 0],
                    "b": "gtceu:ev_energy_input_hatch",
                    "fa": "west",
                    "en": [64000, 65536, 2048, 2, 0, 0],
                },
                {
                    "p": [1, 1, 0],
                    "b": "gtceu:mv_fluid_drilling_rig",
                    "f": 1,
                    "parts": [[1, 0, 0]],
                    "s": "WORKING",
                    "rc": {"eu": 480},
                },
            ]
        }
        report = power.query(base)
        self.assertEqual(diagnostics(report)["possible_contact"]["priority"], "INFO")
        self.assertNotIn("unconfirmed_supply", diagnostics(report))
        base["machines"][0]["out_faces"] = EAST
        base["machines"][1]["in_faces"] = WEST
        report = power.query(base)
        self.assertNotIn("possible_contact", diagnostics(report))
        self.assertEqual(network(report)["deficit_eut"], 0)


class PowerAudit(Game):
    def test_isolated_cable_keeps_local_measurements_in_global_target_and_audit(self):
        current = "measured_overcurrent"
        voltage = "measured_overvoltage"
        base = self.data["base"]
        base.update(machines=[], types_tuyaux=[cable(4)])
        # GTCEu 7.5.3 accumule A × V dans la seconde moyenne du câble.
        for amps, eut, volts, expected in (
            (6.0, 12600, 2100, {current, voltage}),
            (6.0, 2100, 350, {current}),
            (6.0, None, None, {current}),
            (None, 2100, None, set()),
            (0, 0, None, set()),
            (0, 2100, None, set()),
            (4.0, 8192, 2048, set()),
            (1.15, 2355.2, 2048, set()),
            (0.25, 1024, 4096, {voltage}),
            (None, None, None, set()),
        ):
            base["tuyaux"] = [[0, 0, 0, 0, EAST, 0, -1, amps, eut, now_ms()]]
            save(self.directory, self.data)
            for name, report in (
                ("target", power.query(base, (0, 0, 0))),
                ("global", power.query(base)),
                ("audit", inspection.audit(Snapshot(self.reader), "summary")),
            ):
                with self.subTest(name=name, amps=amps, eut=eut):
                    alerts = [d for d in report["diagnosis"] if d.get("priority") == "P0"]
                    self.assertCountEqual([d["code"] for d in alerts], expected)
                    for alert in alerts:
                        self.assertEqual(alert["evidence"][0][0], (0, 0, 0))
                    if name == "global" and (amps is not None or eut is not None):
                        self.assertEqual(network(report)["nodes"], 1)
                    if name == "target":
                        wire = next(r for r in report["observations"] if r["type"] == "cable")
                        self.assertEqual(wire["avg_v_20t"], volts)
                        self.assertEqual(wire["avg_eut_20t"], eut)
                    if name == "audit" and expected:
                        action = report["interventions"][0]
                        self.assertEqual(action["position"], [0, 0, 0])
                        field = "measured_a" if action["code"] == current else "measured_v"
                        self.assertEqual(
                            action["constraint"][field], amps if field.endswith("_a") else volts
                        )

    def test_j_and_k_and_l_reach_the_main_audit(self):
        base = self.data["base"]
        base.update(station())
        extra = diode(False)
        for row in extra["tuyaux"]:
            row[0] += 30
            row[3] = 1
            base["tuyaux"].append(row)
        for m in extra["machines"]:
            m["p"][0] += 30
            base["machines"].append(m)
        save(self.directory, self.data)
        report = inspection.audit(Snapshot(self.reader), "normal")
        self.assertTrue(
            {"isolated_output", "reconnection_overload", "unfed_diode"}
            <= diagnostics(report).keys()
        )
        self.update("monde", droits_indisponibles=True)
        report = inspection.audit(Snapshot(self.reader), "normal")
        self.assertEqual(report["observations"], [])
        self.assertFalse(report.get("diagnosis"))
        self.assertIn("indisponible", report["summary"])
