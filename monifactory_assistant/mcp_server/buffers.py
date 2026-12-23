"""Comparer la dernière série commune de tampons GT sans inventer de trajet."""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from dataclasses import dataclass, replace

from .activity import MAX_FRAME
from .ports import PORT
from .recipes import identifier, number, position
from .snapshots import MAX_ROWS, WINDOW, Source, digest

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


# À 3 min entre scans, une heure donne au plus 21 dates régulières.
# Les demandes manuelles peuvent densifier la série. La plus récente est prioritaire.
MAX_SCANS = 24
MAX_BYTES = 8 * MAX_FRAME
MAX_SKEW_MS = 15_000


@dataclass(frozen=True, slots=True)
class _Sample:
    block: str
    epoch: int | None
    ms: int
    dated: bool
    amount: int
    aggregate: bool
    duplicate_epoch: bool = False


def _projection(records, item, stamp, location, *, archived=False):
    """Sélectionner un ID, sans additionner deux vues d'une même réserve."""
    points = {}
    seen = set()
    epochs = Counter()
    for pos, block, m in records:
        coords = position(pos)
        if not coords or not identifier(block) or not isinstance(m, dict):
            raise ValueError
        pos = tuple(coords)
        if pos in seen:
            raise ValueError
        seen.add(pos)
        epoch = number(m.get("machine_epoch"))
        if epoch and epoch < 2**53:
            epochs[epoch] += 1
        else:
            epoch = None
        if location and pos != location or archived and number(m.get("buffer_schema")) != 1:
            continue
        ms = number(m.get("sample_ms"))
        if m.get("sample_ms") is not None and (not ms or not 0 <= stamp - ms <= 65_000):
            raise ValueError
        # Un contrôleur peut refléter les hatches et bus, y compris les pièces
        # partagées. Au même poste, les vues interne et entrée/sortie peuvent
        # aussi désigner le même tampon. Ne les garder qu'en détail.
        controller = "f" in m or "parts" in m
        values = {k: n for k, entries in fields(m) for obj, n in entries if obj == item}
        for key, amount in values.items():
            aliases = ("fi", "fo", "fl") if key.startswith("f") else ("ei", "eo", "o")
            duplicate = aliases[-1] in values and any(k in values for k in aliases[:2])
            points[pos, key] = _Sample(
                block, epoch, ms or stamp, ms is not None, amount, not controller and not duplicate
            )
    duplicates = {n for n, count in epochs.items() if count > 1}
    if duplicates:
        for key, sample in points.items():
            if sample.epoch in duplicates:
                points[key] = replace(sample, duplicate_epoch=True)
    return points


def _incompatible(older, newer, floor, now):
    if older is None:
        return "missing_amount"
    if older.block != newer.block or older.epoch != newer.epoch:
        return "replacement"
    if older.duplicate_epoch or newer.duplicate_epoch:
        return "duplicate_identity"
    if older.ms < floor or not older.ms < newer.ms <= now:
        return "time"
    if newer.ms - older.ms > WINDOW["base"]:
        return "gap"
    return None


def _rows(item, frames):
    last = frames[0]
    rows = []
    for (pos, field), latest in last.items():
        samples = [f[pos, field] for f in reversed(frames)]
        first = samples[0]
        dated = all(x.dated for x in samples)
        verified = bool(latest.epoch and dated and all(x.aggregate for x in samples))
        amounts = [x.amount for x in samples]
        delta = latest.amount - first.amount
        # Pour chaque intervalle, une hausse exige au moins cette entrée.
        # Une hausse suivie d'une baisse ne disparaît pas dans le solde final.
        added = sum(max(0, b - a) for a, b in zip(amounts, amounts[1:]))
        unit, side = SIDES[field]
        if (
            side == "internal"
            and (match := PORT.fullmatch(latest.block))
            and (match.group(2) == "bus") == (unit == "item")
        ):
            side = match.group(1)
        rows.append(
            {
                "item": item,
                "position": pos,
                "machine": latest.block,
                "unit": unit,
                "side": side,
                "field": field,
                "same_device_confirmed": True if latest.epoch else None,
                "sample_times_known": dated,
                "first_ms": first.ms,
                "last_ms": latest.ms,
                "before": first.amount,
                "after": latest.amount,
                "delta": delta,
                "last_delta": latest.amount - amounts[-2],
                "min_in": added if verified else None,
                "min_out": added - delta if verified else None,
                "net_per_min": round(delta * 60_000 / (latest.ms - first.ms), 6)
                if verified
                else None,
                "grouped": verified,
                "received_per_min": None,
                "transfer_confirmed": None,
            }
        )
    return sorted(
        rows, key=lambda r: (r["unit"], -abs(r["delta"]), r["position"], r["side"], r["field"])
    )


def _group(report, frames):
    """Comparer des bornes locales sur une même série, sans les apparier comme un flux."""
    rows = report["observations"]
    flow = report["flow"]
    groups = defaultdict(Counter)
    valid = [r for r in rows if r["grouped"]]
    flow["local_only"] = len(rows) - len(valid)
    flow["partial"] |= bool(flow["local_only"])
    if not valid:
        return
    keys = [(r["position"], r["field"]) for r in valid]
    dates = []
    for frame in reversed(frames):
        samples = [frame[k].ms for k in keys]
        dates.append((min(samples), max(samples)))
    skew = max(end - start for start, end in dates)
    report["window"]["sample_skew_ms"] = skew
    if skew > MAX_SKEW_MS or any(before[1] >= after[0] for before, after in zip(dates, dates[1:])):
        flow.update(local_only=len(rows), partial=True)
        for row in rows:
            row["grouped"] = False
        report["excluded"]["skew"] = len(valid)
        return
    # Le premier couple de signes opposés donne des points à vérifier,
    # jamais une preuve qu'ils sont reliés. Respecter l'unité et le sens.
    outlets = defaultdict(list)
    for row in valid:
        unit, side = row["unit"], row["side"]
        group = groups[unit, side]
        group["buffers"] += 1
        for key in ("delta", "last_delta", "min_in", "min_out"):
            group[key] += row[key]
        if side == "output" and row["last_delta"] > 0:
            outlets[unit].append(row)
    flow["groups"] = [dict(unit=u, side=k, **values) for (u, k), values in sorted(groups.items())]
    for candidates in outlets.values():
        candidates.sort(key=lambda x: -x["last_delta"])
    inputs = (r for r in valid if r["side"] == "input" and r["last_delta"] < 0)
    for row in sorted(inputs, key=lambda x: (x["unit"], x["last_delta"])):
        outlet = next((x for x in outlets[row["unit"]] if x["position"] != row["position"]), None)
        if outlet:
            flow["check"] = {
                "output": outlet["position"],
                "output_delta": outlet["last_delta"],
                "input": row["position"],
                "input_delta": row["last_delta"],
                "unit": row["unit"],
                "confidence": "possible",
                "action": "Sur la dernière paire, sortie en hausse et entrée en baisse. Vérifier la desserte, les faces, les filtres et la demande.",
            }
            break


def compare(db, s, base, item, seconds, location):
    now = base["t"]
    floor = s.now - seconds * 1000
    flow = {
        "basis": "buffer_endpoints",
        "item": item,
        "produced_per_min": None,
        "consumed_per_min": None,
        "received_per_min": None,
        "unattributed_per_min": None,
        "groups": [],
        "partial": any(base.get(k) for k in ("incomplets", "non_charges", "erreurs", "masques")),
    }
    window = {
        "requested_ms": seconds * 1000,
        "first_ms": now,
        "last_ms": now,
        "span_ms": 0,
        "samples": 1,
        "max_gap_ms": 0,
    }
    report = {
        "observations": [],
        "summary": "Deux relevés de base compatibles sont nécessaires.",
        "flow": flow,
        "window": window,
        "limitations": [
            "Soldes locaux. min_in et min_out bornent les ajouts et retraits observables par tampon. Origine et destination inconnues. Aucune livraison attribuée.",
            "Échantillons décalés. Aucun cumul entre côtés, contrôleurs et pièces. Un remplacement à l’identique sans témoin reste possible.",
        ],
    }
    frames = [_projection(((m["p"], m["b"], m) for m in base["machines"]), item, now, location)]
    excluded = Counter()
    revisions = []
    size = 0
    cursor = db.execute(
        "SELECT t,payload FROM frames WHERE scope=? AND kind='base' AND t>=? AND t<? ORDER BY t DESC LIMIT ?",
        (s.key, floor, now, MAX_SCANS),
    )
    for stamp, raw in cursor:
        if not isinstance(raw, bytes) or not number(stamp):
            window["break_reason"] = "incomplete"
            break
        gap = window["first_ms"] - stamp
        size += len(raw)
        if len(frames) >= MAX_SCANS or len(raw) > MAX_FRAME or size > MAX_BYTES:
            window["break_reason"] = "limit"
            break
        if gap > WINDOW["base"]:
            window["break_reason"] = "gap"
            break
        try:
            records = json.loads(raw)
            if not isinstance(records, list) or not records or len(records) > MAX_ROWS["machines"]:
                raise ValueError
            prior = _projection(records, item, stamp, location, archived=True)
        except (ValueError, TypeError, RecursionError):
            window["break_reason"] = "incomplete"
            break
        # Figer le périmètre sur la dernière paire. Ne pas éliminer une
        # machine pour allonger artificiellement la série commune.
        if len(frames) == 1:
            live = {
                tuple(m["p"]): (m["b"], number(m.get("machine_epoch"))) for m in base["machines"]
            }
            for key in prior.keys() - frames[0].keys():
                sample = prior[key]
                if sample.epoch and live.get(key[0]) == (sample.block, sample.epoch):
                    excluded["missing_current"] += 1
        keep = {}
        for key, current in frames[-1].items():
            reason = _incompatible(prior.get(key), current, floor, s.now)
            if reason:
                if len(frames) > 1:
                    window["break_reason"] = reason
                    break
                excluded[reason] += 1
            else:
                keep[key] = prior[key]
        if "break_reason" in window:
            break
        if not keep:
            window["break_reason"] = "no_comparable_buffers"
            break
        if len(frames) == 1:
            frames[0] = {k: frames[0][k] for k in keep}
        frames.append(keep)
        window.update(
            first_ms=stamp,
            span_ms=now - stamp,
            samples=len(frames),
            max_gap_ms=max(gap, window["max_gap_ms"]),
        )
        revisions.append((stamp, digest(raw)))
    report["excluded"] = dict(excluded)
    flow["partial"] |= bool(excluded or "break_reason" in window or len(frames) < 2)
    if len(frames) > 1:
        rows = report["observations"] = _rows(item, frames)
        _group(report, frames)
        count = "1 tampon comparable" if len(rows) == 1 else f"{len(rows)} tampons comparables"
        report["summary"] = f"{count} pour {item} sur {len(frames)} scans. Livraison inconnue."
        if check := flow.get("check"):
            report["summary"] += (
                f" Vérifier si la sortie {check['output']} en hausse"
                f" doit desservir l’entrée {check['input']} en baisse."
            )
        first = window["first_ms"]
        s.sources["history"] = Source(
            "history.sqlite", "HISTORICAL", first, s.now - first, digest(revisions), window
        )
    flow["coverage"] = "partial" if flow["partial"] else "observed"
    return report
