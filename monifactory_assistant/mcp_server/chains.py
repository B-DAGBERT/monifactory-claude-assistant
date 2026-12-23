"""Projection EMI indicative vers le planificateur Production, et dernier cycle des machines."""

from __future__ import annotations

from collections import Counter, defaultdict, deque
from fractions import Fraction

from monifactory_assistant.game.craft_tree import (
    ALWAYS_AVAILABLE,
    MAX_CANDIDATES,
    NATURAL_RESOURCES,
    CraftTree,
    Possessions,
)
from monifactory_assistant.production.planner import StockLedger, StockSource, plan
from monifactory_assistant.production.recipes import (
    Amount,
    Catalog,
    Ingredient,
    Output,
    Recipe,
    Resource,
)

from . import buffers
from .patterns import providers_for, survey_of
from .recipes import (
    RecipeIndex,
    _input_rows,
    identifier,
    ingredients,
    installed,
    installed_tools,
    machine_fit,
    machines,
    number,
    outputs,
    parsed,
    position,
    quantities,
)
from .throughput import installed_lines, unit_scope

MAX_STEPS = 64
MAX_DEPTH = 10


class _GuaranteedTree(CraftTree):
    """Réutilise le choix des branches de Discussion, en exigeant une sortie certaine."""

    def __init__(self, index, possessions, *, max_candidates=MAX_CANDIDATES):
        super().__init__(index, possessions)
        self.max_candidates = max_candidates
        self.lines = {}
        self.clipped = False
        self.expanding = False

    def solve(self, *roots):
        self.expanding = True
        try:
            super().solve(*roots)
        finally:
            self.expanding = False

    def recipes_for(self, item):
        if item not in self._parsed:
            found = []
            if self.expanding and len(self._parsed) >= 600:
                self.clipped = True
                return found
            candidates = self.index.by_output.get(item, ())
            if len(candidates) > self.max_candidates:
                self.clipped = True
            for line in candidates[: self.max_candidates]:
                recipe = parsed(line)
                if (
                    recipe is None
                    or "(100%)" in line
                    or recipe.category.endswith("_recycling")
                    or recipe.category == "gtceu:gas_collector"
                    or self.index.details.get(recipe.recipe_id, {}).get("details_incomplete")
                    or not recipe.inputs
                    or any(i.spec.endswith(":unknown_ingredient") for i in recipe.inputs)
                ):
                    continue
                if "%" not in line or any(
                    out["item"] == item and out["chance"] == 1 for out in outputs(line)
                ):
                    self.lines[recipe.recipe_id] = line
                    found.append(recipe)
            self._parsed[item] = found
        return self._parsed[item]

    def prefer(self, item, ancestors, active_ids):
        """Une branche alimentée prime sur une recette qui exige de nouveaux intermédiaires."""
        available = []
        growth = []
        for recipe in self.recipes_for(item):
            if self._consumed_members(recipe) & (ancestors | {item}):
                seed = sum(i.quantity for i in recipe.inputs if i.spec == item and i.consumed)
                if seed and not self._consumed_members(recipe).intersection(ancestors):
                    guaranteed = sum(
                        out["amount"]
                        for out in outputs(self.lines[recipe.recipe_id])
                        if out["item"] == item and out["chance"] == 1
                    )
                    if guaranteed > seed:
                        growth.append(recipe)
                continue
            coverage = []
            for part in recipe.inputs:
                if part.consumed:
                    coverage.append(
                        any(
                            self.owned.stock.get(m, 0) >= part.quantity
                            for m in self.tag_members(part.spec)[:8]
                        )
                    )
            if not any(coverage) and recipe.recipe_id not in active_ids:
                continue
            available.append(
                (
                    (
                        not all(coverage),
                        recipe.recipe_id not in active_ids,
                        -sum(coverage) / max(1, len(coverage)),
                        self.recipe_value(recipe),
                        recipe.recipe_id,
                    ),
                    recipe,
                )
            )
        if available:
            return min(available, key=lambda x: x[0])[1]
        # Le planificateur commun sait réinjecter la sortie garantie d’une
        # boucle à gain strict. Sans amorce disponible il expose un manque.
        return self.best(item, ancestors) or min(growth, key=lambda r: r.recipe_id, default=None)


def _amounts(rows):
    return [{"item": a.resource.id, "amount": a.quantity, "unit": a.resource.unit} for a in rows]


def _projection(index, tree, target, quantity, observed, *, bundle=None):
    """Aucune écriture ni attestation. Les IDs sans variante forment une hypothèse de calcul."""

    def resource(item):
        return (
            Resource("fluid", item, "mB")
            if item in index.fluids
            else Resource("item", item, "item")
        )

    active_ids = {
        rc["id"]
        for m in observed
        if m.get("s") == "WORKING"
        and isinstance(rc := m.get("rc"), dict)
        and identifier(rc.get("id"))
    }
    recipes, selected, choices, skipped = {}, {}, {}, set()
    roots = sorted(bundle) if bundle else [target]
    queue = deque((item, frozenset()) for item in roots)
    seen = set()
    if all(
        tree.owned.stock.get(key, 0) >= amount
        for key, amount in (bundle or {target: quantity}).items()
    ):
        queue.clear()
    else:
        tree.solve(*roots)
    while queue and len(seen) < MAX_STEPS:
        item, ancestors = queue.popleft()
        if item in seen or item in NATURAL_RESOURCES:
            continue
        seen.add(item)
        if len(ancestors) >= MAX_DEPTH:
            skipped.add(item)
            continue
        candidate = tree.prefer(item, ancestors, active_ids)
        if candidate is None:
            if tree.index.by_output.get(item):
                skipped.add(item)
            continue
        rid = candidate.recipe_id
        facts = index.meta(candidate)
        inputs = []
        already_equipped = installed_tools(index, candidate, observed)
        parts = list(ingredients(index, candidate))
        assigned = {}
        if any(not identifier(part.spec) for part, _ in parts):
            rows = list(
                _input_rows(index, candidate, tree.owned.stock, 1, equipped=bool(already_equipped))
            )
            if any(row.get("unit_conflict") for row in rows):
                skipped.add(item)
                continue
            # CraftTree regroupe les occurrences du même tag. Répartir les
            # variantes couvertes avant de laisser Production débiter le stock.
            assigned = {row["spec"]: row["covered"] for row in rows if not row["unconfirmed"]}
        for part, consumed in parts:
            if not consumed and already_equipped:
                continue
            if variants := assigned.get(part.spec):
                inputs.extend(
                    Ingredient((Amount(resource(key), amount),), not consumed)
                    for key, amount in variants.items()
                )
                continue
            choice = tree.pick_member(part.spec, part.quantity)
            if not identifier(choice):
                skipped.add(item)
                break
            inputs.append(Ingredient((Amount(resource(choice), part.quantity),), not consumed))
        else:
            produced = tuple(
                Output(Amount(resource(o["item"]), o["amount"]), round(o["chance"] * 100), 100)
                for o in outputs(tree.lines[rid])
            )
            compatible = tuple(
                m for m in index.machines.get(candidate.category, ()) if identifier(m)
            )
            eut = candidate.eut
            if eut is not None:
                eut *= facts.get("amps") or 1
            recipes[rid] = Recipe(
                rid,
                candidate.category,
                tuple(inputs),
                produced,
                compatible,
                candidate.duration,
                eut,
                facts.get("circuit"),
            )
            selected[rid] = candidate
            choices[resource(item)] = rid
            for part in inputs:
                queue.append((part.options[0].resource.id, ancestors | {item}))
    supply = tuple(
        Amount(resource(i), n) for i, n in tree.owned.stock.items() if identifier(i) and number(n)
    )
    if bundle:
        # Une racine privée réunit les postes dans une seule demande au planificateur.
        # La variante interne ne peut être fournie par le stock public projeté par ID.
        goal = Amount(Resource("item", "assistantia:investment", "item", "internal"), 1)
        rid = "assistantia:investment"
        while rid in recipes:
            rid += "_"
        recipes[rid] = Recipe(
            rid,
            "assistantia:investment",
            tuple(Ingredient((Amount(resource(key), bundle[key]),)) for key in roots),
            (Output(goal),),
        )
    else:
        goal = Amount(resource(target), quantity)
    conditional = plan(
        Catalog(1, tuple(recipes.values())),
        goal,
        StockLedger((StockSource("conditional", supply),)),
        recipe_choices=choices,
        max_steps=MAX_STEPS,
        max_depth=MAX_DEPTH,
    )
    return conditional, selected, skipped, bool(queue) or tree.clipped


def idle_candidates(index, graph, target, rate, location):
    """Un poste au repos peut convenir à plusieurs recettes. Aucun n'est affecté."""
    idle = [
        m
        for m in graph.members
        if m.get("s") == "IDLE"
        and not m.get("maintenance")
        and not m.get("parts_partial")
        and not m.get("rc")
        and position(m.get("p"))
        and (location is None or tuple(m["p"]) == location)
    ]
    if not idle:
        return
    # Une seule sortie, sans expansion récursive. Les recettes de recyclage
    # peuvent précéder la première voie de production dans l'index EMI.
    tree = _GuaranteedTree(
        index, Possessions({}, frozenset(m["b"] for m in idle)), max_candidates=256
    )
    stations, examples = {}, []
    budget = 32768
    for recipe in tree.recipes_for(target):
        if len(idle) > budget:
            tree.clipped = True
            break
        budget -= len(idle)
        parts = list(ingredients(index, recipe))
        # Ne pas calculer un solde net arbitraire pour un tag, un retour ou un catalyseur.
        if not parts or any(
            not identifier(p.spec) or not used or not graph.unit(p.spec) for p, used in parts
        ):
            continue
        products = outputs(tree.lines[recipe.recipe_id])
        if {p.spec for p, _ in parts}.intersection(p["item"] for p in products):
            continue
        amount = sum(p["amount"] for p in products if p["item"] == target and p["chance"] == 1)
        if not amount:
            continue
        facts = index.meta(recipe)
        matches = {}
        for m in installed(index, recipe, idle):
            fit = machine_fit(recipe, facts, m)
            if not fit["blockers"] and not fit["unknown"]:
                matches[tuple(m["p"])] = m
        if not matches:
            continue
        stations.update(matches)
        row = {"recipe": recipe.recipe_id, "idle_matches": len(matches)}
        if rate:
            consumed = Counter()
            for part, _ in parts:
                consumed[part.spec] += part.quantity
            if len(consumed) <= 6:
                row["required_per_min"] = {
                    k: round(float(Fraction(str(rate)) * v / amount), 6)
                    for k, v in sorted(consumed.items())
                }
                row["units"] = {k: graph.unit(k) for k in sorted(consumed)}
        examples.append(row)
    if stations:
        ticks = [number(m.get("active_ticks")) for m in stations.values()]
        examples.sort(key=lambda r: (-r["idle_matches"], r["recipe"]))
        return {
            "basis": "idle_emi_alternatives",
            "stations": len(stations),
            "recipes": len(examples),
            "empty_item_inputs": sum(
                m.get("ei") == [] and not m.get("items_partial") for m in stations.values()
            ),
            "active_ticks_seen": sum(n is not None for n in ticks),
            "active_ticks_zero": ticks.count(0),
            "examples": examples[:3],
            "limited": tree.clipped or len(examples) > 3,
        }


def _last_cycles(observed, target, detail, *, ambiguous=None):
    """Traçage inverse par identité de ressource. Une dépendance n'atteste pas la livraison."""
    if ambiguous is None:
        _, ambiguous = unit_scope(observed)
    producers = defaultdict(list)
    for m in observed:
        rc = m.get("rc")
        if not isinstance(rc, dict) or not identifier(rc.get("id")):
            continue
        for key in ("oi", "of"):
            for product in quantities(rc.get(key)):
                producers[product].append(m)
    result, visited, emitted = [], set(), set()
    queue = deque([(target, 0)])
    while queue and len(result) < MAX_STEPS:
        item, depth = queue.popleft()
        if depth > MAX_DEPTH or item in visited:
            continue
        visited.add(item)
        for machine in producers[item]:
            # Les coproduits d'une même opération peuvent rejoindre la cible
            # par des branches différentes. Garder les vrais postes parallèles.
            if id(machine) in emitted:
                continue
            emitted.add(id(machine))
            rc = machine["rc"]
            duration = number(rc.get("du"))
            operation = machine.get("s")
            if operation not in {"IDLE", "WORKING", "WAITING", "SUSPEND"}:
                operation = "UNKNOWN"
            products, consumed = [], []
            for field in ("oi", "of", "ii", "if"):
                stacks = rc.get(field)
                if not isinstance(stacks, list):
                    continue
                for stack in stacks[:64]:
                    if not (
                        isinstance(stack, list)
                        and len(stack) >= 2
                        and identifier(stack[0])
                        and type(stack[1]) in (int, float)
                        and 0 < stack[1] <= 2**53
                    ):
                        continue
                    chance = stack[2] if len(stack) > 2 else 1
                    if type(chance) not in (int, float) or not 0 <= chance <= 1:
                        continue
                    record = {
                        "item": stack[0],
                        "amount": stack[1],
                        "chance": chance,
                        "unit": "mB" if field.endswith("f") else "item",
                    }
                    if field.startswith("o"):
                        record["mean_per_min"] = (
                            round(1200 * chance * stack[1] / duration, 6) if duration else None
                        )
                        products.append(record)
                    else:
                        consumed.append(record)
                        if chance:
                            queue.append((stack[0], depth + 1))
            entry = {
                "basis": "last_machine_recipe",
                "machine": machine["b"],
                "position": position(machine.get("p")),
                "recipe": rc["id"],
                "state": operation,
                "ticks": duration,
                "eut": number(rc.get("eu")),
                "overclocks": number(rc.get("oc")),
                "parallel": number(rc.get("par")),
                "outputs": products,
            }
            if detail != "summary":
                for key in ("active_ticks", "sample_ms"):
                    if (value := number(machine.get(key))) is not None:
                        entry[key] = value
                entry["inputs"] = consumed
                entry["seen_inputs"], entry["seen_outputs"] = {}, {}
                for field, values in buffers.fields(machine):
                    _, side = buffers.SIDES[field]
                    if side in ("input", "output"):
                        entry[f"seen_{side}s"].update(
                            (k, n) for k, n in values if k not in ambiguous
                        )
            result.append(entry)
            if len(result) >= MAX_STEPS:
                break
    return result, bool(queue) or len(result) >= MAX_STEPS


def _stock_yields(result, stock):
    """Rendement d'une branche seule si les autres ressources sont fournies à volonté."""
    steps = {step.id: step for step in result.steps}
    supply = defaultdict(set)
    for allocation in result.allocations:
        if allocation.source_kind == "planned" and allocation.source_id != allocation.consumer:
            supply[allocation.consumer, allocation.resource].add(allocation.source_id)
    queue = deque([("target", result.target.resource, ())])
    found = []
    visits = 0
    while queue and visits < 128 and len(found) < 12:
        consumer, resource, path = queue.popleft()
        visits += 1
        if path and stock.get(resource.id):
            quantity = stock[resource.id]
            for _, required, produced in path:
                quantity = quantity // required * produced
            found.append(
                {
                    "source": resource.id,
                    "stock_seen": stock[resource.id],
                    "target_from_this_path": quantity,
                    "route": [rid for rid, _, _ in path],
                }
            )
        if len(path) >= MAX_DEPTH:
            continue
        for source in sorted(supply[consumer, resource]):
            step = steps[source]
            made = next(o.quantity for o in step.outputs if o.resource == resource) // step.batches
            for part in step.inputs:
                one = (step.recipe_id, part.quantity // step.batches, made)
                queue.append((source, part.resource, (one, *path)))
    return found


def query(
    index: RecipeIndex,
    item: str,
    quantity: int,
    stock: dict[str, int],
    base: dict,
    detail: str,
    data: dict | None = None,
) -> dict:
    if not identifier(item):
        raise ValueError("Identifiant exact du produit requis.")
    limits = [
        "Simulation par ID, à confirmer dans EMI. Variantes NBT, conditions et stocks non attestés.",
        "Débits théoriques à 20 ticks/s. Une dernière recette ne prouve ni activité continue ni acheminement.",
    ] + index.limits()
    observed = machines(base)
    survey = survey_of(data or {})
    patterns = defaultdict(list)
    if survey:
        for pattern in survey.patterns:
            for output, _ in pattern.outputs:
                patterns[output].extend(providers_for(survey, pattern))
        limits.append(
            "Associations AE2 indicatives. Les patterns ne prouvent pas le lancement d’un job."
        )
    units = unit_scope(observed, index.fluids)
    history, truncated = _last_cycles(observed, item, detail, ambiguous=units[1])
    tree = _GuaranteedTree(index, Possessions(stock, frozenset(m["b"] for m in observed)))
    result, selected, skipped, clipped = _projection(index, tree, item, quantity, observed)
    if clipped or skipped or truncated:
        limits.append(
            "Branches bornées ou écartées (boucles, sorties aléatoires ou alternatives non résolues)."
        )
    rows, diagnoses = [], []
    work = defaultdict(int)
    categories = {}
    seen_targets = Counter()
    for allocation in result.allocations:
        if allocation.source_kind == "planned":
            seen_targets[allocation.source_id, allocation.resource.id] += allocation.quantity
    for step in result.steps:
        recipe = selected[step.recipe_id]
        candidates = list(installed(index, recipe, observed))
        tooling = installed_tools(index, recipe, observed)
        facts = index.meta(recipe)
        ticks = recipe.duration
        products = _amounts(step.outputs)
        for row in products:
            rate = row["amount"] / step.duration_ticks if step.duration_ticks else None
            row.update(
                per_second=round(20 * rate, 6) if rate else None,
                per_minute=round(1200 * rate, 6) if rate else None,
                allocated=seen_targets[step.id, row["item"]],
            )
        entry = {
            "basis": "conditional_plan",
            "step": step.id,
            "recipe": recipe.recipe_id,
            "category": recipe.category,
            "batches": step.batches,
            "ticks": ticks,
            "duration_ticks": step.duration_ticks,
            "energy_eu": step.energy_eu,
            "eut": step.energy_eu // step.duration_ticks
            if step.duration_ticks and step.energy_eu is not None
            else None,
            "inputs": _amounts(step.inputs),
            "outputs": products,
            "reusable": _amounts(step.catalysts),
            "machines_seen": len(candidates),
            "already_equipped": len(tooling),
            **facts,
        }
        if detail != "summary":
            entry["dependencies"] = list(step.dependencies)
            entry["possible_coproducts"] = [
                {
                    "item": o.amount.resource.id,
                    "per_batch": o.amount.quantity,
                    "mean_total": round(
                        o.amount.quantity
                        * step.batches
                        * o.chance_numerator
                        / o.chance_denominator,
                        6,
                    ),
                }
                for o in step.probabilistic_outputs_per_batch
            ]
            if survey:
                entry["pattern_providers"] = [
                    p for out in products for p in patterns.get(out["item"], ())
                ][:8]
            entry["stations"] = [
                {
                    "machine": m["b"],
                    "position": position(m.get("p")),
                    "reusable_seen": tooling.get(tuple(m.get("p", ())), []),
                }
                for m in candidates[:12]
            ]
        rows.append(entry)
        if not candidates and recipe.category not in ALWAYS_AVAILABLE:
            diagnoses.append(
                {
                    "cause": "Machine compatible non observée",
                    "category": recipe.category,
                    "confidence": "possible",
                    "evidence": [recipe.recipe_id],
                    "check": tree.machine_status(recipe)[1],
                }
            )
        if candidates and step.duration_ticks:
            stations = tuple(
                sorted(tooling or [tuple(position(m.get("p")) or []) for m in candidates])
            )
            work[stations] += step.duration_ticks
            categories[stations] = recipe.category
    if work:
        busiest = max(work, key=lambda k: work[k] / len(k))
        load_ticks = work[busiest] / len(busiest)
        diagnoses.append(
            {
                "cause": "Charge nominale dominante parmi les postes comparables",
                "confidence": "estimated",
                "category": categories[busiest],
                "machines_seen": len(busiest),
                "nominal_seconds_per_machine": round(load_ticks / 20, 3),
                "seconds_saved_if_one_more_at_this_stage": round(
                    (load_ticks - work[busiest] / (len(busiest) + 1)) / 20, 3
                ),
                "missing_evidence": [
                    "Alimentation, concurrence, circuits, overclock et utilisation réelle."
                ],
            }
        )
    possible_yields = _stock_yields(result, stock)
    if possible_yields:
        limits.append(
            "Rendements de branches isolées, autres entrées supposées fournies. Ne pas les additionner."
        )
    observations = rows + history
    line = installed_lines(index, observed, stock, item, units=units)
    if line:
        if not observations:
            observations = [
                dict(stage, basis="installed_capacity", cycle_source=stage["basis"])
                for stage in line["stages"]
            ]
        diagnoses.insert(
            0,
            {
                "cause": "Approvisionnement potentiellement limitant"
                if line["limiting_supplies"]
                else "Capacités équilibrées"
                if len(line["limiting_recipes"]) == len(line["stages"])
                else "Étape nominalement limitante",
                "priority": "INFO" if not line["extra_station_gain_per_min"] else "P2",
                "confidence": "estimated",
                "evidence": line["limiting_recipes"] + line["limiting_supplies"],
                "gain_per_min": line["extra_station_gain_per_min"],
                "correction": "Contrôler les cadences, les stocks intermédiaires et la concurrence avant toute extension.",
            },
        )
    if not observations and stock.get(item):
        observations = [{"item": item, "basis": "stock_seen", "amount": stock[item]}]
    return {
        **({"installed_line": line} if line else {}),
        "summary": f"{quantity} × {item}. {len(rows)} étapes du plan, {len(history)} cycles natifs reliés."
        + (
            f" Chaîne active de {len(line['stages'])} étapes, plafond estimé {line['nominal_per_min']}/min."
            if line
            else ""
        ),
        "observations": observations,
        "diagnosis": diagnoses[:12],
        "limitations": limits,
        "stock_seen": stock.get(item),
        "material_plan": result.status,
        "conditional_yields": possible_yields,
        "unconfirmed": _amounts(result.missing)[:64],
        "unconfirmed_count": len(result.missing),
        "excluded": sorted(skipped)[:12],
        "issues": sorted({i.code for i in result.issues}),
        "chain_truncated": clipped or truncated or len(result.missing) > 64,
    }
