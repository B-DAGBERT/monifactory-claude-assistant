"""Interventions reliées aux diagnostics existants, sans cumul de gains hypothétiques."""

from __future__ import annotations

from .recipes import position

_CONFIDENCE = ("observed", "probable", "estimated", "possible", "unknown")
_CHECKS = {
    "measured_overcurrent": "Comparer la moyenne en A sur 20 ticks au calibre de ce câble sous charge.",
    "measured_overvoltage": "Comparer la tension pondérée par le courant à la tension admissible et vérifier les sources amont.",
    "stock_draw": "Relire le même stockage et vérifier les apports et les autres réserves avant tout achat.",
    "isolated_output": "Confirmer le sens, la demande et le courant du tronçon commun avant toute liaison.",
    "reconnection_overload": "Simuler la pleine acceptation, puis relever le courant sur le tronçon le plus faible.",
    "branch_overload": "Comparer la pointe de recharge au calibre de chaque dérivation.",
    "unfed_diode": "Vérifier si une charge attend réellement une entrée sur cette face.",
    "unformed": "Vérifier formed, les pièces et la maintenance du contrôleur.",
    "energy_input": "Relever la tension, les charges et la réserve pendant un cycle de travail.",
    "output": "Comparer avant et après le volume disponible à la sortie et la réception en aval.",
}


def _facts(d):
    if d.get("code") in ("measured_overcurrent", "measured_overvoltage", "possible_overvoltage"):
        # Conserver les preuves compactes historiques [position, bloc, valeur, limite].
        for row in d.get("evidence", []):
            if isinstance(row, (tuple, list)) and len(row) == 4:
                measured, rated = {
                    "measured_overcurrent": ("measured_a", "rated_a"),
                    "measured_overvoltage": ("measured_v", "rated_v"),
                    "possible_overvoltage": ("feed_v", "rated_v"),
                }[d["code"]]
                return {"position": row[0], measured: row[2], rated: row[3]}
    return next((e for e in d.get("evidence", []) if isinstance(e, dict)), {})


def _where(d):
    e = _facts(d)
    for k in ("candidate", "device", "position", "cable", "wire", "anchor", "hatch"):
        if loc := position(list(e[k]) if isinstance(e.get(k), (list, tuple)) else None):
            return loc
    for v in d.get("evidence", []):
        if isinstance(v, (list, tuple)) and (loc := position(list(v))):
            return loc


def _order(d):
    confidence = d.get("confidence", "unknown")
    return (
        ("P0", "P1", "P2", "P3", "INFO").index(d["priority"]),
        0 if d.get("code") in ("reconnection_overload", "branch_overload") else 1,
        _CONFIDENCE.index(confidence) if confidence in _CONFIDENCE else 5,
    )


def shortages(report, risks):
    rows = risks["observations"]
    report["local_shortages"] = {"risks_seen": len(rows), **risks["window"]}
    if not rows:
        return
    report["limitations"].extend(risks["limitations"])
    # Une seule investigation pour cette cause, même si plusieurs vues peuvent se recouvrir.
    first = rows[0]
    report["diagnosis"].append(
        {
            "code": "stock_draw",
            "priority": "P2",
            "confidence": "estimated",
            "source": "history",
            "sample_ms": first["window_ms"][-1],
            "cause": f"Baisse locale de {first['item']} à {first['net_per_min']:g}/min.",
            "correction": f"Vérifier l’apport de {first['item']}. À rythme inchangé, ce stockage se vide en {first['minutes_to_empty']:g} min.",
            "evidence": [first],
            "risk": "Déplacement ou consommation possibles. Réserves extérieures inconnues.",
        }
    )


def rank(s, report, count, detail):
    signals = report["diagnosis"]
    hazards = {
        tuple(_where(d)) for d in signals if d.get("code") == "reconnection_overload" and _where(d)
    }
    actions = []
    used = set()
    for i, d in sorted(enumerate(signals), key=lambda p: _order(p[1])):
        code = d.get("code")
        loc = _where(d)
        key = (code, tuple(loc or []))
        if not code or not d.get("correction") or key in used:
            continue
        if code == "isolated_output" and key[1] in hazards:
            continue
        used.add(key)
        facts = _facts(d)
        constraint = {
            k: facts[k]
            for k in (
                "item",
                "net_per_min",
                "minutes_to_empty",
                "start",
                "samples",
                "peak_a",
                "rated_a",
                "measured_a",
                "measured_v",
                "feed_v",
                "rated_v",
                "at_risk_count",
                "consumers",
                "generators",
                "waiting_full",
                "face",
                "terminal_eut",
            )
            if k in facts
        }
        action = {
            "order": len(actions) + 1,
            "code": code,
            "priority": d["priority"],
            "confidence": d.get("confidence"),
            "position": loc,
            "action": d["correction"],
            "reason": d["cause"],
            "proof_index": i,
            "constraint": constraint,
            "cost_remaining": None,
            "gain_confirmed": None,
            "check": _CHECKS.get(
                code, "Relire le même poste sous charge et comparer le motif et la sortie."
            ),
            "risk": d.get("risk") or "Demande, réserve et usage de cette branche à confirmer.",
            "depends_on": [],
        }
        if code == "stock_draw":
            action["cost_remaining"] = {}
            action["depends_on"] = ["same_storage", "unchanged_net_rate"]
            action["conditional_shortfall"] = facts["projections"]
        if code == "reconnection_overload":
            action["action"] = (
                "Garder la sortie isolée pendant le contrôle des injections et du câble commun."
            )
            action["risk"] = (
                "Une reconnexion simultanée peut dépasser le calibre. Courant réel à vérifier."
            )
            action["related"] = ["isolated_output"]
            action["cost_remaining"] = {}
            action["before_reconnection"] = ["verify_injections", "verify_shared_cable"]
        if detail == "detailed":
            action["evidence"] = d.get("evidence", [])[:1]
        actions.append(action)
        if len(actions) >= count:
            break
    if not actions:
        actions.append(
            {
                "order": 1,
                "code": "measure",
                "priority": "INFO",
                "confidence": "unknown",
                "action": "Relever sous charge les entrées, la sortie et la demande de la ligne prioritaire.",
                "check": "Comparer deux fenêtres continues de même couverture avant un achat.",
                "gain_confirmed": None,
                "cost_remaining": None,
            }
        )
    default_source = "base" if report["coverage_scope"] == "survey" else "monde"
    for action in actions:
        diagnosis = signals[action["proof_index"]] if "proof_index" in action else {}
        action["source"] = diagnosis.get("source", default_source)
        source = s.sources.get(action["source"])
        action["observed_ms"] = diagnosis.get("sample_ms") or (
            source.observed_ms if source else None
        )
        action["revision"] = source.revision if source else None
    report["interventions"] = actions
    top = actions[0]
    note = top.get("constraint", {})
    text = ""
    if note.get("peak_a") is not None and note.get("rated_a") is not None:
        text = f" Pointe simulée {note['peak_a']} A pour {note['rated_a']} A."
    report["summary"] = f"{top['priority']} · {top['action']}{text} " + report["summary"]


def progression(ms, checks, stock, tiers):
    rooms = [m for m in ms if m["b"] == "gtceu:cleanroom"]
    hull = "gtceu:iv_machine_hull"
    condition = next((r for r in checks["checks"] if r["item"] == hull), None)
    clean = [
        m.get("clean", {}).get("ready")
        for m in rooms
        if m.get("f") == 1 and isinstance(m.get("clean"), dict)
    ]
    return {
        "tier_iv_seen": True if tiers.get("IV") else None,
        "hulls_seen": stock.get(hull),
        "circuits_seen": {k: stock[k] for k in checks["circuits"] if k in stock},
        "cleanrooms_formed": sum(m.get("f") == 1 for m in rooms) if rooms else None,
        "cleanroom_ready_seen": True
        if True in clean
        else False
        if clean and all(v is False for v in clean)
        else None,
        "first_hull_route": condition["readiness"] if condition else None,
        "first_craft_confirmed": None,
        "sustained_confirmed": None,
        "quest_gate_confirmed": None,
        "energy_margin_confirmed": None,
        "next_check": "Vérifier l'allocation commune de la première coque, puis la branche du poste et le receveur Cleanroom.",
    }
