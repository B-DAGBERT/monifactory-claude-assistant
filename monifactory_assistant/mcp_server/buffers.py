"""Comparer les mêmes réservoirs sur les deux derniers scans, jamais deux trajets supposés."""

from __future__ import annotations

import json
from collections import Counter

from .activity import MAX_FRAME
from .recipes import identifier, number
from .snapshots import Source, digest

SIDES = {
    "ei": ("item", "input"),
    "eo": ("item", "output"),
    "o": ("item", "internal"),
    "fi": ("mB", "input"),
    "fo": ("mB", "output"),
    "fl": ("mB", "internal"),
}


def fields(m):
    """Un réservoir vide sans ID ne démontre aucun solde pour l'ancien fluide."""
    if m.get("parts_partial"):
        return
    for field, (unit, _) in SIDES.items():
        raw = m.get(field)
        if not isinstance(raw, list) or not raw or len(raw) > 64:
            continue
        if unit == "item" and (m.get("items_partial") or field == "o" and len(raw) >= 9):
            continue
        totals = Counter()
        for pair in raw:
            if not isinstance(pair, list) or len(pair) < 2 or number(pair[1]) is None:
                break
            if unit == "mB" and pair[:2] == ["", 0]:
                continue
            if (
                not identifier(pair[0])
                or unit == "item"
                and pair[0] in totals
                or len(pair) > 2
                and pair[2] is not None
                and number(pair[2], -1) < pair[1]
            ):
                break
            totals[pair[0]] += number(pair[1])
        else:
            if 0 < len(totals) <= 32:
                yield field, list(totals.items())


def compare(db, s, base, item, seconds, location):
    now = base["t"]
    report = {
        "observations": [],
        "summary": "Deux relevés de base compatibles sont nécessaires.",
        "flow": {
            "basis": "buffer_endpoints",
            "produced_per_min": None,
            "received_per_min": None,
            "unattributed_per_min": None,
        },
        "limitations": [
            "Soldes par tampon et unité. Scans non simultanés, aucune somme des bus et contrôleurs, aucune livraison attribuée. Un remplacement à l’identique sans témoin reste possible."
        ],
    }
    previous = db.execute(
        "SELECT t,payload FROM frames WHERE scope=? AND kind='base' AND t>=? AND t<? ORDER BY t DESC LIMIT 1",
        (s.key, s.now - seconds * 1000, now),
    ).fetchone()
    if not previous or len(previous[1]) > MAX_FRAME:
        return report
    first, payload = previous
    old = {
        tuple(p): (block, values)
        for p, block, values in json.loads(payload)
        if values.get("buffer_schema") == 1
    }
    rows = report["observations"]
    excluded = Counter()
    for machine in base["machines"]:
        pos = tuple(machine["p"])
        if location and pos != location:
            continue
        current = {
            key: dict(values)[item] for key, values in fields(machine) if item in dict(values)
        }
        if not current:
            continue
        if pos not in old:
            excluded["no_previous_view"] += 1
            continue
        block, prior = old[pos]
        epoch = number(machine.get("machine_epoch"))
        if machine["b"] != block or epoch != prior.get("machine_epoch"):
            excluded["replacement"] += 1
            continue
        start = prior.get("sample_ms", first)
        end = number(machine.get("sample_ms"), now)
        if start < s.now - seconds * 1000 or not start < end <= s.now:
            excluded["time"] += 1
            continue
        for key, amount in current.items():
            before = dict(prior.get(key, [])).get(item)
            if before is None:
                excluded["missing_amount"] += 1
                continue
            unit, side = SIDES[key]
            rows.append(
                {
                    "item": item,
                    "position": pos,
                    "machine": block,
                    "unit": unit,
                    "side": side,
                    "same_device_confirmed": True if epoch else None,
                    "sample_times_known": "sample_ms" in prior
                    and number(machine.get("sample_ms")) is not None,
                    "first_ms": start,
                    "last_ms": end,
                    "before": before,
                    "after": amount,
                    "delta": amount - before,
                    "received_per_min": None,
                    "transfer_confirmed": None,
                }
            )
    rows.sort(key=lambda r: (r["unit"], -abs(r["delta"]), r["position"], r["side"]))
    report["window"] = {"first_ms": first, "last_ms": now, "span_ms": now - first}
    report["excluded"] = dict(excluded)
    report["summary"] = (
        f"{len(rows)} variations locales comparables pour {item}. Livraison inconnue."
    )
    if rows:
        s.sources["history"] = Source(
            "history.sqlite", "HISTORICAL", first, s.now - first, digest(payload), report["window"]
        )
    return report
