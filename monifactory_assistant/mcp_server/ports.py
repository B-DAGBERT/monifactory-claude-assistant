"""Pièces GregTech. Une mesure Forge ne vaut que pour la ligne serveur qui l'a autorisée."""

from __future__ import annotations

import re
from collections import Counter

from .recipes import identifier, number, position

PORT = re.compile(r"gtceu:[a-z0-9]+_(input|output)_(bus|hatch(?:_[49]x)?)")
PAINT_MODS = ("1.0.0-shared.92", "1.0.0-shared.93", "1.0.0-shared.94", "1.0.0-shared.95")
PREVIOUS_PAINT_MOD = "1.0.0-shared.91"
# ColorSprayBehaviour.paintPaintable utilise DyeColor.getMapColor().col (1.20.1).
DYES = {
    0xFFFFFF: "White",
    0xD87F33: "Orange",
    0xB24CD8: "Magenta",
    0x6699D8: "Light Blue",
    0xE5E533: "Yellow",
    0x7FCC19: "Lime",
    0xF27FA5: "Pink",
    0x4C4C4C: "Gray",
    0x999999: "Light Gray",
    0x4C7F99: "Cyan",
    0x7F3FB2: "Purple",
    0x334CB2: "Blue",
    0x664C33: "Brown",
    0x667F33: "Green",
    0x993333: "Red",
    0x191919: "Black",
}


def paint(value):
    if type(value) in (int, float) and value == -1:
        return {"state": "undyed", "raw": -1}
    rgb = number(value)
    if rgb is None or rgb > 0xFFFFFF:
        return {"state": "unknown", "reason": "missing" if value is None else "invalid"}
    return {"state": "painted", "raw": rgb, "rgb": f"#{rgb:06X}", "dye": DYES.get(rgb)}


def _epoch(m):
    n = number(m.get("machine_epoch")) if isinstance(m, dict) else None
    return n if n and n < 2**53 else None


def _measurements(s, world):
    """Les indices sont locaux à monde.json. Refuser toute lecture ambiguë du tableau."""
    data = world.get("peintures")
    if not world:
        return {}, "no_live_survey"
    if s.conflicts:
        return {}, "conflicting_surveys"
    server = number(world.get("v"))
    if server not in (16, 17, 18, 19, 20, 21):
        return {}, "unsupported_server"
    mod = s.state.get("version_mod")
    if mod not in PAINT_MODS and not (mod == PREVIOUS_PAINT_MOD and server == 16):
        return {}, "unsupported_client"
    versions = s.state.get("versions_chargees")
    if not isinstance(versions, dict) or versions.get("gtceu") != "7.5.3":
        return {}, "unsupported_gtceu"
    if not isinstance(data, dict):
        return {}, "no_client_sample"
    date, receipt = number(data.get("t")), number(world.get("recu"))
    if not date or not receipt or not receipt <= date <= min(s.now, receipt + 1500):
        return {}, "invalid_time"
    rows = data.get("lignes")
    chunks = world.get("chunks_complets")
    zone = world.get("zone")
    if (
        not isinstance(rows, list)
        or len(rows) > 128
        or not isinstance(chunks, list)
        or len(chunks) > 25
        or world.get("blocs_masques") != []
        or not isinstance(zone, list)
        or len(zone) != 4
        or any(
            type(c) not in (int, float) or not -2000000 <= c <= 2000000 or int(c) != c for c in zone
        )
        or zone[2] - zone[0] != 4
        or zone[3] - zone[1] != 4
        or any(
            not isinstance(c, list)
            or len(c) != 2
            or not position([*c, 0])
            or not (zone[0] <= c[0] <= zone[2] and zone[1] <= c[1] <= zone[3])
            for c in chunks
        )
        or len({tuple(c) for c in chunks}) != len(chunks)
    ):
        return {}, "invalid_survey"
    blocks = world["blocs"]
    result = {}
    for row in rows:
        i = number(row.get("i")) if isinstance(row, dict) else None
        if i is None or i >= len(blocks) or i in result:
            return {}, "invalid_survey"
        result[i] = row
    return result, "not_sampled"


def _mode(value):
    return bool(value) if number(value) in (0, 1) else None


def _contents(machine):
    """Même convention que la base pour les objets et les cuves, sans texte ou NBT libre."""
    result = {}
    if (circuit := number(machine.get("ci"))) is not None and circuit <= 32:
        result["circuit"] = circuit
    for key in ("o", "ei", "eo", "fl", "fi", "fo"):
        entries = machine.get(key)
        if not isinstance(entries, list):
            continue
        fluid = key.startswith("f")
        lines = []
        for line in entries[:9]:
            if not isinstance(line, list) or len(line) != (3 if fluid else 2):
                break
            item, count = line[:2]
            if (
                not (identifier(item) or fluid and item == "" and count == 0)
                or number(count) is None
            ):
                break
            if fluid and line[2] is not None and number(line[2]) is None:
                break
            lines.append(line)
        if len(entries) != len(lines) or machine.get("items_partial"):
            result["contents_partial"] = True
        if not entries or lines:
            result[key] = lines
    return result


def _links(machine, pos, machines, nearby):
    """Un lien daté doit aussi correspondre au contrôleur encore formé à proximité."""
    links = machine.get("ctrl")
    if not isinstance(links, list):
        return {"ctrl_partial": True} if machine.get("ctrl_partial") else {}
    positions = [p for v in links[:4] if (p := position(v))]
    result = {"ctrl": positions}
    if machine.get("ctrl_partial") or len(set(map(tuple, positions))) != len(links):
        result["ctrl_partial"] = True
    for p in positions:
        controller = machines.get(tuple(p), {})
        _, local = nearby.get(tuple(p), (None, {}))
        current = local.get("m")
        parts = controller.get("parts")
        if (
            controller.get("parts_partial")
            or not isinstance(parts, list)
            or len(parts) >= 64
            or parts.count(list(pos)) != 1
            or not _epoch(controller)
            or _epoch(controller) != _epoch(current)
            or number(controller.get("f")) != 1
            or current.get("f") is not True
        ):
            result["ctrl_partial"] = True
            break
    return result


def _apply_group(row, name, prior, current):
    color = row["paint"]
    group = "UNDYED" if color["state"] == "undyed" else color.get("rgb")
    if name.endswith("_input_bus"):
        row["distinct"] = current if current is not None else prior
        if current is not None:
            row["distinct_source"] = "monde.json"
        elif prior is not None:
            row["distinct_source"] = "base.json"
        if current is not None and prior is not None and current != prior:
            row["distinct_conflict"] = True
            group = None
        elif row["distinct"] is True:
            group = "BUS_DISTINCT"
        elif row["distinct"] is None:
            group = None
    row["handler_group"] = group


def details(s):
    world, base = s.surveys()
    blocks = world.get("blocs", [])
    nearby = {
        tuple(p): (i, b)
        for i, b in enumerate(blocks)
        if isinstance(b, dict) and (p := position(b.get("p"))) and identifier(b.get("b"))
    }
    machines = {tuple(m["p"]): m for m in base.get("machines", [])}
    epochs = Counter(_epoch(m) for m in machines.values())
    local_epochs = Counter(_epoch(b.get("m")) for _, b in nearby.values())
    samples, reason = _measurements(s, world)
    result = {}
    for pos in machines.keys() | nearby.keys():
        i, block = nearby.get(pos, (None, {}))
        machine = machines.get(pos)
        native = block.get("m")
        entry = machine if machine is not None else block
        name = entry["b"]
        if not PORT.fullmatch(name):
            continue
        epoch = _epoch(machine if machine is not None else native)
        source = base if machine is not None else world
        sample = number(machine.get("sample_ms")) if machine is not None else world["t"]
        observed = number(source.get("recu"))
        row = dict(
            machine_epoch=epoch,
            source="base.json" if machine is not None else "monde.json",
            sample_ms=sample,
            **_contents(entry),
        )
        if observed and sample:
            row["observed_ms"] = observed - (source["t"] - sample)
        if machine is not None:
            row.update(_links(machine, pos, machines, nearby))
        problem = reason
        if problem == "not_sampled" and i is None:
            problem = "outside_survey"
        measure = samples.get(i)
        if measure is not None:
            if (
                not epoch
                or epoch != _epoch(native)
                or local_epochs[epoch] != 1
                or machine is not None
                and (
                    epochs[epoch] != 1
                    or not sample
                    or sample < number(base.get("debut"), 0)
                    or not observed
                    or number(base.get("version_serveur")) != number(world.get("v"))
                    or name != block["b"]
                )
            ):
                problem, measure = "unverified_identity", None
            elif [pos[0] // 16, pos[2] // 16] not in world["chunks_complets"]:
                problem, measure = "incomplete_chunk", None
            elif row.get("ctrl_partial") or row.get("ctrl") and native.get("f") is False:
                problem, measure = "unverified_links", None
        color = {"state": "unknown", "reason": problem}
        if measure is not None:
            color = paint(measure.get("rgb"))
            if "rgb" not in measure:
                color["reason"] = "read_failed"
            color.update(source="monde.json", observed_ms=world["peintures"]["t"])
        row["paint"] = color
        prior = _mode(entry.get("ds")) if machine is not None else None
        current = _mode(measure.get("ds")) if measure is not None else None
        _apply_group(row, name, prior, current)
        result[pos] = row
    return result


def routing(controller, parts):
    """Combinaisons par couleur pour une nouvelle recette, sans preuve de stock ni de place."""
    inputs, outputs, unknown = {}, {}, []
    for part in parts:
        if "handler_group" not in part:
            continue
        pos = part["position"]
        group = part["handler_group"]
        if (
            group is None
            or list(controller) not in part.get("ctrl", [])
            or part.get("ctrl_partial")
            or part["paint"].get("reason") in ("unverified_links", "unverified_identity")
        ):
            unknown.append(pos)
            continue
        target = inputs if "_input_" in part["block"] else outputs
        target.setdefault(group, []).append(pos)
    if not (inputs or outputs or unknown):
        return None
    # RecipeRunner essaie chaque bus distinct seul. Ni les fluides ni les objets
    # ne contournent Distinct. Une nouvelle recette commence avec groupColor = -1.
    groups = [
        {"group": "BUS_DISTINCT", "inputs": [pos], "outputs": outputs.get("UNDYED", [])}
        for pos in inputs.pop("BUS_DISTINCT", [])
    ]
    for group, positions in inputs.items():
        common = group != "UNDYED"
        groups.append(
            {
                "group": group,
                "inputs": positions + (inputs.get("UNDYED", []) if common else []),
                "outputs": outputs.get(group, []) + (outputs.get("UNDYED", []) if common else []),
            }
        )
    return {"scope": "colors_only", "groups": groups, "unknown": unknown}


def physical_ports(rows):
    """Un même stock peut apparaître sous plusieurs contrôleurs ou groupes de couleur."""
    seen = set()
    items, fluids = Counter(), Counter()
    inputs = 0
    for row in rows:
        for part in row.get("parts", []):
            pos = part["position"]
            if "paint" not in part or pos in seen:
                continue
            seen.add(pos)
            if "_input_" not in part["block"]:
                continue
            inputs += 1
            for item, amount in part.get("ei", part.get("o", [])):
                items[item] += amount
            for fluid, amount, _ in part.get("fi", part.get("fl", [])):
                if fluid:
                    fluids[fluid] += amount
    if not seen:
        return {}
    summary = {"inputs": inputs, "outputs": len(seen) - inputs}
    for name, amounts in (("input_items_seen", items), ("input_fluids_mb_seen", fluids)):
        if amounts:
            summary[name] = dict(amounts.most_common(9))
            if len(amounts) > 9:
                summary["partial"] = True
    return {"physical_ports": summary}


def add_ages(row, now):
    """Calcul après la preuve de pagination, qui identifie la mesure et non son âge variable."""
    parts = row.get("parts")
    for part in [row, *(parts if isinstance(parts, list) else [])]:
        if isinstance(part, dict) and "paint" in part:
            for value in (part, part["paint"]):
                if value.get("observed_ms"):
                    value["age_ms"] = max(0, now - value["observed_ms"])
