"""Anomalies du graphe GregTech, y compris les faces qui ne constituent pas une arête."""

from __future__ import annotations

from collections import defaultdict
from typing import TYPE_CHECKING

from monifactory_assistant.game.base import FACES

from .multiblocks import number
from .reasons import output_group, signal

if TYPE_CHECKING:
    from .power import Circuit, Pos

PRIORITIES = ("P0", "P1", "P2", "P3", "INFO")


def ranked(alerts, detail):
    # N'afficher qu'une fois un même défaut retrouvé dans la branche et le réseau.
    distinct = {str(a): a for a in alerts}
    ordered = sorted(
        distinct.values(),
        key=lambda a: (
            PRIORITIES.index(a.get("priority", "INFO")),
            a.get("code") not in {"isolated_output", "reconnection_overload", "unfed_diode"},
        ),
    )
    if detail != "summary":
        return ordered
    # L'audit agrège les causes de plusieurs services dans une seule enveloppe.
    for a in ordered:
        if a.get("code") in {
            "isolated_output",
            "reconnection_overload",
            "unfed_diode",
            "branch_overload",
        }:
            for key in ("alternatives", "impact", "risk"):
                a.pop(key, None)
            a["evidence"] = [
                {
                    k: v
                    for k, v in a["evidence"][0].items()
                    if k
                    in (
                        "wire",
                        "face",
                        "device",
                        "generators",
                        "waiting_full",
                        "nominal_eut",
                        "consumers",
                        "hatch",
                        "candidate",
                        "voltage",
                        "rated_a",
                        "peak_a",
                        "measured_a",
                        "at_risk_count",
                        "at_risk",
                    )
                }
            ]
    return ordered


def topology(grid: Circuit, group: list[Pos]) -> dict:
    """Rang cyclomatique du graphe non orienté. Deux sens d'un câble font une seule arête."""
    degree = [len(grid.prev[p] | grid.next[p]) for p in group]
    result = {
        "loops": sum(degree) // 2 - len(group) + 1,
        "junctions": sum(d > 2 for d in degree),
        "unresolved_ends": sum(p in grid.missing for p in group),
        "possible_direct_contacts": sum(len(grid.contacts.get(p, ())) for p in group),
    }
    generators = []
    batteries = []
    for p in group:
        n = grid.nodes[p]
        if n.kind == "battery":
            batteries.append(n)
        if n.kind == "generator" or (
            n.kind == "controller" and n.source and n.block != "gtceu:power_substation"
        ):
            generators.append(grid.machines[p])
    if generators:
        active = [m for m in generators if m.get("s") == "WORKING" and m.get("on") != 0]
        known = [
            value
            for m in active
            if isinstance(rc := m.get("rc"), dict)
            and rc.get("gen") == 1
            and (value := number(rc.get("eu"))) is not None
        ]
        result["generation"] = {
            "generators": len(generators),
            "working": len(active),
            "priced": len(known),
            "active_recipe_eut": sum(known) if known else None,
            "accepted_eut": None,
            "waiting_outputs": output_group(generators),
        }
    if batteries:
        valid = [n for n in batteries if n.storage and n.stored <= n.storage]
        result["batteries"] = {
            "count": len(batteries),
            "observed": len(valid),
            "stored_eu": sum(n.stored for n in valid) if valid else None,
            "capacity_eu": sum(n.storage for n in valid) if valid else None,
        }
    return result


def _gap(grid: Circuit, p: Pos, outgoing: bool) -> dict | None:
    """Ne pas choisir arbitrairement une face parmi plusieurs fils voisins."""
    node = grid.nodes[p]
    mask = node.outputs if outgoing else node.inputs
    matches = [(q, i) for q, i in grid.open_faces.get(p, ()) if mask & (1 << i)]
    if len(matches) != 1:
        return None
    wire, i = matches[0]
    cable = grid.nodes[wire]
    return {
        "device": p,
        "block": node.block,
        "wire": wire,
        "wire_block": cable.block,
        "face": FACES[i ^ 1],
        "blocked": bool(cable.blocked & (1 << (i ^ 1))),
        "device_face_inferred": node.inferred_faces,
    }


def _hazards(grid, group, alerts):
    """Séparer les compteurs locaux 20 ticks des seules tensions nominales amont."""
    hazards = defaultdict(list)
    for p in group:
        n = grid.nodes[p]
        if n.average_a is not None and n.average_a > n.in_a:
            hazards["measured_overcurrent"].append([p, n.block, n.average_a, n.in_a])
        if n.average_v is not None and n.average_v > n.in_v:
            hazards["measured_overvoltage"].append([p, n.block, n.average_v, n.in_v])
        elif n.in_v and n.feed_v and n.feed_v > n.in_v:
            hazards["possible_overvoltage"].append([p, n.block, n.feed_v, n.in_v])
        if (
            n.kind == "transformer"
            and n.in_v != n.out_v
            and n.feed_v == n.out_v
            and not n.mixed
            and grid.prev[p]
            and grid.next[p]
        ):
            alerts.append(
                {
                    "code": "transformer_direction",
                    "priority": "P2" if n.feed_v > n.in_v else "P3",
                    "cause": "Sens de transformation à contrôler",
                    "confidence": "probable",
                    "evidence": [
                        {
                            "device": p,
                            "incoming_v": n.feed_v,
                            "input_v": n.in_v,
                            "output_v": n.out_v,
                        }
                    ],
                    "correction": "Comparer le mode élévateur ou abaisseur et les deux côtés raccordés.",
                    "risk": "Inverser sans contrôler les tensions peut exposer les charges à une surtension.",
                }
            )
    for code, evidence in hazards.items():
        measured = code.startswith("measured")
        alerts.append(
            {
                "code": code,
                "priority": "P0" if measured else "P2",
                "cause": {
                    "measured_overcurrent": "Surintensité moyenne relevée",
                    "measured_overvoltage": "Surtension moyenne pondérée par le courant sur 20 ticks",
                    "possible_overvoltage": "Risque de surtension",
                }[code],
                "confidence": "observed" if measured else "estimated",
                "evidence": evidence[:6],
                "affected": len(evidence),
                "correction": "Contrôler la tension amont et le calibre de chaque câble avant changement.",
                "risk": "La charge moyenne dépasse le calibre du câble. Vérifier les branches communes."
                if code == "measured_overcurrent"
                else "Une hausse de calibre en ampères ne corrige pas une tension excessive.",
            }
        )


def _isolated(grid, group, anchors, partial, alerts):
    """Une sortie coupée ne prouve ni perte permanente ni demande de l'autre côté."""
    nodes = grid.nodes
    sources = [
        p for p in group if nodes[p].kind in ("generator", "output_hatch") and nodes[p].outputs
    ]
    batteries = [p for p in group if nodes[p].kind == "battery"]
    if not sources and not batteries:
        return
    gaps = [anchors[p] for p in group if p in anchors]
    if not gaps:
        if sources and any(nodes[p].kind == "cable" for p in group) and not batteries:
            alerts.append(
                {
                    "code": "no_receiver",
                    "priority": "INFO",
                    "confidence": "unknown",
                    "cause": "Sources sans consommateur identifié",
                    "evidence": [{"anchor": min(group), "sources": len(sources)}],
                    "missing_evidence": ["Usage de la branche et destination hors couverture"],
                }
            )
        return
    p = gaps[0]["device"]
    last = sorted(grid.prev[p])
    saturated = sum(signal(grid.machines[q]) == "energy_full" for q in sources)
    nominal = sum(nodes[q].out_v * nodes[q].out_a for q in sources)
    uncertain = partial or any(q in grid.missing for q in group)
    evidence = {
        **gaps[0],
        "last_link": last[0] if len(last) == 1 else None,
        "branch": min(group),
        "nodes": len(group),
        "generators": len(sources),
        "waiting_full": saturated,
        "nominal_eut": nominal,
        "battery_eu": sum(nodes[q].stored for q in batteries) if batteries else None,
        "battery": min(batteries) if batteries else None,
        "terminal_eut": nodes[p].out_v * nodes[p].out_a,
    }
    alerts.append(
        {
            "code": "isolated_output",
            "priority": "INFO" if uncertain or not sources else ("P2" if saturated else "P3"),
            "cause": "Sortie sans trajet vers une charge identifiée",
            "confidence": "unknown" if uncertain else "probable",
            "evidence": [evidence],
            "alternatives": ["Réserve volontairement isolée", "Raccordement interrompu"],
            "impact": "Puissance nominale sans débouché confirmé. Perte réelle inconnue.",
            "correction": "Vérifier la face et la demande, puis dimensionner tout le trajet commun.",
            "risk": "La reconnexion peut cumuler production et décharge des réserves.",
        }
    )


def _supply(grid, group, missing, partial, alerts):
    """Chercher d'abord une alimentation atteignable dans le bon sens."""
    nodes = grid.nodes
    reachable = {p for p in group if nodes[p].source}
    pending = list(reachable)
    for p in pending:
        for q in grid.next[p]:
            if q not in reachable:
                reachable.add(q)
                pending.append(q)
    loads = [
        p
        for p in group
        if nodes[p].consumer and p not in reachable and grid.machines[p].get("on") != 0
    ]
    active = [p for p in loads if nodes[p].demand or signal(grid.machines[p]) == "energy_input"]
    for p in group:
        n = nodes[p]
        if (
            n.kind != "diode"
            or grid.prev[p]
            or not n.outputs
            or not n.inputs
            or grid.contacts.get(p)
        ):
            continue
        if gap := _gap(grid, p, False):
            alerts.append(
                {
                    "code": "unfed_diode",
                    "priority": "P2" if active and not partial else "INFO",
                    "cause": "Entrée de Diode sans alimentation confirmée",
                    "confidence": "unknown" if partial else "probable",
                    "evidence": [
                        {
                            **gap,
                            "consumers": len(loads),
                            "active_loads": len(active),
                            "unresolved_ends": sum(q in grid.missing for q in group),
                        }
                    ],
                    "impact": "Charges sans trajet amont confirmé."
                    if active
                    else "Extension possible, aucune perte démontrée.",
                    "correction": "Vérifier l'usage, la face et le réglage avant raccordement.",
                    "risk": "La reconnexion peut ajouter une charge sur le câble commun.",
                }
            )
            return
    if not loads:
        return
    possible = [(source, p) for p in group for source in sorted(grid.contacts.get(p, ()))]
    if possible:
        missing.extend(possible)
        return
    alerts.append(
        {
            "code": "unconfirmed_supply",
            "priority": "P2" if active and not partial else "INFO",
            "confidence": "unknown",
            "cause": "Aucune source accessible par les faces observées",
            "evidence": [{"machines": loads[:5], "unfed": len(loads), "active_loads": len(active)}],
            "missing_evidence": [
                "Couverture au-delà des extrémités, alimentation directe et réserves"
            ],
        }
    )


def diagnose(grid: Circuit, groups, detail, alerts, rows, limits):
    """Les coupures s'étudient même quand une Diode empêche le calcul de débit."""
    from .power_charging import charging

    partial = grid.partial
    selected = {p for group in groups for p in group}
    gaps = {}
    for p in sorted(grid.open_faces):
        n = grid.nodes[p]
        if (
            n.kind not in ("transformer", "battery", "generator", "output_hatch")
            or grid.next[p]
            or not n.out_a
        ):
            continue
        if (gap := _gap(grid, p, True)) and (p in selected or gap["wire"] in selected):
            gaps[p] = gap
    contacts = []
    for group in groups:
        _hazards(grid, group, alerts)
        _supply(grid, group, contacts, partial, alerts)
        if not any(grid.nodes[q].consumer or grid.nodes[q].kind == "input_hatch" for q in group):
            _isolated(grid, group, gaps, partial, alerts)
    if contacts:
        alerts.append(
            {
                "code": "possible_contact",
                "priority": "INFO",
                "cause": "Contacts directs possibles sur faces déduites",
                "confidence": "unknown",
                "evidence": contacts[:5],
                "count": len(contacts),
                "missing_evidence": ["in_faces et out_faces des deux blocs"],
            }
        )
    cuts = [
        (p, q, face) for (p, q), face in grid.asymmetric.items() if p in selected or q in selected
    ]
    if cuts:
        alerts.append(
            {
                "code": "asymmetric_wire",
                "priority": "INFO",
                "cause": "Masques de câble non réciproques",
                "confidence": "observed",
                "evidence": sorted(cuts)[:5],
                "count": len(cuts),
                "impact": "Arêtes écartées. Une dérivation parallèle peut maintenir le service.",
            }
        )
    if not grid.coverage_partial:
        # Une erreur de recette rend l'autonomie incertaine sans effacer le
        # risque simulable à partir des calibres des ports et des câbles lus.
        prior = len(alerts)
        charging(grid, selected, gaps, detail, alerts, rows, limits)
        if partial:
            limits.add(
                "Erreurs de collecte. Recharge simulée sur les seuls ports et calibres connus."
            )
            for warning in alerts[prior:]:
                warning["confidence"] = "possible"
