"""Motifs GT traduits en codes fermés. Une attente ne suffit pas à établir une panne."""

from __future__ import annotations

import re
from collections import Counter

from .recipes import number

_CAP_ENERGY = {"recipe.capability.eu.name", "gtceu.recipe.capability.eu.name"}
_DIRECTIONS = {
    "gtceu.recipe_logic.insufficient_out": "output",
    "gtceu.recipe_logic.insufficient_in": "input",
}


def passive_reason(raw, key=None, capability=None):
    text = " ".join(raw[:240].lower().split()) if isinstance(raw, str) else ""
    match = re.fullmatch(r"insufficient (inputs?|outputs?)\s*:\s*(?:gtceu )?energy", text)
    if isinstance(key, str) and key in _DIRECTIONS:
        direction = _DIRECTIONS[key]
        return (
            "energy_" + direction
            if isinstance(capability, str)
            and capability in _CAP_ENERGY
            or not capability
            and match
            and match[1].rstrip("s") == direction
            else direction
        )
    if not isinstance(raw, str):
        return None
    if match:
        return "energy_" + match[1].rstrip("s")
    for marker, label in (
        ("cleanroom", "cleanroom"),
        ("maintenance", "maintenance"),
        ("temperature", "temperature"),
        ("température", "temperature"),
        ("circuit", "circuit"),
        ("output", "output"),
        ("sortie", "output"),
        ("input", "input"),
        ("entrée", "input"),
    ):
        if marker in text:
            return label
    return "unclassified" if text else None


def fill_pct(m):
    energy = m.get("en")
    if isinstance(energy, list) and len(energy) >= 2:
        stored, capacity = map(number, energy[:2])
        if capacity and stored is not None and stored <= capacity:
            return 100 * stored / capacity
    return None


def signal(m):
    if m.get("f") == 0:
        return "unformed"
    if m.get("on") == 0 or m.get("s") == "SUSPEND":
        return "disabled"
    if m.get("maintenance"):
        return "maintenance"
    if m.get("s") == "WAITING":
        cause = passive_reason(m.get("r"), m.get("reason_key"), m.get("reason_capability"))
        rc = m.get("rc")
        if (
            cause == "energy_output"
            and isinstance(rc, dict)
            and rc.get("gen") == 1
            and (fill_pct(m) or 0) >= 98
        ):
            return "energy_full"
        return cause or "waiting"
    if m.get("s") == "IDLE":
        return "idle"


def output_group(machines):
    group = [m for m in machines if signal(m) in ("energy_output", "energy_full")]
    if not group:
        return {}
    levels = [p for m in group if (p := fill_pct(m)) is not None]
    return {
        "count": len(group),
        "reserve_unknown": len(group) - len(levels),
        "near_full": sum(signal(m) == "energy_full" for m in group),
        "by_type": dict(Counter(m["b"] for m in group).most_common(8)),
        "fill_pct_range": [round(min(levels), 2), round(max(levels), 2)] if levels else None,
        "priority": "INFO",
        "evidence": "insufficient_output_eu",
        "interpretation": "Sortie EU en attente. Demande faible, réserves ou branche isolée à distinguer avec power.",
    }
