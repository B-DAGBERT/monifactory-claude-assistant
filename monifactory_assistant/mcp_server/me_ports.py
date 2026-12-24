"""Grilles et faces ME. Un point d'accès, une capacité et un transfert sont trois preuves distinctes."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass

from monifactory_assistant.game.base import OFFSETS, OPPOSITE

from . import pattern_coverage
from .pattern_coverage import withheld
from .recipes import identifier, number, position

MAX_PORTS = 512
MAX_KEYS = 32
BLOCKS = {
    "ae2:pattern_provider",
    "ae2:interface",
    "expatternprovider:ex_pattern_provider",
    "expatternprovider:ex_interface",
    "expatternprovider:oversize_interface",
}
KINDS = {
    "ae2:cable_pattern_provider": "provider",
    "ae2:pattern_provider": "provider",
    "ae2:cable_interface": "interface",
    "ae2:interface": "interface",
    "expatternprovider:ex_pattern_provider": "provider",
    "expatternprovider:ex_interface": "interface",
    "expatternprovider:oversize_interface": "interface",
    "ae2:storage_bus": "storage",
    "ae2:import_bus": "import",
    "ae2:export_bus": "export",
    "expatternprovider:ex_pattern_provider_part": "provider",
    "expatternprovider:ex_interface_part": "interface",
    "expatternprovider:ex_export_bus_part": "export",
    "expatternprovider:ex_import_bus_part": "import",
}
LOCKS = ("NONE", "LOCK_WHILE_LOW", "LOCK_WHILE_HIGH", "LOCK_UNTIL_PULSE", "LOCK_UNTIL_RESULT")
ENUMS = {
    "access": ("NO_ACCESS", "READ", "WRITE", "READ_WRITE"),
    "redstone": ("IGNORE", "LOW_SIGNAL", "HIGH_SIGNAL", "SIGNAL_PULSE"),
    "fuzzy_mode": ("IGNORE_ALL", "PERCENT_25", "PERCENT_50", "PERCENT_75", "PERCENT_99"),
    "storage_filter": ("NONE", "EXTRACTABLE_ONLY"),
    "blocking_mode": ("ALL", "SMART", "DEFAULT"),
    "lock": LOCKS,
    "lock_mode": LOCKS,
}
SWITCHES = ("fuzzy", "filter_on_extract", "blocking", "send_pending")


def adjacent(pos, face):
    return tuple(a + b for a, b in zip(pos, OFFSETS[face]))


def _config(raw):
    if not isinstance(raw, dict):
        return {}
    out = {k: raw[k] for k, options in ENUMS.items() if raw.get(k) in options}
    out.update({k: raw[k] for k in SWITCHES if type(raw.get(k)) is bool})
    priority = raw.get("priority")
    if (
        type(priority) in (int, float)
        and -(2**31) <= priority < 2**31
        and int(priority) == priority
    ):
        out["priority"] = int(priority)
    return out


def _keys(raw, field):
    values = raw.get(field)
    if not isinstance(values, list) or len(values) > MAX_KEYS:
        return None
    result = []
    for value in values:
        if not isinstance(value, dict) or withheld(value):
            return None
        key, unit = value.get("item"), value.get("unit")
        if not identifier(key) or unit not in ("item", "mB"):
            return None
        entry = {"item": key, "unit": unit}
        if field == "probes":
            if type(value.get("accepted")) is not bool:
                return None
            entry["accepted"] = value["accepted"]
        else:
            amount = number(value.get("amount"))
            if amount is None or amount >= 2**53 or not amount and field == "contents":
                return None
            entry["amount"] = amount
        result.append(entry)
    return result


def _port(raw, grids, captured, started):
    """Sélection stricte, sans recopier de texte, de NBT ou de référence à une face cachée."""
    if raw.get("node_authorized") is not True or withheld(raw):
        return None
    p, face, block = position(raw.get("p")), raw.get("face"), raw.get("b")
    grid, stamp = number(raw.get("g")), number(raw.get("sample_ms"))
    if (
        grid is None
        or grid >= len(grids)
        or not p
        or not isinstance(face, str)
        or face not in OFFSETS
        and face != "block"
        or not identifier(block)
        or block not in KINDS
        or face == "block"
        and block not in BLOCKS
        or KINDS[block] != raw.get("kind")
        or not stamp
        or not captured
        or not 0 <= captured - stamp <= 65_000
        or started
        and stamp < started
    ):
        return None
    port = dict(position=p, face=face, block=block, kind=KINDS[block], grid=grid, sample_ms=stamp)
    if (identity := number(raw.get("port_epoch"))) and identity < 2**53:
        port["port_epoch"] = identity
    if type(raw.get("active")) is bool:
        port["active"] = raw["active"]
    if raw.get("mode") in ("include", "exclude"):
        port["mode"] = raw["mode"]
    config = _config(raw.get("config"))
    if config:
        port["config"] = config
    for field, marker in (("filters", "filter_partial"), ("contents", "contents_partial")):
        values = _keys(raw, field)
        if values is not None:
            port[field] = values
        port[marker] = values is None or raw.get(marker) is not False
    target = raw.get("target")
    if (
        face in OFFSETS
        and isinstance(target, dict)
        and target.get("node_authorized") is True
        and not withheld(target)
        and identifier(target.get("b"))
        and position(target.get("p")) == list(adjacent(p, face))
    ):
        port["target"] = {"position": position(target["p"]), "block": target["b"]}
        if target["b"].startswith("gtceu:"):
            caps = raw.get("accepts")
            if isinstance(caps, dict):
                port["accepts"] = {
                    k: caps[k] for k in ("item", "fluid") if type(caps.get(k)) is bool
                }
            probes = _keys(raw, "probes")
            if probes:
                port["probes"] = probes
    return port


@dataclass
class Topology:
    faces: dict
    by_grid: dict
    partial: bool
    available: bool

    def opposite(self, port):
        """Les deux parts doivent se regarder, chacune sur sa propre grille autorisée."""
        face = port["face"]
        if face not in OFFSETS or not port.get("target"):
            return None
        if port["target"]["block"] in BLOCKS:
            peer = self.faces.get((tuple(port["target"]["position"]), "block"))
            return peer if peer and peer["block"] == port["target"]["block"] else None
        other = self.faces.get((adjacent(port["position"], face), OPPOSITE[face]))
        if not other:
            return None
        for side, peer in ((port, other), (other, port)):
            target = side.get("target")
            expected = peer["block"] if peer["block"] in BLOCKS else "ae2:cable_bus"
            if not target or target["block"] != expected:
                return None
        return other


def read(data):
    """Un doublon de face rend les deux déclarations inutilisables, même sur deux grilles."""
    grids, raw = data.get("reseaux"), data.get("ports")
    if (
        data.get("version_serveur") != 20
        or not pattern_coverage.grid_selection(data)
        or pattern_coverage.provider_masks(data) is None
        or data.get("erreurs") != []
        or not isinstance(data.get("providers"), list)
        or len(data["providers"]) > 400
        or not isinstance(raw, list)
        or len(raw) > MAX_PORTS
    ):
        return Topology({}, {}, True, False)
    faces, seen, by_grid = {}, set(), defaultdict(list)
    partial = data.get("ports_partial") is not False
    providers = {
        (tuple(pos), p.get("face", "block"), number(p.get("g")), p["b"])
        for p in data.get("providers", [])
        if isinstance(p, dict)
        and not withheld(p)
        and (pos := position(p.get("p")))
        and isinstance(p.get("face", "block"), str)
        and identifier(p.get("b"))
    }
    for value in raw:
        if not isinstance(value, dict):
            partial = True
            continue
        p, face = position(value.get("p")), value.get("face")
        if not p or not isinstance(face, str) or face not in OFFSETS and face != "block":
            partial = True
            continue
        key = (tuple(p), face)
        if key in seen:
            faces.pop(key, None)
            partial = True
            continue
        seen.add(key)
        port = _port(value, grids, number(data.get("t")), number(data.get("debut")))
        if (
            not port
            or port["kind"] == "provider"
            and (*key, port["grid"], port["block"]) not in providers
        ):
            partial = True
            continue
        faces[key] = port
    for port in faces.values():
        by_grid[port["grid"]].append(port)
    return Topology(faces, dict(by_grid), partial, True)


def filter_check(port, item, unit):
    """Décision de filtre exacte uniquement, sans extrapoler place, débit ou carte fuzzy."""
    config = port.get("config", {})
    if (
        port["kind"] not in ("storage", "export", "import")
        or port.get("filter_partial", True)
        or config.get("fuzzy") is not False
    ):
        return "unknown"
    entries = port.get("filters")
    if not entries:
        return "unknown"
    match = any(k["item"] == item and k["unit"] == unit for k in entries)
    if port.get("mode") not in ("include", "exclude"):
        return "unknown"
    return "match" if match == (port["mode"] == "include") else "excluded"


def query(data, survey, q):
    if not survey:
        return {"summary": "Aucune grille autorisée exploitable."}
    topology = read(data)
    expanded = data.get("version_serveur") == 20 or (
        "version_serveur" not in data and "grid_scan" in data
    )
    limit = pattern_coverage.MAX_GRIDS if expanded else 4
    limited = (
        data["grid_scan"]["limited"]
        if expanded
        else pattern_coverage.grid_limit_reached(data) or None
    )
    coverage = dict(
        grids_seen=survey.grids,
        grid_limit=limit,
        scan_limited=limited,
        ports_seen=len(topology.faces) if topology.available else None,
        ports_partial=topology.partial,
    )
    rows, limits = [], []
    selected = getattr(q, "grid", None)
    if not topology.available:
        limits.append("Faces et filtres ME indisponibles. Vérifier le relevé du script serveur 20.")
    elif topology.partial:
        limits.append("Faces ME partiellement relevées. Une face absente reste inconnue.")
    if limited:
        limits.append("Limite de découverte atteinte. D’autres grilles peuvent exister.")
    if q.mode == "networks":
        from . import jobs, patterns

        status, warnings = patterns._cpu_status(data, None, {}, limit=jobs.MAX_CPUS)
        usable = not (status["cpus_partial"] or status["cpus_truncated"])
        if not usable:
            limits.extend(warnings)
        visible = Counter(
            number(p.get("g")) for p in survey.providers if isinstance(p, dict) and not withheld(p)
        )
        for i, g in enumerate(data["reseaux"]):
            if selected is not None and i != selected:
                continue
            cpus = [c for c in status["crafting_cpus"] if c["grid"] == i]
            verified = number(g.get("providers")) == visible[i]
            if not verified and "providers" in g:
                limits.append("Comptage des providers incohérent sur la grille " + str(i) + ".")
            row = dict(
                grid=i,
                access_position=position(g.get("p")) if expanded else None,
                nodes=number(g.get("noeuds")),
                providers=visible[i] if verified else None,
                cpus=len(cpus) if usable else None,
                busy=sum(c["busy"] for c in cpus) if usable else None,
                ports=dict(Counter(p["kind"] for p in topology.by_grid.get(i, ())))
                if topology.available
                else None,
            )
            rows.append(row)
        summary = f"{len(rows)} grille(s) retenue(s) sur {survey.grids} visibles. Le point d’accès peut changer."
    else:
        for port in topology.faces.values():
            if selected is not None and port["grid"] != selected:
                continue
            if q.position and tuple(port["position"]) != tuple(q.position):
                continue
            if q.item and not any(
                k["item"] == q.item
                for key in ("filters", "contents", "probes")
                for k in port.get(key, ())
            ):
                continue
            row = dict(port)
            if other := topology.opposite(port):
                row["opposite"] = {k: other[k] for k in ("grid", "kind", "position", "face")}
            if q.detail == "summary":
                for field in ("filters", "contents", "probes"):
                    if field in row:
                        row[field + "_seen"] = len(row.pop(field))
            rows.append(row)
        rows.sort(key=lambda r: (r["grid"], r["position"], r["face"]))
        summary = (
            f"{len(rows)} face(s) ME retenue(s). Une capacité présente ne prouve aucune livraison."
        )
    return {
        "summary": summary,
        "observations": rows,
        "limitations": limits,
        "me_coverage": coverage,
    }
