"""Comparer des capacités installées, sans choisir de nouvelle recette ni allouer un stock."""

from __future__ import annotations

from collections import Counter, defaultdict
from fractions import Fraction

from .recipes import identifier, ingredients, number, outputs, parsed, quantities


def _cycle(index, rc):
    """Le natif contient déjà les parallèles. Un ID EMI seul ne permet pas de les multiplier."""
    if (
        not isinstance(rc, dict)
        or not identifier(rc.get("id"))
        or rc.get("gen")
        or not number(rc.get("du"))
        or any(
            not isinstance(rc.get(k, []), list) or len(rc.get(k, [])) > 64
            for k in ("ii", "if", "oi", "of")
        )
    ):
        return
    consumed = Counter()
    native = [*rc.get("oi", ()), *rc.get("of", ())]
    if any(
        not isinstance(pair, list)
        or len(pair) not in (2, 3)
        or not identifier(pair[0])
        or not number(pair[1])
        or len(pair) == 3
        and (type(pair[2]) not in (int, float) or not 0 <= pair[2] <= 1)
        for pair in native
    ):
        return
    if native and not rc.get("partial"):
        first = next((p for p in native if len(p) == 2 or p[2] == 1), None)
        if first is None:
            return
        for key in ("ii", "if"):
            for pair in rc.get(key, [])[:64]:
                if (
                    not isinstance(pair, list)
                    or len(pair) < 2
                    or not identifier(pair[0])
                    or not number(pair[1])
                ):
                    return
                if len(pair) > 2 and pair[2] != 1:
                    if pair[2] == 0:
                        continue
                    return
                consumed[pair[0]] += number(pair[1])
        if consumed:
            return first[0], number(first[1]), consumed, "machine"
        return
    if any(rc.get(k, 1) != 1 for k in ("par", "bp", "stp")):
        return
    line = index.by_id.get(rc["id"])
    if (
        not line
        or not (recipe := parsed(line))
        or recipe.recipe_id != rc["id"]
        or recipe.category == "gtceu:gas_collector"
    ):
        return
    products = outputs(line)
    guaranteed = [p for p in products if p["chance"] == 1 and not p.get("rounded_to_100")]
    if not guaranteed:
        return
    consumed.clear()
    catalysts = Counter()
    for part, used in ingredients(index, recipe):
        if not used:
            catalysts[part.spec] += part.quantity
            continue
        if not identifier(part.spec):
            return
        consumed[part.spec] += part.quantity
    if not consumed:
        return
    # Une partie native connue qui contredit EMI interdit le comblement des données manquantes.
    known_consumed, known_kept = Counter(), Counter()
    for pair in [*rc.get("ii", ()), *rc.get("if", ())]:
        if (
            not isinstance(pair, list)
            or len(pair) not in (2, 3)
            or not identifier(pair[0])
            or not number(pair[1])
            or len(pair) == 3
            and (type(pair[2]) not in (int, float) or pair[2] not in (0, 1))
        ):
            return
        target = known_kept if len(pair) == 3 and pair[2] == 0 else known_consumed
        target[pair[0]] += number(pair[1])
    if any(
        source[k] != n
        for source, values in ((consumed, known_consumed), (catalysts, known_kept))
        for k, n in values.items()
    ):
        return
    # Vérifier chaque coproduit déjà lu, y compris les probabilités et les doublons.
    known = Counter((p[0], p[1], p[2] if len(p) == 3 else 1) for p in native)
    declared = Counter(
        (p["item"], p["amount"], p["chance"]) for p in products if not p.get("rounded_to_100")
    )
    if known - declared:
        return
    return guaranteed[0]["item"], guaranteed[0]["amount"], consumed, "emi_exact_id"


def _active(index, observed):
    groups = defaultdict(list)
    by_output = defaultdict(set)
    fluids = set(index.fluids)
    items = set()
    for m in observed:
        rc = m.get("rc")
        if not isinstance(rc, dict) or m.get("s") != "WORKING":
            continue
        for field in ("ii", "oi", "if", "of"):
            (fluids if field.endswith("f") else items).update(quantities(rc.get(field)))
    ambiguous = fluids & items
    for m in observed:
        if m.get("s") != "WORKING" or m.get("on") == 0 or m.get("f") == 0:
            continue
        rc = m.get("rc")
        if not (cycle := _cycle(index, rc)):
            continue
        item, out, inputs, origin = cycle
        # Un poste n'est attaché qu'à son cycle courant, même si deux étapes ont le même type.
        if item in ambiguous or ambiguous.intersection(inputs):
            continue
        key = rc["id"], out, tuple(sorted(inputs.items())), number(rc["du"]), m["b"], item
        groups[key].append((m, origin))
        by_output[item].add(key)
    return groups, by_output, fluids


def _line(active, target, stock):
    groups, by_output, fluids = active
    chain = []
    seen = set()
    product = target
    amount = Fraction(1)
    raw = Counter()
    while product in by_output:
        if product in seen or len(chain) >= 10 or len(by_output[product]) != 1:
            return
        seen.add(product)
        key = next(iter(by_output[product]))
        recipe, out, inputs, ticks, block, _ = key
        stations = groups[key]
        per_station = Fraction(1200 * out, ticks) / amount
        intermediate = sum(
            quantities(m.get("fo" if product in fluids else "eo"))[product] for m, _ in stations
        )
        row = {
            "recipe": recipe,
            "machine": block,
            "stations": len(stations),
            "output": product,
            "unit": "mB" if product in fluids else "item",
            "ticks": ticks,
            "anchor": stations[0][0]["p"],
            "basis": "emi_exact_id" if any(o == "emi_exact_id" for _, o in stations) else "machine",
            "nominal_per_min": round(1200 * out * len(stations) / ticks, 5),
            "stock_seen": stock.get(product),
            "output_slots_seen": intermediate or None,
        }
        chain.append((row, per_station))
        previous = []
        for item, qty in inputs:
            ratio = amount * qty / out
            if item in by_output:
                previous.append((item, ratio))
            else:
                raw[item] += ratio
        if not previous:
            break
        if len(previous) > 1:
            same_unit = [q for q in previous if (q[0] in fluids) == (product in fluids)]
            if len(same_unit) != 1:
                return
            for other, ratio in previous:
                if other != same_unit[0][0]:
                    raw[other] += ratio
            previous = same_unit
        product, amount = previous[0]
    if len(chain) < 2:
        return
    chain.reverse()
    caps = [r["stations"] * rate for r, rate in chain]
    support = {}
    for item, q in raw.items():
        if item in seen:
            return
        if item not in by_output:
            continue
        support[item] = sum(
            Fraction(1200 * key[1] * len(groups[key]), key[3]) for key in by_output[item]
        )
    ceilings = [capacity / raw[item] for item, capacity in support.items()]
    minimum = min(caps + ceilings)
    for (row, _), cap in zip(chain, caps):
        row["target_equivalent_per_min"] = round(float(cap), 5)
    limited = [r["recipe"] for (r, _), cap in zip(chain, caps) if cap == minimum]
    best = max(
        min([c + rate if i == n else c for i, c in enumerate(caps)] + ceilings)
        for n, (_, rate) in enumerate(chain)
    )
    return {
        "target": target,
        "stages": [r for r, _ in chain],
        "nominal_per_min": round(float(minimum), 5),
        "measured_per_min": None,
        "limiting_recipes": limited,
        "support_capacity_per_min": {k: round(float(q), 5) for k, q in support.items()},
        "limiting_supplies": [k for k, q in support.items() if q / raw[k] == minimum],
        "demand_per_min": {k: round(float(q * minimum), 5) for k, q in sorted(raw.items())},
        "extra_station_gain_per_min": round(float(best - minimum), 5),
        "assumption": "20 TPS, mêmes cycles et entrées disponibles. Liaison, stocks en transit et livraison non attestés.",
    }


def installed_lines(index, observed, stock, target=None):
    """Limité aux chaînes linéaires de cycles actifs, à producteur unique par intermédiaire."""
    active = _active(index, observed)
    if target:
        return _line(active, target, stock)
    groups, by_output, fluids = active
    consumed = {item for _, _, inputs, _, _, _ in groups for item, _ in inputs}
    results = [
        line
        for product in sorted(by_output.keys() - consumed)[:128]
        if (line := _line(active, product, stock))
    ]
    results.sort(key=lambda row: (-len(row["stages"]), row["target"]))
    shared = Counter(k for line in results for k in line["demand_per_min"])
    return [
        {
            **{k: v for k, v in line.items() if k not in ("stages", "assumption")},
            "stations": [s["stations"] for s in line["stages"]],
            "shared_inputs": [k for k in line["demand_per_min"] if shared[k] > 1],
        }
        for line in results[:6]
    ]
