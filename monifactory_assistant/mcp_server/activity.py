"""Comparaisons locales. Une minute de proximité par fenêtre, aucune interpolation."""

from __future__ import annotations

import json
from datetime import datetime, timedelta

from .forecast import forecasts, scores
from .snapshots import Source, Unavailable, digest
from .trends import MAX_INTERVAL

MINUTE = 60000
DAY = 1440 * MINUTE
RETENTION = 36 * 3600000
MAX_SUMMARIES = 2 * 1024**2
MAX_MACHINES = 48
MAX_STORES = 64
MAX_SAMPLES = 40
MAX_FRAME = 1024**2
CONFIG = (
    "last_recipe",
    "recipe_eut",
    "ci",
    "amps",
    "capacity_eu",
    "enabled",
    "front",
    "maintenance",
    "f",
)


def owner(s):
    return digest((s.reader.directory, s.scope.world, s.scope.dimension, s.state["joueur"]))


def prepare(db, now):
    db.execute(
        "CREATE TABLE IF NOT EXISTS activity (owner TEXT, session TEXT, t INTEGER, payload BLOB,"
        " PRIMARY KEY(owner, session, t))"
    )
    db.execute("DELETE FROM activity WHERE t<? OR t>?", (now - RETENTION, now + 1500))


def chronological(db, s, kind, t):
    if db.execute(
        "SELECT 1 FROM frames WHERE scope=? AND kind=? AND t>? LIMIT 1", (s.key, kind, t)
    ).fetchone():
        message = "Trame antérieure à la dernière observation locale de la même source."
        s.conflicts.append(message)
        raise Unavailable(message)


def _compact(payload, location, positions=None):
    # Borne mémoire sur les projections décodées, indépendamment de la taille des scans.
    rows = json.loads(payload)
    machines = sorted(
        (
            r
            for r in rows
            if "state" in r[2]
            and (location is None or tuple(r[0]) == location)
            and (positions is None or tuple(r[0]) in positions)
        ),
        key=lambda r: (r[0], r[1]),
    )
    if positions is not None:
        return machines[:MAX_MACHINES]
    stores = sorted((r for r in rows if "stock" in r[2]), key=lambda r: (r[0], r[1]))
    return machines[: MAX_MACHINES + 1] + stores[: MAX_STORES + 1]


def recent(db, s, t, payload, seconds=60, location=None, *, positions=None):
    """La trame lue en direct remplace celle du collecteur à la même date."""
    chronological(db, s, "monde", t)
    if len(payload) > MAX_FRAME or not 0 <= s.now - t <= MAX_INTERVAL:
        return []
    frames = [(t, _compact(payload, location, positions))]
    for stamp, raw in db.execute(
        "SELECT t,payload FROM frames WHERE scope=? AND kind='monde' AND t>=? AND t<? ORDER BY t DESC LIMIT ?",
        (s.key, s.now - seconds * 1000, t, MAX_SAMPLES),
    ):
        if len(raw) > MAX_FRAME or len(frames) >= MAX_SAMPLES:
            return []
        frames.append((stamp, _compact(raw, location, positions)))
    return frames


def _window(frames):
    if len(frames) < 3:
        return {}
    end = frames[0][0]
    start = frames[-1][0]
    if end - start < MINUTE - MAX_INTERVAL or any(
        not 0 < x[0] - y[0] <= MAX_INTERVAL for x, y in zip(frames, frames[1:])
    ):
        return {}
    # Conserver uniquement les machines présentes à chaque mesure, avec la même configuration.
    states = {}
    for i, (_, rows) in enumerate(reversed(frames)):
        keep = {}
        for pos, block, v in rows:
            if "state" not in v:
                continue
            key = (tuple(pos), block)
            if i and key not in states:
                continue
            if len(keep) >= MAX_MACHINES:
                break
            signature = tuple(v.get(k) for k in CONFIG)
            epoch = v.get("machine_epoch")
            ticks = v.get("active_ticks")
            working = v["state"] == "WORKING"
            output = v.get("reason") in ("output", "energy_output", "energy_full")
            if i:
                old, identity, n, blocked, running, previous = states[key]
                if (
                    old != signature
                    or identity != epoch
                    or (
                        working
                        and running
                        and ticks is not None
                        and previous is not None
                        and ticks < previous
                    )
                ):
                    continue
            else:
                n = 0
                blocked = False
            keep[key] = (signature, epoch, n + working, blocked or output, working, ticks)
        states = keep
    return {
        key: [digest(sig), digest(epoch) if epoch else None, n, output]
        for key, (sig, epoch, n, output, _, _) in states.items()
    }


def save(db, s, frames):
    rows = _window(frames)
    if not rows:
        return False
    data = [frames[-1][0], len(frames), {digest(key): value for key, value in rows.items()}]
    payload = json.dumps(data, separators=(",", ":")).encode()
    db.execute(
        "INSERT OR IGNORE INTO activity VALUES (?,?,?,?)", (owner(s), s.key, frames[0][0], payload)
    )
    db.execute("DELETE FROM activity WHERE t<?", (s.now - RETENTION,))
    db.execute(
        """DELETE FROM activity WHERE rowid IN (SELECT id FROM (
        SELECT rowid AS id, SUM(length(payload)) OVER (ORDER BY t DESC,rowid DESC) AS bytes
        FROM activity) WHERE bytes>?)""",
        (MAX_SUMMARIES,),
    )
    return True


def _point(start, end, n, working):
    return {
        "first_ms": start,
        "last_ms": end,
        "samples": n,
        "working_sample_pct": round(100 * working / n, 2),
    }


def yesterday(db, s, frames, location=None):
    rows = _window(frames)
    if not rows:
        return []
    end = frames[0][0]
    start = frames[-1][0]
    date = datetime.fromtimestamp(end / 1000).date() - timedelta(days=1)
    pending = {digest(k): k for k in rows if location is None or k[0] == location}
    result = []
    # Une seule référence par poste. Ne pas chercher une autre fenêtre plus favorable.
    for session, stamp, payload in db.execute(
        "SELECT session,t,payload FROM activity WHERE owner=? AND t BETWEEN ? AND ? ORDER BY abs(t-?),t DESC LIMIT 96",
        (owner(s), end - DAY - 7200000, end - DAY + 7200000, end - DAY),
    ):
        if datetime.fromtimestamp(stamp / 1000).date() != date or len(payload) > MAX_FRAME:
            continue
        first, n, old = json.loads(payload)
        for key in sorted(old.keys() & pending.keys()):
            pos, block = pending.pop(key)
            before, identity, prev, blocked = old[key]
            current, epoch, work, output = rows[(pos, block)]
            same = session == s.key
            checks = []
            if current != before:
                checks.append("configuration")
            if same and identity != epoch:
                checks.append("replacement")
            if abs((stamp - first) - (end - start)) > 3000 or abs(n - len(frames)) > 1:
                checks.append("coverage")
            if blocked or output:
                checks.append("output_or_demand")
            result.append(
                {
                    "position": pos,
                    "block": block,
                    "checks": checks,
                    "comparable": not checks,
                    "same_session": same,
                    "same_device_confirmed": (identity == epoch)
                    if same and identity and epoch
                    else None,
                    "current": _point(start, end, len(frames), work),
                    "previous": _point(first, stamp, n, prev),
                    "working_sample_delta_points": round(100 * (work / len(frames) - prev / n), 2)
                    if not checks
                    else None,
                    "production_delta": None,
                    "cause_confirmed": None,
                }
            )
        if not pending:
            break
    return sorted(
        result,
        key=lambda r: (not r["comparable"], r["working_sample_delta_points"] or 0, r["position"]),
    )


def quantities(stores):
    values = {}
    for pos, value in sorted(stores.items())[:MAX_STORES]:
        for item, amount in list(value["items"].items())[:32]:
            values[(pos, value["block"], item)] = amount
    return values


def validation(db, s, visible, seconds, item, location, *, watch=None):
    current = s.frames["monde"]["t"]
    chronological(db, s, "monde", current)
    keys = {
        key
        for key in visible
        if (not location or key[0] == location) and (not item or key[2] == item)
    }
    if not keys:
        tracking = {"state": "no_visible_stock"}
    elif watch is None:
        tracking = {"state": "unknown_collector"}
    else:
        tracking = watch.tracking(s.key, current, s.now, keys)
    rows = []
    for stamp, payload in db.execute(
        "SELECT t,payload FROM frames WHERE scope=? AND kind='validation' AND t BETWEEN ? AND ? ORDER BY t DESC LIMIT 64",
        (s.key, s.now - seconds * 1000, min(s.now, current)),
    ):
        if len(payload) > MAX_FRAME:
            continue
        for row in json.loads(payload):
            pos = tuple(row["position"])
            if (pos, row["block"], row["item"]) in keys and row["observed_ms"] == stamp:
                rows.append(row)
    if rows:
        last = rows[0]["observed_ms"]
        s.sources["history"] = Source(
            "history.sqlite", "HISTORICAL", last, s.now - last, digest(rows), {"mode": "validation"}
        )
    if tracking["state"] == "pending":
        wait = (tracking["next_due_ms"] - s.now + 999) // 1000
        minutes, seconds_left = divmod(wait, 60)
        delay = f"{minutes} min {seconds_left:02d} s" if minutes else f"{seconds_left} s"
        status = (
            f"Prochain contrôle dans environ {delay} si le suivi reste continu."
            if wait > 0
            else "Échéance atteinte. Premier relevé de contrôle attendu."
        )
    else:
        status = {
            "collecting": "La collecte doit encore établir une tendance.",
            "interrupted": "Suivi interrompu. Il faut une nouvelle série continue.",
            "no_projection": "Aucune prévision de baisse programmée sur la sélection visible.",
            "no_visible_stock": "Aucun stock admissible visible pour cette sélection.",
            "unknown_collector": "Les échéances en cours ne sont pas connues de ce client.",
            "awaiting_capture": "Le collecteur et le dernier relevé doivent être synchronisés.",
        }[tracking["state"]]
    checks = (
        f"{len(rows)} vérifications"
        if len(rows) > 1
        else "1 vérification"
        if rows
        else "Aucune vérification"
    )
    return {
        "summary": f"{checks} dans la fenêtre. {status}",
        "tracking": tracking,
        "score": scores(rows) if item else None,
        "observations": rows,
        "limitations": [
            "Écart en objets, observé moins prévu. Première mesure dans les 7,5 s après échéance. Filtrer par ID pour la moyenne. Réservations et remplacement à l’identique inconnus.",
            "Fenêtres parfois superposées. Une perte de vue annule le contrôle. Un ID absent ne démontre ni stock nul ni pénurie.",
        ],
    }


def shortages(frames, now, item, *, all_draws=False):
    if len(frames) < 3:
        return [], 0
    stores = {}
    for t, rows in frames:
        for pos, block, v in rows:
            if "stock" not in v:
                continue
            key = (tuple(pos), block)
            if key not in stores and (t != frames[0][0] or len(stores) >= MAX_STORES):
                continue
            stores.setdefault(key, []).append(dict(observed_ms=t, source="monde", stock=v["stock"]))
    risks = []
    for (pos, block), seq in stores.items():
        if len(seq) != len(frames):
            continue
        for r in forecasts(seq, item, now):
            if r["minutes_to_empty"] is not None and (all_draws or r["minutes_to_empty"] <= 60):
                risks.append(dict(r, position=pos, block=block))
    return sorted(risks, key=lambda r: (r["minutes_to_empty"], r["item"], r["position"])), len(
        stores
    )


def report(s, frames, rows, mode, count=None):
    day = mode == "yesterday"
    intervals = [a[0] - b[0] for a, b in zip(frames, frames[1:])]
    gaps = sum(delta > MAX_INTERVAL for delta in intervals)
    largest = max(intervals, default=None)
    if day:
        summary = (
            f"{len(rows)} postes rapprochés d’hier. Comparaison des états observés uniquement."
            if rows
            else "Aucune paire de fenêtres datées exploitable pour hier."
        )
    else:
        summary = (
            f"{len(rows)} risques locaux à 60 min si la baisse se maintient."
            if rows
            else "Aucun épuisement chiffrable à 60 min dans ces relevés."
        )
    if gaps:
        summary += (
            f" Fenêtre interrompue par un intervalle de {largest:,} ms "
            f"au-delà du seuil de {MAX_INTERVAL:,} ms."
        ).replace(",", " ")
    if rows:
        last = frames[0][0]
        s.sources["history"] = Source(
            "history.sqlite",
            "HISTORICAL",
            last,
            s.now - last,
            digest(rows),
            {
                "first_ms": frames[-1][0],
                "samples": len(frames),
                "mode": mode,
            },
        )
    return {
        "summary": summary,
        "observations": rows,
        "window": {
            "samples": len(frames),
            "gaps": gaps,
            "largest_gap_ms": largest,
            "max_interval_ms": MAX_INTERVAL,
            "limit_reached": any(
                sum(("state" if day else "stock") in row[2] for row in entries)
                > (MAX_MACHINES if day else MAX_STORES)
                for _, entries in frames
            ),
            "first_ms": frames[-1][0] if frames else None,
            "last_ms": frames[0][0] if frames else None,
            **(
                {"yesterday_available": bool(rows), "max_machines": MAX_MACHINES}
                if day
                else {"stores_checked": count, "max_stores": MAX_STORES}
            ),
        },
        "limitations": [
            "Deux fenêtres de proximité indépendantes. La demande, la production et le maintien du même appareil entre sessions restent inconnus."
            if day
            else "Variations nettes par stockage visible, sans addition ni preuve de réservation, de consommation ou de manque global. Au plus 32 ID par stockage."
        ],
    }
