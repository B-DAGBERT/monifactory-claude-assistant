"""Diagnostic des commandes AE2 déjà en cours, indépendant des devis et du catalogue EMI."""

from __future__ import annotations

from collections import Counter

from . import crafting_status, job_ports, jobs
from .job_machines import inspect_routes, track

# Borner aussi le calcul avant la pagination. Les filtres CPU et composant sont appliqués en amont.
MAX_ROUTES = 64
MAX_INPUTS = 8
CHECKS = {
    "storage": "Vérifier la place et les types acceptés par le stockage ME pour ranger les restes du CPU.",
    "inactive": "Vérifier que le CPU est formé et connecté au réseau ME.",
    "suspended": "Vérifier dans Crafting Status si la suspension est volontaire.",
    "unknown": "La cible du CPU reste inconnue. Vérifier Crafting Status.",
    "advancing": "Le compteur avance. Suivre la tâche sans la relancer.",
    "components_changed": "Les compteurs des composants changent. Surveiller le prochain relevé.",
    "return_path": "Contrôler la sortie indiquée, son extraction et le retour vers la même grille ME.",
    "processing": "La recette observée produit cette clé. Vérifier la fin du cycle avant de conclure.",
    "machine_stopped": "La machine candidate a cessé de travailler pendant l’attente. Contrôler sa sortie et le retour vers le ME.",
    "pending_inputs": "Comparer les entrées du pattern avec les réserves du CPU et les retours en cours.",
    "return_wait": "Vérifier le provider candidat, la machine desservie et son chemin de retour.",
    "pending": "Vérifier les composants en attente et la disponibilité des providers dans Crafting Status.",
    "plateau": "Vérifier dans Crafting Status la prochaine étape et les retours attendus. Ne pas relancer en double.",
    "observing": "Attendre une seconde mesure de la même tâche pour vérifier sa progression.",
    "finishing": "Contrôler la fin de la tâche et la destination du produit.",
}
MACHINE_CHECKS = {
    "energy_input": "Vérifier l’alimentation EU de la machine candidate et les limites de ses câbles.",
    "output": "Contrôler la place en sortie de la machine candidate et son extraction.",
    "input": "Vérifier les entrées physiques et le transfert du provider vers la machine.",
    "disabled": "Contrôler la désactivation ou le signal redstone de la machine candidate.",
    "maintenance": "Vérifier la maintenance de la machine candidate.",
    "unformed": "Contrôler la formation du multibloc candidat.",
    "cleanroom": "Contrôler la Cleanroom de la machine candidate.",
    "circuit": "Vérifier la configuration du circuit de la machine candidate.",
    "temperature": "Vérifier la température ou les bobines de la machine candidate.",
}
CHECKS.update({"machine_" + key: msg for key, msg in MACHINE_CHECKS.items()})
CHECKS.update(job_ports.CHECKS)


def _batch(by_grid, survey, grid, row, inventory):
    """Une fabrication possible, sans choisir une variante ni déduire le plan suivi par AE2."""
    if not (row.get("pending") or row.get("active")):
        return None
    item = row["item"]
    if ("mB" if item in survey.fluids else "item") != row["unit"]:
        return None
    candidates = by_grid.get((grid, item), [])
    if len(candidates) != 1 or candidates[0].primary != item:
        return None
    pattern = candidates[0]
    required = Counter()
    ambiguous = set()
    for ids, n in pattern.inputs:
        if len(ids) != 1:
            ambiguous.update(ids)
        else:
            required[ids[0]] += n
    inputs = []
    for key, n in required.items():
        if key in ambiguous or n >= 2**53:
            continue
        unit = "mB" if key in survey.fluids else "item"
        data = inventory.get((key, unit), {})
        stored = data.get("stored")
        inputs.append(
            {
                "item": key,
                "unit": unit,
                "per_batch": n,
                "cpu_stored": stored,
                "active": data.get("active"),
                "pending": data.get("pending"),
                "gap_in_cpu": max(0, n - stored) if stored is not None else None,
            }
        )
    inputs.sort(key=lambda i: (not i["gap_in_cpu"], i["item"]))
    return {
        "candidate_only": True,
        "inputs": inputs[:MAX_INPUTS],
        "partial": bool(ambiguous or len(inputs) > MAX_INPUTS or len(inputs) != len(required)),
    }


def _clue(row):
    """Une machine voisine donne un contrôle à effectuer, jamais l'identité de l'exécutant."""
    machines = [
        m
        for p in row.get("routes", {}).get("providers", [])
        for m in p["machines"]
        if m.get("aligned")
    ]
    if row.get("active"):
        for m in machines:
            if m.get("output_amount"):
                return "return_path", m["position"]
        for m in machines:
            if m.get("recipe_output") and m.get("state") == "WORKING":
                return "processing", m["position"]
        for m in machines:
            if m.get("matches_icon") and m.get("issue") in MACHINE_CHECKS:
                return "machine_" + m["issue"], m["position"]
        for m in machines:
            if m.get("matches_icon") and m.get("recent_activity", {}).get("stopped_seen"):
                return "machine_stopped", m["position"]
    if not row.get("active") and any(
        i.get("gap_in_cpu") for i in row.get("candidate_batch", {}).get("inputs", ())
    ):
        return "pending_inputs", None
    return None, None


def _state(cpu, focus):
    job = cpu.get("job", {})
    trend = cpu.get("trend", {})
    if not cpu["active"]:
        return "inactive"
    if not cpu["busy"] and cpu.get("cant_store_items"):
        return "storage"
    if not job:
        return "unknown"
    if job.get("suspended"):
        return "suspended"
    if job.get("total") and job.get("progress") == job["total"]:
        return "finishing"
    if trend.get("same_job_confirmed"):
        if trend.get("status") == "advanced":
            return "advancing"
        if trend.get("components_changed"):
            return "components_changed"
    if focus.get("check"):
        return focus["check"]
    if trend.get("same_job_confirmed") and trend.get("plateau_ms", 0) >= jobs.PLATEAU_MS:
        return "plateau"
    if focus.get("active"):
        return "return_wait"
    if focus.get("pending"):
        return "pending"
    return "observing"


def _order(row):
    return (
        not bool(row.get("port_check")),
        not bool(row.get("active")),
        0
        if row.get("check") == "return_path"
        else 1
        if row.get("check") == "processing"
        else 2
        if row.get("check")
        else 3,
        -(row.get("return_unchanged_ms") or 0),
        not bool(row.get("pending")),
        not bool(row.get("target_only")),
    )


def _summary(cpu, rows, counts, detail):
    job = cpu.get("job", {})
    trend = cpu.get("trend", {})
    focus = rows[0] if rows else {}
    state = _state(cpu, focus)
    out = {
        "type": "cpu",
        "grid": cpu["grid"],
        "position": cpu["position"],
        "sample_ms": cpu["sample_ms"],
        "item": job.get("item"),
        "amount": job.get("amount"),
        "unit": job.get("unit"),
        "progress_percent": job.get("progress_percent"),
        "state": state,
        "next_check": CHECKS[state],
        "blocked": None,
        "delivered": None,
        "plateau_ms": trend.get("plateau_ms"),
        "components_seen": counts,
        "counts_partial": job.get("crafting_status", {}).get("partial", True),
    }
    if detail != "summary":
        out.update(
            trend=trend,
            active=cpu["active"],
            busy=cpu["busy"],
            suspended=job.get("suspended"),
            tasks_count=job.get("tasks_count"),
            cant_store_items=cpu.get("cant_store_items"),
        )
    if focus:
        out["focus"] = {
            k: focus[k]
            for k in (
                "item",
                "unit",
                "stored",
                "active",
                "pending",
                "check",
                "machine",
                "port_check",
                "return_unchanged_ms",
                "target_only",
            )
            if k in focus
        }
    return out


def _priority(row):
    if row["state"] in ("storage", "inactive", "suspended"):
        return 0
    if row["state"] in ("advancing", "components_changed", "processing", "finishing"):
        return 3
    if (row["plateau_ms"] or 0) >= jobs.PLATEAU_MS:
        return 1
    return 2


def diagnose(s, survey, report, by_grid, q, history=None):
    """Conserver un résumé par tâche, puis paginer les composants observés."""
    summaries, details = [], []
    limits = list(report["limitations"])
    component = getattr(q, "component", None)
    inspected = 0
    skipped = 0
    partial = False
    selections = []
    for cpu in report["crafting_cpus"]:
        if not cpu["busy"] and not cpu.get("cant_store_items"):
            continue
        job = cpu.get("job", {})
        status = job.get("crafting_status", {})
        partial |= bool(cpu["busy"] and status.get("partial", True))
        if status.get("conflict"):
            limits.append("Retours contradictoires pour une même clé. Compteurs concernés écartés.")
        entries = crafting_status.components(job)
        inventory = {(r["item"], r["unit"]): r for r in entries}
        rows = [r for r in entries if not component or r["item"] == component]
        if component and not rows:
            continue
        if (
            not any(r.get("active") or r.get("pending") for r in rows)
            and not component
            and job.get("unit")
            and (job["item"], job["unit"]) not in inventory
        ):
            rows.append(
                {
                    "item": job["item"],
                    "unit": job["unit"],
                    "target_only": True,
                    "stored": None,
                    "active": None,
                    "pending": None,
                }
            )
        for row in rows:
            row.update(
                type="component",
                position=cpu["position"],
                grid=cpu["grid"],
                job_item=job.get("item"),
            )
            if not (row.get("active") or row.get("pending") or row.get("target_only")):
                continue
            if inspected >= MAX_ROUTES:
                skipped += 1
                row["routes_omitted"] = True
                continue
            inspected += 1
            batch = _batch(by_grid, survey, cpu["grid"], row, inventory)
            row["routes"] = inspect_routes(s, survey, cpu, row["item"], row["unit"], batch=batch)
            if batch and row.get("pending"):
                row["candidate_batch"] = batch
        selections.append((cpu, rows, len(entries)))
    track(s, history, selections)
    if any(row.get("routes", {}).get("missing_port") for _, rows, _ in selections for row in rows):
        limits.append(
            "Face ME non confirmée pour au moins un provider. Vérifier la couverture de patterns en mode ports."
        )
    if s.conflicts:
        return {"summary": "Relevés incompatibles. Attendre une nouvelle mesure."}
    for cpu, rows, count in selections:
        for row in rows:
            check, machine = _clue(row)
            if (port_check := job_ports.clue(row)) and check != "processing":
                row["port_check"] = port_check
                check, machine = port_check["check"], None
            if check:
                row.update(check=check, next_check=CHECKS[check])
            if machine:
                row["machine"] = machine
        rows.sort(key=_order)
        cpu_row = _summary(cpu, rows, count, q.detail)
        summaries.append(cpu_row)
        if q.detail != "summary":
            details.extend(rows)
    summaries.sort(key=_priority)
    details.sort(key=_order)
    if skipped:
        limits.append("Trajets limités. Filtrer par position de CPU ou par component.")
    if partial:
        limits.append(
            "Compteurs partiels. Une ligne absente ne prouve ni un manque ni une quantité nulle."
        )
    if summaries:
        limits.append(
            "Les providers et machines sont des candidats. L’affectation, le blocage et la livraison restent à confirmer."
        )
        if q.detail == "summary":
            limits.append(
                "Utiliser le détail normal ou detailed pour lire chaque composant et ses trajets."
            )
        main = summaries[0]
        summary = f"{len(summaries)} CPU à examiner. {main['next_check']}"
    elif component:
        report["job_tracking"]["jobs_seen"] = None
        summary = "Composant non identifié dans les tâches visibles. Les compteurs peuvent être incomplets."
    elif report["job_tracking"]["cpu_coverage_complete"]:
        summary = "Aucune tâche ni difficulté de rangement observée pour cette sélection."
    else:
        summary = "Aucune tâche identifiée dans cette couverture partielle."
    findings = []
    for row in summaries:
        if _priority(row) > 1:
            continue
        observed = row["state"] in ("suspended", "storage", "inactive")
        findings.append(
            dict(
                priority="P2",
                confidence="observed" if observed else "possible",
                cause={
                    "suspended": "Suspension signalée par AE2",
                    "storage": "Rangement des restes du CPU impossible",
                    "inactive": "CPU occupé inactif",
                }.get(row["state"], "Aucune progression observée sur la fenêtre comparable"),
                evidence=[row["position"], row["item"], row["plateau_ms"]],
                correction=row["next_check"],
                risk="Vérifier la tâche avant toute relance.",
            )
        )
    return {
        "summary": summary,
        "observations": summaries + details,
        "diagnosis": findings,
        "limitations": limits,
        "job_tracking": report["job_tracking"],
        "cpus_selected": len(summaries),
        "routes_skipped": skipped,
        "counts_partial": partial if summaries else None,
    }
