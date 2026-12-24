"""Compteurs AE2 d'une tâche. Les réserves du CPU ne font pas partie du stock libre."""

from __future__ import annotations

from collections import Counter

from .recipes import identifier, number

MAX_ENTRIES = 32


def read(raw, job):
    """Lire les cinq colonnes du format 19. Ne jamais agréger de doublon."""
    if not isinstance(raw, dict) or type(raw.get("partial")) is not bool:
        return None
    entries = raw.get("entries")
    if not isinstance(entries, list) or len(entries) > MAX_ENTRIES:
        return None
    partial = raw["partial"]
    # waiting est une seconde projection de la même valeur active, pas un second retour.
    waiting = {(r["item"], r["unit"]): r["amount"] for r in job.get("waiting", [])}
    keys = Counter(
        (row[0], row[1])
        for row in entries
        if isinstance(row, list)
        and len(row) >= 2
        and identifier(row[0])
        and row[1] in ("item", "mB")
    )
    conflicts = set()
    rows = []
    for row in entries:
        if not (
            isinstance(row, list)
            and len(row) == 5
            and identifier(row[0])
            and row[1] in ("item", "mB")
            and keys[row[0], row[1]] == 1
        ):
            partial = True
            continue
        key = (row[0], row[1])
        values = [number(v) for v in row[2:]]
        if any(n is None and v is not None or n == 2**53 for n, v in zip(values, row[2:])):
            partial = True
            continue
        stored, active, pending = values
        if key in waiting and active is not None and waiting[key] != active:
            conflicts.add(key)
            partial = True
            continue
        partial |= None in values
        if all(n is None for n in values):
            continue
        rows.append(dict(item=key[0], unit=key[1], stored=stored, active=active, pending=pending))
    if conflicts:
        job["waiting"] = [r for r in job["waiting"] if (r["item"], r["unit"]) not in conflicts]
    if set(waiting).difference(keys) or not rows:
        partial = True
    return {"entries": rows, "partial": partial, "conflict": bool(conflicts)}


def components(job):
    """Compteurs présentés séparément par clé et unité, y compris les anciens serveurs."""
    rows = {
        (r["item"], r["unit"]): dict(r) for r in job.get("crafting_status", {}).get("entries", [])
    }
    for wait in job.get("waiting", []):
        key = wait["item"], wait["unit"]
        current = rows.setdefault(key, dict(item=key[0], unit=key[1], stored=None, pending=None))
        current["active"] = wait["amount"]
        if "return_unchanged_ms" in wait:
            current["return_unchanged_ms"] = wait["return_unchanged_ms"]
    return sorted(
        rows.values(),
        key=lambda r: (
            not r.get("active"),
            -(r.get("return_unchanged_ms") or 0),
            not r.get("pending"),
            r["item"],
            r["unit"],
        ),
    )


def compact(report):
    """Garder le mode jobs paginable même sur les gros plans et les clés longues."""
    for cpu in report.get("crafting_cpus", []):
        job = cpu.get("job", {})
        status = job.get("crafting_status")
        if status is None:
            continue
        rows = status["entries"]
        counts = {k: sum(bool(r[k]) for r in rows) for k in ("stored", "active", "pending")}
        job["crafting_status"] = {
            "entries_seen": len(rows),
            "partial": status["partial"],
            "conflict": status["conflict"],
            "positive_keys": counts,
            "details": "patterns/diagnosis",
        }
