"""Ciblage, recherche spatiale, audit des arrêts et journal de filons."""

from __future__ import annotations

import math
import re
from collections import Counter

from monifactory_assistant.game.base import FACES, TIERS, pretty_id
from monifactory_assistant.game.veins import find_veins, ore_material

from . import health, patterns, priorities, recipes, stock
from .reasons import output_group, passive_reason, signal
from .recipes import identifier, number, position
from .snapshots import Snapshot, Unavailable


def origin(s: Snapshot):
    return tuple(int(s.state[k]) for k in ("x", "y", "z"))


def target(s: Snapshot):
    hit = s.state.get("cible")
    if (
        isinstance(hit, dict)
        and position(hit.get("p"))
        and identifier(hit.get("b"))
        and hit.get("face") in FACES
        and math.dist(origin(s), hit["p"]) <= 64
    ):
        return {"position": position(hit["p"]), "block": hit["b"], "face": hit["face"]}
    return None


def player(s: Snapshot):
    data = s.state
    if not data:
        return {
            "connected": None,
            "readiness": health.readiness(),
            "compatibility": {"mcp": health.__version__, "status": "unknown"},
            "summary": "Partie non confirmée. Minecraft fermé, déconnecté ou relevé périmé.",
            "observations": [],
        }
    hit = target(s)
    if not hit:
        s.limits.append("Aucun raycast exploitable. Écran ouvert, cible manquée ou ancien client.")
    info = {
        "position": origin(s),
        "target": hit,
        "held": data.get("en_main") if identifier(data.get("en_main")) else None,
        "interface_open": data.get("ecran") is not None,
        "menu": "machine"
        if data.get("machine_ouverte")
        else "container"
        if data.get("coffre_ouvert")
        else None,
    }
    for key in (
        "yaw",
        "pitch",
        "sante",
        "faim",
        "cases_libres",
        "version_script",
        "quetes_terminees",
        "quetes_total",
    ):
        if type(data.get(key)) in (int, float):
            info[key] = data[key]
    return {
        "summary": "Partie active dans "
        + s.scope.dimension
        + (". Bloc visé " + hit["block"] + "." if hit else "."),
        "observations": [info],
        **health.producers(s),
    }


# Libellés contrôlés, par ordre d’urgence. Une machine IDLE sans demande n'est pas une panne.
ADVICE = {
    "unformed": ("Structure non formée", "Contrôler le motif, les bus et les Energy Hatches."),
    "energy_input": (
        "Entrée EU insuffisante",
        "Tracer la source puis comparer Diodes, charges et réserves avec power.",
    ),
    "energy_output": (
        "Sortie EU en attente",
        "Vérifier la demande, le raccordement et la réserve de sortie.",
    ),
    "output": (
        "Sortie à vérifier",
        "Vérifier la place, le sens et l’auto-output avant de remplacer la machine.",
    ),
    "cleanroom": (
        "Condition de Cleanroom",
        "Lire le contrôleur et la couverture avec multiblocks.",
    ),
    "maintenance": ("Maintenance signalée", "Vérifier le Maintenance Hatch."),
    "temperature": ("Température", "Comparer les coils et la température requise."),
    "circuit": ("Circuit", "Comparer la configuration avec la recette."),
    "input": ("Entrées à vérifier", "Comparer les quantités, tags, fluides et faces d’entrée."),
    "disabled": ("Machine désactivée ou suspendue", "Vérifier la commande et la redstone."),
    "waiting": ("Attente non expliquée", "Vérifier la recette, l’énergie et la sortie."),
    "unclassified": ("Attente non classée", "Vérifier la raison native dans l’interface."),
}


ALERTS = ADVICE.keys() - {"energy_output"}


def advice(m):
    code = signal(m)
    if code not in ADVICE:
        return []
    cause, action = ADVICE[code]
    return [
        {
            "cause": cause,
            "code": code,
            "priority": "INFO"
            if code in ("disabled", "energy_output")
            else "P1"
            if code == "unformed"
            else "P2",
            "confidence": "observed"
            if code in ("disabled", "unformed") or code == "maintenance" and m.get("maintenance")
            else "probable",
            "evidence": [m["p"], m["b"], m.get("s"), code],
            "correction": action,
        }
    ]


def _projection(m, detail):
    status = m.get("s")
    row = {
        "position": m["p"],
        "block": m["b"],
        "state": status if status in ("WORKING", "IDLE", "SUSPEND", "WAITING") else None,
        "issue": signal(m),
    }
    row["kind"] = m.get("kind", "machine")
    if row["issue"] == "energy_full":
        row["interpretation"] = (
            "Générateur en attente de sortie, réserve ≥ 98 %. Demande ou isolement à vérifier."
        )
    if row["issue"] == "idle":
        reasons = m.get("idle_reasons")
        row["idle_checks"] = (
            sorted(
                {
                    passive_reason(None, r.get("reason_key"), r.get("reason_capability"))
                    or "unclassified"
                    for r in reasons[:10]
                    if isinstance(r, dict)
                }
            )
            if isinstance(reasons, list)
            else []
        )
        row["demand_confirmed"] = None
    if "mask" in m:
        row["connected_faces"] = [face for i, face in enumerate(FACES) if m["mask"] & (1 << i)]
    tier = number(m.get("t"))
    if tier is not None and tier < len(TIERS):
        row["tier"] = TIERS[tier]
    if m.get("sample_ms"):
        row["sample_ms"] = m["sample_ms"]
    if detail == "summary":
        return row
    row["name_from_id"] = pretty_id(m["b"])
    for k, out in {
        "pr": "progress_ticks",
        "du": "duration_ticks",
        "f": "formed",
        "ci": "circuit",
        "ot": "overclock_tier",
        "on": "enabled",
        "ev": "recipe_voltage",
        "maintenance": "maintenance",
        "in_per_sec": "energy_input_eu_s",
        "out_per_sec": "energy_output_eu_s",
        "machine_epoch": "machine_epoch",
        "active_ticks": "active_ticks",
    }.items():
        if number(m.get(k)) is not None:
            row[out] = m[k]
    if m.get("fa") in FACES:
        row["front"] = m["fa"]
    if isinstance(m.get("en"), list):
        row["energy"] = dict(
            zip(("stored_eu", "capacity_eu", "input_v", "input_a", "output_v", "output_a"), m["en"])
        )
    rc = m.get("rc")
    if isinstance(rc, dict) and identifier(rc.get("id")):
        row["last_recipe"] = {
            k: rc[k] for k in ("id", "du", "eu", "gen", "oc", "par", "bp", "stp") if k in rc
        }
        row["current_recipe"] = rc["id"] if row["state"] == "WORKING" else None
        row["cycle_partial"] = bool(rc["partial"]) if "partial" in rc else None
        row["missing_conditions"] = [row["issue"]] if row["issue"] in ALERTS else []
        if detail == "detailed":
            row["cycle"] = {
                k: dict(recipes.quantities(rc[k]))
                for k in ("ii", "oi", "if", "of")
                if isinstance(rc.get(k), list)
            }
    if detail == "detailed":
        for key in (
            "ei",
            "eo",
            "fi",
            "fo",
            "o",
            "fl",
            "so",
            "sf",
            "rt",
            "ra",
            "ctrl",
            "parts",
            "coil",
            "clean",
            "amps",
            "in_faces",
            "out_faces",
        ):
            if key in m:
                row[key] = m[key]
        if isinstance(m.get("cv"), list):
            row["cv"] = [
                {
                    k: c[k]
                    for k in (
                        "i",
                        "f",
                        "io",
                        "on",
                        "mode",
                        "r",
                        "man",
                        "tm",
                        "filtre",
                        "filter_mode",
                        "allow_flow",
                    )
                    if k in c
                }
                for c in m["cv"][:6]
                if isinstance(c, dict) and identifier(c.get("i"))
            ]
    return row


def survey(s):
    world, base = s.surveys()
    by_pos = {tuple(m["p"]): m for m in recipes.machines(base)}
    for row in base.get("tuyaux", []):
        props = base["types_tuyaux"][row[3]]
        if identifier(props.get("b")):
            by_pos.setdefault(
                tuple(row[:3]),
                {
                    "p": row[:3],
                    "b": props["b"],
                    "kind": "pipe",
                    "mask": row[4],
                    "sample_ms": row[9] if len(row) > 9 else None,
                },
            )
    for entry in base.get("me", []):
        if position(entry.get("p")) and identifier(entry.get("b")):
            by_pos.setdefault(tuple(entry["p"]), {"p": entry["p"], "b": entry["b"], "kind": "ae2"})
    types = base.get("types_autres", [])
    for row in base.get("autres", []):
        if (
            len(row) >= 4
            and position(row[:3])
            and number(row[3], 99999) < len(types)
            and identifier(types[row[3]])
        ):
            by_pos.setdefault(
                tuple(row[:3]), {"p": row[:3], "b": types[row[3]], "kind": "container"}
            )
    for entry in world.get("blocs", []):
        pos = position(entry.get("p"))
        if not pos or not identifier(entry.get("b")):
            continue
        pos = tuple(pos)
        previous = by_pos.get(pos)
        if previous and previous["b"] != entry["b"]:
            s.conflicts.append(f"Bloc différent à {pos} entre monde et base.")
            by_pos.pop(pos)
            continue
        if not previous:
            native = entry.get("m") or {}
            by_pos[pos] = {
                k: v
                for k, v in native.items()
                if k
                in (
                    "pr",
                    "du",
                    "s",
                    "r",
                    "reason_key",
                    "reason_capability",
                    "idle_reasons",
                    "f",
                    "on",
                )
            }
            by_pos[pos].update(
                p=list(pos),
                b=entry["b"],
                observed_by="monde",
                kind="machine" if native else "container" if "o" in entry else "block",
                sample_ms=world["t"],
            )
        elif (entry.get("m") or {}).get("s") and previous.get("s") != entry["m"]["s"]:
            s.limits.append(
                "Les états de proximité et de base diffèrent. Diagnostic sur la base datée uniquement."
            )
    return base, by_pos


def machines(s: Snapshot, mode, location, search, radius, item, detail):
    base, by_pos = survey(s)
    hit = target(s)
    if mode in ("target", "column", "group"):
        if location is None and not hit:
            raise Unavailable("Aucun raycast. Fournir une position ou choisir nearby.")
        center = location or tuple(hit["position"])
        if location is None and center in by_pos and by_pos[center]["b"] != hit["block"]:
            s.conflicts.append("Le raycast contredit le relevé de base.")
            by_pos = {}
        elif location is None and center not in by_pos and mode == "target":
            s.limits.append("Identification visuelle par le client seul. Aucun contenu déduit.")
            by_pos[center] = {"b": hit["block"], "p": list(center), "kind": "raycast"}
    else:
        center = location or origin(s)
    primary = by_pos.get(center, {})
    if mode in ("group", "column") and not primary:
        return {"summary": "Bloc de départ non observé.", "observations": []}
    selected = []
    for p, m in by_pos.items():
        dist = math.dist(center, p)
        if mode == "target" and p != center:
            continue
        if mode in ("group", "column") and m["b"] != primary["b"]:
            continue
        if mode == "column" and (p[0], p[2]) != (center[0], center[2]):
            continue
        if mode == "blocked" and signal(m) not in ALERTS:
            continue
        if mode == "idle" and signal(m) != "idle":
            continue
        if mode == "nearest" and m.get("kind", "machine") != "machine":
            continue
        if mode not in ("blocked", "idle") and dist > radius:
            continue
        if search and not all(w in m["b"] for w in re.findall("[a-z0-9]+", search.lower())):
            continue
        selected.append((dist, p, m))
    selected.sort(key=lambda t: (t[0], t[1]))
    if mode == "nearest":
        selected = selected[:1]
    obs = []
    diagnosis = []
    ports = s.port_details() if detail == "detailed" else {}
    for i, (dist, p, m) in enumerate(selected):
        row = _projection(m, detail)
        if p in ports:
            row.update(ports[p])
        row["distance"] = round(dist, 2)
        obs.append(row)
        if i < 10:
            diagnosis.extend(advice(m))
        if (
            mode in ("target", "column", "group")
            and m.get("kind", "machine") == "machine"
            and i < 6
            and (item or signal(m) == "idle" and (m.get("ei") or m.get("fi")))
        ):
            try:
                match = recipes.diagnose(s.catalog(), m, item)
                row["candidates"] = match["observations"][:3]
                row["candidate_count"] = len(match["observations"])
                diagnosis.extend(dict(d, position=p) for d in match["diagnosis"])
                s.limits.extend(match["limitations"])
            except (OSError, ValueError):
                s.limits.append("Catalogue indisponible pour le diagnostic.")
    if mode in ("group", "column"):
        s.limits.append(
            "Groupe spatial du même ID. Aucune alimentation commune déduite. Recettes des six premières machines au plus."
        )
    if not obs:
        s.limits.append("Aucun bloc correspondant dans la couverture exploitable.")
    more = {}
    if (
        primary
        and mode in ("target", "column", "group")
        and primary.get("kind", "machine") == "machine"
    ):
        peers = sorted(
            (math.dist(center, p), p, m)
            for p, m in by_pos.items()
            if p != center and m["b"] == primary["b"] and math.dist(center, p) <= radius
        )
        running = [(p, m) for _, p, m in peers if m.get("s") == "WORKING"]
        more["peers"] = {
            "seen": len(peers),
            "working": len(running),
            "working_positions": [list(p) for p, _ in running[:6]],
            "states": dict(Counter(m.get("s", "unknown") for _, _, m in peers)),
        }
        if running and primary.get("s") != "WORKING":
            neighbor = running[0][1]
            more["peers"]["compare"] = dict(
                position=neighbor["p"],
                circuit=number(neighbor.get("ci")),
                last_recipe=_projection(neighbor, "normal").get("last_recipe"),
                observed_inputs=dict(
                    (
                        recipes.quantities(neighbor.get("ei"))
                        + recipes.quantities(neighbor.get("fi"))
                    ).most_common(10)
                ),
            )
        me = s.me()
        nearby = patterns.adjacent_providers(me, center, item)
        if nearby:
            more["nearby_providers"] = nearby
        if base and mode == "target" and (primary.get("s") in ("WAITING", "IDLE") or item):
            from .power import query

            grid = query(base, center, "summary")
            more["power_checks"] = [
                {
                    k: r[k]
                    for k in (
                        "anchor",
                        "sources",
                        "loads",
                        "recipe_demand_eut",
                        "deficit_eut",
                        "unknown_loads",
                    )
                    if k in r
                }
                for r in grid["observations"]
                if r.get("type") in ("branch", "network")
            ][:2]
            diagnosis.extend(grid["diagnosis"][:3])
            if more["power_checks"]:
                s.limits.append(
                    "Puissance modélisée sur la trame de base. Un voisin ou provider adjacent ne prouve aucune livraison."
                )
    return {
        **more,
        "summary": f"{len(obs)} blocs observés. Recherche {mode}.",
        "observations": obs,
        "center": center,
        "diagnosis": diagnosis,
        "coverage_count": len(by_pos),
    }


def audit(s, detail, actions=3, risks=None, iv_target=None):
    base, blocks = survey(s)
    if not base and not blocks:
        return {"summary": "Couverture de la base indisponible.", "observations": []}
    ms = [m for m in blocks.values() if m.get("kind", "machine") == "machine"]
    states = Counter(m.get("s", "unreported") for m in ms)
    tiers = Counter(
        TIERS[m["t"]]
        for m in ms
        if type(m.get("t")) is int and 0 <= m["t"] < len(TIERS) and "f" not in m
    )
    issues = [m for m in ms if signal(m) in ALERTS]
    issues.sort(key=lambda m: (list(ADVICE).index(signal(m)), m["p"]))
    grouped = {}
    for m in issues:
        grouped.setdefault(signal(m), []).append(m)
    observations = [
        dict(
            _projection(members[0], detail),
            recommendation=ADVICE[code][1],
            count=len(members),
            positions=[m["p"] for m in members[:12]],
        )
        for code, members in grouped.items()
    ]
    result = {
        "summary": f"{len(ms)} machines et pièces, {len(issues)} alertes machine.",
        "coverage_scope": "survey" if base else "nearby",
        "tiers": dict(tiers),
        "states": dict(states),
        "issues_by_cause": dict(Counter(signal(m) for m in issues)),
        "observations": observations,
        "multiblocks": sum("f" in m for m in ms),
        "diagnosis": [
            dict(
                advice(group[0])[0],
                count=len(group),
                source="monde" if group[0].get("observed_by") == "monde" else "base",
                sample_ms=number(group[0].get("sample_ms")),
            )
            for group in grouped.values()
        ],
        "formed": sum(m.get("f") == 1 for m in ms),
        "working_by_type": dict(
            Counter(m["b"] for m in ms if m.get("s") == "WORKING").most_common(6)
        ),
        "limitations": [
            "Ordre de vérification par cause. IDLE seul ne prouve ni panne ni sous-utilisation.",
            "Coût, gain et puissance soutenable exigent une recette et une branche identifiées.",
        ],
    }
    if not base:
        result["summary"] = "Proximité uniquement. " + result["summary"]
        result["limitations"].append(
            "Relevé de base indisponible. Topologie et bilan global inconnus."
        )
    if waiting := output_group(ms):
        result["waiting_outputs"] = waiting
        result["summary"] += f" {waiting['count']} attentes de sortie EU."
        if waiting["near_full"]:
            result["summary"] += f" {waiting['near_full']} générateurs avec réserve ≥ 98 %."
        if waiting["reserve_unknown"]:
            result["summary"] += f" {waiting['reserve_unknown']} réserves inconnues."
    if me := patterns.overview(s.me()):
        result["me"] = me
        result["limitations"].append(
            "Un CPU occupé ou une sortie avec plusieurs patterns ne démontre aucun blocage."
        )
    if all(type(s.state.get(k)) is int for k in ("quetes_terminees", "quetes_total")):
        result["quests"] = {
            "completed": s.state["quetes_terminees"],
            "total": s.state["quetes_total"],
        }
    if base:
        from .power import query

        balance = query(base, None, "summary")
        result["power_summary"] = balance["summary"]
        result["diagnosis"] = balance["diagnosis"][:8] + result["diagnosis"]
        result["summary"] += f" {len(balance['diagnosis'])} constats électriques."
        if not (issues or balance["diagnosis"]):
            s.limits.append("Aucun défaut identifié dans les données accessibles.")
        result["limitations"].extend(
            balance["limitations"] if detail != "summary" else balance["limitations"][:1]
        )
        networks = [r for r in balance["observations"] if r["type"] == "network"]
        networks.sort(key=lambda r: (-(r["deficit_eut"] or 0), -r["unknown_loads"], r["anchor"]))
        result["networks_seen"] = len(networks)
        limit = {"summary": 1, "normal": 3, "detailed": 8}[detail]
        result["network_checks"] = [
            {
                k: r[k]
                for k in (
                    "anchor",
                    "loads",
                    "unknown_loads",
                    "recipe_demand_eut",
                    "deficit_eut",
                    "internal_loaded_eu",
                    "generation",
                    "batteries",
                    "meters",
                    "sample_span_ms",
                )
                if k in r
            }
            for r in networks[:limit]
        ]
        if len(networks) > limit:
            result["limitations"].append(
                "Réseaux prioritaires affichés. Utiliser power pour la liste."
            )
    if detail != "summary":
        observed = stock.indicative(s)
        ids = (
            "ram_chip",
            "titanium_ingot",
            "stainless_steel_ingot",
            "tungsten_ingot",
            "tungsten_steel_ingot",
            "tungsten_steel_dust",
            "polytetrafluoroethylene_plate",
            "iv_machine_hull",
            "raw_graphite",
            "graphite_dust",
        )
        result["strategic_stock"] = {
            k: observed[k] for k in ["gtceu:" + i for i in ids] if k in observed
        }
        recipes_seen = Counter(
            m["rc"]["id"]
            for m in ms
            if m.get("s") == "WORKING"
            and isinstance(m.get("rc"), dict)
            and identifier(m["rc"].get("id"))
        )
        result["active_recipes"] = dict(recipes_seen.most_common(8))
        if detail == "detailed" and base:
            from .chains import installed_lines
            from .investment import first_project, investment_cost

            try:
                index = s.catalog()
                material = stock.indicative(s, index)
                result["installed_lines"] = installed_lines(index, ms, material)
                result["progression_iv"] = iv_checks(index, base, material)
                result["progression_iv"]["access"] = priorities.progression(
                    ms, result["progression_iv"], material, tiers
                )
                if iv_target:
                    project = result["iv_project"] = first_project(index, iv_target, material, base)
                    if project.get("cost_limited"):
                        result["observations"].extend(
                            dict(row, basis="iv_project_gap") for row in project["gaps"]
                        )
                        project["gaps"] = project["gaps"][:8]
                        project["details_in_observations"] = True
                    result["limitations"].append(
                        "Le projet IV et la coque seule sont deux scénarios distincts. Ne pas additionner leurs ressources."
                    )
                hull = "gtceu:iv_machine_hull"
                if hull in index.by_output:
                    cost = investment_cost(index, {hull: 1}, material, base)
                    result["progression_iv"]["first_hull"] = {
                        "partial": cost["partial"],
                        "covered": cost["covered"],
                        "remaining": cost["remaining"],
                        "gaps": cost["unconfirmed"][:5],
                        "gap_count": cost.get("unconfirmed_count", len(cost["unconfirmed"])),
                        "steps": cost.get("steps_count"),
                        "basis": "Une allocation par ID pour la coque seule, hors pose et droits.",
                    }
            except Unavailable as e:
                s.limits.append(str(e))
    if iv_target and "iv_project" not in result:
        result["iv_project"] = {
            "target": iv_target,
            "status": "missing_survey_or_catalog",
            "gap_count": None,
            "first_craft_confirmed": None,
        }
    if risks:
        priorities.shortages(result, risks)
    result["diagnosis"].sort(
        key=lambda d: d.get("priority", "INFO") if d.get("priority", "INFO") != "INFO" else "Z"
    )
    priorities.rank(s, result, actions, detail)
    return result


def iv_checks(index, base, stock_seen):
    """Étapes indicatives dans le pack chargé, indépendantes d'un arbre de fabrication choisi."""
    circuits = index.members("#gtceu:circuits/iv")
    items = [
        "gtceu:" + part
        for part in (
            "tungsten_steel_dust",
            "hot_tungsten_steel_ingot",
            "tungsten_steel_ingot",
            "polytetrafluoroethylene",
            "iv_machine_casing",
            "iv_machine_hull",
        )
    ]
    checks = []
    primary = {
        "gtceu:tungsten_steel_dust": ("gtceu:mixer", None),
        "gtceu:tungsten_steel_ingot": ("gtceu:vacuum_freezer", "gtceu:hot_tungsten_steel_ingot"),
    }
    for item in [*items, *circuits[:4]]:
        if item not in index.by_output:
            continue
        choice = recipes.query(index, item, 1, "stock", stock_seen, base, "normal")
        rows = choice["observations"]
        if not rows:
            continue
        row = rows[0]
        # Pour démarrer la filière, éviter un retour par décomposition ou par pépites
        # sans matière. Une alternative déjà alimentée garde sa priorité.
        if item in primary and row["missing_inputs"]:
            category, feed = primary[item]
            row = next(
                (
                    r
                    for r in rows
                    if r["category"] == category
                    and r["guaranteed_per_batch"]
                    and r["best_machine"]
                    and not r["best_machine"]["blockers"]
                    and (not feed or any(i["spec"] == feed for i in r["inputs"]))
                ),
                row,
            )
        checks.append(
            {
                "item": item,
                "stock_seen": stock_seen.get(item),
                "route": row["recipe"],
                "readiness": row["readiness"],
                "tier": row["required_tier"],
                "temperature": row.get("temperature"),
                "machine": row.get("best_machine"),
                "missing": [
                    [k["spec"], k["unconfirmed"]] for k in row.get("inputs", []) if k["unconfirmed"]
                ][:8],
            }
        )
    return {
        "circuits": circuits[:4],
        "checks": checks,
        "ready_confirmed": None,
        "basis": "Une unité par référence, alternatives de circuits. Aucun engagement de stock commun.",
    }


def _mining_stock(s, item):
    term = item.lower().strip().replace(" ", "_")
    namespace, _, name = term.rpartition(":")
    if name.endswith("_ore"):
        name = ore_material(name)
    material = (
        name.removeprefix("raw_")
        .removeprefix("crushed_")
        .removesuffix("_dust")
        .removesuffix("_ingot")
    )
    if not material:
        return "", {}
    candidates = [term] if identifier(term) else []
    if namespace in ("", "gtceu", "minecraft"):
        candidates.extend(
            (
                f"gtceu:raw_{material}",
                f"gtceu:crushed_{material}_ore",
                f"gtceu:{material}_dust",
                f"gtceu:{material}_ingot",
                f"minecraft:{material}",
                f"minecraft:raw_{material}",
            )
        )
    available = stock.indicative(s)
    return material, {key: available[key] for key in candidates if available.get(key)}


def veins(s, item, intent="mine"):
    wanted, alternatives = _mining_stock(s, item)
    frame = s.get("filons_mod")
    if frame.get("source") != "gregtech" or frame.get("v") != 2:
        if intent != "obtain" or not alternatives:
            raise Unavailable("Résumé GregTech du monde indisponible.")
        return {
            "stock_alternatives": alternatives,
            "first_check": "stock",
            "nearest_seen": None,
            "summary": "Stock observé à vérifier avant extraction. Journal GregTech indisponible.",
            "observations": [],
            "limitations": ["Variantes et recettes à vérifier. Aucun filon confirmé."],
        }

    class Journal:
        def read(self, name):
            return frame if name == "filons_mod.json" else None

    rows = []
    for entry in find_veins(Journal()):
        if entry["dimension"] != s.scope.dimension:
            continue
        material = entry["minerai"]
        if (wanted and wanted not in material.lower()) or not re.fullmatch(
            r"[a-z0-9_./-]{1,160}", material
        ):
            continue
        pos = tuple(entry[k] for k in ("x", "y", "z"))
        if not position(list(pos)):
            continue
        # Le résumé v2 peut contenir un centre de gisement sans bloc vérifié.
        rows.append(
            {
                "material": material,
                "center": pos,
                "distance": round(math.dist(origin(s), pos), 1),
                "seen": entry["vus"],
                "mined": entry["mines"],
                "dimension": s.scope.dimension,
                "remaining_at_scan": entry["vus"] if entry["complet"] else None,
                "age_ms": s.now - entry["t"]
                if number(entry["t"]) and entry["t"] != frame.get("t") and entry["t"] <= s.now
                else None,
                "age_at_export_ms": frame["t"] - entry["t"]
                if number(entry["t"]) and number(frame.get("t")) and entry["t"] < frame["t"]
                else None,
                "complete": entry["complet"],
                "exhausted": entry["epuise"] or entry["minerai_epuise"],
                "verification_ms": entry["t"]
                if number(entry["t"])
                and entry["t"] < number(frame.get("t"), 0)
                and entry["t"] <= s.now
                else None,
                "status": "HISTORICAL" if entry["trouves"] or entry["complet"] else "UNKNOWN",
            }
        )
    rows.sort(
        key=lambda r: (r["exhausted"], not r["seen"], r["distance"], r["center"], r["material"])
    )
    return {
        "stock_alternatives": alternatives,
        "first_check": "stock" if intent == "obtain" and alternatives else "scan",
        "nearest_seen": next((r["center"] for r in rows if r["seen"] and not r["exhausted"]), None),
        "summary": (
            "Vérifier le stock utilisable avant extraction. "
            if intent == "obtain" and alternatives
            else ""
        )
        + f"{len(rows)} indices du journal GregTech dans cette dimension.",
        "observations": rows,
        "limitations": [
            "Centres mémorisés. Disponibilité actuelle non garantie. Aucun scan déclenché."
        ],
    }
