"""Observations dédupliquées, distinctes d'une allocation ou d'un droit au retrait."""

from __future__ import annotations

from collections import Counter

from monifactory_assistant.production.knowledge import Freshness

from .recipes import identifier, machines, number, quantities
from .snapshots import Snapshot


def _ids(values):
    if (
        not isinstance(values, list)
        or len(values) > 16000
        or not all(identifier(k) for k in values)
    ):
        return None
    return set(values)


def _network_counts(data: dict, network: dict):
    """Un seul cache AE2. Une clé de pattern n’est jamais une seconde source."""
    if not isinstance(network, dict) or network.get("node_authorized") is not True:
        return None
    if any(
        frame.get(key)
        for frame in (data, network)
        for key in (
            "tronque",
            "stock_partiel",
            "erreurs",
            "masques",
            "droits_indisponibles",
            "patterns_omis",
        )
    ):
        return None
    values = network.get("stock")
    typed = "stock_fluides" in network
    fluids = _ids(network["stock_fluides"] if typed else data.get("fluides", []))
    ambiguous = _ids(network.get("stock_ambigu", []))
    if not isinstance(values, dict) or len(values) > 3000 or ambiguous is None or fluids is None:
        return None
    counts = {
        key: amount
        for key, value in values.items()
        if identifier(key)
        and (amount := number(value)) is not None
        and amount < 2**53
        and key not in ambiguous
    }
    return counts, fluids, typed


def _epoch(network):
    value = number(network.get("grid_epoch")) if isinstance(network, dict) else None
    return value if value and value < 2**53 else None


def network_stock(data: dict, network: dict):
    """Une seule trame. Une identité répétée ne peut pas conserver deux états."""
    counts = _network_counts(data, network)
    if counts is not None and (identity := _epoch(network)):
        for other in data.get("reseaux", ()):
            if other is not network and _epoch(other) == identity:
                if _network_counts(data, other) != counts:
                    return None
    return counts


def _networks(s: Snapshot):
    data = s.me()
    networks = data.get("reseaux", [])
    seen = set()
    for i, network in enumerate(networks):
        identity = _epoch(network)
        if identity:
            if identity in seen:
                continue
            seen.add(identity)
        result = network_stock(data, network)
        if result is None:
            if identity and any(_epoch(other) == identity for other in networks[i + 1 :]):
                s.limits.append("CONFLICT — identité de grille ME répétée sans stock concordant.")
            else:
                s.limits.append("Réseau ME sans inventaire exploitable.")
            continue
        if network.get("stock_ambigu") or network.get("stock_ambigu_total"):
            s.limits.append("Variantes ou unités ambiguës du réseau ME écartées.")
        if not result[2]:
            s.limits.append("Ancienne vue ME sans preuve par clé. Unité et variante à vérifier.")
        yield (i, *result)


def _possible_aliases(view):
    """Un Storage Bus pourrait réexposer les mêmes objets malgré une exclusion."""
    return {
        key
        for row in view.select("storage")
        if (row.value.get("ineligible") or row.value.get("identity_ambiguous"))
        and row.evidence[0].freshness == Freshness.LIVE
        for key in row.value.get("items", {})
    }


def _pools(s, view, fluids=frozenset()):
    """Un total par univers. Les coffres de la même trame sont déjà dédupliqués."""
    pools = {"personal": Counter(), "container": Counter(), "me_max": Counter()}
    for row in view.stock_observations():
        source = "personal" if row.kind == "inventory" else "container"
        pools[source].update(row.value["items"])
    # Le contenu d'un seau ou d'une cellule ne se déduit pas de son ID.
    for source in ("personal", "container"):
        for key in pools[source].keys() & fluids:
            del pools[source][key]
    data = s.me()
    if data and not any(data.get(k) for k in ("tronque", "stock_partiel", "erreurs")):
        denied = _possible_aliases(view)
        for _, counts, liquid, typed in _networks(s):
            for key, n in counts.items():
                # Un bus peut réexposer un stock local exclu. Éviter aussi qu'une
                # ancienne clé ME non typée confirme des mB à partir d'objets.
                if key in denied or (key in fluids) != (key in liquid):
                    continue
                if key in liquid and not typed:
                    continue
                pools["me_max"][key] = max(pools["me_max"][key], n)
    s.limits.append(
        "Indice par ID au maximum des poches, des stockages et de chaque ME. "
        "Réservations, exclusions client, transfert simultané et variantes NBT non attestés."
    )
    return pools


def indicative(s: Snapshot, index=None):
    """Indice pour choisir les pistes de fabrication, jamais utilisé pour un retrait."""
    if not s.scope:
        return {}
    pools = _pools(s, s.knowledge(), index.fluids if index else frozenset())
    return dict(pools["personal"] | pools["container"] | pools["me_max"])


def _balance(s, view, rows, item, quantity):
    """Bornes de l’union des vues admissibles, sous hypothèse de stock stable."""
    eligible = [
        row
        for row in rows
        if row["source"] not in ("machine", "history") and not row.get("ineligible")
    ]
    units = {row["unit"] for row in eligible}
    unit = next(iter(units)) if len(units) == 1 else None
    typed_units = units - {None}
    pools = _pools(s, view, {item} if typed_units == {"mB"} else set())
    totals = {k: v[item] for k, v in pools.items() if item in v}
    hint = max(totals.values(), default=None)
    if len(typed_units) > 1:
        s.limits.append("Unités incompatibles pour cet ID, aucun total consolidé.")
        hint = None
    # Le maximum ME du V2 n'est pas la somme des caches. Pour la borne haute,
    # considérer une fois chaque grille admissible, jamais les entrées de patterns.
    grids = [row for row in eligible if row["source"] == "me"]
    overlap = len(totals) > 1 or len(grids) > 1
    bounds = {}
    for kind in sorted(typed_units):
        values = [row["amount"] for row in grids if row["unit"] == kind]
        if kind == "item":
            values.extend(totals[k] for k in ("personal", "container") if k in totals)
        if values:
            bounds[kind] = {"lower": max(values), "upper": sum(values)}
    lower = upper = None
    if unit in bounds and hint is not None:
        lower = bounds[unit]["lower"]
        upper = bounds[unit]["upper"]
    if overlap:
        s.limits.append(
            "Bornes sur les vues lues à stock stable, hors réservations. "
            "Aucune simultanéité ni couverture de la base entière démontrée."
        )
    result = {
        "planning_hint": hint,
        "observed_by_source": totals,
        "unit": unit,
        "potential_overlap": overlap,
        "production_observed": view.availability().get(item),
        "physically_unique": lower if not overlap and "me_max" not in totals else None,
        "observed_bounds": {"lower": lower, "upper": upper, "basis": "stable_sampled_views"},
        "available_for_calculation": hint,
        "reserved": None,
        "unreserved": None,
        "transferable": None,
    }
    if not unit and bounds:
        result["observed_bounds_by_unit"] = bounds
    if quantity:
        result["requested"] = quantity
        result["unconfirmed"] = max(0, quantity - hint) if hint is not None else None
        result["unconfirmed_bounds"] = (
            {"lower": max(0, quantity - upper), "upper": max(0, quantity - lower)}
            if upper is not None and lower is not None
            else None
        )
        result["surplus_vs_request"] = max(0, hint - quantity) if hint is not None else None
    return result


def _backpack(frame, item, amount):
    """Les sacs font partie du total Forge. Pas de soustraction entre deux relevés."""
    bags = frame.get("backpacks")
    inside = number(bags.get(item)) if isinstance(bags, dict) else None
    if inside is None or inside > amount:
        return {"backpack_included": None, "outside_backpack": None}
    return {"backpack_included": inside, "outside_backpack": amount - inside}


def query(s: Snapshot, item: str = "", location=None, source="all", quantity=None):
    tag = item and item.startswith("#")
    wanted = {item}
    if tag:
        index = s.catalog()
        wanted = set(index.members(item))
        s.limits.append("Variantes du tag visibles dans EMI, sans cumul entre alternatives.")
        if item in index.ambiguous_tags:
            s.limits.append("Tag homonyme d’objet et de fluide. Registre à confirmer dans EMI.")
    if source == "personal":
        frame = s.get("inventaire_joueur")
        inventory = frame.get("inventaire", s.state.get("inventaire", {}))
        if not isinstance(inventory, dict):
            s.limits.append("Inventaire personnel illisible.")
            inventory = {}
        rows = [
            {
                "item": key,
                "amount": number(n),
                "unit": "item",
                "source": "personal",
                "observed_ms": number((frame or s.state).get("t")),
                **_backpack(frame, key, number(n)),
            }
            for key, n in inventory.items()
            if location is None
            and identifier(key)
            and (not item or key in wanted)
            and number(n) is not None
        ]
        if not frame:
            s.limits.append("Poches KubeJS uniquement. Backpack non attesté.")
        return {
            "summary": f"{len(rows)} références portées observées.",
            "observations": sorted(rows, key=lambda a: a["item"]),
        }
    view = s.knowledge(history=source in ("history", "all"))
    rows = []

    def add(where, counts, pos=None, **meta):
        if location is not None and location != pos and location not in meta.get("positions", ()):
            return
        for key, n in counts.items():
            if identifier(key) and (not item or key in wanted) and number(n) is not None:
                entry = dict(source=where, item=key, amount=number(n), position=pos, **meta)
                if where == "personal":
                    frame = s.get("inventaire_joueur")
                    if not frame or frame.get("t") != meta.get("observed_ms"):
                        frame = {}
                    entry.update(_backpack(frame, key, entry["amount"]))
                rows.append(entry)

    for row in view.observations:
        if (
            row.kind not in ("inventory", "storage")
            or row.evidence[0].dimension != s.scope.dimension
        ):
            continue
        proof = row.evidence[0]
        if proof.freshness != Freshness.LIVE:
            kind = "history"
        else:
            kind = "personal" if row.kind == "inventory" else "container"
        if source not in ("all", kind):
            continue
        meta = {}
        if positions := row.value.get("positions"):
            meta["positions"] = positions
        if reason := row.value.get("ineligible"):
            meta.update(ineligible=reason, excluded=reason == "excluded")
        if row.value.get("identity_ambiguous"):
            meta["ineligible"] = "ambiguous_identity"
        add(
            kind,
            row.value.get("items", {}),
            row.position,
            block=row.value.get("block"),
            unit="item",
            observed_ms=proof.observed_at_ms,
            proof=proof.reference,
            **meta,
        )
    if source in ("all", "me"):
        denied = _possible_aliases(view)
        for i, counts, liquid, typed in _networks(s):
            epoch = _epoch(s.me()["reseaux"][i])
            for key, n in counts.items():
                if not item or key in wanted:
                    meta = {"grid_epoch": epoch} if epoch else {}
                    if key in denied:
                        meta["ineligible"] = "possible_storage_alias"
                    add(
                        "me",
                        {key: n},
                        network=i,
                        observed_ms=s.sources["patterns_me"].observed_ms,
                        unit=("mB" if key in liquid else "item") if typed else None,
                        **meta,
                    )
    if source in ("all", "machine") and not s.revoked:
        for m in machines(s.surveys()[1]):
            for field in ("ei", "eo", "o", "fi", "fo", "fl"):
                if (
                    field == "o"
                    and ("ei" in m or "eo" in m)
                    or field == "fl"
                    and ("fi" in m or "fo" in m)
                ):
                    continue
                add(
                    "machine",
                    quantities(m.get(field)),
                    tuple(m["p"]),
                    block=m["b"],
                    slot=field,
                    unit="mB" if field.startswith("f") else "item",
                    observed_ms=m.get("sample_ms"),
                    ineligible="machine",
                )
    rows.sort(key=lambda r: (r["item"], r["source"], r.get("position") or (), r.get("slot", "")))
    result = {
        "summary": f"{len(rows)} observations de stock. Sources séparées, sans cumul.",
        "observations": rows,
        "limitations": [
            *view.limitations,
            "ME, tampons, exclusions, réservations et transit sans preuve commune. Aucun retrait garanti.",
        ],
    }
    if tag:
        result["tag_members"] = len(wanted)
    elif item and location is None and source == "all":
        result.update(_balance(s, view, rows, item, quantity))
    return result
