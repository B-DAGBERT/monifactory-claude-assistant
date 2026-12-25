"""Comptage par rang de provider, sans attribuer d'identité à une clé refusée."""

from __future__ import annotations

from collections import Counter

from . import specific_patterns
from .recipes import identifier, number, position

FORMAT_2_SERVERS = (17, 18, 19, 20, 21)
MAX_GRIDS = 64

REASONS = frozenset(
    {
        "tagged_input",
        "tagged_output",
        "secondary_key",
        "variant_limit",
        "variant_budget",
        "input_count",
        "output_count",
        "invalid_key",
        "invalid_amount",
        "mixed_options",
        "invalid_pattern",
        "provider_limit",
        "pattern_limit",
        "payload_limit",
        "read_error",
    }
)


def extended(data):
    return data.get("pattern_format") == 2 and (
        "version_serveur" not in data or data["version_serveur"] in FORMAT_2_SERVERS
    )


def withheld(raw):
    """Un refus sur un élément individuel ne peut pas être contourné par une autre vue."""
    return (
        raw.get("node_authorized", True) is not True
        or raw.get("droits_indisponibles", False) is not False
        or raw.get("masques", 0) != 0
        or raw.get("blocs_masques", []) != []
    )


def grid_limit(data):
    version = data.get("version_serveur")
    if version == 21:
        return MAX_GRIDS
    if version == 20 or version is None and "grid_scan" in data:
        return 16
    return 4


def grid_selection(data):
    """Le serveur 21 signale une éviction réelle, le 20 une saturation possible."""
    grids = data.get("reseaux")
    if not isinstance(grids, list) or not grids:
        return False
    version = data.get("version_serveur")
    maximum = grid_limit(data)
    if maximum == 4:
        return len(grids) <= 4
    scan = data.get("grid_scan")
    if (
        not extended(data)
        or not isinstance(scan, dict)
        or number(scan.get("seen")) != len(grids)
        or len(grids) > maximum
        or type(scan.get("limited")) is not bool
        or scan["limited"]
        and len(grids) != maximum
        or version != 21
        and not scan["limited"]
        and len(grids) == maximum
        or scan["limited"]
        and (data.get("tronque") is not True or data.get("cpu_survey_complete", False) is not False)
    ):
        return False
    points = set()
    for grid in grids:
        if not isinstance(grid, dict) or grid.get("node_authorized") is not True or withheld(grid):
            return False
        point = position(grid.get("p"))
        if not point or tuple(point) in points:
            return False
        points.add(tuple(point))
    return True


def provider_masks(data):
    """Nombre de providers déjà exclus par le producteur, ou None si l'accès est incertain."""
    if data.get("droits_indisponibles", False) is not False or data.get("blocs_masques", []) != []:
        return None
    masked = number(data.get("masques", 0))
    if not masked:
        return masked
    # Sur les dédiés 17 à 21, etapeProvider saute le candidat AVANT de lire ses cartes.
    # Un refus à la revalidation remplace au contraire toute la trame par un avis vide.
    return masked if _valid_selection(data, masked) else None


def grid_limit_reached(data):
    """Les grilles conservées sont vérifiables, sans preuve sur les autres."""
    grids = data.get("reseaux")
    return (
        isinstance(grids, list)
        and len(grids) == grid_limit(data)
        and (
            data.get("version_serveur") != 21
            or isinstance(data.get("grid_scan"), dict)
            and data["grid_scan"].get("limited") is True
        )
        and data.get("tronque") is True
        and number(data.get("masques")) == 0
        and provider_masks(data) == 0
        and _valid_selection(data, 0)
        and len(data["providers"]) < 400
    )


def _valid_selection(data, masked):
    grids, providers = data.get("reseaux"), data.get("providers")
    if (
        number(data.get("v")) != 1
        or data.get("version_serveur") not in FORMAT_2_SERVERS
        or not extended(data)
        or data.get("cpu_survey_complete") is not False
        or data.get("erreurs") != []
        or not isinstance(grids, list)
        or not grid_selection(data)
        or not isinstance(providers, list)
        or len(providers) + masked > 400
        or not isinstance(data.get("patterns"), list)
        or not isinstance(data.get("fluides"), list)
        or number(data.get("patterns_omis")) is None
        or type(data.get("tronque")) is not bool
    ):
        return False
    visible = Counter()
    for provider in providers:
        if (
            not isinstance(provider, dict)
            or not position(provider.get("p"))
            or (grid := number(provider.get("g"))) is None
            or grid >= len(grids)
        ):
            return False
        visible[grid] += 1
    for i, grid in enumerate(grids):
        if (
            not isinstance(grid, dict)
            or grid.get("node_authorized") is not True
            or number(grid.get("providers")) != visible[i]
            or any(grid.get(k) for k in ("droits_indisponibles", "masques", "blocs_masques"))
        ):
            return False
    return True


def _details(provider, total, omitted, remaining):
    entries = provider.get("rejets")
    if not isinstance(entries, list) or omitted is None or total is None:
        return [], False
    result, seen = [], set()
    for entry in entries[: min(32, omitted, remaining)]:
        if not isinstance(entry, dict):
            continue
        i, code = number(entry.get("i")), entry.get("code")
        if i is None or i >= total or i in seen or not isinstance(code, str) or code not in REASONS:
            continue
        seen.add(i)
        row = {"index": i, "reason": code}
        recipe = entry.get("r")
        if identifier(recipe) and len(recipe) <= 192:
            row["recipe"] = recipe
        variants = number(entry.get("variants"))
        if variants and code in ("variant_limit", "variant_budget"):
            row["variants"] = variants
        result.append(row)
    return result, len(result) == len(entries) == omitted


def counts(data, survey, detail=None, *, cards=None):
    """Les anciennes trames ne distinguent pas deux encodages identiques d'une omission."""
    modern = extended(data)
    associations = Counter(n for p in survey.patterns for n in p.providers)
    if cards is None:
        cards = specific_patterns.read(data, survey)
    specific = Counter(meta["provider_index"] for meta, _, _ in cards or [])
    associations.update(specific)
    declared = number(data.get("patterns_omis"))
    incomplete = (
        not survey.grids
        or len(survey.patterns) != len(data["patterns"])
        or number(data.get("masques")) is None
        or data.get("erreurs") != []
        or type(data.get("tronque")) is not bool
        or declared is None
        or not modern
        and data.get("version_serveur") != 16
        or any(g.get("node_authorized") is not True for g in data["reseaux"])
    )
    invalid = cards is None or any(n >= len(survey.providers) for n in associations)
    reasons = Counter()
    grid_counts = Counter()
    rows = []
    total = duplicates = rejected = gaps = missing = 0
    detailed = modern
    for idx, provider in enumerate(survey.providers):
        n = number(provider.get("n"))
        grid = number(provider.get("g"))
        pos = position(provider.get("p"))
        if grid is None or grid >= survey.grids:
            invalid = True
            grid = None
        grid_counts[grid] += 1
        known = associations[idx]
        repeat = number(provider.get("doublons")) if modern else None
        omitted = number(provider.get("omis")) if modern else None
        gap = None if n is None else n - known - (repeat or 0)
        conflict = gap is not None and (gap < 0 or modern and gap != omitted)
        invalid |= conflict
        incomplete |= pos is None or n is None or modern and (repeat is None or omitted is None)
        missing += n is None
        total += n or 0
        duplicates += repeat or 0
        rejected += omitted or 0
        gaps += max(0, gap or 0)
        if detail is None:
            continue
        row = {
            "provider_index": idx,
            "position": pos,
            "grid": grid,
            "occurrences": n,
            "associations": known,
            "gap": gap,
            "duplicates": repeat,
            "omitted": omitted,
            "count_conflict": conflict,
        }
        if detail != "summary":
            for k, field in (("b", "block"), ("m", "group_icon")):
                if identifier(provider.get(k)):
                    row[field] = provider[k]
        if specific[idx]:
            row["specific_occurrences"] = specific[idx]
        if modern:
            entries, ok = _details(provider, n, omitted, 256 - reasons.total())
            detailed &= ok
            if omitted or not ok:
                row["reasons_complete"] = ok
                row["reason_counts"] = dict(Counter(e["reason"] for e in entries))
                reasons.update(row["reason_counts"])
                if detail != "summary":
                    row["rejections"] = entries
        rows.append(row)
    if modern:
        invalid |= rejected != declared or any(
            grid_counts[i] != number(g.get("providers")) for i, g in enumerate(data["reseaux"])
        )
    complete = not (
        incomplete
        or invalid
        or gaps
        or declared
        or survey.masked
        or survey.truncated
        or data.get("erreurs")
    )
    if detail is None:
        return complete
    rows.sort(
        key=lambda r: (
            not r["count_conflict"],
            -(r["gap"] or 0),
            -r.get("specific_occurrences", 0),
            r["provider_index"],
        )
    )
    limits = []
    if specific:
        limits.append(
            "Les occurrences à NBT sont comptées séparément. Consulter le mode specific pour leurs clés."
        )
    if invalid:
        limits.append("CONFLICT Les comptes par provider ne concordent pas avec la trame.")
    if not modern:
        limits.append(
            "Sans le format 2, un écart peut aussi venir de doublons. Les serveurs 17 à 21 précisent les motifs."
        )
    elif rejected:
        limits.append(
            "Les indices partent de zéro dans la liste publiée par AE2. Ils ne désignent pas les cases du terminal."
        )
        if not detailed:
            limits.append("Le détail des refus est limité ou incomplet.")
    if not complete:
        limits.append("Une recette invisible peut toujours être encodée.")
    if missing:
        label = f"{missing} provider(s) sans total exploitable."
    else:
        label = f"{gaps} écart(s) sur {total} occurrences."
    extra = f" simples et {specific.total()} occurrence(s) à NBT" if specific else ""
    return {
        "summary": f"{len(survey.patterns)} définitions{extra} sur {len(rows)} providers. {label}",
        "observations": rows,
        "limitations": limits,
        "pattern_coverage": {
            "definitions": len(survey.patterns),
            "providers": len(rows),
            "masked_providers": survey.masked,
            "occurrences": None if missing else total,
            "associations": associations.total(),
            "specific_occurrences": specific.total()
            if cards is not None and data.get("version_serveur") == 21
            else None,
            "gap": None if missing else gaps,
            "providers_with_gap": sum((r["gap"] or 0) > 0 for r in rows),
            "omissions_reported": declared,
            "duplicates": duplicates if modern else None,
            "reasons": dict(reasons),
            "visible_reasons_complete": detailed and not invalid and not incomplete,
            "reasons_complete": detailed and not invalid and not incomplete and not survey.masked,
            "complete": complete,
            "count_conflict": invalid,
        },
    }
