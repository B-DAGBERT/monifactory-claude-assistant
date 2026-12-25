"""Rejeu conditionnel d'une nouvelle demande ME avec les allocations du planificateur commun."""

from __future__ import annotations

from collections import Counter, deque

from monifactory_assistant.production.planner import StockLedger, StockSource, plan
from monifactory_assistant.production.recipes import (
    Amount,
    Catalog,
    Ingredient,
    Output,
    Recipe,
    Resource,
)

from . import pattern_coverage
from .recipes import number, position
from .stock import network_stock

MAX_PATTERNS = 80
MAX_DEPTH = 8
MAX_INPUTS = 256


def _coverage(data, grid, survey):
    """Vérifier les compteurs du producteur, y compris les index de providers non résolus."""
    network = data["reseaux"][grid]
    if (
        survey.truncated
        or data.get("tronque") is not False
        or number(data.get("masques")) != 0
        or data.get("erreurs") != []
        or network.get("node_authorized") is not True
        or any(network.get(k) for k in ("masques", "tronque", "erreurs"))
    ):
        return False
    counts = Counter(index for p in survey.patterns for index in p.providers)
    if any(not p.providers for p in survey.patterns) or any(
        i >= len(survey.providers) for i in counts
    ):
        return False
    seen = 0
    for i, provider in enumerate(survey.providers):
        g = number(provider.get("g"))
        if g is None or g >= survey.grids:
            return False
        if g == grid:
            duplicates = (
                number(provider.get("doublons"), 0) if pattern_coverage.extended(data) else 0
            )
            if (
                not position(provider.get("p"))
                or number(provider.get("n")) != counts[i] + duplicates
            ):
                return False
            seen += 1
    return seen == number(network.get("providers"))


def _subgraph(by_grid, grid, item):
    """Suivre uniquement les branches amont de cette grille. Ne pas choisir un provider arbitraire."""
    seen, signatures = set(), {}
    pending = deque([(item, 0)])
    size = 0
    while pending:
        target, depth = pending.popleft()
        if target in seen:
            continue
        seen.add(target)
        for pat in by_grid.get((grid, target), ()):
            signature = (pat.kind, pat.recipe_id, pat.inputs, pat.outputs)
            if signature in signatures:
                continue
            size += sum(len(ids) for ids, _ in pat.inputs)
            if depth >= MAX_DEPTH or len(signatures) >= MAX_PATTERNS or size > MAX_INPUTS:
                return None
            signatures[signature] = pat
            for ids, _ in pat.inputs:
                pending.extend((key, depth + 1) for key in ids)
    return list(signatures.values())


def _conflicting_inputs(patterns, survey, grid, counts):
    """Le total d'une entrée n'est comparable qu'au même ensemble de clés sur une seule grille."""
    for pattern in patterns:
        grids = {
            survey.providers[i].get("g") for i in pattern.providers if i < len(survey.providers)
        }
        if grids != {grid}:
            continue
        for i, (ids, _) in enumerate(pattern.inputs):
            seen = pattern.stocked(i)
            if (
                seen is not None
                and all(k in counts for k in ids)
                and sum(counts[k] for k in ids) != seen
            ):
                yield from ids


def _zero_inputs(data, survey, grid, relevant):
    """Un zéro explicite des serveurs 16 à 21 porte sur la clé simple lue dans le cache AE2.

    Le relevé agrégé n'énumère que des piles positives. Conserver la distinction
    entre absence de clé et compte nul, y compris si le parseur fusionne deux slots.
    """
    network = data["reseaux"][grid]
    if (
        number(data.get("version_serveur")) not in (16, 17, 18, 19, 20, 21)
        or number(data.get("patterns_omis")) != 0
        or data.get("stock_partiel") is not False
        or not isinstance(data.get("fluides"), list)
        or number(network.get("stock_ambigu_total")) != 0
        or network.get("stock_ambigu") != []
    ):
        return set(), set()
    observed = {}
    # La couverture complète garantit la présence de toutes les lignes et des providers.
    for raw, pattern in zip(data["patterns"], survey.patterns, strict=True):
        if {survey.providers[i]["g"] for i in pattern.providers} != {grid}:
            continue
        for line in raw["i"]:
            if len(line[0]) != 1 or line[0][0] not in relevant:
                continue
            observed.setdefault(line[0][0], set()).add(line[2] if len(line) == 3 else None)
    zeros = {
        key
        for key, values in observed.items()
        if values == {0} and key not in network["stock"] and key not in network["stock_fluides"]
    }
    return zeros, {key for key, values in observed.items() if len(values - {None}) > 1}


def _path(result, resource):
    """Suivre le consommateur réellement découvert, même après partage de stock entre branches."""
    credits = Counter()
    parents = {}
    for allocation in result.allocations:
        credits[allocation.consumer, allocation.resource] += allocation.quantity
        if allocation.source_kind == "planned" and allocation.consumer != allocation.source_id:
            parents.setdefault(allocation.source_id, (allocation.consumer, allocation.resource.id))
    for step in result.steps:
        if not any(
            a.resource == resource and a.quantity > credits[step.id, resource] for a in step.inputs
        ):
            continue
        path, current = [resource.id], step.id
        while current in parents and len(path) <= MAX_DEPTH:
            current, key = parents[current]
            path.append(key)
        return path[::-1], step.recipe_id
    return [resource.id], None


def _gap(result, routes, survey, grid, counts):
    issue = next((i for i in result.issues if i.blocking), None)
    if issue is None:
        return None
    resource = issue.resource
    missing = next((a.quantity for a in result.missing if a.resource == resource), None)
    path, consumer = _path(result, resource)
    code = {
        "missing_recipe": "input_shortfall" if resource.id in counts else "stock_unknown",
        "ambiguous_recipe": "pattern_choice",
        "ambiguous_ingredient": "variant_choice",
        "unsupported_recipe": "incomplete_pattern",
    }.get(issue.code, issue.code)
    if code == "cycle":
        path = list(issue.candidates)
    route = routes.get(issue.recipe_id or consumer)
    providers = []
    if route:
        for i in route.providers:
            if i >= len(survey.providers):
                continue
            provider = survey.providers[i]
            p = position(provider.get("p"))
            if number(provider.get("g")) == grid and p and p not in providers:
                providers.append(p)
    return {
        "path": path,
        "code": code,
        "item": resource.id,
        "unit": resource.unit,
        "stock_seen": counts.get(resource.id),
        "uncovered": missing if code == "input_shortfall" else None,
        "required_total": counts[resource.id] + missing if code == "input_shortfall" else None,
        "providers": providers[:4],
    }


def assess(data, survey, grid, by_grid, item, quantity, detail):
    """Les quantités de sortie commandées sont additionnelles. Aucun stock cible n'est soustrait."""
    network = data["reseaux"][grid]
    complete = _coverage(data, grid, survey)
    row = {
        "grid": grid,
        "item": item,
        "quantity": quantity,
        "analysis": "simulation",
        "coverage_complete": complete,
        "blocked_job": None,
        "result_returned": None,
        "material_plan": "unknown",
        "first_gap": None,
    }
    if not by_grid.get((grid, item)):
        row["first_gap"] = {
            "path": [item],
            "code": "pattern_absent_in_grid" if complete else "pattern_unseen",
        }
        return row
    patterns = _subgraph(by_grid, grid, item)
    direct = None
    if patterns is None:
        # Une branche profonde peut être inutile si tous les composants directs
        # sont déjà en grille. Conserver les bornes, sans choisir entre variantes.
        limited = {"path": [item], "code": "plan_limit"}
        roots = by_grid[grid, item]
        if len(roots) != 1 or roots[0].primary != item:
            return dict(row, first_gap=limited)
        root = roots[0]
        if (
            not 1 <= len(root.inputs) <= 16
            or len(root.outputs) != 1
            or any(len(ids) != 1 or item in ids for ids, _ in root.inputs)
        ):
            return dict(row, first_gap=limited)
        batches = (quantity + root.made - 1) // root.made
        direct = {ids[0]: n * batches for ids, n in root.inputs}
        if max(*direct.values(), root.made * batches) >= 2**53:
            return dict(row, first_gap={"path": [item], "code": "quantity_limit"})
        if detail == "detailed":
            row["direct_requirements"] = {
                "batches": batches,
                "inputs": [
                    {"item": k, "quantity": n, "unit": "mB" if k in survey.fluids else "item"}
                    for k, n in direct.items()
                ],
            }
        patterns = [root]

    def resource(key):
        return (
            Resource("fluid", key, "mB") if key in survey.fluids else Resource("item", key, "item")
        )

    routes = {f"ae2:pattern/{i}": pat for i, pat in enumerate(patterns)}
    recipes = []
    relevant = set()
    for key, pat in routes.items():
        inputs = []
        for ids, amount in pat.inputs:
            relevant.update(ids)
            inputs.append(Ingredient(tuple(Amount(resource(i), amount) for i in ids)))
        # Le contenu encodé est une obligation de retour, jamais la preuve d'un cycle réussi.
        outputs = tuple(Output(Amount(resource(i), n)) for i, n in pat.outputs)
        recipes.append(
            Recipe(
                key,
                "ae2:pattern",
                tuple(inputs),
                outputs,
                unsupported=() if inputs else ("Entrées inconnues",),
            )
        )
    raw = network_stock(data, network)
    counts = {}
    zeros, conflicts = set(), set()
    if raw and raw[2]:
        values, fluids, _ = raw
        counts = {
            key: values[key]
            for key in relevant
            if key != item and key in values and (key in fluids) == (key in survey.fluids)
        }
        if complete:
            zeros, conflicts = _zero_inputs(data, survey, grid, relevant - {item})
            counts.update(dict.fromkeys(zeros, 0))
    conflicts = sorted(conflicts.union(_conflicting_inputs(patterns, survey, grid, counts)))
    if conflicts:
        row["coverage_complete"] = False
        row["first_gap"] = {
            "path": [item],
            "code": "stock_conflict",
            "items": conflicts[:8],
        }
        return row
    if direct is not None and (
        not complete or any(counts.get(k, 0) < n for k, n in direct.items())
    ):
        # Au-delà de la borne, un sous-craft peut encore couvrir la différence.
        # Les besoins bruts du pattern restent lisibles sans annoncer de manque.
        return dict(row, first_gap=limited)
    stock = StockSource("grid", tuple(Amount(resource(k), n) for k, n in counts.items() if n))
    result = plan(
        Catalog(1, tuple(recipes)),
        Amount(resource(item), quantity),
        StockLedger((stock,)),
        max_depth=MAX_DEPTH,
        max_steps=MAX_PATTERNS,
    )
    if any(
        a.quantity >= 2**53 for step in result.steps for a in (*step.inputs, *step.outputs)
    ) or any(a.quantity >= 2**53 for a in result.missing):
        row["first_gap"] = {"path": [item], "code": "quantity_limit"}
        return row
    row["first_gap"] = _gap(result, routes, survey, grid, counts)
    if row["first_gap"] and row["first_gap"].get("item") in zeros:
        row["first_gap"]["stock_basis"] = "pattern_counter"
    row["material_plan"] = result.status if complete else "partial"
    if detail == "detailed":
        allocated = Counter()
        for allocation in result.allocations:
            if allocation.source_kind == "physical":
                allocated[allocation.resource.id] += allocation.quantity
        row["stock_allocated"] = dict(sorted(allocated.items())[:16])
        row["steps"] = [
            {"item": routes[s.recipe_id].primary, "batches": s.batches} for s in result.steps[:12]
        ]
        row["trace_limited"] = len(result.steps) > 12 or len(allocated) > 16
    return row
