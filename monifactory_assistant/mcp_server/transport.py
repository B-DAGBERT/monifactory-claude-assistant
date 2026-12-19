"""Simulation bornée à partir des faces et covers publiées. Aucune insertion native."""

from __future__ import annotations

from collections import defaultdict, deque

from monifactory_assistant.game.base import FACES, OFFSETS, OPPOSITE

from .reasons import signal
from .recipes import identifier, number, position, routes
from .snapshots import Unavailable


def _step(p, face):
    return tuple(a + b for a, b in zip(p, OFFSETS[face]))


def _mover(c, kind):
    names = ("conveyor", "robot_arm") if kind == "item" else ("pump", "regulator")
    return any(name in c.get("i", "") for name in names)


def _rule(c, kind, item, outward):
    """False = refus démontré, None = indécidable, True = pas de veto de cette cover."""
    machine = c.get("i", "")
    if _mover(c, kind) and (c.get("on") is False or c.get("io") == ("IN" if outward else "OUT")):
        return False if c.get("man") == "DISABLED" else None
    if "shutter" in machine:
        return None
    mode = c.get("filter_mode")
    if mode and mode == ("FILTER_INSERT" if outward else "FILTER_EXTRACT"):
        return {"UNFILTERED": True, "DISABLED": False}.get(c.get("allow_flow"))
    rule = c.get("rule")
    if isinstance(rule, dict) and rule.get("kind") == kind and isinstance(rule.get("ids"), list):
        if not item or type(rule.get("blacklist")) is not bool:
            return None
        match = item in rule["ids"]
        if match and not rule.get("ignore_nbt"):
            return None
        return match != rule["blacklist"]
    if c.get("filtre") or "filter" in machine or not machine:
        return None
    return True


class Transport:
    def __init__(self, base, kind):
        self.kind = kind
        self.ports = {tuple(m["p"]): m for m in base.get("machines", [])}
        names = base.get("types_autres", [])
        for row in base.get("autres", []):
            if len(row) > 3 and position(row[:3]) and number(row[3], 99999) < len(names):
                self.ports[tuple(row[:3])] = {"b": names[row[3]]}
        for entry in base.get("me", []):
            if position(entry.get("p")):
                self.ports[tuple(entry["p"])] = entry
        self.pipes = {}
        self.covers = defaultdict(list)
        for row in base.get("tuyaux", []):
            props = base["types_tuyaux"][row[3]]
            if props.get("k") == kind[0]:
                self.pipes[tuple(row[:3])] = (
                    props,
                    row[4],
                    row[5] if len(row) > 5 else None,
                    row[6] if len(row) > 6 else None,
                )
        for entry in [*self.ports.values(), *base.get("covers_tuyaux", [])]:
            if position(entry.get("p")):
                for cover in entry.get("cv", []):
                    if cover.get("f") in FACES:
                        self.covers[tuple(entry["p"]), cover["f"]].append(cover)
        self.interruptions = {}
        self.visits = 0
        self.limited = False

    def links(self, p, item):
        for i, face in enumerate(FACES):
            q = _step(p, face)
            if q not in self.pipes and q not in self.ports:
                continue
            checks = []
            speed = []
            priority = 0
            colors = []
            for pos, bit in ((p, i), (q, i ^ 1)):
                if pos in self.pipes:
                    props, mask, blocked, paint = self.pipes[pos]
                    if not mask & (1 << bit) or blocked is not None and blocked & (1 << bit):
                        reciprocal = (
                            pos == q and p in self.pipes and bool(self.pipes[p][1] & (1 << i))
                        )
                        if reciprocal or mask & (1 << bit):
                            self.interruptions[p, q] = {
                                "from": p,
                                "to": q,
                                "face": FACES[bit],
                                "at": pos,
                                "reason": "non_reciprocal"
                                if not mask & (1 << bit)
                                else "blocked_face",
                            }
                        break
                    if paint is not None:
                        colors.append(paint)
                    if blocked is None:
                        checks.append("blocked_faces_unknown")
                    rate = props.get("r" if self.kind == "item" else "d")
                    if type(rate) in (float, int):
                        speed.append(rate * (64 if self.kind == "item" else 20))
                    if pos == q:
                        priority += number(props.get("pr"), 0)
            else:
                if len(set(colors)) > 1:
                    # Une face peinte et une face neutre peuvent rester connectées.
                    checks.append("different_paint")
                covers = [(c, True) for c in self.covers[p, face]] + [
                    (c, False) for c in self.covers[q, OPPOSITE[face]]
                ]
                output = self.ports.get(p, {}).get("so" if self.kind == "item" else "sf")
                direct = output == [face, 1]
                for c, outward in covers:
                    ok = _rule(c, self.kind, item, outward)
                    if ok is False:
                        self.interruptions[p, q] = {
                            "from": p,
                            "to": q,
                            "face": face,
                            "at": p if outward else q,
                            "reason": "cover_denied",
                            "cover": c.get("i") if identifier(c.get("i")) else None,
                        }
                        break
                    if ok is None:
                        checks.append("cover_or_filter_unknown")
                    if (
                        _mover(c, self.kind)
                        and c.get("on") is not False
                        and c.get("io") == ("OUT" if outward else "IN")
                    ):
                        direct = True
                        if number(c.get("r")) is not None:
                            speed.append(c["r"])
                    if c.get("mode"):
                        checks.append(str(c["mode"])[:40])
                else:
                    if p in self.ports and not direct:
                        if q in self.ports:
                            continue
                        if output and output != [face, 1] and not covers:
                            continue
                        checks.append("extraction_unknown")
                    yield q, checks, min(speed, default=None), priority

    def exits(self, start, item, depth):
        queue = deque([(start, [start], set(), None, 0)])
        seen = {start}
        while queue:
            p, path, issues, rate, cost = queue.popleft()
            if len(path) > depth:
                self.limited = True
                continue
            for q, checks, speed, priority in self.links(p, item):
                if q in seen:
                    continue
                seen.add(q)
                self.visits += 1
                if self.visits > 4096:
                    self.limited = True
                    return
                speed = (
                    min(x for x in (speed, rate) if x is not None)
                    if speed is not None or rate is not None
                    else None
                )
                entry = (q, path + [q], issues.union(checks), speed, cost + priority)
                if q in self.ports:
                    yield entry
                else:
                    queue.append(entry)


def query(base, start, kind, item, depth, detail, index=None):
    graph = Transport(base, kind)
    if start not in graph.pipes and start not in graph.ports:
        raise Unavailable("Point de départ non observé ou mauvais type de réseau.")
    queue = deque([(start, item, 0)])
    seen = set()
    rows = []
    limits = [
        "Trajets possibles par faces. Premier chemin par destination, pas de test d’insertion.",
        "Priorité, Round Robin, couleur, vitesse et place libre ne garantissent pas la destination.",
    ]
    while queue and len(rows) < 256 and len(seen) < 96 and graph.visits <= 4096:
        entry, resource, step = queue.popleft()
        if (entry, resource) in seen:
            continue
        seen.add((entry, resource))
        for end, path, checks, speed, cost in graph.exits(entry, resource, depth):
            machine = graph.ports[end]
            block = machine.get("b")
            if not identifier(block):
                continue
            jam = signal(machine) == "output"
            if jam:
                checks.add("output_wait")
            if kind == "fluid" and resource and machine.get("fi"):
                if not any(
                    len(f) >= 3 and f[0] in ("", resource) and f[1] < f[2] for f in machine["fi"]
                ):
                    checks.add("fluid_space_unconfirmed")
            options = routes(index, block, resource, limit=4) if resource and index else []
            row = {
                "transfer_confirmed": None,
                "received_per_min": None,
                "from": entry,
                "to": end,
                "block": block,
                "resource": resource or None,
                "step": step,
                "hops": len(path) - 1,
                "checks": sorted(checks),
                "status": "PARTIAL" if checks else "ESTIMATED",
                "ceiling_per_s": speed,
                "pipe_priority": cost,
                "unit": "mB" if kind == "fluid" else "item",
            }
            if detail == "detailed":
                row["path"] = path
                row["controls"] = [
                    {
                        "position": pos,
                        "face": face,
                        **{
                            k: c[k]
                            for k in ("i", "io", "on", "mode", "r", "filter_mode", "allow_flow")
                            if k in c
                        },
                    }
                    for a, b in zip(path, path[1:])
                    for face in FACES
                    if _step(a, face) == b
                    for pos, face in ((a, face), (b, OPPOSITE[face]))
                    for c in graph.covers.get((pos, face), ())[:6]
                    if identifier(c.get("i"))
                ][:12]
            if options:
                row["recipes"] = options if detail != "summary" else [v["recipe"] for v in options]
                if not jam and step >= 7:
                    graph.limited = True
                if not jam and step < 7:
                    for opt in options:
                        if len(opt["outputs"]) > 8:
                            graph.limited = True
                        for output in opt["outputs"][:8]:
                            if (output["item"] in index.fluids) != (kind == "fluid"):
                                continue
                            if len(queue) < 256:
                                queue.append((end, output["item"], step + 1))
                            else:
                                graph.limited = True
            rows.append(row)
            if len(rows) >= 256:
                graph.limited = True
                break
    if graph.limited or queue:
        limits.append("Parcours borné, certaines branches restent inexplorées.")
    if not rows:
        limits.append(
            "Aucune sortie accessible démontrée. Vérifier filtres, interruptions et chunks."
        )
    return {
        "summary": f"{len(rows)} étapes candidates, aucune insertion.",
        "flow": {
            "basis": "possible_routes",
            "unit": "mB" if kind == "fluid" else "item",
            "produced_per_min": None,
            "received_per_min": None,
            "accumulated_per_min": None,
            "unattributed_per_min": None,
            "visits": graph.visits,
            "bounded": bool(queue) or graph.limited,
            "check": "Relever simultanément émission et réception par ressource à chaque destination.",
        },
        "observations": rows,
        "interruptions": list(graph.interruptions.values())[:10],
        "interruptions_seen": len(graph.interruptions),
        "alternatives_at_start": sum(r["step"] == 0 for r in rows),
        "diagnosis": [
            {
                "cause": "Passage refusé sur le trajet observé",
                "confidence": "observed",
                "priority": "P2" if not rows else "INFO",
                "evidence": list(graph.interruptions.values())[:2],
                "correction": "Vérifier le sens et le filtre avant toute modification.",
                "risk": "Une ouverture peut aussi détourner des ressources.",
            }
        ]
        if graph.interruptions
        else [],
        "limitations": limits,
    }
