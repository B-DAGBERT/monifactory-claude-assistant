"""Coût matériel d'un ensemble de postes, sur un seul registre du planificateur."""

from __future__ import annotations

from collections import Counter

from monifactory_assistant.game.craft_tree import Possessions

from .chains import MAX_STEPS, _amounts, _GuaranteedTree, _projection
from .recipes import RecipeIndex, identifier, machines, number


def investment_cost(
    index: RecipeIndex,
    machines_needed: dict[str, int],
    available: dict[str, int],
    base: dict,
    *,
    detailed: bool = False,
) -> dict:
    """Les quantités couvrent une hypothèse par ID et ne réservent rien dans le jeu."""
    if any(not identifier(k) or number(v) is None for k, v in machines_needed.items()):
        raise ValueError("Identifiant ou nombre de postes invalide.")
    gross = {k: int(v) for k, v in sorted(machines_needed.items()) if v}
    report = {
        "gross": gross,
        "covered": {},
        "remaining": gross,
        "materials": [],
        "unconfirmed": [],
        "steps": [],
        "partial": bool(gross),
        "limitations": [],
    }
    if not gross:
        return report
    limits = report["limitations"]
    limits.append("Coût indicatif par ID, hors pose, câblage et droits de transfert.")
    if not index or len(gross) >= MAX_STEPS or index.fluids.intersection(gross):
        limits.append("Catalogue absent, budget de postes dépassé ou unité de poste ambiguë.")
        report["unconfirmed"] = [
            {"item": key, "amount": amount, "unit": "item"} for key, amount in gross.items()
        ]
        return report

    observed = machines(base)
    tree = _GuaranteedTree(index, Possessions(available, frozenset(m["b"] for m in observed)))
    result, selected, skipped, clipped = _projection(index, tree, None, 1, observed, bundle=gross)
    # La racine synthétique est le seul pas absent des recettes choisies dans EMI.
    root = next(step for step in result.steps if step.recipe_id not in selected)
    covered, materials = Counter(), Counter()
    for allocation in result.allocations:
        if allocation.source_kind != "physical":
            continue
        if allocation.consumer == root.id:
            covered[allocation.resource.id] += allocation.quantity
        else:
            materials[allocation.resource] += allocation.quantity
    for missing in result.missing:
        materials[missing.resource] += missing.quantity
    if clipped or skipped:
        limits.append("Projection bornée ou branche sans variante garantie. Vérifier les manques.")
    steps = [
        {"recipe": step.recipe_id, "batches": step.batches}
        for step in result.steps
        if step.id != root.id
    ]
    report.update(
        covered=dict(covered),
        remaining=dict(Counter(gross) - covered),
        materials=[
            {"item": resource.id, "amount": amount, "unit": resource.unit}
            for resource, amount in sorted(materials.items())
        ],
        unconfirmed=_amounts(result.missing),
        steps=steps,
        partial=result.status != "complete" or clipped,
    )
    for key in ("materials", "steps", "unconfirmed"):
        count = len(report[key])
        report[key + "_count"] = count
        if not detailed and count > 12:
            report[key] = report[key][:12]
            report["details_limited"] = True
    if report.get("details_limited"):
        limits.append("Douze exemples par liste. Demander detailed pour les lignes suivantes.")
    return report


def first_project(index, target, available, base):
    """Le projet inclut sa coque éventuelle et tous ses circuits dans le même panier."""
    from . import recipes

    project = {
        "target": target,
        "quantity": 1,
        "first_craft_confirmed": None,
        "sustained_confirmed": None,
        "status": "unknown_recipe",
        "gap_count": None,
        "selected_recipe": None,
        "basis": "Une unité, une allocation commune sur la route retenue. Pose, puissance et droits à vérifier.",
    }
    if target not in index.by_output or target in index.fluids:
        return project
    cost = investment_cost(index, {target: 1}, available, base, detailed=True)
    by_recipe = {
        r["recipe"]: r
        for r in recipes.query(index, target, 1, "stock", available, base, "normal")["observations"]
    }
    route = next((by_recipe[r["recipe"]] for r in cost["steps"] if r["recipe"] in by_recipe), None)
    project.update(
        status="observed_target"
        if cost["covered"].get(target)
        else "partial"
        if cost["partial"] or not route
        else "conditional_plan",
        covered=cost["covered"],
        remaining=cost["remaining"],
        gap_count=len(cost["unconfirmed"]),
        gaps=cost["unconfirmed"],
        steps=cost["steps_count"],
        cost_limited=len(cost["unconfirmed"]) > 8,
    )
    if route:
        project.update(
            selected_recipe=route["recipe"],
            station=route.get("best_machine"),
            station_tier=route.get("required_tier"),
            direct_readiness=route["readiness"],
            direct_inputs=[
                {
                    "spec": r["spec"],
                    "amount": r["quantity"],
                    "unit": None if r.get("unit_conflict") else r.get("unit", "item"),
                }
                for r in route.get("inputs", [])[:12]
            ],
            direct_inputs_count=len(route.get("inputs", [])),
        )
    return project
