"""Lecture des contrôleurs et modèles conditionnels GTCEu 7.5.3, sans accès au jeu."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

from monifactory_assistant.game.craft_tree import TIERS

try:  # Tests métier sans les dépendances facultatives de l'environnement MCP.
    from pydantic import StrictBool, StrictInt
except ImportError:
    StrictBool, StrictInt = bool, int

Pos = tuple[StrictInt, StrictInt, StrictInt]
NAMES = TIERS + ("OpV", "MAX")
VOLTAGES = tuple(8 * 4**i for i in range(len(NAMES)))
CLEANROOM = "gtceu:cleanroom"
EBF = "gtceu:electric_blast_furnace"
FREEZER = "gtceu:vacuum_freezer"
BLOCK = re.compile(r"[a-z0-9_.-]{1,64}:[a-z0-9_./-]{1,120}")
THRESHOLD = 95


def number(value: object, maximum: int = 2**63 - 1) -> int | None:
    return value if type(value) is int and 0 <= value <= maximum else None


def coords(value: object) -> Pos | None:
    if (
        isinstance(value, (tuple, list))
        and len(value) == 3
        and all(type(c) is int and abs(c) <= 30_000_000 for c in value)
    ):
        return tuple(value)
    return None


def machines(base: dict) -> dict[Pos, dict]:
    """Filtrer les positions historiques sans jamais fusionner deux lectures contradictoires."""
    rows = base.get("machines")
    out = {}
    if isinstance(rows, list) and len(rows) <= 4000:
        for m in rows:
            if not isinstance(m, dict) or "anc" in m:
                continue
            p = coords(m.get("p"))
            block = m.get("b")
            if p is not None and isinstance(block, str) and BLOCK.fullmatch(block):
                if p in out:
                    raise ValueError("Plusieurs machines à la même position")
                out[p] = m
    return out


@dataclass(frozen=True)
class Hatch:
    """Energy Input Hatch, tension nominale en V et courant admis en A."""

    __pydantic_config__ = {"extra": "forbid"}
    voltage: StrictInt
    amps: StrictInt

    def __post_init__(self):
        if number(self.voltage) not in VOLTAGES or number(self.amps) not in (2, 4, 16):
            raise ValueError("Energy Input Hatch invalide")
        if self.voltage < 2048 and self.amps != 2:
            raise ValueError("Les hatches 4 A et 16 A commencent en EV")


@dataclass(frozen=True)
class MultiblockSimulation:
    """Remplacement virtuel des entrées. Taille extérieure (X, Y, Z), progression en ticks."""

    __pydantic_config__ = {"extra": "forbid"}
    hatches: list[Hatch] = field(default_factory=list)
    size: Pos | None = None
    cleanliness: StrictInt | None = None
    maintenance: StrictInt = 0
    progress: StrictInt = 0
    compare_cleanroom: StrictBool = False

    def __post_init__(self):
        if len(self.hatches) > 2 or not all(isinstance(h, Hatch) for h in self.hatches):
            raise ValueError("Un ou deux Energy Input Hatches")
        if self.size is not None and (
            not coords(self.size) or not all(5 <= x <= 255 for x in self.size)
        ):
            raise ValueError("Taille de Cleanroom invalide")
        if self.cleanliness is not None and number(self.cleanliness, 100) is None:
            raise ValueError("Propreté hors de 0 à 100")
        if number(self.maintenance, 6) is None or number(self.progress, 1_000_000) is None:
            raise ValueError("Maintenance ou progression invalide")
        if not isinstance(self.compare_cleanroom, bool):
            raise ValueError("Comparaison invalide")


def input_hatch(m: dict) -> Hatch | None:
    en = m.get("en")
    if "_energy_input_hatch" in m["b"] and isinstance(en, list) and len(en) >= 4:
        try:
            return Hatch(en[2], en[3])
        except ValueError:
            pass
    return None


def floor_tier(voltage: int) -> int:
    return max(0, min(len(NAMES) - 1, (voltage.bit_length() - 4) // 2))


def max_recipe_kelvin(coil_kelvin: int, tier_index: int) -> int:
    return coil_kelvin + 100 * max(0, tier_index - 2)


def profile(hatches: list[Hatch], cleanroom: bool = False) -> dict:
    """EnergyContainerList.calculateVoltageAmperage et WorkableElectricMultiblockMachine."""
    by_voltage = Counter()
    for hatch in hatches:
        by_voltage[hatch.voltage] += hatch.amps
    capacity = sum(v * a for v, a in by_voltage.items())
    total_amps = sum(by_voltage.values())
    # GT réduit 4^n à 1 A, 2 × 4^n à 2 A. Les autres sommes se réduisent à 1 A.
    equivalent_a = (
        2 if not total_amps & (total_amps - 1) and total_amps.bit_length() % 2 == 0 else 1
    )
    equivalent_v = capacity // equivalent_a
    highest = max(by_voltage)
    recipe = floor_tier(highest) + int(sum(h.voltage == highest for h in hatches) > 1)
    if cleanroom:
        recipe = floor_tier(equivalent_v)
    return {
        "input_amps_by_voltage": {str(v): a for v, a in sorted(by_voltage.items())},
        "capacity_eut": capacity,
        "recipe_tier": NAMES[min(recipe, len(NAMES) - 1)],
        "overclock_tier": NAMES[floor_tier(equivalent_v)],
        "equivalent_voltage": equivalent_v,
        "equivalent_amps": equivalent_a,
    }


def cycle(
    tier: int,
    duration: int | None,
    progress: int | None,
    cleanliness: int | None,
    maintenance: int | None,
) -> dict:
    """CleanroomLogic.serverTick compare progress++ à duration avant chaque gain."""
    voltage = VOLTAGES[tier]
    cleaning_eut = voltage * 15 // 16
    gain = 2 + 3 * max(1, tier) - maintenance if maintenance is not None else None
    result = {
        "threshold": THRESHOLD,
        "gain_per_cycle": gain,
        "cycle_ticks": duration + 1 if duration else None,
        "cleaning_eut": cleaning_eut,
        "maintenance_eut": max(8, 3 * voltage // 16),
        "eta_ticks": None,
        "eta_seconds_at_20tps": None,
        "cleaning_cost_eu": None,
    }
    if cleanliness is None or maintenance is None or maintenance >= 6 or not gain or gain < 0:
        return result
    cycles = max(0, (THRESHOLD - cleanliness + gain - 1) // gain)
    result["cycles_to_threshold"] = cycles
    if duration and progress is not None and progress <= duration:
        ticks = max(0, cycles * (duration + 1) - progress)
        result.update(
            eta_ticks=ticks, eta_seconds_at_20tps=ticks / 20, cleaning_cost_eu=ticks * cleaning_eut
        )
    return result


def _clean(m: dict, all_machines: dict, maintenance: int | None) -> dict:
    data = m.get("clean")
    data = data if isinstance(data, dict) else {}
    tier = number(data.get("tier", m.get("ot")), len(NAMES) - 1)
    duration = number(data.get("duration", m.get("du")), 1_000_000)
    progress = number(data.get("progress", m.get("pr")), 1_000_000)
    amount = number(data.get("amount"), 100)
    ready = data.get("ready") if isinstance(data.get("ready"), bool) else None
    clean = {
        "ready": ready,
        "cleanliness": amount,
        "progress": progress,
        "duration": duration,
        "tier": NAMES[tier] if tier is not None else None,
        "threshold": THRESHOLD,
    }
    if isinstance(data.get("receivers"), list):
        clean["receivers"] = [
            p for entry in data["receivers"][:128] if (p := coords(entry)) in all_machines
        ]
        if len(clean["receivers"]) != len(data["receivers"]):
            clean["receivers_partial"] = True
    if tier is not None and m.get("f") == 1:
        clean["estimated"] = cycle(tier, duration, progress, amount, maintenance)
        if ready is True:
            clean["estimated"].update(eta_ticks=0, eta_seconds_at_20tps=0, cleaning_cost_eu=0)
        if ready is not None and amount is not None and ready != (amount >= THRESHOLD):
            clean["conflict"] = True
            clean.pop("estimated")
    return clean


def _compare(
    sim: MultiblockSimulation, current: dict, inputs: list[Hatch], cleanroom: bool
) -> list:
    proposals = [sim.hatches] if sim.hatches else []
    if cleanroom and sim.compare_cleanroom:
        proposals.extend(
            ([Hatch(512, 2)] * 2, [Hatch(2048, 4)], [Hatch(2048, 4)] * 2, [Hatch(2048, 16)])
        )
    if not proposals and inputs:
        proposals.append(inputs)
    duration = current.get("duration")
    if sim.size:
        x, y, z = sim.size
        duration = max(100, int((x * z) ** 0.8 * y))
    rows = []
    for hatches in proposals:
        row = profile(hatches, cleanroom)
        row["hatch_count"] = len(hatches)
        if cleanroom:
            if duration and sim.progress > duration:
                raise ValueError("Progression au-delà de la durée")
            row["hatch_count_allowed"] = 1 <= len(hatches) <= 2
            row["initial_cleanliness"] = sim.cleanliness if sim.cleanliness is not None else 0
            row.update(
                cycle(
                    NAMES.index(row["recipe_tier"]),
                    duration,
                    sim.progress,
                    row["initial_cleanliness"],
                    sim.maintenance,
                )
            )
        rows.append(row)
    return rows


def _last_recipe(m: dict, row: dict, room: dict | None) -> dict:
    """Confronter les seuls prérequis publiés à la structure visible, sans relancer la recette."""
    blocked, unknown = [], []
    recipe = m.get("rc") if isinstance(m.get("rc"), dict) else {}
    estimated = row.get("estimated", {})
    check = {
        "admissible": None,
        "blockers": blocked,
        "unknown": unknown,
        "recipe_eut": number(recipe.get("eu")),
        "required_kelvin": number(recipe.get("temperature"), 100000),
    }
    if isinstance(recipe.get("id"), str) and BLOCK.fullmatch(recipe["id"]):
        check["recipe"] = recipe["id"]
    else:
        unknown.append("recipe")
    if row["formed"] is not True:
        (blocked if row["formed"] is False else unknown).append("structure")
    if m.get("on") == 0 or m.get("s") == "SUSPEND":
        blocked.append("disabled")
    if not row["parts_complete"] or not estimated:
        unknown.append("hatches")
    if row.get("controller_conflict"):
        unknown.append("controller_conflict")
    if row["maintenance_issues"] is None:
        unknown.append("maintenance")
    elif row["maintenance_issues"]:
        # Un défaut augmente les coûts ou réduit la cadence. Seul, il ne prouve pas l'arrêt.
        unknown.append("maintenance_effect")
    if check["recipe_eut"] is None or recipe.get("gen"):
        unknown.append("demand")
    elif estimated and check["recipe_eut"] > estimated["capacity_eut"]:
        blocked.append("nominal_input")
    if m["b"] == EBF:
        if (
            row.get("controller_conflict")
            or not check["required_kelvin"]
            or not estimated.get("max_recipe_kelvin")
        ):
            unknown.append("temperature")
        elif check["required_kelvin"] > estimated["max_recipe_kelvin"]:
            blocked.append("temperature")
    conditions = recipe.get("conditions", [])
    if not isinstance(conditions, list) or len(conditions) > 16 or recipe.get("partial"):
        unknown.append("conditions")
    elif any(not isinstance(c, dict) or c.get("or") or c.get("reverse") for c in conditions):
        unknown.append("conditions")
    else:
        for condition in conditions:
            if condition.get("key") not in (
                "cleanroom",
                "gtceu:cleanroom",
                "gtceu.recipe.condition.cleanroom",
            ):
                unknown.append("conditions")
            elif room is None or type(room.get("ready")) is not bool:
                unknown.append("cleanroom")
            elif not room["ready"]:
                blocked.append("cleanroom")
    # La puissance après overclock ne donne pas la tension de recette de départ.
    unknown.extend(("base_recipe_tier", "power_delivery", "inputs"))
    check["unknown"] = sorted(set(unknown))
    check["blockers"] = sorted(set(blocked))
    if blocked:
        check["admissible"] = False
    return check


def query(
    base: dict,
    position: Pos | None = None,
    detail: str = "normal",
    simulation: MultiblockSimulation | None = None,
    *,
    ports: dict | None = None,
) -> dict:
    """Inspecter une structure ou ses pièces présentes dans une seule trame autorisée."""
    all_machines = machines(base)
    # Même règle que recipes pour rattacher une Cleanroom à ses receveurs explicites.
    from .ports import physical_ports, routing
    from .recipes import machines as linked_machines

    rooms = {
        coords(m.get("p")): m["clean"]
        for m in linked_machines(base)
        if isinstance(m.get("clean"), dict) and m["clean"].get("room")
    }
    rows, diagnosis, limits = [], [], set()
    for p, m in sorted(all_machines.items()):
        is_room = m["b"] == CLEANROOM
        if simulation and simulation.compare_cleanroom and not is_room:
            continue
        if not is_room and "f" not in m:
            continue
        raw = m.get("parts")
        raw = raw if isinstance(raw, list) else []
        parts = {q: all_machines[q] for r in raw[:64] if (q := coords(r)) in all_machines}
        if position is not None and p != position and position not in parts:
            continue
        missing = len(parts) != len(raw) or len(raw) >= 64 or m.get("parts_partial")
        if missing:
            limits.add("Pièces absentes du relevé ou limite de 64 pièces atteinte.")
        inputs, maintenance = [], None
        for part in parts.values():
            if hatch := input_hatch(part):
                inputs.append(hatch)
            elif "_energy_input_hatch" in part["b"]:
                missing = True
                limits.add("Propriétés d'un Energy Input Hatch indisponibles.")
            if (n := number(part.get("maintenance"), 6)) is not None:
                maintenance = n
        formed = bool(m["f"]) if number(m.get("f"), 1) is not None else None
        row = {
            "position": p,
            "block": m["b"],
            "formed": formed,
            "maintenance_issues": maintenance,
            "controller_voltage": number(m.get("ev")),
            "part_count": len(parts),
        }
        active = (
            formed
            and m.get("s") == "WORKING"
            and isinstance(m.get("rc"), dict)
            and not m["rc"].get("gen")
        )
        row["active_recipe_eut"] = number(m["rc"].get("eu")) if active else None
        row["parallel"] = number(m["rc"].get("par")) if active else None
        row["parts_complete"] = not missing and isinstance(m.get("parts"), list)
        if detail != "summary":
            row["ports"] = dict(
                Counter(a["b"] for a in parts.values() if "hatch" in a["b"] or "_bus" in a["b"])
            )
        if formed is False:
            diagnosis.append(
                {
                    "cause": "Structure non formée",
                    "evidence": [p, "f=0"],
                    "confidence": "observed",
                    "correction": "Contrôler le motif du Controller et les blocs manquants en jeu.",
                }
            )
        if maintenance:
            diagnosis.append(
                {
                    "cause": "Maintenance requise",
                    "evidence": [p, maintenance],
                    "confidence": "observed",
                    "correction": "Vérifier le Maintenance Hatch.",
                }
            )
        if detail != "summary":
            row["parts"] = [
                {"position": q, "block": a["b"], **(ports or {}).get(q, {})}
                for q, a in sorted(parts.items())
                if detail == "detailed"
                or any(k in a["b"] for k in ("energy_", "diode", "hull", "maintenance"))
            ]
            if detail == "detailed" and ports and formed and row["parts_complete"]:
                if groups := routing(p, row["parts"]):
                    row["port_routing"] = groups
                    if groups["unknown"]:
                        limits.add("Peinture, mode Distinct ou lien de pièce non confirmé.")
        if inputs and m["b"] in (CLEANROOM, EBF, FREEZER) and not missing and formed:
            row["estimated"] = profile(inputs, is_room)
            if row["active_recipe_eut"] is not None:
                row["nominal_load_pct"] = round(
                    100 * row["active_recipe_eut"] / row["estimated"]["capacity_eut"], 2
                )
            if (
                row["controller_voltage"]
                and NAMES[floor_tier(row["controller_voltage"])] != row["estimated"]["recipe_tier"]
            ):
                row["controller_conflict"] = True
                limits.add(
                    "CONFLICT entre le tier déduit des hatches et la tension native du Controller."
                )
            if (
                m["b"] == EBF
                and isinstance(coil := m.get("coil"), list)
                and len(coil) >= 2
                and number(coil[1], 100_000)
            ):
                row["coil_kelvin"] = coil[1]
                row["estimated"]["max_recipe_kelvin"] = max_recipe_kelvin(
                    coil[1], NAMES.index(row["estimated"]["recipe_tier"])
                )
        if m["b"] in (EBF, FREEZER):
            check = _last_recipe(m, row, rooms.get(p))
            row["last_recipe_check"] = check
            if check["blockers"]:
                limits.add("Dernière recette incompatible avec au moins une condition observée.")
        if is_room:
            clean = row["cleanroom"] = _clean(m, all_machines, maintenance)
            if clean.get("conflict"):
                limits.add("CONFLICT entre le seuil et le drapeau natif isClean().")
            elif clean["ready"] is False:
                diagnosis.append(
                    {
                        "cause": "Cleanroom sous le seuil",
                        "evidence": [p, "isClean=false"],
                        "confidence": "observed",
                        "correction": "Vérifier alimentation et maintenance pendant les cycles.",
                    }
                )
            if clean["cleanliness"] is None:
                limits.add(
                    "Propreté chiffrée non exposée. La progression du cycle ne mesure pas ce pourcentage."
                )
            if "receivers" not in clean:
                limits.add("Machines réellement couvertes non identifiées.")
            if clean.get("receivers_partial"):
                limits.add("Couverture limitée aux receveurs autorisés présents dans cette trame.")
            limits.add(
                "Portes et filtres non relevés individuellement. Les coûts excluent les machines intérieures."
            )
        if simulation:
            if m["b"] not in (CLEANROOM, EBF, FREEZER):
                limits.add(
                    "Simulation réservée à Cleanroom, Electric Blast Furnace et Vacuum Freezer."
                )
            elif is_room or not simulation.compare_cleanroom:
                row["simulation"] = _compare(
                    simulation, row.get("cleanroom", {}), [] if missing else inputs, is_room
                )
                limits.add(
                    "ESTIMATED avec formation supposée, alimentation continue, 20 TPS et sans perturbation environnementale."
                )
                if is_room and simulation.cleanliness is None:
                    limits.add(
                        "Comparaison depuis 0 % par convention, distincte du temps restant réel."
                    )
        rows.append(row)
    if not rows and position is None and simulation and simulation.compare_cleanroom:
        rows.append(
            {
                "type": "cleanroom_model",
                "formed": None,
                "rules": "GTCEu 7.5.3",
                "simulation": _compare(simulation, {}, [], True),
            }
        )
        limits.add(
            "ESTIMATED sans Controller observé, sous réserve de formation et d'alimentation continue."
        )
        if simulation.size is None:
            limits.add("Taille inconnue. Seul le nombre de cycles est calculable.")
        if simulation.cleanliness is None:
            limits.add("Départ supposé à 0 %.")
        return {
            "summary": "Comparaison théorique des Energy Input Hatches d'une Cleanroom.",
            "observations": rows,
            "diagnosis": [],
            "limitations": sorted(limits),
        }
    if not rows:
        limits.add("Aucun Controller correspondant dans le relevé accessible.")
    return {
        "summary": f"{len(rows)} multibloc(s) observé(s), {len(diagnosis)} alerte(s).",
        **(physical_ports(rows) if detail == "detailed" and ports else {}),
        "observations": rows,
        "diagnosis": diagnosis,
        "limitations": sorted(limits),
    }
