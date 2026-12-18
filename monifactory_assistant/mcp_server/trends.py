"""Échantillons ordonnés d'une même source. Pas de débit extrapolé à travers une lacune."""

from __future__ import annotations

from collections import Counter

# Le voisinage est publié toutes les 3 s environ. Les scans de base espacés de
# plusieurs minutes permettent des différences d'état, jamais une durée continue.
MAX_INTERVAL = 7500


def period(rows, start, end):
    samples = [r for r in rows if start <= r["observed_ms"] <= end]
    samples.sort(key=lambda r: r["observed_ms"])
    working = sum(r.get("state") == "WORKING" for r in samples)
    states = sum("state" in r for r in samples)
    covered = waiting = stops = changes = 0
    for a, b in zip(samples, samples[1:]):
        dt = b["observed_ms"] - a["observed_ms"]
        changes += int(
            any(
                k in a and k in b and a[k] != b[k]
                for k in ("ci", "amps", "capacity_eu", "enabled", "front")
            )
        )
        if not 0 < dt <= MAX_INTERVAL:
            continue
        covered += dt
        if a.get("state") == b.get("state") == "WAITING":
            waiting += dt
        if a.get("state") == "WORKING" and b.get("state") in ("WAITING", "SUSPEND", "IDLE"):
            stops += 1
    result = {
        "samples": len(samples),
        "state_samples": states,
        "working_samples": working,
        "working_sample_pct": round(100 * working / states, 2) if states else None,
        "estimated_wait_ms": waiting,
        "known_wait_ms": 0,
        "stops_seen": stops,
        "configuration_changes": changes,
        "unobserved_ms": max(0, end - start - covered),
    }
    if len(samples) < 2:
        return result
    dt = samples[-1]["observed_ms"] - samples[0]["observed_ms"]
    if dt <= 0:
        return result
    result["span_ms"] = dt
    levels = [r["stored_eu"] for r in samples if r.get("stored_eu") is not None]
    if len(levels) == len(samples) and not any(
        "capacity_eu" in r and r["capacity_eu"] != samples[0].get("capacity_eu") for r in samples
    ):
        delta = levels[-1] - levels[0]
        result["stored_delta_eu"] = delta
        if dt == covered:
            result["net_eu_per_second"] = round(delta * 1000 / dt, 3)
            if len(levels) >= 3 and dt >= 6000:
                if all(x > y for x, y in zip(levels, levels[1:])) and working == len(samples):
                    result["falling_while_working"] = True
                capacity = samples[0].get("capacity_eu")
                if capacity and min(levels) >= capacity * 0.98:
                    result["reserve_profile"] = "near_full_samples"
                elif max(levels) == 0:
                    result["reserve_profile"] = "empty_samples"
    for key in ("in_per_sec", "out_per_sec"):
        seen = [r[key] for r in samples if key in r]
        if seen:
            result["sample_mean_" + key] = round(sum(seen) / len(seen), 2)
    return result


def changes(rows):
    samples = sorted((r for r in rows if "stock" in r), key=lambda r: r["observed_ms"])
    if len(samples) < 2:
        return []
    first, last = samples[0], samples[-1]
    milliseconds = last["observed_ms"] - first["observed_ms"]
    if milliseconds <= 0:
        return []
    # L'absence d'une ligne, même dans un coffre familier, n'est pas un zéro.
    common = set(first["stock"])
    for r in samples[1:]:
        common.intersection_update(r["stock"])
    continuous = all(
        0 < b["observed_ms"] - a["observed_ms"] <= MAX_INTERVAL
        for a, b in zip(samples, samples[1:])
    )
    result = []
    for item in sorted(common):
        values = [r["stock"][item] for r in samples]
        diff = [b - a for a, b in zip(values, values[1:])]
        net = values[-1] - values[0]
        result.append(
            {
                "item": item,
                "first": values[0],
                "last": values[-1],
                "net": net,
                "span_ms": milliseconds,
                "samples": len(samples),
                "increases": sum(x for x in diff if x > 0),
                "decreases": -sum(x for x in diff if x < 0),
                "net_per_min": round(net * 60000 / milliseconds, 3) if continuous else None,
                "seconds_at_net_draw": round(-values[-1] * milliseconds / net / 1000, 2)
                if continuous and net < 0 and max(diff) <= 0
                else None,
            }
        )
    return result


def summarize(rows, now, seconds):
    start = now - seconds * 1000
    result = {}
    for source in ("monde", "base"):
        stream = [r for r in rows if r["source"] == source]
        if not stream:
            continue
        stats = period(stream, start, now)
        if len(stream) >= 4:
            mid = (start + now) // 2
            stats["halves"] = [period(stream, start, mid - 1), period(stream, mid, now)]
        stats["reasons"] = dict(Counter(r["reason"] for r in stream if r.get("reason")))
        result[source] = stats
    return result
