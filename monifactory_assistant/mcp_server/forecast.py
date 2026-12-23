"""Soldes à régime constant et comparaison de deux fenêtres de même portée."""

from __future__ import annotations

from fractions import Fraction
from threading import Lock

from .trends import MAX_INTERVAL

HORIZONS = (15, 30, 60)
INTERVAL_MS = 60_000


def _rounded(value):
    return round(float(value), 5)


def balance(stock, rate, capacity=None):
    """Le taux signé doit être un solde. Une diminution ne prouve jamais sa destination."""
    projected = []
    for minutes in HORIZONS:
        raw = stock + rate * minutes
        amount = max(0, raw)
        if capacity is not None:
            amount = min(amount, capacity)
        projected.append(
            {
                "minutes": minutes,
                "balance": _rounded(amount),
                "unmet": _rounded(max(0, -raw)),
                "overflow": _rounded(max(0, raw - capacity)) if capacity is not None else None,
            }
        )
    return {
        "start": stock,
        "net_per_min": _rounded(rate),
        "minutes_to_empty": _rounded(stock / -rate) if rate < 0 else None,
        "minutes_to_full": _rounded((capacity - stock) / rate)
        if capacity is not None and rate > 0
        else None,
        "projections": projected,
    }


def simulate(item, scenario):
    rate = Fraction(str(scenario.received_per_min)) - Fraction(str(scenario.consumed_per_min))
    row = {
        "basis": "simulation",
        "item": item,
        "unit": scenario.unit,
        "received_per_min": scenario.received_per_min,
        "consumed_per_min": scenario.consumed_per_min,
        **balance(scenario.usable, rate, scenario.capacity),
    }
    return {
        "observations": [row],
        "summary": f"Simulation à régime constant. Solde {row['net_per_min']:+g} {row['unit']}/min."
        + (f" Épuisement en {row['minutes_to_empty']:g} min." if rate < 0 else ""),
        "limitations": [
            "Stock utilisable et flux fournis comme hypothèses. Aucune mesure sur la partie."
        ],
    }


def forecasts(rows, item, now):
    # Ne pas combiner plusieurs emplacements, les trames de base et celles du voisinage.
    seq = sorted(
        (r for r in rows if r["source"] == "monde" and "stock" in r), key=lambda r: r["observed_ms"]
    )
    if not seq:
        return []
    ids = {item} if item else set(seq[-1]["stock"])
    pairs = list(zip(seq, seq[1:]))
    if (
        len(seq) < 3
        or not 0 <= now - seq[-1]["observed_ms"] <= MAX_INTERVAL
        or any(not 0 < b["observed_ms"] - a["observed_ms"] <= MAX_INTERVAL for a, b in pairs)
    ):
        return []
    results = []
    for key in sorted(ids):
        if not all(key in r["stock"] for r in seq):
            continue
        rates = [
            Fraction(
                (b["stock"][key] - a["stock"][key]) * 60000, b["observed_ms"] - a["observed_ms"]
            )
            for a, b in pairs
        ]
        # Ne pas prolonger une inversion ou un arrêt des apports. Tolérer la gigue
        # des exports uniquement lorsque tous les intervalles sont concordants.
        span = seq[-1]["observed_ms"] - seq[0]["observed_ms"]
        delta = seq[-1]["stock"][key] - seq[0]["stock"][key]
        rate = Fraction(delta * 60000, span)
        if span < 6000 or any(abs(r - rate) > abs(rate) / 5 for r in rates):
            continue
        results.append(
            {
                "item": key,
                "basis": "net_change",
                "unit": "item",
                "samples": len(seq),
                "window_ms": [seq[0]["observed_ms"], seq[-1]["observed_ms"]],
                "received_per_min": None,
                "consumed_per_min": None,
                "usable": None,
                **balance(seq[-1]["stock"][key], rate),
            }
        )
    return sorted(
        results,
        key=lambda row: (
            row["minutes_to_empty"] is None,
            row["minutes_to_empty"] or 0,
            row["item"],
        ),
    )


def comparison(rows, profiles):
    evaluations = {}
    for source, stats in profiles.items():
        halves = stats.get("halves")
        if not halves:
            evaluations[source] = {
                "comparable": False,
                "checks": ["insufficient_samples"],
                "working_sample_delta_points": None,
                "production_delta": None,
                "cause_confirmed": None,
            }
            continue
        a, b = halves
        reasons = []
        if any(
            h["state_samples"] < 2
            or h["unobserved_ms"] > MAX_INTERVAL
            or h["state_samples"] != h["samples"]
            for h in halves
        ):
            reasons.append("coverage")
        seq = sorted((r for r in rows if r["source"] == source), key=lambda r: r["observed_ms"])
        if any(
            not 0 < y["observed_ms"] - x["observed_ms"] <= MAX_INTERVAL
            for x, y in zip(seq, seq[1:])
        ):
            reasons.append("gap")
        if stats["configuration_changes"] or any(
            len({r.get(field) for r in seq}) > 1
            for field in (
                "last_recipe",
                "machine_epoch",
                "recipe_eut",
                "ci",
                "amps",
                "capacity_eu",
                "enabled",
                "front",
                "maintenance",
                "f",
            )
        ):
            reasons.append("configuration")
        if any(
            x.get("state") == y.get("state") == "WORKING"
            and x.get("active_ticks") is not None
            and y.get("active_ticks") is not None
            and y["active_ticks"] < x["active_ticks"]
            for x, y in zip(seq, seq[1:])
        ):
            reasons.append("counter_reset")
        if any(x.get("reason") in ("output", "energy_output", "energy_full") for x in seq):
            reasons.append("output_or_demand")
        evaluations[source] = {
            "comparable": not reasons,
            "checks": reasons,
            "working_sample_delta_points": round(
                b["working_sample_pct"] - a["working_sample_pct"], 2
            )
            if not reasons
            else None,
            "production_delta": None,
            "cause_confirmed": None,
        }
    return evaluations


class Watch:
    """Suivi en mémoire du collecteur élu. Un trou annule les échéances en cours."""

    def __init__(self):
        self.lock = Lock()
        self.session = self.last = self.scheduled = None
        self.visible = {}
        self.pending = {}
        self.state = "collecting"

    def observe(self, session, t, values):
        with self.lock:
            return self._observe(session, t, values)

    def _observe(self, session, t, values):
        if self.session != session or self.last is None or not 0 < t - self.last <= MAX_INTERVAL:
            self.state = "interrupted" if self.session == session else "collecting"
            self.pending.clear()
            self.visible.clear()
            self.scheduled = t
        elif missing := self.visible.keys() - values.keys():
            # Ne pas conserver une échéance pendant une perte de vue, même
            # si le même ID réapparaît plus tard sur le même bloc.
            for due, entries in list(self.pending.items()):
                remaining = [entry for entry in entries if entry[0] not in missing]
                if remaining:
                    self.pending[due] = remaining
                else:
                    del self.pending[due]
        self.session, self.last = session, t
        self.visible = {k: self.visible.get(k, t) for k in values}
        completed = []
        for due in sorted(d for d in self.pending if d <= t):
            for key, first, minutes, expected in self.pending.pop(due):
                if self.visible.get(key) != first or t - due > MAX_INTERVAL:
                    continue
                pos, block, item = key
                completed.append(
                    {
                        "position": pos,
                        "block": block,
                        "item": item,
                        "unit": "item",
                        "minutes": minutes,
                        "predicted_ms": due - minutes * 60000,
                        "observed_ms": t,
                        "late_ms": t - due,
                        "forecast": expected,
                        "actual": values[key],
                        "error": _rounded(values[key] - expected),
                    }
                )
        return completed

    def due(self, t):
        return self.last == t and self.scheduled is not None and t - self.scheduled >= INTERVAL_MS

    def schedule(self, t, risks):
        with self.lock:
            self._schedule(t, risks)

    def _schedule(self, t, risks):
        if not self.due(t):
            return
        self.scheduled = t
        self.state = "no_projection"
        for row in risks[:64]:
            key = (tuple(row["position"]), row["block"], row["item"])
            first = self.visible.get(key)
            if first is None or first > row["window_ms"][0] or row["window_ms"][1] != t:
                continue
            for point in row["projections"]:
                minutes = point["minutes"]
                self.pending.setdefault(t + minutes * 60000, []).append(
                    (key, first, minutes, point["balance"])
                )

    def tracking(self, session, stamp, now, keys):
        """Les échéances appartiennent au seul processus qui assure la collecte."""
        with self.lock:
            if self.session != session or self.last is None:
                return {"state": "unknown_collector"}
            if now - self.last > MAX_INTERVAL:
                return {"state": "interrupted"}
            if self.last != stamp or now < self.last:
                return {"state": "awaiting_capture"}
            active = self.visible.keys() & keys
            if not active:
                return {"state": "awaiting_capture"}
            horizons = {}
            for due, entries in sorted(self.pending.items()):
                for key, first, minutes, _ in entries:
                    if key in active and self.visible[key] == first:
                        horizon = horizons.setdefault(
                            str(minutes), {"pending": 0, "next_due_ms": due}
                        )
                        horizon["pending"] += 1
            result = {"sample_ms": self.last, "next_attempt_ms": self.scheduled + INTERVAL_MS}
            if horizons:
                result.update(
                    state="pending",
                    horizons=horizons,
                    next_due_ms=min(v["next_due_ms"] for v in horizons.values()),
                )
            elif all(self.visible[k] > self.scheduled for k in active):
                result["state"] = "collecting"
            else:
                result["state"] = self.state
            return result


def scores(rows):
    results = {}
    for minutes in HORIZONS:
        checks = [row for row in rows if row["minutes"] == minutes]
        errors = [row["error"] for row in checks]
        if errors:
            empty = [r for r in checks if r["forecast"] == 0]
            results[str(minutes)] = {
                "n": len(errors),
                "mean_absolute_error": _rounded(sum(map(abs, errors)) / len(errors)),
                "mean_error": _rounded(sum(errors) / len(errors)),
                "max_absolute_error": max(map(abs, errors)),
                "predicted_empty": len(empty),
                "positive_after_predicted_empty": sum(r["actual"] > 0 for r in empty),
            }
    return results
