"""Santé des producteurs. Ne jamais rendre un message d'exception provenant du jeu."""

from __future__ import annotations

import re
from collections import Counter

from . import __version__, jobs
from .ports import PAINT_MODS, PREVIOUS_PAINT_MOD
from .recipes import number
from .snapshots import Source, digest

SUPPORTED_MODS = ("1.0.0-shared.90", PREVIOUS_PAINT_MOD, *PAINT_MODS)
EXPECTED = {"client": 24, "server": 15, "mod": SUPPORTED_MODS[-1]}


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


def readiness(world=None, base=None, me=None, conflict=False):
    """Séparer version déclarée, producteurs présents et champs effectivement vus."""
    from .patterns import _cpu_status

    version = number((world or {}).get("v"))

    def compare(target):
        if conflict:
            return "conflict"
        if not version:
            return "unknown"
        if version < target:
            return "older"
        return "reported" if version == target else "different"

    result = {
        "server_16": compare(16),
        "server_17": compare(17),
        "server_18": compare(18),
        "server_19": compare(19),
        "server_20": compare(20),
        "server_21": compare(21),
        "crafting_status_seen": None,
        "pattern_format": number((me or {}).get("pattern_format")),
        "patterns_omitted": number((me or {}).get("patterns_omis")),
        "base_server": number((base or {}).get("version_serveur")),
        "patterns_server": number((me or {}).get("version_serveur")),
        "identified_jobs_seen": None,
        "providers_reported": None,
        "providers_masked": number((me or {}).get("masques")),
        "cpu_coverage_complete": None,
        "active_tick_counters": None,
        "next_checks": [],
    }
    checks = result["next_checks"]
    if not world:
        checks.append("nearby_survey")
    if not base:
        checks.append("base_survey")
    if not me:
        checks.append("authorized_me_survey")
    if conflict:
        checks.append("matching_versions")
        return result
    if version and version < 16:
        checks.append("server_16_for_identity")
    if version and version < 17:
        checks.append("server_17_for_pattern_diagnostics")
    if (version or result["patterns_server"]) in (15, 16, 17, 18):
        checks.append("server_19_for_crafting_status")
    if (version or result["patterns_server"]) in (15, 16, 17, 18, 19):
        checks.append("server_20_for_me_ports")
    if (
        version == 20
        and me
        and (
            me.get("patterns_omis")
            or isinstance(me.get("grid_scan"), dict)
            and me["grid_scan"].get("limited") is True
        )
    ):
        checks.append("server_21_for_grids_and_variants")
    if base:
        result["active_tick_counters"] = sum(
            number(m.get("active_ticks")) is not None for m in base["machines"]
        )
        if any(not number(m.get("machine_epoch")) for m in base["machines"]):
            checks.append("machine_identity")
    if me:
        if result["patterns_server"] == 21:
            from .patterns import coverage

            info = coverage(me, "summary").get("pattern_coverage", {})
            result["specific_occurrences"] = (
                info.get("specific_occurrences") if not info.get("count_conflict") else None
            )
        if result["patterns_server"] in (20, 21):
            from .me_ports import read

            topology = read(me)
            result.update(
                grid_scan_limited=me["grid_scan"].get("limited")
                if isinstance(me.get("grid_scan"), dict)
                else None,
                me_ports_seen=len(topology.faces) if topology.available else None,
                me_ports_partial=topology.partial,
            )
            if topology.partial:
                checks.append("me_ports_coverage")
        cpus, _ = _cpu_status(me, None, {}, limit=jobs.MAX_CPUS)
        status_count = sum(
            bool(cpu.get("job", {}).get("crafting_status", {}).get("entries"))
            for cpu in cpus["crafting_cpus"]
        )
        if status_count:
            result["crafting_status_seen"] = status_count
        if result["patterns_server"] in (19, 20, 21) and cpus["busy_seen"] and not status_count:
            checks.append("check_crafting_status")
        cpu_samples = not (
            cpus["cpus_partial"]
            or cpus["cpus_truncated"]
            or me.get("erreurs")
            or me.get("masques")
            or me.get("droits_indisponibles")
        )
        complete = jobs.cpu_coverage(me, cpus)
        if me.get("patterns_omis") or me.get("masques"):
            checks.append("pattern_coverage")
        if (
            version == 17
            and result["providers_masked"]
            and base
            and any(
                block.get("b") == "expatternprovider:assembler_matrix_pattern"
                for block in base.get("me", [])
            )
        ):
            checks.append("server_18_for_matrix")
        result["cpu_coverage_complete"] = complete
        if isinstance(me.get("providers"), list):
            result["providers_reported"] = len(me["providers"])
        # Le serveur 16 peut omettre des patterns tout en publiant les CPU
        # contrôlés. Garder uniquement les témoins positifs de cette trame.
        partial_patterns = (
            cpu_samples
            and result["patterns_server"] == 16
            and me.get("tronque") is True
            and number(me.get("patterns_omis"), 0) > 0
            and me.get("erreurs") == []
            and all(
                grid.get("node_authorized") is True and grid.get("cpus_partial") is False
                for grid in me["reseaux"]
            )
        )
        comparable = jobs.cpu_samples_allowed(me, cpus)
        if comparable or partial_patterns:
            identified = sum(
                bool(
                    cpu.get("active")
                    and cpu.get("busy")
                    and cpu.get("grid_epoch")
                    and cpu.get("cpu_epoch")
                    and cpu.get("job", {}).get("job_epoch")
                )
                for cpu in cpus["crafting_cpus"]
            )
            if identified or complete:
                result["identified_jobs_seen"] = identified
        if not complete:
            checks.append("complete_me_survey")
        if comparable and result["identified_jobs_seen"]:
            checks.append("second_sample_same_job")
        elif complete:
            checks.append("active_job_identity")
    return result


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
    mismatch = [
        k
        for k, v in versions.items()
        if v is not None
        and v != EXPECTED[k]
        and not (k == "server" and v in (16, 17, 18, 19, 20, 21))
        and not (k == "mod" and v in SUPPORTED_MODS)
    ]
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
                "complete": None,
                "generation_verified": None,
            }
            if catalog["indexed"]:
                catalog.update(s.catalog().coverage())
            s.observed_files["recettes_info"] = s.reader.cache["recettes_info"][0]
            s.sources["recettes_info"] = Source(
                "recettes_info.json",
                "HISTORICAL",
                t,
                max(0, s.now - t),
                digest(stamp),
                {"manifest_only": not catalog["indexed"]},
            )
    except (OSError, ValueError, TypeError, RecursionError):
        pass
    ms = base.get("machines", [])
    ports = s.port_details()
    return {
        "connected": True,
        "readiness": readiness(world, base, me, status == "conflict"),
        "compatibility": {
            **versions,
            "mcp": __version__,
            "loaded": components,
            "expected": EXPECTED,
            "status": status,
            "different": mismatch,
            "supported_server": [15, 16, 17, 18, 19, 20, 21],
            "recommended_server": 21,
            "supported_mod": list(SUPPORTED_MODS),
        },
        "collection_errors": errors,
        "catalog": catalog,
        "coverage": {
            "port_paint": dict(Counter(p["paint"]["state"] for p in ports.values())),
            "machines": len(ms) if base else None,
            "dated_stations": sum(bool(number(m.get("sample_ms"))) for m in ms) if base else None,
            "station_identities": sum(bool(number(m.get("machine_epoch"))) for m in ms)
            if base
            else None,
            "grid_identities": sum(bool(number(g.get("grid_epoch"))) for g in me.get("reseaux", []))
            if me
            else None,
            "working_with_recipe": sum(
                m.get("s") == "WORKING"
                and isinstance(m.get("rc"), dict)
                and not m["rc"].get("partial")
                for m in ms
            )
            if base
            else None,
            "delivery_counters": None,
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
