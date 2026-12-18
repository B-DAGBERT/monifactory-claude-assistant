"""Santé des producteurs. Ne jamais rendre un message d'exception provenant du jeu."""

from __future__ import annotations

import re
from collections import Counter

from . import __version__
from .recipes import number
from .snapshots import Source, digest

EXPECTED = {"client": 24, "server": 15, "mod": "1.0.0-shared.90"}


def categories(values):
    counts = Counter()
    for message in values[:64] if isinstance(values, list) else []:
        text = str(message)[:256]
        code = "other"
        if "m_43908_" in text:
            code = "ingredient_api"
        elif text in (
            "objets de recette",
            "contenu de recette",
            "logique de recette",
            "dernière recette",
        ):
            code = "recipe"
        elif text == "énergie de machine":
            code = "energy"
        elif text == "droits FTB Chunks":
            code = "permissions"
        elif "TypeError" in text:
            code = "script_type"
        elif "ReferenceError" in text:
            code = "script_reference"
        counts[code] += 1
    return dict(counts)


def producers(s):
    world, base = s.surveys()
    me = s.me()
    s.get("inventaire_joueur")
    client = number(s.state.get("version_script"))
    server = number(world.get("v"))
    mod = s.state.get("version_mod")
    if not isinstance(mod, str) or not re.fullmatch(r"\d+(?:\.\d+){1,3}-shared\.\d+", mod):
        mod = None
    pack = s.state.get("versions_chargees")
    components = {
        k: pack[k]
        for k in ("minecraft", "forge", "gtceu", "ae2", "emi", "kubejs")
        if isinstance(pack, dict)
        and isinstance(pack.get(k), str)
        and re.fullmatch(r"[a-zA-Z0-9._+-]{1,60}", pack[k])
    }
    versions = dict(client=client, server=server, mod=mod)
    mismatch = [k for k, v in versions.items() if v is not None and v != EXPECTED[k]]
    status = "unknown" if None in versions.values() else "matched"
    if mismatch:
        status = (
            "legacy"
            if any(k != "mod" and versions[k] < EXPECTED[k] for k in mismatch)
            else "different"
        )
    for source in (base, me):
        if server and source.get("version_serveur") not in (None, server):
            s.conflicts.append("Versions serveur différentes selon les producteurs.")
            status = "conflict"
    errors = {k: categories(v["erreurs"]) for k, v in s.frames.items() if v.get("erreurs")}
    catalog = None
    try:
        # Lecture du manifeste seul, sans payer l'indexation EMI à chaque diagnostic.
        manifest, stamp = s.reader.read("recettes_info")
        t = number(manifest.get("t"))
        if number(manifest.get("nombre")) and t:
            catalog = {
                "declared": number(manifest["nombre"]),
                "failed": number(manifest.get("ratees")),
                "parts": number(manifest.get("parties")),
                "indexed": bool(s.reader.index and s.reader.index.valid()),
            }
            s.sources["recettes_info"] = Source(
                "recettes_info.json",
                "HISTORICAL",
                t,
                max(0, s.now - t),
                digest(stamp),
                {"manifest_only": True},
            )
    except (OSError, ValueError, TypeError, RecursionError):
        pass
    ms = base.get("machines", [])
    return {
        "connected": True,
        "compatibility": {
            **versions,
            "mcp": __version__,
            "loaded": components,
            "expected": EXPECTED,
            "status": status,
            "different": mismatch,
        },
        "collection_errors": errors,
        "catalog": catalog,
        "coverage": {
            "machines": len(ms) if base else None,
            "diodes_with_setting": sum(
                number(m.get("amps")) is not None for m in ms if "diode" in m["b"]
            )
            if base
            else None,
            "cables_with_meters": sum(
                len(r) > 8 and r[7] is not None and r[8] is not None for r in base.get("tuyaux", [])
            )
            if base
            else None,
            "authorized_grids": len(me.get("reseaux", [])) if me else None,
            "substation_reserve_seen": any(m.get("bank") for m in ms),
            "inventory_sync": bool(s.frames.get("inventaire_joueur")),
        },
    }
