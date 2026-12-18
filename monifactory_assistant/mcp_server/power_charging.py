"""Chemins de recharge observés et hypothèses de reconnexion sans écriture en jeu."""

from __future__ import annotations

from collections import Counter
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .power import Circuit, Pos

MAX_LINES = 12
MAX_CABLES = 512


def _rail(grid: Circuit, start: Pos) -> tuple[set[Pos], set[Pos], set[Pos]]:
    """S'arrêter aux premiers appareils. Une batterie et son Transformer ne s'ajoutent pas."""
    wires = {start}
    senders, receivers = set(), set()
    queue = [start]
    for p in queue:
        for q in grid.prev[p]:
            if grid.nodes[q].kind != "cable":
                senders.add(q)
            elif q not in wires:
                if len(wires) >= MAX_CABLES:
                    from .power import _BudgetExceeded

                    raise _BudgetExceeded
                wires.add(q)
                queue.append(q)
        receivers.update(q for q in grid.next[p] if grid.nodes[q].kind != "cable")
    return wires, senders, receivers


def _radial_peaks(grid, wires, sources, hatch, gap):
    """Sur un arbre, chaque fil transporte les injections du sous-arbre qui le précède."""
    incoming = grid.prev[hatch] & wires
    if len(incoming) != 1 or sum(len(grid.prev[p] & wires) for p in wires) != 2 * (len(wires) - 1):
        return None
    first = next(iter(incoming))
    queue = [first]
    parent = {first: None}
    for p in queue:
        for q in sorted(grid.prev[p] & wires):
            if q not in parent:
                parent[q] = p
                queue.append(q)
    current = Counter()
    voltage = grid.nodes[hatch].in_v
    for p in sources:
        links = {gap["wire"]} if gap and p == gap["device"] else grid.next[p] & wires
        if len(links) != 1:
            return None
        current[next(iter(links))] += grid.nodes[p].limit // voltage
    for p in reversed(queue):
        if parent[p] is not None:
            current[parent[p]] += current[p]
    # Une limite de réception est une borne par tronçon, pas un partage garanti.
    return {p: min(current[p], grid.nodes[hatch].in_a) for p in queue}


def _dispatch(grid, wires, senders, hatch, gap):
    """Le fil virtuel relie uniquement la sortie proposée à l'entrée de la ligne existante."""
    from .power import UNLIMITED, Flow

    target = grid.nodes[hatch]
    voltage = target.in_v
    new = gap["device"] if gap else None
    sources = senders | {new} if new else senders
    if not sources or not target.in_a or not voltage:
        return None
    if any(
        n.mixed or n.loss != 0 or n.in_v < voltage or n.feed_v not in (None, voltage)
        for n in (grid.nodes[p] for p in wires)
    ):
        return None
    if any(
        n.out_v != voltage or not n.out_a or n.conflict or n.mixed
        for n in (grid.nodes[p] for p in sources)
    ):
        return None
    members = sorted(wires | sources | {hatch})

    # Le coût est borné par ligne et par nombre d'hypothèses, même sur une trame hostile.
    def solve(supply=None, thermal=True):
        flow = Flow(
            grid,
            members,
            sources,
            ignore_cables=not thermal,
            source_limits=supply,
            line_voltage=voltage,
        )
        if new:
            flow.add(flow.index[new] + 1, flow.index[gap["wire"]], UNLIMITED)
        amount, cut = flow.solve({hatch: UNLIMITED})
        return amount // voltage, [p for p in cut if p in wires]

    rated, cut = solve()
    peak, _ = solve(thermal=False)
    nominal_before = sum(grid.nodes[p].out_a for p in senders)
    nominal_after = sum(grid.nodes[p].out_a for p in sources)
    # Décharge théorique des réserves de sortie sans régénération, par paquets complets.
    # Aucune hypothèse de simultanéité des dates pour les classer comme une mesure.
    local = {}
    for p in sources:
        n = grid.nodes[p]
        if n.stored is None or n.storage is None or n.stored > n.storage:
            break
        local[p] = (n.stored // voltage) * voltage
    discharge = solve(local, thermal=False)[0] if len(local) == len(sources) else None
    no_drain = None
    if target.storage and target.stored is not None and target.stored <= target.storage:
        no_drain = min(peak, (target.storage - target.stored) // voltage)
    direct = sorted(wires & grid.prev[hatch])
    # La mesure ne concerne que le dernier câble quand il est unique.
    meter = grid.nodes[direct[0]].average_a if len(direct) == 1 else None
    peaks = _radial_peaks(grid, wires, sources, hatch, gap)
    weak = None
    if peaks is not None:
        weak = [p for p, v in peaks.items() if v > grid.nodes[p].in_a]
    return {
        "type": "charging",
        "hatch": hatch,
        "hatch_a": target.in_a,
        "voltage": voltage,
        "incoming": direct,
        "candidate": gap,
        "sources_before": len(senders),
        "nominal_before_a": nominal_before,
        "nominal_after_a": nominal_after,
        "rated_a": rated,
        "cut": [[p, grid.nodes[p].in_a] for p in cut[:6]],
        "cut_count": len(cut),
        "measured_a": meter,
        "at_risk_count": len(weak) if weak is not None else None,
        "at_risk": [[p, grid.nodes[p].in_a, peaks[p]] for p in weak[:32]] if weak else [],
        "profiles": {
            "no_drain_a": no_drain,
            "buffer_discharge_a": discharge,
            "max_acceptance_a": peak,
        },
        # Une répartition sûre peut exister sans être imposée aux émetteurs.
        "risk": True if weak or (peak > rated and cut) else (False if weak == [] else None),
    }


def _advice(row, prior):
    gap = row["candidate"]
    peak = row["profiles"]["max_acceptance_a"]
    rated = row["rated_a"]
    conditional = peak == rated and bool(row["at_risk"])
    options = []
    if prior and not prior["risk"]:
        options.append(
            {
                "choice": "Conserver la coupure",
                "cost": "Aucun matériel",
                "peak_a": prior["profiles"]["max_acceptance_a"],
                "risk": "La branche supplémentaire ne rejoint pas cette entrée.",
            }
        )
    options.extend(
        [
            {
                "choice": "Plafonner la somme des injections avant la jonction",
                "cost": "Limiteurs par branche ou pilotage des sorties",
                "peak_a": rated,
                "risk": "Plafond global seulement. Contrôler chaque dérivation et chaque décharge.",
            },
            {
                "choice": "Renforcer tous les tronçons communs ou séparer les arrivées",
                "cost": "Câbles et seconde entrée éventuelle à dimensionner",
                "cables_to_check": row["at_risk_count"],
                "peak_a": peak,
                "gain_a": peak - rated,
                "risk": "Un second trajet en parallèle ne garantit aucune répartition égale.",
            },
        ]
    )
    if conditional:
        options[-2].update(
            choice="Plafonner chaque injection sur la dérivation exposée",
            risk="Le plafond du hatch seul ne protège pas cette dérivation.",
        )
        options[-1]["choice"] = "Renforcer les tronçons exposés de la dérivation"
    row["alternatives"] = options
    return {
        "code": "reconnection_overload" if gap else "branch_overload",
        "priority": "P2",
        "confidence": "estimated",
        "cause": "Surcharge possible après reconnexion"
        if gap
        else "Surcharge possible à la recharge",
        "evidence": [
            {
                "hatch": row["hatch"],
                "hatch_a": row["hatch_a"],
                "voltage": row["voltage"],
                "candidate": gap["device"] if gap else None,
                "cut": row["cut"][:2],
                "at_risk_count": row["at_risk_count"],
                "at_risk": row["at_risk"][:2],
                "incoming": row["incoming"],
                "nominal_before_a": row["nominal_before_a"],
                "nominal_after_a": row["nominal_after_a"],
                "peak_a": peak,
                "rated_a": rated,
                "measured_a": row["measured_a"],
            }
        ],
        "impact": "Débit global atteignable. Surcharge locale possible selon la répartition des injections."
        if conditional
        else "Pointe théorique à pleine acceptation, décharge simultanée possible.",
        "correction": "Plafonner la dérivation exposée à son calibre ou renforcer ses câbles."
        if conditional
        else "Limiter les injections ou séparer les arrivées avant tout raccordement.",
        "risk": "Échauffement des tronçons exposés. Demande réelle à vérifier.",
    }


def charging(grid, selected, gaps, detail, alerts, rows, limits):
    """Une simulation par sortie candidate, aucune addition de scénarios incompatibles."""
    from .power import _BudgetExceeded

    starts = {
        q
        for p in selected
        if "substation_input_hatch" in grid.nodes[p].block
        for q in grid.prev[p]
        if grid.nodes[q].kind == "cable"
    }
    pending = [gap for gap in gaps.values() if not gap["blocked"]]
    starts.update(gap["wire"] for gap in pending)
    seen = set()
    checks = []
    count = 0
    try:
        for start in sorted(starts):
            if start in seen:
                continue
            if count >= MAX_LINES:
                raise _BudgetExceeded
            wires, senders, receivers = _rail(grid, start)
            seen.update(wires)
            count += 1
            targets = [p for p in receivers if "substation_input_hatch" in grid.nodes[p].block]
            if not targets:
                continue
            if len(targets) != 1 or senders & receivers or wires & grid.missing:
                limits.add(
                    "Arrivées multiples, boucle de relais ou ligne incomplète. Pointe de recharge inconnue."
                )
                continue
            hatch = targets[0]
            options = [
                gap for gap in pending if gap["wire"] in wires and gap["device"] not in receivers
            ]
            prior = _dispatch(grid, wires, senders, hatch, None)
            if prior:
                checks.append(prior)
            if prior and prior["risk"]:
                alerts.append(_advice(prior, None))
            if prior and (not options or prior["risk"] or detail == "detailed"):
                rows.append(prior)
            for gap in options:
                if count >= MAX_LINES:
                    raise _BudgetExceeded
                count += 1
                trial = _dispatch(grid, wires, senders, hatch, gap)
                if trial:
                    checks.append(trial)
                    # Une dérivation déjà exposée à la même pointe n'est pas un
                    # nouveau défaut de reconnexion. Comparer les listes complètes.
                    unchanged = (
                        prior
                        and prior["risk"]
                        and trial["at_risk_count"] == len(trial["at_risk"])
                        and trial["at_risk"] == prior["at_risk"]
                        and trial["rated_a"] == prior["rated_a"]
                        and trial["profiles"]["max_acceptance_a"]
                        == prior["profiles"]["max_acceptance_a"]
                    )
                    if trial["risk"] and not unchanged:
                        alerts.append(_advice(trial, prior))
                    rows.append(trial)
                else:
                    limits.add(
                        "Tension, pertes ou protection incertaines. Reconnexion non chiffrée."
                    )
            if prior or options:
                limits.add(
                    "Recharge de la station seule, sorties supposées alimentées. Ni le débit de la banque ni une demande simultanée ne sont attestés."
                )
    except _BudgetExceeded:
        limits.add("Simulation de recharge bornée. Certaines arrivées restent à examiner.")
    if any(row["at_risk_count"] is None for row in checks):
        limits.add(
            "Plusieurs trajets possibles. Le flot optimisé ne garantit aucune répartition réelle du courant."
        )
