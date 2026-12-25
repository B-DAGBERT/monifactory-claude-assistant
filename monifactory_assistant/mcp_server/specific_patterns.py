"""Cartes dont une clé AE2 ne peut pas être remplacée par son seul identifiant."""

from __future__ import annotations

from .recipes import identifier, number, position


def _name(value):
    if not identifier(value) or len(value) > 192:
        raise ValueError
    return value


def _option(value, fluids, grid, refs):
    ref = None
    if isinstance(value, list):
        if len(value) != 2 or not (ref := number(value[1])) or ref > 1024:
            raise ValueError
        value = value[0]
    item = _name(value)
    unit = "mB" if item in fluids else "item"
    if ref is not None:
        identity = grid, item, unit
        if refs.setdefault(ref, identity) != identity:
            raise ValueError
    return {"item": item, "unit": unit, "variant_ref": ref}


def _lines(lines, output, fluids, grid, refs):
    if not isinstance(lines, list) or not 1 <= len(lines) <= (8 if output else 32):
        raise ValueError
    rows = []
    count = 0
    for line in lines:
        if not isinstance(line, list) or len(line) != 2:
            raise ValueError
        keys = [line[0]] if output else line[0]
        amount = number(line[1])
        if not isinstance(keys, list) or not 1 <= len(keys) <= 512 or not amount or amount >= 2**53:
            raise ValueError
        count += len(keys)
        if count > 1024:
            raise ValueError
        options = [_option(k, fluids, grid, refs) for k in keys]
        if len({o["unit"] for o in options}) != 1 or len(
            {(o["item"], o["variant_ref"]) for o in options}
        ) != len(options):
            raise ValueError
        rows.append((amount, options))
    return rows


def read(data, survey):
    """Refuser le lot spécifique ambigu sans perdre les CPU ni les définitions simples."""
    from .pattern_coverage import extended, withheld

    raw = data.get("specific_patterns", [])
    if raw == []:
        return []
    if (
        data.get("version_serveur") != 21
        or not extended(data)
        or not isinstance(raw, list)
        or len(raw) > 128
        or data.get("erreurs") != []
    ):
        return None
    rows, seen, refs = [], set(), {}
    try:
        for entry in raw:
            if not isinstance(entry, dict) or withheld(entry):
                return None
            idx, rank = number(entry.get("provider")), number(entry.get("index"))
            if idx is None or idx >= len(survey.providers) or rank is None or (idx, rank) in seen:
                return None
            provider = survey.providers[idx]
            grid = number(provider.get("g"))
            pos = position(provider.get("p"))
            if (
                withheld(provider)
                or not pos
                or grid is None
                or grid >= survey.grids
                or rank >= number(provider.get("n"), 0)
                or not isinstance(provider.get("rejets", []), list)
                or any(
                    isinstance(r, dict) and number(r.get("i")) == rank
                    for r in provider.get("rejets", [])
                )
            ):
                return None
            seen.add((idx, rank))
            fluid_ids = entry.get("fluides")
            if not isinstance(fluid_ids, list) or len(fluid_ids) > 1032:
                return None
            fluids = {_name(item) for item in fluid_ids}
            inputs = _lines(entry.get("i"), False, fluids, grid, refs)
            outputs = _lines(entry.get("o"), True, fluids, grid, refs)
            keys = [key for _, group in inputs + outputs for key in group]
            if not any(k["variant_ref"] for k in keys) or not fluids.issubset(
                {k["item"] for k in keys}
            ):
                return None
            meta = dict(grid=grid, position=pos, provider_index=idx, index=rank)
            for field, key in (("r", "recipe"), ("d", "definition")):
                if field in entry:
                    meta[key] = _name(entry[field])
            rows.append((meta, inputs, outputs))
    except ValueError:
        return None
    return rows


def query(data, survey, q):
    from .pattern_coverage import counts

    if survey is None or data.get("version_serveur") != 21:
        return {"summary": "Cartes à NBT indisponibles. Vérifier le relevé serveur 21."}
    cards = read(data, survey)
    if (
        cards is None
        or counts(data, survey, "summary", cards=cards)["pattern_coverage"]["count_conflict"]
    ):
        return {
            "summary": "Cartes à NBT incohérentes.",
            "limitations": ["CONFLICT Données de variantes invalides."],
        }
    rows = []
    selected = 0
    grid = getattr(q, "grid", None)
    for meta, inputs, outputs in cards:
        if (
            grid is not None
            and meta["grid"] != grid
            or q.position
            and tuple(meta["position"]) != tuple(q.position)
        ):
            continue
        if q.item and not any(
            opt["item"] == q.item for _, group in inputs + outputs for opt in group
        ):
            continue
        selected += 1
        if q.detail == "summary":
            rows.append(dict(**meta, inputs=len(inputs), outputs=len(outputs)))
            continue
        for direction, lines in (("output", outputs), ("input", inputs)):
            for slot, (amount, options) in enumerate(lines):
                for start in range(0, len(options), 8):
                    rows.append(
                        dict(
                            **meta,
                            direction=direction,
                            slot=slot,
                            quantity=amount,
                            offset=start,
                            option_count=len(options),
                            options=options[start : start + 8],
                        )
                    )
    limits = [
        "variant_ref distingue les clés NBT dans ce relevé et cette grille uniquement. Le stock, les substitutions et la livraison ne sont pas déduits de ces cartes."
    ]
    if survey.truncated or survey.masked:
        limits.append("Les autres cartes ou grilles ne sont pas toutes vérifiables.")
    return {
        "summary": f"{selected} carte(s) à NBT sur {len(cards)} visibles.",
        "observations": rows,
        "limitations": limits,
    }
