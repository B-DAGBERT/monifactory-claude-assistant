"""Contrôle des patterns AE2 visibles, limité à la grille de chaque provider."""

from __future__ import annotations

from collections import Counter, defaultdict, deque

from monifactory_assistant.game.craft_tree import Possessions, tier_of_machine
from monifactory_assistant.game.patterns import KINDS, Pattern, PatternCheck, Survey, read_survey

from . import autocraft
from .reasons import signal
from .recipes import (
    RecipeIndex,
    compatible,
    identifier,
    machine_fit,
    machines,
    number,
    outputs,
    parsed,
    position,
)

_MAX_CANDIDATES = 128
_MAX_DIAGNOSES = 12
_PROVIDER_BLOCKS = {
    "ae2:pattern_provider",
    "ae2:pattern_provider_part",
    "expatternprovider:ex_pattern_provider",
    "expatternprovider:ex_pattern_provider_part",
}
_MOLECULAR_MISMATCH = "molecular_pattern_mismatch"


def _raw_pattern(row):
    """Le parseur du jeu tolère des lignes manquantes. Ici, ne jamais les chiffrer à zéro."""
    if not isinstance(row, dict):
        return False
    inputs, outputs, providers = (row.get(k) for k in ("i", "o", "pv"))
    if not all(isinstance(value, list) for value in (inputs, outputs, providers)):
        return False
    if len(inputs) > 32 or len(outputs) > 8 or len(providers) > 16:
        return False
    return (
        all(
            isinstance(line, list)
            and len(line) in (2, 3)
            and isinstance(line[0], list)
            and 1 <= len(line[0]) <= 6
            and all(identifier(key) for key in line[0])
            and number(line[1])
            and (len(line) == 2 or line[2] is None or number(line[2]) is not None)
            for line in inputs
        )
        and all(
            isinstance(line, list) and len(line) == 2 and identifier(line[0]) and number(line[1])
            for line in outputs
        )
        and all(number(i) is not None for i in providers)
    )


def _duplicate_grid(grids):
    seen = set()
    for grid in grids:
        epoch = number(grid.get("grid_epoch")) if isinstance(grid, dict) else None
        if epoch and epoch < 2**53:
            if epoch in seen:
                return True
            seen.add(epoch)
    return False


def survey_of(data: dict) -> Survey | None:
    grids = data.get("reseaux")
    if (
        not isinstance(grids, list)
        or data.get("masques")
        or data.get("droits_indisponibles")
        or _duplicate_grid(grids)
        or any(
            not isinstance(grid, dict)
            or "node_authorized" in grid
            and grid["node_authorized"] is not True
            for grid in grids
        )
    ):
        return None
    patterns = data.get("patterns")
    providers = data.get("providers")
    if not isinstance(patterns, list) or not isinstance(providers, list):
        return None
    if len(patterns) > 2000 or len(providers) > 400:
        raise ValueError("Relevé de patterns hors limites.")
    valid = []
    for row in patterns:
        if not _raw_pattern(row):
            continue
        # Le parseur conserve le suffixe des définitions inconnues. Une clé telle
        # que test:processing ne prouve pas le type natif ae2:processing_pattern.
        definition = row.get("d")
        if (
            isinstance(definition, str)
            and definition not in KINDS
            and definition.rpartition(":")[2] in KINDS.values()
        ):
            row = {**row, "d": ""}
        valid.append(row)
    survey = read_survey({**data, "patterns": valid})
    if not survey:
        return None
    if len(patterns) != len(survey.patterns) or data.get("patterns_omis"):
        survey.truncated = True
    safe = []
    for pattern in survey.patterns:
        if (
            len(pattern.inputs) <= 32
            and len(pattern.outputs) <= 8
            and len(pattern.providers) <= 16
            and all(
                len(ids) <= 6 and all(identifier(i) for i in ids) and number(q)
                for ids, q in pattern.inputs
            )
            and all(identifier(i) and number(q) for i, q in pattern.outputs)
        ):
            safe.append(pattern)
        else:
            survey.truncated = True
    survey.patterns = safe
    return survey


def providers_for(survey: Survey, pattern: Pattern) -> list[dict]:
    result = []
    for n in pattern.providers:
        if n < 0 or n >= len(survey.providers):
            continue
        p = survey.providers[n]
        prio = p.get("prio")
        result.append(
            {
                "index": n,
                "position": position(p.get("p")),
                "grid": number(p.get("g"))
                if number(p.get("g"), survey.grids) < survey.grids
                else None,
                "block": p.get("b") if identifier(p.get("b")) else None,
                "group_icon": p.get("m") if identifier(p.get("m")) else None,
                "priority": int(prio)
                if type(prio) in (float, int) and -(2**31) <= prio < 2**31
                else None,
            }
        )
    return result


def adjacent_providers(data, center, item):
    survey = survey_of(data)
    if not survey:
        return []
    found = {}
    for pattern in survey.patterns:
        if item and item not in dict(pattern.outputs):
            continue
        for provider in providers_for(survey, pattern):
            pos = provider["position"]
            if pos and sum(abs(a - b) for a, b in zip(pos, center)) == 1:
                found[provider["index"]] = {
                    "position": pos,
                    "grid": provider["grid"],
                    "example_output": pattern.primary,
                    "connection_confirmed": None,
                }
                if len(found) == 6:
                    return list(found.values())
    return list(found.values())


def _adjacent(provider, blocks, index, exact):
    if not (p := provider["position"]):
        return []
    result = []
    for axis in range(3):
        for move in (-1, 1):
            q = p.copy()
            q[axis] += move
            if m := blocks.get(tuple(q)):
                row = {
                    "position": q,
                    "machine": m["b"],
                    "matches_icon": m["b"] == provider["group_icon"]
                    if provider["group_icon"]
                    else None,
                    "state": signal(m),
                    "recipe_compatible": None,
                }
                if m.get("s") == "WORKING" and m.get("on") != 0:
                    rc = m.get("rc")
                    current = rc.get("id") if isinstance(rc, dict) else None
                    row["state"] = "working"
                    if identifier(current) and exact:
                        row["state"] = (
                            "working_candidate"
                            if current in {r.recipe_id for r in exact}
                            else "busy_other_recipe"
                        )
                elif m.get("s") == "WAITING":
                    row["reason_basis"] = (
                        "translation_key"
                        if m.get("reason_key")
                        in (
                            "gtceu.recipe_logic.insufficient_out",
                            "gtceu.recipe_logic.insufficient_in",
                        )
                        else "text_hint"
                    )
                if index is not None and exact and len(exact) <= 8:
                    candidates = [r for r in exact if compatible(index, r, m)]
                    if candidates or m["b"] in index.machine_of:
                        row["recipe_compatible"] = bool(candidates)
                    if len(candidates) == 1:
                        recipe = candidates[0]
                        facts = index.meta(recipe)
                        fit = machine_fit(recipe, facts, m)
                        row["check"] = {
                            "recipe": recipe.recipe_id,
                            "blockers": fit["blockers"],
                            "unknown": fit["unknown"],
                        }
                        if "circuit" in facts:
                            row["check"].update(
                                expected_circuit=facts["circuit"], circuit=number(m.get("ci"))
                            )
                result.append(row)
    return result


def _match(index, check, pattern):
    """Le contenu est testé indépendamment du groupe qui reçoit le pattern."""
    rows = []
    candidates = index.by_output.get(pattern.primary, ())
    for line in candidates[:_MAX_CANDIDATES]:
        recipe = parsed(line)
        if recipe is None:
            continue
        score = check.match_score(pattern, recipe, None)
        if score is None:
            continue
        produced = Counter()
        for o in outputs(line):
            if o["chance"] == 1 and not o.get("rounded_to_100"):
                produced[o["item"]] += o["amount"]
        guaranteed = produced.get(pattern.primary, 0)
        if not guaranteed or pattern.made % guaranteed:
            continue
        factor = pattern.made // guaranteed
        exact = all(produced.get(k, 0) * factor == n for k, n in pattern.outputs)
        # Match scores account for input amounts and extra consumed inputs.
        compatible_inputs = score >= (0.95 if recipe.category.endswith("_recycling") else 1)
        rows.append(
            (exact and compatible_inputs, pattern.recipe_id == recipe.recipe_id, score, recipe)
        )
    rows.sort(key=lambda t: (not t[0], not t[1], -t[2], t[3].recipe_id))
    return rows, len(candidates) > _MAX_CANDIDATES


def _grids(survey, pattern):
    return {p["grid"] for p in providers_for(survey, pattern) if p["grid"] is not None}


def _molecular_mismatch(data, provider) -> bool:
    """ExtendedAE 1.4.11 exige IMolecularAssemblerSupportedPattern dans acceptJob.

    AEProcessingPattern de Cosmolite.36 n'implémente pas cette interface.
    L'icône du groupe ne prouve pas quel appareil reçoit réellement les entrées.
    """
    grid = provider["grid"]
    return (
        provider["group_icon"] == "expatternprovider:ex_molecular_assembler"
        and provider["block"] in _PROVIDER_BLOCKS
        and provider["position"] is not None
        and grid is not None
        and data["reseaux"][grid].get("node_authorized") is True
        and bool(number(data["providers"][provider["index"]].get("n")))
    )


def _trace(survey, target, by_grid):
    """Breadth-first alternatives, never obtaining an ingredient from a different grid."""
    edges, cycles, leaves = [], [], set()
    queue = deque((g, target, ()) for g, item in by_grid if item == target)
    expanded = set()
    limited = False
    while queue and len(edges) < 80:
        grid, item, path = queue.popleft()
        if item in path:
            cycles.append({"grid": grid, "path": list(path) + [item]})
            continue
        if (grid, item) in expanded:
            continue
        if len(path) >= 8:
            limited = True
            continue
        expanded.add((grid, item))
        for pattern in by_grid[grid, item]:
            for ids, amount in pattern.inputs:
                if len(edges) >= 80:
                    limited = True
                    break
                made = [i for i in ids if (grid, i) in by_grid]
                edges.append(
                    {
                        "grid": grid,
                        "output": item,
                        "input_options": list(ids),
                        "quantity": amount,
                        "patterns_seen": made,
                    }
                )
                if not made:
                    leaves.add((grid, ids[0]))
                for sub in made:
                    if sub in path or sub == item:
                        cycles.append({"grid": grid, "path": [*path, item, sub]})
                    else:
                        queue.append((grid, sub, (*path, item)))
    return {
        "dependencies": edges,
        "possible_cycles": cycles[:8],
        "inputs_without_visible_pattern": [{"grid": g, "item": i} for g, i in sorted(leaves)],
        "trace_truncated": limited or bool(queue) or len(cycles) > 8,
    }


def _cpu_status(data: dict, item: str, by_grid: dict) -> tuple[dict, list[str]]:
    """Les CPU ne sont connus que si le collecteur a pu vérifier chaque bloc du cluster."""
    jobs = []
    seen = {}
    epochs = set()
    conflict = False
    partial = False
    grids = data.get("reseaux")
    if not isinstance(grids, list) or not grids or _duplicate_grid(grids):
        grids = []
        partial = True
    captured = number(data.get("t"))
    started = number(data.get("debut"))
    for grid, raw in enumerate(grids):
        if (
            isinstance(raw, dict)
            and "node_authorized" in raw
            and raw["node_authorized"] is not True
        ):
            partial = True
            continue
        cpus = raw.get("cpus") if isinstance(raw, dict) else None
        if not isinstance(cpus, list):
            partial = True
            continue
        partial |= bool(raw.get("cpus_partial")) or len(cpus) > 16
        for cpu in cpus[:16]:
            if not isinstance(cpu, dict):
                partial = True
                continue
            sample = number(cpu.get("sample_ms"))
            location = position(cpu.get("p"))
            if location and tuple(location) in seen:
                # Doublon identique sur sa grille, une seule observation visible.
                # Des grilles ou des contenus différents interdisent toute attribution.
                partial = True
                conflict |= seen[tuple(location)] != (grid, cpu)
                continue
            if (
                not location
                or not sample
                or not captured
                or started is not None
                and sample < started
                or not 0 <= captured - sample <= 65_000
                or not isinstance(cpu.get("active"), bool)
                or not isinstance(cpu.get("busy"), bool)
            ):
                partial = True
                continue
            seen[tuple(location)] = (grid, cpu)
            row = {
                "grid": grid,
                "position": location,
                "sample_ms": sample,
                "active": cpu["active"],
                "busy": cpu["busy"],
                "bytes": number(cpu.get("bytes")),
                "coprocessors": number(cpu.get("coprocessors")),
            }
            if raw.get("node_authorized") is True:
                for source, key in ((raw, "grid_epoch"), (cpu, "cpu_epoch")):
                    value = number(source.get(key))
                    if value and value < 2**53:
                        row[key] = value
            job = cpu.get("job")
            if isinstance(job, dict) and identifier(job.get("id")):
                progress = number(job.get("progress"))
                total = number(job.get("total"))
                if not cpu["busy"] or (
                    total is not None and progress is not None and progress > total
                ):
                    partial = True
                    continue
                details = {
                    "item": job["id"],
                    "patterns_seen": len(by_grid.get((grid, job["id"]), ())),
                }
                details.update(
                    {
                        key: number(job.get(key))
                        for key in ("amount", "total", "progress", "elapsed_ms")
                    }
                )
                epoch = number(job.get("job_epoch"))
                if raw.get("node_authorized") is True and epoch and epoch < 2**53:
                    details["job_epoch"] = epoch
                row["job"] = details
            elif cpu["busy"]:
                partial = True
            for kind, token in (
                ("cpu", row.get("cpu_epoch")),
                ("job", row.get("job", {}).get("job_epoch")),
            ):
                if token:
                    if (kind, token) in epochs:
                        conflict = True
                    epochs.add((kind, token))
            jobs.append(row)
    if conflict:
        # Une même identité ne peut pas être simultanément sur deux clusters.
        partial = True
        jobs.clear()
    selected = [r for r in jobs if not item or r.get("job", {}).get("item") == item]
    limitations = []
    if conflict:
        limitations.append("CONFLICT Position, CPU ou tâche attribués à plusieurs clusters.")
    if partial:
        limitations.append(
            "CPU non relevés ou partiellement accessibles. Aucun nombre total de jobs déduit."
        )
    if jobs:
        limitations.append(
            "Un instantané CPU ne confirme ni blocage durable, ni attentes, ni réception."
        )
    selected.sort(key=lambda r: (not r["busy"], r["grid"], r["position"]))
    return {
        "cpus_seen": len(jobs) if jobs or not partial else None,
        "busy_seen": sum(r["busy"] for r in jobs) if jobs or not partial else None,
        "cpus_partial": partial,
        "cpu_identity_conflict": conflict,
        "cpus_matching": len(selected) if jobs or not partial else None,
        "cpus_truncated": len(selected) > 16,
        "crafting_cpus": selected[:16],
    }, limitations


def _by_grid(survey):
    by_grid = defaultdict(list)
    for pattern in survey.patterns:
        for grid in _grids(survey, pattern):
            for output, _ in pattern.outputs:
                by_grid[grid, output].append(pattern)
    return by_grid


def _cpu_availability(data, grid, item):
    """Un CPU occupé par cette sortie reste un indice, jamais une preuve de blocage."""
    current = data["reseaux"][grid]
    status, _ = _cpu_status(
        {"debut": data.get("debut"), "t": data.get("t"), "reseaux": [current]}, None, {}
    )
    cpus = status["crafting_cpus"]
    if any(cpu["active"] and not cpu["busy"] for cpu in cpus):
        state = "idle_seen"
    elif (
        status["cpus_partial"]
        or current.get("cpus_partial") is not False
        or data.get("erreurs")
        or data.get("tronque")
    ):
        state = "unknown"
    elif not cpus:
        state = "none"
    elif not any(cpu["active"] for cpu in cpus):
        state = "inactive"
    else:
        state = "busy"
    matches = sum(c["busy"] and c.get("job", {}).get("item") == item for c in cpus)
    if not matches and (status["cpus_partial"] or state == "unknown"):
        matches = None
    return {"status": state, "matching_jobs": matches}


def overview(data: dict):
    """Résumé de grille sans index EMI, sans confondre CPU occupé et blocage."""
    survey = survey_of(data)
    if not survey:
        return None
    by_grid = _by_grid(survey)
    status, _ = _cpu_status(data, None, by_grid)
    return {
        "grids_seen": survey.grids,
        "patterns_seen": len(survey.patterns),
        "providers_seen": len(survey.providers),
        "survey_truncated": survey.truncated,
        "outputs_with_alternatives": sum(len(values) > 1 for values in by_grid.values()),
        "cpus_seen": status["cpus_seen"],
        "cpus_partial": status["cpus_partial"],
        "busy_seen": status["busy_seen"],
    }


def query(
    index: RecipeIndex | None, data: dict, item: str, base: dict, detail: str, quantity: int = 1
) -> dict:
    survey = survey_of(data)
    if not survey:
        duplicate = isinstance(data.get("reseaux"), list) and _duplicate_grid(data["reseaux"])
        return {
            "summary": "Aucun relevé AE2 exploitable pour cette portée.",
            "observations": [],
            "diagnosis": [],
            "limitations": [
                "CONFLICT Identité de grille répétée dans le relevé."
                if duplicate
                else "Ouvrir le menu de l’assistant près du réseau ME."
            ],
        }
    observed = machines(base)
    check = (
        PatternCheck(survey, index, Possessions(machines=frozenset(m["b"] for m in observed)))
        if index is not None
        else None
    )
    limits = [
        "L’icône du groupe AE2 indique une association possible. Contrôler le raccordement physique.",
        "Stocks par entrée au relevé, sans garantie de réservation, de NBT ou de disponibilité.",
    ] + (index.limits() if index is not None else ["Comparaison EMI indisponible."])
    if data.get("patterns_omis"):
        limits.append("Patterns non représentables exclus. Vérifier les variantes dans AE2.")
    if data.get("stock_partiel") or survey.truncated or survey.masked or data.get("erreurs"):
        limits.append("Relevé AE2 partiel, protégé ou tronqué.")
    by_grid = _by_grid(survey)
    cpu_status, cpu_limits = _cpu_status(data, item, by_grid)
    limits.extend(cpu_limits)
    results, diagnoses = [], []
    limited = False
    counts = Counter()
    fingerprints = set()
    redundant = 0
    blocks = {tuple(p): m for m in observed if (p := position(m.get("p")))}
    stock_complete = not (survey.truncated or data.get("stock_partiel") or data.get("erreurs"))

    for pattern in survey.patterns:
        if item and item not in dict(pattern.outputs) and item != pattern.recipe_id:
            continue
        matches, clipped = _match(index, check, pattern) if check is not None else ([], False)
        limited |= clipped
        providers = providers_for(survey, pattern)
        grid_ids = _grids(survey, pattern)
        exact = [entry[3] for entry in matches if entry[0]]
        candidate = matches[0][3] if matches else None
        conflicts = set()
        for grid in grid_ids:
            if len(by_grid[grid, pattern.primary]) > 1:
                conflicts.add(grid)
        warnings = []
        if index is None:
            warnings.append("catalog_unavailable")
        elif not candidate:
            warnings.append("recipe_not_identified")
        elif not exact:
            warnings.append("content_mismatch")
        if index is not None and pattern.recipe_id and pattern.recipe_id not in index.by_id:
            warnings.append("encoded_recipe_not_seen")
        if conflicts:
            warnings.append("several_patterns")
        if len(exact) > 1:
            warnings.append("several_recipes")
        for grid in sorted(grid_ids):
            fingerprint = (grid, pattern.kind, pattern.recipe_id, pattern.inputs, pattern.outputs)
            if fingerprint in fingerprints:
                redundant += 1
                warnings.append("duplicate_visible_content")
            fingerprints.add(fingerprint)
        if detail != "summary":
            for provider in providers:
                provider["adjacent"] = _adjacent(provider, blocks, index, [] if clipped else exact)
                provider["connection_confirmed"] = None
        quantities_known = (
            len(grid_ids) == 1
            and stock_complete
            and all(
                p["grid"] is not None
                and data["reseaux"][p["grid"]].get("node_authorized") is True
                and not data["reseaux"][p["grid"]].get("stock_ambigu")
                and not data["reseaux"][p["grid"]].get("stock_ambigu_total")
                for p in providers
            )
        )
        if quantities_known:
            for slot, (_, amount) in enumerate(pattern.inputs):
                seen = number(pattern.stocked(slot))
                if seen is not None and seen < amount:
                    warnings.append("possible_input_shortage")
                    break
        if pattern.kind == "processing":
            for provider in providers:
                if _molecular_mismatch(data, provider):
                    provider.update(warning=_MOLECULAR_MISMATCH, connection_confirmed=None)
                    warnings.append(_MOLECULAR_MISMATCH)
                    continue
                machine = provider["group_icon"]
                if check is None or not machine or not exact or clipped:
                    continue
                compatible_recipes = [r for r in exact if compatible(index, r, {"b": machine})]
                if not compatible_recipes and machine in index.machine_of:
                    provider["warning"] = "machine_mismatch"
                    warnings.append("machine_mismatch")
                elif compatible_recipes:
                    tier = tier_of_machine(machine)
                    if tier is not None and all(
                        r.tier is not None and r.tier > tier for r in compatible_recipes
                    ):
                        provider["warning"] = "tier_mismatch"
                        warnings.append("tier_mismatch")
            if check is not None and any(check.kept(ids[0]) for ids, _ in pattern.inputs):
                warnings.append("possible_reusable_input")
        entry = {
            "output": pattern.primary,
            "quantity": pattern.made,
            "kind": pattern.kind
            if pattern.kind in {"processing", "crafting", "smithing", "stonecutting"}
            else "unknown",
            "providers": providers,
            "recipe": candidate.recipe_id if candidate else None,
            "category": candidate.category if candidate else None,
            "matches_visible_content": bool(exact) if index is not None else None,
            "warnings": sorted(set(warnings)),
        }
        if candidate:
            entry.update(index.meta(candidate))
        if detail != "summary":
            entry["inputs"] = [
                {
                    "options": list(ids),
                    "quantity": amount,
                    "unit": "mB" if ids[0] in survey.fluids else "item",
                    "seen_at_capture": number(pattern.stocked(slot)) if quantities_known else None,
                }
                for slot, (ids, amount) in enumerate(pattern.inputs)
            ]
            if detail == "detailed":
                entry["outputs"] = dict(pattern.outputs)
                entry["other_candidates"] = [r.recipe_id for r in exact[1:9]]
                entry["multiple_patterns_on_grids"] = sorted(conflicts)
        results.append(entry)
        counts.update(entry["warnings"])
        for provider in providers:
            if "warning" in provider and len(diagnoses) < _MAX_DIAGNOSES:
                molecular = provider["warning"] == _MOLECULAR_MISMATCH
                diagnoses.append(
                    {
                        "cause": provider["warning"],
                        "confidence": "possible",
                        "evidence": [provider, "ae2:processing_pattern", entry["output"]]
                        if molecular
                        else [provider, entry["category"], entry["recipe"]],
                        "correction": (
                            "Vérifier la destination réelle du Pattern Provider. Si elle correspond à "
                            "l’icône Extended Molecular Assembler, ce poste refuse un Processing Pattern. "
                            "Contrôler le type encodé et le poste requis dans EMI."
                        )
                        if molecular
                        else "Vérifier la machine desservie et son tier avant de déplacer le pattern.",
                    }
                )
    if limited:
        limits.append(f"Au moins un produit dépasse {_MAX_CANDIDATES} recettes candidates.")
    results.sort(
        key=lambda e: (
            _MOLECULAR_MISMATCH not in e["warnings"],
            "machine_mismatch" not in e["warnings"],
            not e["warnings"],
            e["output"],
        )
    )
    suspect = sum(
        "machine_mismatch" in entry["warnings"] or _MOLECULAR_MISMATCH in entry["warnings"]
        for entry in results
    )
    result = {
        **cpu_status,
        "summary": f"{len(results)} patterns correspondants sur {len(survey.patterns)} relevés. "
        + (
            f"{suspect} avec type de machine suspect."
            if index is not None
            else "Compatibilité EMI inconnue."
        ),
        "observations": results or cpu_status["crafting_cpus"],
        "diagnosis": diagnoses,
        "limitations": limits,
        "warnings_by_type": dict(counts),
        "redundant_on_grid": redundant,
        "distinct_alternatives": sum(
            len({(p.kind, p.recipe_id, p.inputs, p.outputs) for p in group}) > 1
            for (grid, out), group in by_grid.items()
            if not item or item == out
        ),
        "grid_count": survey.grids,
        "providers_seen": len(survey.providers),
        "masked": survey.masked,
        "patterns_omitted": number(data.get("patterns_omis")),
        "survey_truncated": survey.truncated,
    }
    if count := counts[_MOLECULAR_MISMATCH]:
        noun = (
            "du Processing Pattern associé"
            if count == 1
            else f"des {count} Processing Patterns associés"
        )
        result["summary"] += (
            f" Vérifier la destination {noun} à l’icône Extended Molecular Assembler. "
            "Raccordement inconnu."
        )
    if item and not results and not survey.truncated:
        result["pattern_not_seen"] = True
        limits.append(
            "Aucun pattern correspondant dans les grilles visibles. D’autres providers peuvent exister."
        )
    if item and detail != "summary":
        result.update(_trace(survey, item, by_grid))
    if item and not any(p.recipe_id == item and p.primary != item for p in survey.patterns):
        rows = []
        for grid, raw in enumerate(data["reseaux"][:4]):
            if raw.get("node_authorized") is not True:
                continue
            row = autocraft.assess(data, survey, grid, by_grid, item, quantity, detail)
            row["cpu"] = (
                {"status": "unknown", "matching_jobs": None}
                if cpu_status["cpu_identity_conflict"]
                else _cpu_availability(data, grid, item)
            )
            rows.append(row)
        if rows:
            # L’enveloppe peut raccourcir la liste. Garder la tâche visée, puis sa recette.
            rows.sort(
                key=lambda r: (
                    not r["cpu"]["matching_jobs"],
                    not by_grid.get((r["grid"], item)),
                    r["grid"],
                )
            )
            result["autocraft"] = rows
            limits.append(
                "Simulation d’une nouvelle commande. Stock de la grille affecté une fois, sans réserver "
                "ni déduire le produit demandé. Plan de tâche, livraisons et retour du résultat inconnus."
            )
            if survey.grids > 4:
                limits.append("Simulation limitée aux quatre premières grilles visibles.")
            candidate = rows[0]
            gap = candidate["first_gap"]
            cpu = candidate["cpu"]
            if cpu["matching_jobs"]:
                jobs = cpu["matching_jobs"]
                match = "Un CPU signale" if jobs == 1 else f"{jobs} CPU signalent"
                result["summary"] += f" {match} la même sortie. Le détail des tâches reste inconnu."
            elif cpu["status"] in ("inactive", "busy", "none"):
                result["summary"] += (
                    f" Aucun CPU actif libre sur la grille {candidate['grid']} au relevé."
                )
            if any((row["first_gap"] or {}).get("code") == "stock_conflict" for row in rows):
                limits.append(
                    "CONFLICT Stock de grille et compte d’entrée incompatibles. Relever à nouveau."
                )
            if gap and gap["code"] == "plan_limit":
                result["summary"] += (
                    " Limite du calcul des dépendances atteinte. Manque non établi."
                )
            if gap and gap["code"] == "input_shortfall":
                unit = "mB" if gap["unit"] == "mB" else "unité(s)"
                result["summary"] += (
                    f" Pour une nouvelle commande sur la grille {candidate['grid']}, "
                    f"il manquerait {gap['uncovered']} {unit} de {gap['item']}."
                )
    return result
