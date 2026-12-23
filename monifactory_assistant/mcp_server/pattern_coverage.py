"""Comptage par rang de provider, sans attribuer d'identité à une clé refusée."""

from __future__ import annotations

from collections import Counter

from .recipes import identifier, number, position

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
        "version_serveur" not in data or data["version_serveur"] == 17
    )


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


def counts(data, survey, detail=None):
    """Les anciennes trames ne distinguent pas deux encodages identiques d'une omission."""
    modern = extended(data)
    associations = Counter(n for p in survey.patterns for n in p.providers)
    declared = number(data.get("patterns_omis"))
    incomplete = (
        not survey.grids
        or len(survey.patterns) != len(data["patterns"])
        or number(data.get("masques")) != 0
        or data.get("erreurs") != []
        or type(data.get("tronque")) is not bool
        or declared is None
        or not modern
        and data.get("version_serveur") != 16
        or any(g.get("node_authorized") is not True for g in data["reseaux"])
    )
    invalid = any(n >= len(survey.providers) for n in associations)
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
        incomplete or invalid or gaps or declared or survey.truncated or data.get("erreurs")
    )
    if detail is None:
        return complete
    rows.sort(key=lambda r: (not r["count_conflict"], -(r["gap"] or 0), r["provider_index"]))
    limits = []
    if invalid:
        limits.append("CONFLICT Les comptes par provider ne concordent pas avec la trame.")
    if not modern:
        limits.append(
            "Sans le format 2, un écart peut aussi venir de doublons. Le serveur 17 précise les motifs."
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
    return {
        "summary": f"{len(survey.patterns)} définitions sur {len(rows)} providers. {label}",
        "observations": rows,
        "limitations": limits,
        "pattern_coverage": {
            "definitions": len(survey.patterns),
            "providers": len(rows),
            "occurrences": None if missing else total,
            "associations": associations.total(),
            "gap": None if missing else gaps,
            "providers_with_gap": sum((r["gap"] or 0) > 0 for r in rows),
            "omissions_reported": declared,
            "duplicates": duplicates if modern else None,
            "reasons": dict(reasons),
            "reasons_complete": detailed and not invalid and not incomplete,
            "complete": complete,
            "count_conflict": invalid,
        },
    }
