"""Observations dédupliquées, distinctes d'une allocation ou d'un droit au retrait."""

from __future__ import annotations

from collections import Counter

from monifactory_assistant.production.knowledge import Freshness

from .recipes import identifier, machines, number, quantities
from .snapshots import Snapshot


def _ids(values):
    if not isinstance(values, list) or not all(identifier(k) for k in values):
        return None
    return set(values)


def _networks(s: Snapshot):
    data = s.me()
    legacy_fluids = _ids(data.get("fluides", []))
    for i, network in enumerate(data.get("reseaux", [])):
        values = network.get("stock")
        ambiguous = _ids(network.get("stock_ambigu", []))
        fluids = _ids(network["stock_fluides"]) if "stock_fluides" in network else legacy_fluids
        if not isinstance(values, dict) or ambiguous is None or fluids is None:
            s.limits.append("Réseau ME sans inventaire exploitable.")
            continue
        if ambiguous:
            s.limits.append("Variantes ou unités ambiguës du réseau ME écartées.")
        counts = {
            k: number(v)
            for k, v in values.items()
            if identifier(k) and number(v) is not None and k not in ambiguous
        }
        yield i, counts, fluids, "stock_fluides" in network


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
        denied = {
            key
            for row in view.select("storage")
            if (row.value.get("ineligible") or row.value.get("identity_ambiguous"))
            and row.evidence[0].freshness == Freshness.LIVE
            for key in row.value.get("items", {})
        }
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


def query(s: Snapshot, item: str = "", location=None, source="all", quantity=None):
    tag = item and item.startswith("#")
    wanted = set(s.catalog().members(item)) if tag else {item}
    if tag:
        s.limits.append("Variantes du tag visibles dans EMI, sans cumul entre alternatives.")
    if source == "personal":
        frame = s.get("inventaire_joueur")
        bags = frame.get("backpacks", {})
        bags = bags if isinstance(bags, dict) else {}
        rows = [
            {
                "item": key,
                "amount": n,
                "source": "personal",
                "backpack_included": number(bags.get(key)),
            }
            for key, n in frame.get("inventaire", s.state.get("inventaire", {})).items()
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
                rows.append(dict(source=where, item=key, amount=number(n), position=pos, **meta))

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
            observed_ms=proof.observed_at_ms,
            proof=proof.reference,
            **meta,
        )
    if source in ("all", "me"):
        for i, counts, liquid, typed in _networks(s):
            for key, n in counts.items():
                if not item or key in wanted:
                    add(
                        "me",
                        {key: n},
                        network=i,
                        observed_ms=s.sources["patterns_me"].observed_ms,
                        unit="mB" if key in liquid else "item" if typed else None,
                    )
    if source in ("all", "machine") and not s.revoked:
        for m in machines(s.frames.get("base", {})):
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
        units = {r.get("unit") or "item" for r in rows if r["source"] not in ("machine", "history")}
        fluids = {item} if units == {"mB"} else set()
        pools = _pools(s, view, fluids)
        totals = {k: v[item] for k, v in pools.items() if item in v}
        observed = max(totals.values(), default=None) if len(units) <= 1 else None
        if len(units) > 1:
            s.limits.append("Unités incompatibles pour cet ID, aucun total consolidé.")
        result.update(
            planning_hint=observed,
            observed_by_source=totals,
            unit=next(iter(units)) if len(units) == 1 else None,
            potential_overlap=len(totals) > 1 or sum(r["source"] == "me" for r in rows) > 1,
            production_observed=view.availability().get(item),
            reserved=None,
            transferable=None,
        )
        if quantity:
            result["requested"] = quantity
            result["unconfirmed"] = max(0, quantity - observed) if observed is not None else None
            result["surplus_vs_request"] = (
                max(0, observed - quantity) if observed is not None else None
            )
    return result
