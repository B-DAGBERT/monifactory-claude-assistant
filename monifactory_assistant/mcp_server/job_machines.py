"""Indices de retour d'un autocraft. L'adjacence ne prouve jamais le trajet emprunté."""

from __future__ import annotations

import sqlite3
from collections import defaultdict

from monifactory_assistant.game.base import OFFSETS

from . import buffers, job_ports, patterns
from .pattern_coverage import withheld as _withheld
from .reasons import passive_reason, signal
from .recipes import identifier, number, position, quantities
from .snapshots import WINDOW, Unavailable
from .trends import MAX_INTERVAL

MAX_PROVIDERS = 4
MAX_MACHINES = 2


def _authorized_cpu(network, cpu):
    """Relier la projection au cluster lu sur cette même grille et à cette date."""
    clusters = network.get("cpus")
    if (
        network.get("node_authorized") is not True
        or _withheld(network)
        or not isinstance(clusters, list)
        or cpu.get("grid_epoch") != number(network.get("grid_epoch"))
    ):
        return False
    return any(
        isinstance(raw, dict)
        and not _withheld(raw)
        and position(raw.get("p")) == cpu["position"]
        and number(raw.get("sample_ms")) == cpu["sample_ms"]
        and number(raw.get("cpu_epoch")) == cpu.get("cpu_epoch")
        for raw in clusters[:16]
    )


def _index(s, survey, world, base):
    """Un seul parcours par Snapshot, même pour plusieurs CPU et retours."""
    cache = getattr(s, "_job_routes", None)
    if cache and cache[0] is survey:
        return cache[1:]
    routes = defaultdict(dict)
    for pattern in survey.patterns:
        for provider in patterns.providers_for(survey, pattern):
            idx = provider["index"]
            if (
                provider["grid"] is None
                or not provider["position"]
                or _withheld(survey.providers[idx])
            ):
                continue
            for item, _ in pattern.outputs:
                # Une cinquième entrée suffit à signaler une coupure. Une même sortie
                # peut avoir plusieurs recettes associées au même provider.
                group = routes[provider["grid"], item]
                if len(group) <= MAX_PROVIDERS or idx in group:
                    if idx not in group or pattern.kind == "processing":
                        group[idx] = (provider, pattern.kind == "processing")
    machines = {tuple(m["p"]): m for m in base.get("machines", []) if m["b"].startswith("gtceu:")}
    nearby = {}
    for row in world.get("blocs", []):
        m = row.get("m")
        if _withheld(row) or isinstance(m, dict) and _withheld(m):
            machines.pop(tuple(row["p"]), None)
            continue
        if row["b"].startswith("gtceu:") and isinstance(m, dict) and m:
            # La trame de proximité ne fournit ni recette ni tampon directionnel.
            nearby[tuple(row["p"])] = {
                "b": row["b"],
                "s": m.get("s"),
                "r": m.get("r"),
                "reason_key": m.get("reason_key"),
                "reason_capability": m.get("reason_capability"),
                "f": m.get("f"),
                "sample_ms": world["t"],
            }
    s._job_routes = (survey, routes, machines, nearby)
    return routes, machines, nearby


def _activity(frames, machine, first_ms):
    """Observations contiguës sur le même appareil pendant le retour comparable."""
    location = tuple(machine["position"])
    samples = []
    epoch = None
    for stamp, rows in frames:
        if stamp < first_ms or samples and not 0 < samples[-1][0] - stamp <= MAX_INTERVAL:
            break
        point = rows.get(location)
        if not point or point[0] != machine["block"]:
            break
        values = point[1]
        identity = number(values.get("machine_epoch"))
        state = values.get("state")
        if not identity or identity >= 2**53 or (epoch and epoch != identity):
            break
        if (
            state not in ("WORKING", "IDLE", "WAITING", "SUSPEND")
            or not samples
            and state != machine["state"]
        ):
            break
        epoch = identity
        samples.append((stamp, state))
    if len(samples) < 2:
        return
    running = [t for t, state in samples if state == "WORKING"]
    result = {
        "samples": len(samples),
        "span_ms": samples[0][0] - samples[-1][0],
        "working_samples": len(running),
        "sample_ms": samples[0][0],
    }
    if running and samples[0][1] != "WORKING":
        result.update(stopped_seen=True, last_working_ms=running[0])
    machine["recent_activity"] = result


def track(s, history, selections):
    """Rapprocher une minute de voisinage des attentes continues en une seule passe."""
    if not history:
        return
    world, _ = s.surveys()
    targets = []
    for cpu, rows, _ in selections:
        if (
            not cpu.get("sample_ms")
            or abs(world.get("t", 0) - cpu["sample_ms"]) > buffers.MAX_SKEW_MS
        ):
            continue
        for row in rows:
            duration = row.get("return_unchanged_ms")
            if not duration or not row.get("active"):
                continue
            for provider in row.get("routes", {}).get("providers", ()):
                for machine in provider["machines"]:
                    if machine.get("aligned"):
                        targets.append((machine, cpu["sample_ms"] - duration))
    if not targets:
        return
    positions = {tuple(machine["position"]) for machine, _ in targets}
    try:
        recent = history.adjacent_activity(s, positions)
        frames = [
            (t, {tuple(p): (block, values) for p, block, values in rows}) for t, rows in recent
        ]
    except (Unavailable, OSError, sqlite3.Error, ValueError, RecursionError):
        s.limits.append("Historique des machines voisines indisponible.")
        return
    for machine, start in targets:
        _activity(frames, machine, start)


def _project(m, pos, source, icon, cpu_ms, item, unit):
    stamp = number(m.get("sample_ms"))
    skew = abs(cpu_ms - stamp) if stamp and cpu_ms else None
    state = m.get("s")
    issue = signal(m)
    result = {
        "position": list(pos),
        "block": m["b"],
        "matches_icon": m["b"] == icon if icon else None,
        "state": state if state in ("WORKING", "WAITING", "SUSPEND", "IDLE") else None,
        "issue": issue,
        "source": source,
        "sample_ms": stamp,
        "skew_ms": skew,
        "aligned": skew is not None and skew <= buffers.MAX_SKEW_MS,
    }
    if source == "monde" or m.get("parts_partial") or unit == "item" and m.get("items_partial"):
        result["partial"] = True
    if (
        state == "WAITING"
        and issue not in ("waiting", "disabled", "unformed")
        and not m.get("maintenance")
    ):
        native = passive_reason(None, m.get("reason_key"), m.get("reason_capability"))
        expected = "energy_output" if issue == "energy_full" else issue
        result["reason_basis"] = "translation_key" if native == expected else "text_hint"
    energy = m.get("en")
    if isinstance(energy, list) and len(energy) >= 2 and not m.get("parts_partial"):
        stored, capacity = map(number, energy[:2])
        if capacity and stored is not None and stored <= capacity < 2**53:
            result.update(stored_eu=stored, capacity_eu=capacity)
    recipe = m.get("rc")
    if isinstance(recipe, dict) and identifier(recipe.get("id")):
        # getLastRecipe() ne certifie pas la commande qui l'a déclenchée.
        result["last_recipe"] = recipe["id"]
        if state == "WORKING" and issue not in ("unformed", "disabled"):
            if quantities(recipe.get("oi" if unit == "item" else "of"))[item]:
                result["recipe_output"] = True
    # Même ID, même unité, uniquement les slots directionnels. Une recette, un
    # bus interne ou une vue partielle ne prouvent aucun retour au CPU.
    for field, totals in buffers.fields(m):
        measure, side = buffers.SIDES[field]
        if measure == unit and side != "internal":
            amount = dict(totals).get(item)
            if amount and amount < 2**53:
                result[f"{side}_amount"] = amount
    return result


def _neighbors(s, provider, machines, nearby, cpu_ms, item, unit, face=None):
    result = []
    for offset in [OFFSETS[face]] if face else OFFSETS.values():
        pos = tuple(a + b for a, b in zip(provider["position"], offset))
        machine, local = machines.get(pos), nearby.get(pos)
        if machine and _withheld(machine):
            continue
        stamp = number(machine.get("sample_ms")) if machine else None
        if stamp and s.now - stamp >= WINDOW["base"]:
            machine = None
        # Garder une seule observation par machine. Si le relevé de base est
        # trop décalé, privilégier la proximité lorsqu'elle est mieux datée.
        if local and (
            machine is None
            or not stamp
            or abs(stamp - cpu_ms) > buffers.MAX_SKEW_MS
            and abs(local["sample_ms"] - cpu_ms) < abs(stamp - cpu_ms)
        ):
            machine, source = local, "monde"
        else:
            source = "base"
        if machine is None:
            continue
        row = _project(machine, pos, source, provider["group_icon"], cpu_ms, item, unit)
        if (
            source == "base"
            and row["aligned"]
            and local
            and abs(local["sample_ms"] - cpu_ms) <= buffers.MAX_SKEW_MS
            and local.get("s")
            and row["state"]
            and local["s"] != row["state"]
        ):
            row.update(state_conflict=True, aligned=False)
        result.append(row)
    result.sort(
        key=lambda m: (
            not m["aligned"],
            not m.get("output_amount"),
            not m.get("recipe_output"),
            not m["matches_icon"],
        )
    )
    return result


def inspect_routes(s, survey, cpu, item, unit, *, batch=None):
    """Rapprocher un objet ou fluide d'un seul CPU sur sa grille autorisée."""
    report = {"providers": [], "partial": True, "routing_confirmed": None}
    data = s.me()
    grid, cpu_ms = number(cpu.get("grid")), number(cpu.get("sample_ms"))
    if (
        not data
        or not s.scope
        or s.revoked
        or s.conflicts
        or not survey
        or survey.dimension != s.scope.dimension
        or grid is None
        or grid >= len(data["reseaux"])
        or not position(cpu.get("position"))
        or not cpu_ms
        or s.now - cpu_ms >= WINDOW["patterns_me"]
        or not identifier(item)
        or unit != ("mB" if item in survey.fluids else "item")
    ):
        return report
    if not _authorized_cpu(data["reseaux"][grid], cpu):
        return report
    world, base = s.surveys()
    version = data.get("version_serveur")
    if version and (
        base.get("version_serveur") not in (None, version) or world.get("v") not in (None, version)
    ):
        return report
    routes, machines, nearby = _index(s, survey, world, base)
    candidates = routes.get((grid, item), {})
    partial = (
        not candidates
        or len(candidates) > MAX_PROVIDERS
        or survey.truncated
        or survey.masked
        or not base
        or data.get("erreurs")
        or any(base.get(k) for k in ("tronque", "incomplets", "non_charges", "erreurs"))
    )
    for provider, processing in list(candidates.values())[:MAX_PROVIDERS]:
        # read_survey conserve chaque dictionnaire natif de provider. Un rang
        # réattribué sur un nouveau relevé ne prouve plus cette association.
        index = provider["index"]
        raw = data.get("providers")
        if (
            not isinstance(raw, list)
            or index >= len(raw)
            or survey.providers[index] is not raw[index]
        ):
            partial = True
            continue
        neighbors = []
        port = None
        if processing:
            port = job_ports.connect(
                s, survey, cpu, {"item": item, "unit": unit}, machines, provider, batch
            )
            if version in (20, 21) and port:
                target = port.get("target")
                if target and target["block"].startswith("gtceu:"):
                    neighbors = _neighbors(
                        s, provider, machines, nearby, cpu_ms, item, unit, port["face"]
                    )
                    if neighbors and neighbors[0]["block"] != target["block"]:
                        s.conflicts.append(
                            "Le bloc visé par le provider a changé depuis le relevé ME."
                        )
                        neighbors = []
            elif version not in (20, 21):
                neighbors = _neighbors(s, provider, machines, nearby, cpu_ms, item, unit)
            else:
                report["missing_port"] = True
            if (
                not neighbors
                or len(neighbors) > MAX_MACHINES
                or any(not m["aligned"] or m.get("partial") for m in neighbors)
            ):
                partial = True
        report["providers"].append(
            {
                "position": provider["position"],
                "block": provider["block"],
                "machines": neighbors[:MAX_MACHINES],
                **({"me_port": port} if port else {}),
            }
        )
    report["partial"] = bool(partial)
    return report
