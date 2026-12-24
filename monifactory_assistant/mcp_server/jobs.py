"""Relevés AE2. Une tâche observée et le devis d'une commande sont indépendants."""

from __future__ import annotations

from collections import Counter
from itertools import islice

from . import crafting_status
from .pattern_coverage import (
    FORMAT_2_SERVERS,
    MAX_GRIDS,
    grid_limit_reached,
    grid_selection,
    provider_masks,
)
from .recipes import identifier, number, position
from .snapshots import digest

MAX_CPUS = 16 * MAX_GRIDS
MAX_SAMPLES = 20
MAX_WAITING = 8
MAX_GAP_MS = 360_000
PLATEAU_MS = 60_000


def cpu_coverage(data, status):
    """Un échantillon de CPU visibles ne certifie pas la couverture de toutes les grilles."""
    return (
        not data.get("masques")
        and data.get("cpu_survey_complete", True) is True
        and cpu_samples_allowed(data, status)
    )


def cpu_samples_allowed(data, status):
    """Autoriser la comparaison des CPU vérifiés, sans déduire d'absence ailleurs."""
    grids = data.get("reseaux")
    masked = provider_masks(data)
    if (
        not isinstance(grids, list)
        or not grid_selection(data)
        or data.get("erreurs")
        or masked is None
        or status.get("cpus_partial") is not False
        or status.get("cpus_truncated") is not False
        or status.get("cpu_identity_conflict")
        or any(
            not isinstance(g, dict)
            or g.get("node_authorized") is not True
            or not isinstance(g.get("cpus"), list)
            or g.get("cpus_partial")
            for g in grids
        )
    ):
        return False
    if "version_serveur" not in data:
        return not (
            data.get("tronque") or data.get("patterns_omis") or "cpu_survey_complete" in data
        )
    if (
        data.get("erreurs") != []
        or "masques" not in data
        or any(g.get("cpus_partial") is not False for g in grids)
    ):
        return False
    version = number(data.get("version_serveur"))
    if version == 16:
        return (
            data.get("tronque") is False
            and not data.get("patterns_omis")
            and "cpu_survey_complete" not in data
        )
    # Les scripts 17 à 20 invalident leur témoin global quand ils limitent
    # les grilles ou écartent un provider avant lecture.
    # Les clusters publiés ont toutefois été contrôlés individuellement à l'envoi.
    if masked or grid_limit_reached(data):
        return True
    if version not in FORMAT_2_SERVERS or data.get("cpu_survey_complete") is not True:
        return False
    return data.get("tronque") is False or (
        data.get("tronque") is True and number(data.get("patterns_omis"), 0) > 0
    )


def waiting(raw_job):
    """Projeter les témoins typés du serveur, sans recopier de champ libre."""
    details = {}
    if type(raw_job.get("suspended")) is bool:
        details["suspended"] = raw_job["suspended"]
    count = number(raw_job.get("tasks_count"))
    if count is not None and count < 2**31:
        details["tasks_count"] = count
    if "waiting" not in raw_job and "waiting_partial" not in raw_job:
        return details
    rows = raw_job.get("waiting")
    if not isinstance(rows, list):
        return dict(details, waiting=[], waiting_partial=True)
    kept = {}
    for entry in rows[:MAX_WAITING]:
        if (
            not isinstance(entry, list)
            or len(entry) != 3
            or not identifier(entry[0])
            or not 0 < number(entry[1], 0) < 2**53
            or entry[2] not in ("item", "mB")
        ):
            continue
        key, amount, unit = entry
        if (key, unit) in kept:
            kept[key, unit] = None
        else:
            kept[key, unit] = {"item": key, "amount": int(amount), "unit": unit}
    # Sur ces versions, seules quelques clés peuvent être interrogées. Même une liste
    # vide correctement transmise n'atteste pas l'absence de retour en cours.
    return dict(details, waiting=[v for v in kept.values() if v], waiting_partial=True)


_EPISODE_LIMIT = 4
_MAX_RETURNS = crafting_status.MAX_ENTRIES + MAX_WAITING


def _visible_returns(job):
    """Les deux témoins sont déjà projetés par le lecteur, sans recopier les données natives."""
    for row in job.get("waiting", [])[:MAX_WAITING]:
        yield row, row["amount"]
    for row in job.get("crafting_status", {}).get("entries", [])[: crafting_status.MAX_ENTRIES]:
        if row.get("active"):
            yield row, row["active"]


def return_unchanged_ms(cpu, item, unit, amount):
    """Durée du suffixe comparable, pour la clé et la quantité actuellement visibles."""
    for row, n in _visible_returns(cpu.get("job", {})):
        if (row["item"], row["unit"], n) == (item, unit, amount):
            return row.get("return_unchanged_ms")
    return None


def _counters(job):
    """Aucune quantité intermédiaire persistée. L'ordre des lignes est sans portée."""
    status = job.get("crafting_status", {})
    if (
        len(status.get("entries", [])) > crafting_status.MAX_ENTRIES
        or len(job.get("waiting", [])) > MAX_WAITING
    ):
        return {}
    values = {
        (r["item"], r["unit"]): (r.get("stored"), r.get("active"), r.get("pending"))
        for r in crafting_status.components(job)
    }
    complete = (
        status.get("partial") is False
        and not status.get("conflict")
        and len(values) == len(status.get("entries", []))
        and all(None not in counters for counters in values.values())
    )
    tasks = number(job.get("tasks_count"))
    if not values and tasks is None and not complete:
        return {}
    # Une sonde partielle dont les clés ou les compteurs lisibles changent n'établit
    # aucune consommation. À couverture complète, une apparition est comparable.
    scope = (
        None
        if complete
        else sorted((k, tuple(n is not None for n in v)) for k, v in values.items())
    )
    result = {
        "view": digest((scope, tasks is not None)),
        "values": digest((sorted(values.items()), tasks)),
        "returns": sorted(digest((*k, v[1])) for k, v in values.items() if v[1]),
    }
    if complete and not result["returns"] and any(v[2] for v in values.values()):
        result["pending_only"] = True
    return result


def sample(rows):
    """Conserver les identités, le compteur final et les empreintes des mesures intermédiaires."""
    return [
        {
            **{
                k: row[k]
                for k in (
                    "grid",
                    "position",
                    "sample_ms",
                    "active",
                    "busy",
                    "grid_epoch",
                    "cpu_epoch",
                )
                if k in row
            },
            "job": {
                k: v
                for k, v in row.get("job", {}).items()
                if k in ("item", "unit", "job_epoch", "amount", "total", "progress", "elapsed_ms")
                or k == "suspended"
                and type(v) is bool
            }
            | _counters(row.get("job", {})),
        }
        for row in rows
    ]


def _valid_counters(job):
    if "suspended" in job and type(job["suspended"]) is not bool:
        return False
    if not any(k in job for k in ("returns", "view", "values", "pending_only")):
        return True  # Trame antérieure à la V3.3, aucun témoin supplémentaire.
    keys = job.get("returns")
    return (
        isinstance(keys, list)
        and len(keys) <= _MAX_RETURNS
        and type(job.get("pending_only", False)) is bool
        and not (keys and job.get("pending_only"))
        and all(
            isinstance(s, str) and len(s) == 24 and not set(s).difference("0123456789abcdef")
            for s in (job.get("view"), job.get("values"), *keys)
        )
        and len(keys) == len(set(keys))
    )


def by_position(rows, captured):
    """Une trame historique illisible coupe la série, sans sauter l'intervalle."""
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_CPUS:
        return {}
    frame = {}
    for row in rows:
        if (
            not isinstance(row, dict)
            or not (pos := position(row.get("position")))
            or tuple(pos) in frame
            or number(row.get("grid")) is None
            or not (stamp := number(row.get("sample_ms")))
            or not 0 <= captured - stamp <= 65_000
            or type(row.get("busy")) is not bool
            or type(row.get("active")) is not bool
            or not isinstance(row.get("job", {}), dict)
            or not _valid_counters(row.get("job", {}))
        ):
            return {}
        frame[tuple(pos)] = row
    return frame


def _identified(cpu):
    return all(
        number(value) and value < 2**53
        for value in (
            cpu.get("grid_epoch"),
            cpu.get("cpu_epoch"),
            cpu.get("job", {}).get("job_epoch"),
        )
    )


def _transition(old, current):
    if not all(c.get("active") and c.get("busy") and c.get("job") for c in (old, current)):
        return None
    a, b = old["job"], current["job"]
    if any(old.get(k) != current.get(k) for k in ("grid_epoch", "cpu_epoch")) or a.get(
        "job_epoch"
    ) != b.get("job_epoch"):
        return None
    confirmed = _identified(old) and _identified(current)
    if not confirmed and old["grid"] != current["grid"]:
        return None
    if a.get("unit") != b.get("unit") or not all(
        a.get(k) is not None and a[k] == b.get(k) for k in ("item", "total", "amount")
    ):
        return None
    if (
        not number(b["total"])
        or not number(b["amount"])
        or not all(
            number(job.get(k)) is not None for job in (a, b) for k in ("progress", "elapsed_ms")
        )
    ):
        return None
    span = current["sample_ms"] - old["sample_ms"]
    elapsed = b["elapsed_ms"] - a["elapsed_ms"]
    # AE2 ElapsedTimeTracker cesse de compter quand tout le travail lancé est terminé.
    # Seuls des témoins positifs aux deux extrémités justifient ce cas particulier.
    frozen = (
        confirmed
        and elapsed == 0
        and a["progress"] == b["progress"]
        and (
            a.get("suspended") is b.get("suspended") is True
            or a.get("pending_only") is b.get("pending_only") is True
        )
    )
    if (
        not 0 < span <= MAX_GAP_MS
        or not frozen
        and (elapsed <= 0 or abs(elapsed - span) > (1500 if confirmed else 0))
        or b["progress"] < a["progress"]
        or b["progress"] > b["total"]
    ):
        return None
    return span, b["progress"] - a["progress"], confirmed


def _episodes(cpu, intervals):
    """Résumer les intervalles joints, puis dater seulement les retours visibles à présent."""
    trend = cpu["trend"]
    episodes = []
    plateau = stable = 0
    changed = None
    for old, new, span, delta in reversed(intervals):
        comparable = old.get("view") == new.get("view")
        changed = old["values"] != new["values"] if comparable and "view" in old else None
        if new.get("suspended"):
            state = "suspended"
        elif old.get("suspended"):
            state = "resumed" if new.get("suspended") is False else "coverage_changed"
        elif delta:
            state = "resumed" if plateau >= PLATEAU_MS else "advanced"
        elif not comparable or ("suspended" in old) != ("suspended" in new):
            state = "coverage_changed"
        elif changed:
            state = "components_changed"
        else:
            state = "unchanged"
        plateau = plateau + span if state == "unchanged" else 0
        stable = stable + span if changed is False else 0
        if not episodes or episodes[-1]["state"] != state:
            episodes.append({"state": state, "span_ms": 0, "progress_delta": 0})
        episodes[-1]["span_ms"] += span
        episodes[-1]["progress_delta"] += delta
    trend["plateau_ms"] = plateau
    trend["episodes"] = episodes[-_EPISODE_LIMIT:]
    if len(episodes) > _EPISODE_LIMIT:
        trend["episodes_truncated"] = True
    if changed is not None:
        trend.update(components_changed=changed, components_unchanged_ms=stable)
    if intervals[0][0]["elapsed_ms"] == intervals[0][1]["elapsed_ms"]:
        trend["elapsed_frozen"] = True

    # Même clé, unité et quantité sur toutes les mesures du suffixe, hors suspension.
    visible = set(intervals[0][1].get("returns", []))
    durations = Counter()
    for old, new, span, _ in intervals:
        if not visible or old.get("suspended") or new.get("suspended"):
            break
        visible.intersection_update(old.get("returns", []))
        for token in visible:
            durations[token] += span
    for row, amount in _visible_returns(cpu["job"]):
        token = digest((row["item"], row["unit"], amount))
        if token in durations:
            row["return_unchanged_ms"] = durations[token]


def compare(report, frames, *, allow_legacy=False):
    """Parcourir les trames jointives en remontant le temps, arrêt à la première rupture."""
    for cpu in report["crafting_cpus"]:
        cpu.pop("trend", None)
        if not cpu.get("job"):
            continue
        for row, _ in _visible_returns(cpu["job"]):
            row.pop("return_unchanged_ms", None)
        previous = sample([cpu])[0]
        intervals = []
        for count, frame in enumerate(islice(frames, MAX_SAMPLES - 1), 2):
            old = frame.get(tuple(cpu["position"]))
            change = _transition(old, previous) if old else None
            if not change:
                break
            span, moved, confirmed = change
            if not confirmed and not allow_legacy:
                break
            if count == 2:
                cpu["trend"] = {
                    "status": "advanced" if moved else "unchanged_samples",
                    "span_ms": span,
                    "progress_delta": moved if confirmed else None,
                    "same_job_confirmed": True if confirmed else None,
                    "basis": "job_identity" if confirmed else "sample_values_only",
                }
            if not confirmed:
                report["limitations"].append(
                    "Valeurs CPU seulement. Tâche non identifiable, aucune continuité déduite."
                )
                break
            # Un ajout de travail peut faire reculer l'indicateur. Dans ce cas
            # la fenêtre comparable s'arrête sans supposer un nouveau job.
            trend = cpu["trend"]
            duration = cpu["sample_ms"] - old["sample_ms"]
            delta = cpu["job"]["progress"] - old["job"]["progress"]
            trend.update(samples=count, window_ms=duration, window_progress_delta=delta)
            if count == 2 or not delta:
                trend["unchanged_ms"] = 0 if delta else duration
            intervals.append((old["job"], previous["job"], span, moved))
            previous = old
        if not intervals:
            continue
        _episodes(cpu, intervals)
        unchanged = cpu["trend"]["plateau_ms"]
        job = cpu["job"]
        if unchanged >= PLATEAU_MS and job["progress"] < job["total"] and not job.get("suspended"):
            report["diagnosis"].append(
                {
                    "cause": "Progression CPU identique sur plusieurs relevés",
                    "priority": "P2",
                    "confidence": "possible",
                    "evidence": [cpu["position"], job["item"], unchanged],
                    "correction": "Contrôler les entrées, la machine desservie et le retour du produit.",
                    "risk": "Une attente volontaire est possible. Éviter de relancer en double.",
                }
            )


def _providers(survey, requests):
    """La recette visible de la même grille est seulement une piste de contrôle."""
    from .patterns import providers_for

    wanted = {item for _, item, _ in requests}
    for pattern in survey.patterns:
        for item, _ in pattern.outputs:
            if item not in wanted:
                continue
            unit = "mB" if item in survey.fluids else "item"
            for provider in providers_for(survey, pattern):
                locations = requests.get((provider["grid"], item, unit))
                pos = provider["position"]
                if locations is not None and pos and pos not in locations and len(locations) < 4:
                    locations.append(pos)


def annotate_jobs(report, data, survey=None):
    if "crafting_cpus" not in report:
        return
    coverage = cpu_coverage(data, report)
    states = Counter()
    requests = {}
    for cpu in report["crafting_cpus"]:
        job = cpu.get("job")
        if cpu.get("cant_store_items") and cpu["active"] and not job:
            states["storage"] += 1
            cpu["next_check"] = "Contrôler le rangement des restes du CPU dans le réseau ME."
        if not cpu["busy"] or not job:
            continue
        states["seen"] += 1
        if _identified(cpu):
            states["identified"] += 1
        if job.get("suspended"):
            states["suspended"] += 1
        total, progress = job.get("total"), job.get("progress")
        if total and progress is not None and progress <= total:
            job["progress_percent"] = round(100 * progress / total, 8)
            job["progress_basis"] = "fixed_scale" if total == 2**31 - 1 else "internal_work"
        trend = cpu.get("trend", {})
        if trend.get("same_job_confirmed"):
            states[trend["status"]] += 1
        has_returns = any(_visible_returns(job))
        if not cpu["active"]:
            cpu["next_check"] = "Vérifier que le CPU est actif et relié au réseau."
        elif job.get("suspended"):
            cpu["next_check"] = "Vérifier si la suspension de cette tâche est volontaire."
        elif (
            trend.get("plateau_ms", 0) >= PLATEAU_MS
            and total
            and progress is not None
            and progress < total
        ):
            cpu["next_check"] = (
                "Contrôler les entrées, la machine desservie et le retour du produit."
            )
        elif has_returns:
            cpu["next_check"] = "Suivre les retours attendus sur cette grille."
        if has_returns:
            states["waiting"] += 1
            for entry in job.get("waiting", []):
                key = (cpu["grid"], entry["item"], entry["unit"])
                entry["candidate_providers"] = requests.setdefault(key, [])
    if requests:
        if survey is None:
            from .patterns import survey_of

            survey = survey_of(data)
        if survey is not None:
            _providers(survey, requests)
    report["job_tracking"] = {
        "cpu_coverage_complete": coverage,
        "jobs_seen": states["seen"] if states["seen"] or coverage else None,
        "identified": states["identified"],
        "advanced": states["advanced"],
        "unchanged": states["unchanged_samples"],
        "suspended": states["suspended"],
        "storage_issues": states["storage"],
        "waiting": states["waiting"] or None,
        "delivered": None,
    }


def only(report):
    """Les CPU sont ici les lignes paginées, sans les dupliquer dans les métadonnées."""
    if "job_tracking" not in report:
        return report
    tracking = report["job_tracking"]
    summary = (
        f"{tracking['jobs_seen']} tâche(s) visible(s) pour cette recherche."
        if tracking["jobs_seen"] is not None
        else "Aucune tâche identifiée dans cette couverture partielle."
    )
    if tracking["suspended"]:
        summary += f" Suspension signalée pour {tracking['suspended']} tâche(s)."
    if tracking["storage_issues"]:
        summary += f" Rangement des restes à vérifier sur {tracking['storage_issues']} CPU."
    if tracking["waiting"]:
        summary += f" Retours attendus sur {tracking['waiting']} tâche(s)."
    if tracking["advanced"] or tracking["unchanged"]:
        summary += (
            f" Progression sur {tracking['advanced']}, compteur stable sur {tracking['unchanged']}."
        )
    elif tracking["jobs_seen"]:
        summary += " Aucune évolution comparable. Relever à nouveau la même tâche."
    return {
        **{
            k: v
            for k, v in report.items()
            if k.startswith("cpu") or k in ("busy_seen", "job_tracking", "diagnosis")
        },
        "summary": summary,
        "observations": report["crafting_cpus"],
        "limitations": [
            "Travail interne du CPU. Le pourcentage ne mesure ni les unités livrées ni le temps restant.",
            "Les retours visibles et leurs providers candidats n'établissent ni panne ni attribution.",
            *report.get("limitations", []),
        ],
    }
