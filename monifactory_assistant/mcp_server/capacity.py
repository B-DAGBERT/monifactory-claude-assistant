"""Dimensionnement local de postes entiers sur un graphe de cycles, à tier inchangé."""

from __future__ import annotations

import json
from collections import Counter
from fractions import Fraction
from math import ceil

from . import power
from .chains import idle_candidates
from .investment import investment_cost
from .line_graph import MAX_EDGES, MAX_GROUPS, Network, Unresolved, dec, ratios
from .transport import Transport


class InvalidSupply(ValueError):
    """Contrainte valide syntaxiquement mais incompatible avec la ligne."""


def _links(base, graph, stages):
    """Associer au plus une fois un point de départ. La connectivité ne donne aucun flux."""
    paths = []
    traces = {}
    samples = 0
    for sender in stages:
        for item in sorted(sender.products):
            receivers = {
                tuple(m["p"]) for g in stages if item in g.inputs for m in g.running + g.idle
            }
            if not receivers:
                continue
            if samples >= 12:
                return paths, True
            samples += 1
            kind = "fluid" if item in graph.fluids else "item"
            if kind not in traces:
                traces[kind] = Transport(base, kind)
            trace = traces[kind]
            src = tuple(sender.anchor)
            route = next((x for x in trace.exits(src, item, 48) if x[0] in receivers), None)
            paths.append(
                {
                    "item": item,
                    "from": src,
                    "to": route[0] if route else None,
                    "connection": "possible" if route else "not_proven",
                    "checks": sorted(route[2]) if route else [],
                    "ceiling_per_s": route[3] if route else None,
                    "delivered_per_min": None,
                }
            )
    return paths, any(t.limited for t in traces.values())


def _size(stages, rate):
    """Borne inférieure atteinte dans la famille de clones à cycles fixes."""
    counts = []
    gross = Counter()
    for g in stages:
        extra = max(0, ceil(rate / g.per_station) - g.stations)
        recover = min(extra, len(g.idle))
        counts.append((recover, extra - recover))
        gross[g.block] += extra - recover
    return counts, +gross


def _startup(stages, counts):
    """Un amorçage par poste. Même une reprise peut exiger son propre moule."""
    startup = Counter()
    for g, (recover, add) in zip(stages, counts):
        for key, n in g.seed.items():
            startup[key] += n * (g.stations + recover + add)
    return startup


def _funded(stages, counts, gross, stock):
    if stock is None or not any(a or b for a, b in counts):
        return True
    needed = _startup(stages, counts) + gross
    return all(stock.get(k, 0) >= n for k, n in needed.items())


def _limit(stages, counts, caps):
    options = [
        (g.recipe, (g.stations + a + b) * g.per_station) for g, (a, b) in zip(stages, counts)
    ]
    options.extend(caps.items())
    rate = min(v for _, v in options)
    return rate, [k for k, v in options if v == rate]


def _select(stages, goal, budget, stock):
    # Le coût entier ne change qu'aux seuils où un poste supplémentaire devient nécessaire.
    # Explorer ces seuils évite une exponentielle de combinaisons redondantes.
    def within(rate):
        counts, gross = _size(stages, rate)
        return sum(gross.values()) <= budget and _funded(stages, counts, gross, stock)

    if within(goal):
        return goal, 1
    levels = sorted(
        {
            n * g.per_station
            for g in stages
            for n in range(g.stations, g.stations + len(g.idle) + budget + 1)
            if n * g.per_station < goal
        }
    )
    low, high = 0, len(levels)
    trials = 1
    while low < high:
        mid = (low + high) // 2
        trials += 1
        if within(levels[mid]):
            low = mid + 1
        else:
            high = mid
    return (levels[low - 1] if low else Fraction(0)), trials


def _electricity(check, stages, counts, eut_per_unit, after):
    extra = Counter()
    existing = {}
    unknown = False
    for g, (recover, add) in zip(stages, counts):
        if not (add or recover):
            continue
        if g.eut is None or g.eut * (add + recover) > 2**53 - 1:
            unknown = True
        elif g.eut:
            if add:
                extra[tuple(g.anchor)] += g.eut * add
            for m in g.idle[:recover]:
                extra[tuple(m["p"])] += g.eut
                existing[tuple(m["p"])] = g.eut
    status = {"status": "unknown" if unknown else "unchanged"}
    if not unknown and extra and len(extra) <= 64:
        status = check(dict(extra), existing_loads=existing)
    elif len(extra) > 64:
        status = {"status": "unknown", "issues": ["connection_limit"]}
    return {
        **status,
        "extra_peak_eut": None if unknown else sum(extra.values()),
        "line_average_eut": None if eut_per_unit is None else dec(eut_per_unit * after),
    }


def _comparisons(q, stages, caps, funding, before, check):
    """Réévaluer les reprises et l'ajout isolé sous la même limite de branche."""
    free, _ = _limit(stages, [(len(g.idle), 0) for g in stages], caps)
    if funding is not None and free > before:
        free, _ = _select(stages, free, 0, funding)
    comparisons = {"without_build_per_min": dec(free), "best_single_gain_per_min": 0}
    if free > before:
        power_check = _electricity(check, stages, _size(stages, free)[0], None, free)
        comparisons["without_build_power"] = power_check["status"]
        if power_check["status"] == "limited":
            comparisons["without_build_per_min"] = None
    if q.max_additions:
        for i, stage in enumerate(stages):
            isolated = [(0, int(j == i)) for j in range(len(stages))]
            solo, _ = _limit(stages, isolated, caps)
            if solo <= before or not _funded(stages, isolated, Counter({stage.block: 1}), funding):
                continue
            # Un ajout ne peut améliorer le minimum que sur l'unique étape limitante.
            power_check = _electricity(check, stages, isolated, None, solo)
            comparisons["single_power"] = power_check["status"]
            comparisons["best_single_gain_per_min"] = (
                None if power_check["status"] == "limited" else dec(solo - before)
            )
            break
    return comparisons


def _changes(stages, counts):
    return [
        {
            "recipe": g.recipe,
            "machine": g.block,
            "at": g.anchor,
            "from": g.stations,
            "add": add,
            "resume": recover,
            "idle_positions": [m["p"] for m in g.idle[: min(recover, 12)]],
            "to": g.stations + add + recover,
        }
        for g, (recover, add) in zip(stages, counts)
        if add or recover
    ]


def _scenario(q, graph, stages, need, external, stock, index, base):
    target = Fraction(str(q.target_per_min))
    caps = graph.circulation_caps()
    finite = caps.copy()
    # Une unité vue par un bus ME et dans le poste d'amorçage ne peut financer
    # l'extension. Exclure les supports en circulation du panier à fabriquer.
    carriers = {k for loop in graph.loops for k in loop.returns}
    if carriers:
        stock = {k: v for k, v in stock.items() if k not in carriers}
    funding = stock if q.stock_only else None
    buffers = []
    for limit in q.supplies:
        key = limit.item
        if key not in need or key == q.item or graph.unit(key) != limit.unit:
            raise InvalidSupply("Apport hors chaîne ou unité incompatible.")
        total = Fraction(str(limit.per_min))
        prior = Fraction(str(limit.priority_per_min))
        free = max(Fraction(0), total - prior)
        caps[key] = free / need[key]
        finite[key] = caps[key]
        if free < need[key] * target:
            buffers.append(Fraction(limit.buffer) / (need[key] * target + prior - total))
        if q.horizon_minutes:
            finite[key] = (
                max(Fraction(), total + Fraction(limit.buffer, q.horizon_minutes) - prior)
                / need[key]
            )
    energy = None
    if all(g.eut is not None for g in stages):
        energy = sum((g.cycles * g.ticks * g.eut / 1200 for g in stages), Fraction())
    if q.max_eut is not None:
        if energy is None:
            return {"status": "unknown_power", "target_met": None, "feasible_confirmed": False}
        if energy:
            # La moyenne ne peut pas rendre possible un seul cycle trop puissant.
            ceiling = Fraction(q.max_eut) / energy
            if any(g.eut > q.max_eut for g in stages):
                ceiling = Fraction()
            caps["power"] = finite["power"] = ceiling
    current = [(0, 0)] * len(stages)
    before, limiting = _limit(stages, current, caps)
    grid = None

    def check(additions, *, existing_loads):
        nonlocal grid
        if grid is None:
            grid = power.ExtensionCheck(base)
        return grid(additions, existing_loads=existing_loads)

    comparisons = _comparisons(q, stages, caps, funding, before, check)
    # Ne pas acheter de postes pour une cadence qu'une limite commune interdit.
    goal = min([target, *finite.values()])

    def plan(rate):
        counts, gross = _size(stages, rate)
        after, next_limits = _limit(stages, counts, caps)
        horizon, _ = _limit(stages, counts, finite)
        startup = _startup(stages, counts)
        remaining = dict(Counter(stock) - startup) if startup else stock
        cost = investment_cost(index, dict(gross), remaining, base, detailed=q.detail == "detailed")
        power_check = _electricity(check, stages, counts, energy, after)
        if q.max_eut is not None:
            peak = sum(ceil(min(target, after) / g.per_station) * g.eut for g in stages)
            power_check.update(
                max_eut=q.max_eut,
                largest_cycle_eut=max(g.eut for g in stages),
                simultaneous_peak_eut=peak,
                needs_scheduling=peak > q.max_eut,
            )
            if q.horizon_minutes and horizon > after:
                temporary = sum(ceil(min(target, horizon) / g.per_station) * g.eut for g in stages)
                power_check.update(
                    horizon_peak_eut=temporary,
                    horizon_needs_scheduling=temporary > q.max_eut,
                )
        blocked = power_check["status"] == "limited"
        reached = after >= target and not blocked
        if reached and power_check.get("needs_scheduling"):
            reached = None
        result = {
            "after_per_min": None if blocked else dec(after),
            "target_met": reached,
            "feasible_confirmed": False,
            "gain_per_min": None if blocked else dec(after - before),
            "next_limits": next_limits,
            "additions": sum(gross.values()),
            "reactivations": sum(a for a, _ in counts),
            "changes": _changes(stages, counts),
            "requirements_per_min": ratios(external, after),
            "cost": cost,
            "power": power_check,
            "horizon_ceiling_per_min": dec(horizon) if q.horizon_minutes and not blocked else None,
        }
        if startup:
            missing = startup - Counter(stock)
            maximum = {"summary": 2, "normal": 8, "detailed": 16}[q.detail]
            result["startup_unconfirmed"] = dict(sorted(missing.items())[:maximum])
            result["startup_unconfirmed_count"] = len(missing)
            cost["limitations"].append(
                "Amorces déduites avant le panier. Vérifier les outils déjà équipés et les variantes."
            )
        return result, after, startup

    selected, trials = _select(stages, goal, q.max_additions, funding)
    main, after, startup = plan(selected)
    flow = min(target, after)
    cost = main["cost"]
    power_check = main["power"]
    electricity_blocked = power_check["status"] == "limited"
    shortages = [k for k, v in caps.items() if v < target]
    if selected < goal:
        shortages.append("stock_or_budget" if q.stock_only else "budget")
    if electricity_blocked:
        shortages.append("branch")
    if main["target_met"] is None:
        shortages.append("schedule_unproven")
    before_used = min(before, target)
    extra = max(0, flow - before_used)
    details = {
        **main,
        **comparisons,
        "status": "limited" if shortages else "conditional",
        "target_per_min": dec(target),
        "unit": graph.unit(q.item),
        "before_per_min": dec(before),
        "material_ceiling_per_min": dec(after),
        "sustained_confirmed": None,
        "gain_pct": dec(100 * (after - before) / before)
        if before and not electricity_blocked
        else None,
        "limits_before": limiting,
        "shortfalls": shortages,
        "startup": dict(startup),
        "extra_per_min": ratios(external, after - before),
        "all_inputs_per_min": ratios({k: v for k, v in need.items() if k != q.item}, after),
        "limits_per_min": {
            supply.item: {
                "before_priority": supply.per_min,
                "priority": supply.priority_per_min,
                "buffer": supply.buffer,
                "unit": supply.unit,
                "external": getattr(supply, "external", False),
            }
            for supply in q.supplies
        },
        "search": {
            "criterion": "fewest_new_stations",
            "family": "identical_cycles_same_tier",
            "max_additions": q.max_additions,
            "trials": trials,
            "stock_only": q.stock_only,
            "keep_tier": q.keep_tier,
            "other_tiers_searched": False,
            "lower_bound_at_target": sum(_size(stages, target)[1].values()),
        },
        "buffer_minutes_at_target": dec(min(buffers)) if buffers else None,
        "horizon_minutes": q.horizon_minutes,
        "check": "Comparer les sorties et les entrées sur une fenêtre commune, puis la marge de chaque branche.",
    }
    if q.detail == "detailed" and details["additions"] > 1:
        # La deuxième hypothèse réutilise la topologie, jamais une allocation.
        lower, _ = _select(stages, goal, details["additions"] - 1, funding)
        if _size(stages, lower)[1]:
            smaller, _, _ = plan(lower)
            smaller["cost"] = {k: smaller["cost"][k] for k in ("gross", "remaining", "partial")}
            if len(json.dumps(smaller)) > 4000:
                # Préserver le plan principal. La même demande avec le budget
                # réduit rend le détail du palier dans l'enveloppe principale.
                for field in (
                    "changes",
                    "cost",
                    "next_limits",
                    "requirements_per_min",
                    "startup_unconfirmed",
                ):
                    smaller.pop(field, None)
                smaller.update(details_limited=True, max_additions=details["additions"] - 1)
            details["fewer_stations"] = smaller
    if flow != after and not electricity_blocked:
        details["operating_point"] = {
            "per_min": dec(flow),
            "gain_per_min": dec(extra),
            "requirements_per_min": ratios(external, flow),
            "extra_per_min": ratios(external, extra),
            "average_eut": dec(energy * flow) if energy is not None else None,
        }
    if q.detail == "summary":
        for key in ("changes", "startup", "extra_per_min", "search", "all_inputs_per_min"):
            details.pop(key)
        details["cost"] = {k: cost[k] for k in ("gross", "remaining", "partial")}
    return details


def analyse(index, base, stock, q, dimension):
    """La projection de quantités de CraftTree reste séparée de la demande par minute."""
    graph = Network(index, base)
    item = q.item
    rate = getattr(q, "target_per_min", None)
    horizon = getattr(q, "horizon_minutes", None)
    evidence = {
        "target": item,
        "tps": 20,
        "unit": graph.unit(item),
        "measured_per_min": None,
        "unattributed_per_min": None,
        "consumers": graph.consumers([item], []),
        "consumers_truncated": graph.consumers_limited,
        "excluded_cycles": dict(graph.unresolved),
    }
    result = {"production_graph": evidence}
    if q.detail != "summary":
        evidence["buffers"], evidence["buffers_truncated"] = graph.buffers(item)
    if rate and getattr(q, "avoid_dimension", None) == dimension and dimension:
        result["simulation"] = {"status": "excluded_dimension", "feasible_confirmed": False}
        return result
    external_inputs = {
        s.item for s in getattr(q, "supplies", ()) if rate and getattr(s, "external", False)
    }
    if item in external_inputs:
        raise InvalidSupply("Le produit cible ne peut pas être son propre apport.")
    if external_inputs:
        evidence["external_inputs"] = sorted(external_inputs)
    try:
        stages, need, external, edges = graph.upstream(
            item, q.position, external_inputs=external_inputs
        )
    except Unresolved as exc:
        evidence["unresolved"] = str(exc)
        evidence["check"] = (
            "Relever le cycle complet en marche, ses intrants, sa durée et les sorties garanties."
        )
        if exc.alternative_item:
            evidence["alternative_item"] = exc.alternative_item
            evidence["check"] = (
                "Préciser le poste qui produit la cible."
                if exc.alternative_item == item
                else "Plusieurs sources possibles. Vérifier la desserte ou simuler un apport externe borné."
            )
        if str(exc) in ("missing_or_partial_cycle", "position_or_product") and graph.unit(item):
            if chance := graph.chance_output(item, q.position):
                evidence["chance_output"] = chance
                evidence["check"] = (
                    "Coproduit aléatoire à 20 TPS. Vérifier les sorties sur plusieurs lots. "
                    "Aucune cadence ni livraison garantie."
                )
            elif q.detail != "summary" and (
                idle := idle_candidates(index, graph, item, rate, q.position)
            ):
                evidence["idle_candidates"] = idle
                evidence["check"] = (
                    "Recettes EMI possibles au repos, sans affectation. Comparer les entrées "
                    "puis relever le cycle en marche avant tout dimensionnement."
                )
        if exc.required_seed:
            evidence["required_seed"] = exc.required_seed
            evidence["check"] = (
                "Chercher un lot complet de l'un des supports à l'entrée de son poste en marche."
            )
        if rate:
            result["simulation"] = {
                "status": str(exc),
                "target_met": None,
                "feasible_confirmed": False,
            }
        return result
    cap, limits = _limit(stages, [(0, 0)] * len(stages), graph.circulation_caps())
    carriers = {k for loop in graph.loops for k in loop.returns}
    if graph.loops:
        evidence["recycling"] = [loop.row(rate) for loop in graph.loops]
        evidence["check"] = (
            "Vérifier la variante, l'appoint, le retour de chaque lot et le délai de transport. "
            "Seule la plus grande entrée observée amorce chaque boucle."
        )
    evidence.update(
        nominal_per_min=dec(cap),
        limiting_recipes=limits,
        external_per_min=ratios(external, cap),
        stages_seen=len(stages),
        edges=edges,
        bounds=[MAX_GROUPS, MAX_EDGES],
        consumers=graph.consumers(need.keys() | carriers, stages),
        consumers_truncated=graph.consumers_limited,
        supplied_externally=sorted(external),
        unresolved_suppliers=sorted(graph.unknown_outputs.intersection(external)),
        units={k: graph.unit(k) for k in sorted(need.keys() | carriers)},
        station_coverage="observed_cycles",
        delivery_confirmed=None,
    )
    if q.position is not None:
        station = stages[-1]
        m = station.selection
        evidence["selected_station"] = {
            "position": q.position,
            "state": m.get("s"),
            "active_in_model": m in station.running,
            "nominal_per_min": dec(station.per_station),
            "sample_ms": m.get("sample_ms"),
            "scope": "same_recipe_group_for_totals",
        }
    if q.detail != "summary":
        evidence["stages"] = [g.row(stock, q.detail) for g in stages]
    if q.detail == "detailed":
        links, cut = _links(base, graph, stages)
        evidence.update(links=links, links_truncated=cut)
    if horizon and not rate:
        evidence.update(
            horizon_minutes=horizon,
            nominal_within_horizon=dec(cap * horizon),
            minimum_rate_for_quantity=dec(Fraction(q.quantity, horizon)),
        )
    if rate:
        result["simulation"] = _scenario(q, graph, stages, need, external, stock, index, base)
    return result
