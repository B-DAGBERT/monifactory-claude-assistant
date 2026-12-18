"""Lecture de l'index EMI et projections conditionnelles, sans publication de catalogue."""

from __future__ import annotations

import hashlib
import json
import re
import stat
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path

from monifactory_assistant.game.craft_tree import (
    ALWAYS_AVAILABLE,
    CraftTree,
    Ingredient,
    Possessions,
    Recipe,
    parse_recipe,
    tier_name,
    tier_of_machine,
)
from monifactory_assistant.game.recipes import RecipeIndex as GameIndex
from monifactory_assistant.production.acquisition import capture_stamp

from .multiblocks import CLEANROOM, EBF, THRESHOLD, floor_tier, max_recipe_kelvin

_ID = re.compile(r"[a-z0-9_.-]+:[a-z0-9_./-]+")
_OUTPUT = re.compile(r"(?:(\d{1,12})x )?([a-z0-9_.-]+:[a-z0-9_./-]+)(?: \((\d{1,3})%\))?")
_NOT_RECIPE = re.compile(r"^emi:|^emi_loot:|loot|multiblock_info$|:info$|diagram")
# Only for unextended exports. An exact pack file and matching EMI recipe are both required.
_AE2 = "6b670770bcf3c430502de6d2e94f39f2b890b7c36feb6ce9281bc2c3351bc746"
_GT = "d6560d8b695828a763389d3f45e0210ef70c1892c7b1633ac458544905df1a0d"
_MAX_PART = 32 * 1024**2
_MAX_TOTAL = 96 * 1024**2
_MAX_ROWS = 512


def identifier(value) -> bool:
    return isinstance(value, str) and len(value) <= 256 and bool(_ID.fullmatch(value))


def position(value) -> list[int] | None:
    if (
        isinstance(value, list)
        and len(value) == 3
        and all(
            type(n) in (float, int) and -30_000_000 <= n <= 30_000_000 and n == int(n)
            for n in value
        )
    ):
        return [int(n) for n in value]
    return None


def number(value, default=None):
    if type(value) in (int, float) and 0 <= value <= 2**53 and int(value) == value:
        return int(value)
    return default


def _spec(value: str) -> bool:
    return (
        isinstance(value, str)
        and len(value) <= 1024
        and all(identifier(s.removeprefix("#")) for s in value.split("|"))
    )


def quantities(entries) -> Counter:
    result = Counter()
    if isinstance(entries, list):
        for pair in entries[:256]:
            if isinstance(pair, list) and len(pair) >= 2 and identifier(pair[0]):
                result[pair[0]] += number(pair[1], 0)
    return result


def machines(base: dict) -> list[dict]:
    rows = [
        m
        for m in base.get("machines", [])
        if isinstance(m, dict) and identifier(m.get("b")) and "anc" not in m
    ]
    # Seul le Controller connaît ses receveurs. La proximité ne donne aucune preuve.
    links = defaultdict(list)
    for m in rows:
        clean = m.get("clean")
        if (
            m["b"] != CLEANROOM
            or m.get("f") != 1
            or m.get("parts_partial")
            or not isinstance(clean, dict)
            or not isinstance(clean.get("receivers"), list)
            or not position(m.get("p"))
        ):
            continue
        ready, amount = clean.get("ready"), number(clean.get("amount"))
        if (
            type(ready) is not bool
            or amount is not None
            and (amount > 100 or ready != (amount >= THRESHOLD))
        ):
            ready = None
        for value in clean["receivers"][:128]:
            if p := position(value):
                links[tuple(p)].append({"ready": ready, "room": m["p"]})
    if links:
        for i, m in enumerate(rows):
            point = position(m.get("p"))
            if point and (rooms := links.get(tuple(point))):
                clean = rooms[0] if len(rooms) == 1 and "clean" not in m else {"ready": None}
                rows[i] = {**m, "clean": clean}
    return rows


def _stamp(path: Path):
    # N'autoriser ni FIFO, ni liens physiques ou symboliques, y compris les parents.
    if path.resolve(strict=False) != path.absolute():
        raise ValueError("Lien dans les sources du catalogue.")
    value = capture_stamp(path)
    if value is not None:
        info = path.lstat()
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_nlink != 1
            or getattr(info, "st_file_attributes", 0) & 0x400
        ):
            raise ValueError("Source du catalogue non régulière.")
    return value


class RecipeIndex(GameIndex):
    """Une génération locale. Le manifeste, chaque partie et les machines sont surveillés."""

    def __init__(self, directory: Path):
        # Sur macOS /var est un alias de /private/var. Résoudre l'instance avant
        # d'interdire les liens dans kubejs/assistant et dans les sources du pack.
        directory = directory.absolute()
        directory = directory.parent.parent.resolve() / directory.parent.name / directory.name
        self.stamps = {}
        self.details: dict[str, dict] = {}
        self.by_id = {}
        self.by_input = defaultdict(list)
        self.skipped = 0
        self.fluids = {"minecraft:water", "minecraft:lava"}
        self.ae2_rule = self.gt_rule = False
        self._watch(directory / "machines_recettes.txt", 1024**2)
        super().__init__(directory)
        # Le fichier de catégories est un export externe. Ne pas propager de libellés
        # dans les suggestions du planificateur qui attend des identifiants de machine.
        self.machines = {
            kind: [name for name in names if identifier(name)]
            for kind, names in self.machines.items()
            if identifier(kind)
        }
        if directory.name == "assistant" and directory.parent.name == "kubejs":
            pack = directory.parent.parent
            self.ae2_rule = self._matches(pack / "kubejs/server_scripts/mods/AE2.js", _AE2)
            self.gt_rule = self._matches(pack / "mods/gtceu-1.20.1-7.5.3.jar", _GT)
            if self.ae2_rule:
                self.fluids.update(
                    (
                        "gtceu:polyethylene",
                        "gtceu:polytetrafluoroethylene",
                        "gtceu:polybenzimidazole",
                    )
                )
        if not self.valid():
            raise ValueError("Catalogue modifié pendant sa lecture.")
        self.tree = CraftTree(self, Possessions())
        self.tags_by_item = defaultdict(list)
        for key, tag_members in self.tree._tag_table().items():
            parts = key.split("/", 4)
            if len(parts) != 5:
                continue
            tag = f"#{parts[3]}:{parts[4]}"
            if _spec(tag):
                for member in tag_members:
                    if identifier(member):
                        self.tags_by_item[member].append(tag)
                        if parts[2] == "fluid":
                            self.fluids.add(member)
        self.items = sorted(set(self.by_output) | set(self.by_input) | set(self.machine_of))

    def _watch(self, path, limit):
        stamp = _stamp(path)
        if stamp and stamp[2] > limit:
            raise ValueError("Source du catalogue trop volumineuse.")
        self.stamps[path] = stamp
        return stamp

    def _matches(self, path, expected):
        try:
            if self._watch(path, _MAX_PART):
                with path.open("rb") as stream:
                    digest = hashlib.sha256()
                    for block in iter(lambda: stream.read(1024 * 1024), b""):
                        digest.update(block)
                return digest.hexdigest() == expected
        except (ValueError, OSError):
            pass
        return False

    def valid(self) -> bool:
        try:
            return all(_stamp(path) == old for path, old in self.stamps.items())
        except (OSError, ValueError, RuntimeError):
            return False

    def catalog_lines(self, manifest_path):
        self._watch(manifest_path, 64 * 1024)
        manifest = json.loads(manifest_path.read_bytes())
        if not isinstance(manifest, dict) or type(manifest.get("parties")) is not int:
            raise ValueError("Manifeste illisible.")
        self.timestamp = number(manifest.get("t"))
        self.failed = number(manifest.get("ratees"))
        count, group = manifest["parties"], manifest.get("groupe")
        if not 1 <= count <= 128 or not 1 <= number(manifest.get("nombre"), 0) <= 400000:
            raise ValueError("Taille du catalogue hors limites.")
        if manifest.get("version", 1) in (1, 2):
            prefix = "recettes_"
        elif manifest.get("version") == 3 and group in ("a", "b"):
            prefix = f"recettes_{group}_"
        else:
            raise ValueError("Génération EMI inconnue.")
        total = 0
        for n in range(count):
            path = manifest_path.with_name(f"{prefix}{n}.json")
            stamp = self._watch(path, _MAX_PART)
            if not stamp or not 0 < (total := total + stamp[2]) <= _MAX_TOTAL:
                raise ValueError("Partie absente ou catalogue trop volumineux.")
            if manifest.get("details") == 1:
                data = json.loads(path.read_bytes())
                if not isinstance(data, dict) or not isinstance(data.get("details", {}), dict):
                    raise ValueError("Détails de recettes invalides.")
                for rid, meta in data.get("details", {}).items():
                    if identifier(rid) and isinstance(meta, dict):
                        self.details[rid] = meta
                        fluids = meta.get("fluids")
                        if isinstance(fluids, list):
                            self.fluids.update(f for f in fluids[:64] if identifier(f))
        # Le lecteur commun vérifie aussi la génération de chaque partie et l'effectif.
        for line in super().catalog_lines(manifest_path):
            if len(line) > 16384:
                self.skipped += 1
                continue
            yield line

    def publish_provider_catalog(self, folder, lines, machine_lines):
        """Le serveur ne publie aucun fichier. Index inversé des entrées pour les machines IDLE."""
        for line in lines:
            fields = line.split(" | ", 3)
            if len(fields) < 3 or _NOT_RECIPE.search(fields[0]) or not identifier(fields[2]):
                continue
            self.by_id[fields[2]] = line
            if fields[0].startswith("gtceu:"):
                left = fields[1].partition(" => ")[0]
                for part in set(left.split(" + ")):
                    spec = part.partition("x ")[2] or part
                    for member in spec.split("|"):
                        if _spec(member):
                            self.by_input[member].append(line)

    def members(self, spec):
        return [i for i in self.tree.tag_members(spec) if identifier(i)]

    def consumers(self, item):
        for key in [item, *self.tags_by_item.get(item, ())]:
            yield from self.by_input.get(key, ())

    def meta(self, recipe: Recipe) -> dict:
        raw = self.details.get(recipe.recipe_id, {})
        meta = {}
        if type(raw.get("cleanroom")) is bool:
            meta["cleanroom"] = raw["cleanroom"]
        if raw.get("partial") is True:
            meta["details_incomplete"] = True
        for field in ("temperature", "circuit", "amps"):
            value = number(raw.get(field))
            if value is not None and (field != "circuit" or value <= 32):
                meta[field] = value
        conditions = raw.get("conditions")
        if isinstance(conditions, list):
            meta["conditions"] = [
                s
                for s in conditions[:32]
                if isinstance(s, str) and re.fullmatch(r"!?[a-zA-Z0-9_./:-]{1,128}", s)
            ]
        catalysts = raw.get("catalysts")
        if isinstance(catalysts, list):
            meta["catalysts"] = [
                s
                for s in catalysts[:32]
                if isinstance(s, str) and _spec(re.sub(r"^\d{1,9}x ", "", s))
            ]
        if (
            self.ae2_rule
            and "cleanroom" not in meta
            and "conditions" not in meta
            and recipe.category == "gtceu:assembler"
            and re.fullmatch(r"kubejs:assembler/ae2/\d+[km]_storage_assembler", recipe.recipe_id)
            and recipe.duration == 200
            and recipe.eut == 240
        ):
            meta.update(cleanroom=True, inferred_from="KubeJS AE2.js#6b670770")
        if (
            self.gt_rule
            and "catalysts" not in meta
            and recipe.category == "gtceu:laser_engraver"
            and re.fullmatch(
                r"gtceu:laser_engraver/engrave_[a-z0-9_]+_gem_to_[a-z0-9_]+", recipe.recipe_id
            )
            and recipe.duration == 300
            and recipe.eut == 240
        ):
            meta.update(catalysts=["#forge:lenses/white"], inferred_from="GTCEu 7.5.3#d6560d8b")
        return meta

    def limits(self):
        limits = []
        if self.failed:
            limits.append(f"{self.failed} recettes non exportées par EMI.")
        if self.skipped:
            limits.append(f"{self.skipped} lignes EMI trop longues ignorées.")
        if not self.details:
            limits.append("Ancien export EMI. Conditions et catalyseurs incomplets.")
        if not self.machine_of:
            limits.append("Correspondance machines_recettes.txt indisponible.")
        return limits


@lru_cache(maxsize=12288)
def parsed(line: str) -> Recipe | None:
    if re.search(r"\d{13}", line):
        return None
    row = parse_recipe(line)
    if (
        row is None
        or not identifier(row.recipe_id)
        or not identifier(row.category)
        or _NOT_RECIPE.search(row.category)
        or len(row.inputs) > 64
        or len(row.outputs) > 64
        or not all(_spec(i.spec) and 0 < i.quantity <= 10**12 for i in row.inputs)
        or not all(identifier(i) and 0 < n <= 10**12 for i, n in row.outputs)
    ):
        return None
    return row


def dimension_marker(recipe: Recipe, spec: str) -> bool:
    return recipe.category == "gtceu:gas_collector" and (
        spec.startswith("gtceu:")
        and spec.endswith("_marker")
        or spec.startswith("telepastries:")
        and spec.endswith("_cake")
    )


def ingredients(index: RecipeIndex, recipe: Recipe):
    """Ne pas multiplier un catalyseur et ne pas compter un double affichage EMI."""
    keep = {}
    facts = index.meta(recipe)
    for value in facts.get("catalysts", ()):
        n, sep, spec = value.partition("x ")
        keep[spec if sep else n] = int(n) if sep else 1
    for part in recipe.inputs:
        if dimension_marker(recipe, part.spec):
            continue
        if part.spec == "gtceu:programmed_circuit" and "circuit" in facts:
            continue
        if part.spec not in keep:
            yield part, part.consumed
    for spec, amount in keep.items():
        if amount > 0 and spec != "gtceu:programmed_circuit" and not dimension_marker(recipe, spec):
            yield Ingredient(spec, amount), False


def outputs(line: str) -> list[dict]:
    result = []
    for value in line.partition(" => ")[2].partition(" | ")[0].split(" + "):
        match = _OUTPUT.fullmatch(value.strip())
        if match and identifier(match[2]):
            n, percent = int(match[1] or "1"), int(match[3] or "100")
            if n > 0 and percent <= 100:
                row = {"item": match[2], "amount": n, "chance": percent / 100}
                if match[3] == "100":
                    # Seules les chances < 1 ont un suffixe dans decrireStack.
                    row["rounded_to_100"] = True
                result.append(row)
    return result


# GTCEu 7.5.3, RecyclingRecipes. EMI sépare ces catégories d’affichage
# alors que le poste conserve le type natif. Aucun alias par suffixe seul.
_RECYCLING_TYPES = {
    "gtceu:macerator_recycling": "gtceu:macerator",
    "gtceu:extractor_recycling": "gtceu:extractor",
    "gtceu:arc_furnace_recycling": "gtceu:arc_furnace",
}


def _native_category(recipe):
    kind = _RECYCLING_TYPES.get(recipe.category)
    if kind and recipe.recipe_id.startswith(kind + "/"):
        return kind
    return recipe.category


def compatible(index, recipe, machine):
    """True/False seulement si le type est connu, sans conclure sur l'alimentation."""
    name = machine.get("b")
    actual = machine.get("rt")
    if isinstance(actual, list) and actual and all(identifier(k) for k in actual):
        if recipe.category in actual:
            return True
        return _native_category(recipe) in actual and name in index.machines.get(
            recipe.category, ()
        )
    if name in index.machine_of:
        return name in index.machines.get(recipe.category, ())
    return None


def _recipe_tier(machine):
    """Un Controller expose le voltage de recette dans ev. ot concerne l'overclock."""
    voltage = number(machine.get("ev"))
    if voltage and machine.get("f") == 1 and not machine.get("parts_partial"):
        return floor_tier(voltage)
    return tier_of_machine(machine.get("b", ""))


def _fits_tier(recipe, machine):
    tier = _recipe_tier(machine)
    return tier is None or recipe.tier is None or tier >= recipe.tier


def installed(index, recipe, observed):
    for machine in observed:
        if (
            machine.get("f") != 0
            and compatible(index, recipe, machine)
            and _fits_tier(recipe, machine)
        ):
            yield machine


def machine_fit(recipe, facts, machine):
    """Conditions du poste observé, indépendamment du stock et de la puissance livrée."""
    tier = _recipe_tier(machine)
    blockers, unknown = [], []
    row = {
        "machine": machine.get("b"),
        "position": position(machine.get("p")),
        "tier": tier_name(tier),
        "blockers": blockers,
        "unknown": unknown,
    }
    if machine.get("f") == 0:
        blockers.append("unformed")
    if machine.get("on") == 0 or machine.get("s") == "SUSPEND":
        blockers.append("disabled")
    if not _fits_tier(recipe, machine):
        blockers.append("tier")
    elif recipe.tier is not None and tier is None:
        unknown.append("tier")
    if "temperature" in facts:
        coil = machine.get("coil")
        temp = number(coil[1]) if isinstance(coil, list) and len(coil) > 1 else None
        if (
            machine.get("b") == EBF
            and machine.get("f") == 1
            and temp
            and temp <= 100_000
            and tier is not None
        ):
            row["max_recipe_kelvin"] = max_recipe_kelvin(temp, tier)
            if row["max_recipe_kelvin"] < facts["temperature"]:
                blockers.append("temperature")
        else:
            unknown.append("temperature")
    if "circuit" in facts:
        row["circuit"] = number(machine.get("ci"))
        if row["circuit"] is None:
            unknown.append("circuit")
        elif row["circuit"] != facts["circuit"]:
            blockers.append("circuit")
    if facts.get("cleanroom"):
        clean = machine.get("clean")
        ready = clean.get("ready") if isinstance(clean, dict) else None
        if isinstance(clean, dict) and position(clean.get("room")):
            row["room"] = clean["room"]
        if ready is False:
            blockers.append("cleanroom")
        elif ready is not True:
            unknown.append("cleanroom")
    if facts.get("details_incomplete") or any(
        not (facts.get("cleanroom") and key in ("cleanroom", "gtceu:cleanroom"))
        for key in facts.get("conditions", ())
    ):
        unknown.append("conditions")
    modes = machine.get("rt")
    if isinstance(modes, list) and len(modes) > 1:
        active = number(machine.get("ra"))
        if active is None or active >= len(modes):
            unknown.append("mode")
        elif modes[active] not in (recipe.category, _native_category(recipe)):
            blockers.append("mode")
    return row


def _input_rows(index, recipe, stock, batches):
    # Affecter d'abord les entrées à choix restreint. Un stock ne couvre qu'une demande.
    slots = []
    for part, consumed in ingredients(index, recipe):
        members = index.members(part.spec)
        slots.append((members, part, consumed))
    used = Counter()
    for members, part, consumed in sorted(slots, key=lambda x: len(x[0])):
        need = part.quantity * (batches if consumed else min(batches, 1))
        evidence = {}
        for key in sorted(members, key=lambda k: -stock.get(k, 0)):
            take = min(need - sum(evidence.values()), max(0, stock.get(key, 0) - used[key]))
            if take:
                evidence[key] = take
                used[key] += take
            if sum(evidence.values()) >= need:
                break
        line = {
            "spec": part.spec,
            "quantity": need,
            "consumed": consumed,
            "covered": dict(evidence),
            "unconfirmed": need - sum(evidence.values()),
        }
        if len(members) != 1 or members[0] != part.spec:
            line.update(options=members[:12], option_count=len(members))
        else:
            line["stock_seen"] = stock.get(part.spec)
        if part.spec in index.fluids or members and all(m in index.fluids for m in members):
            line["unit"] = "mB"
        yield line


def _comparison(index, recipe, line, target, need, stock, observed, detail):
    facts = index.meta(recipe)
    produced = outputs(line)
    guaranteed = sum(
        o["amount"]
        for o in produced
        if o["item"] == target and o["chance"] == 1 and not o.get("rounded_to_100")
    )
    average = sum(o["amount"] * o["chance"] for o in produced if o["item"] == target)
    batches = (need + guaranteed - 1) // guaranteed if guaranteed else None
    rows = list(_input_rows(index, recipe, stock, batches if batches is not None else 1))
    candidates = [m for m in observed if _fits_tier(recipe, m) and m.get("f") != 0]

    def station_rank(pair):
        machine, fit = pair
        state, active = machine.get("s"), machine.get("rc")
        # À compatibilité égale, éviter de détourner un poste déjà occupé.
        same = (
            state == "WORKING" and isinstance(active, dict) and active.get("id") == recipe.recipe_id
        )
        activity = 0 if same or state == "IDLE" else 2 if state in ("WORKING", "WAITING") else 1
        return len(fit["blockers"]), len(fit["unknown"]), activity, fit["position"] or []

    _, best = min(
        ((m, machine_fit(recipe, facts, m)) for m in observed),
        key=station_rank,
        default=(None, None),
    )
    ticks = recipe.duration
    amps = facts.get("amps")
    eut = recipe.eut * (amps or 1) if recipe.eut is not None else None
    duration = ticks * batches if ticks is not None and batches is not None else None
    result = {
        "recipe": recipe.recipe_id,
        "category": recipe.category,
        "required_tier": tier_name(recipe.tier),
        "nominal_eut": eut,
        "ticks": ticks,
        "guaranteed_per_batch": guaranteed,
        "mean_per_batch": round(average, 6),
        "batches": batches,
        "total_ticks": duration,
        "total_eu": duration * eut if duration is not None and eut is not None else None,
        "mean_per_min": round(1200 * average / ticks, 6) if ticks else None,
        "machines_seen": len(candidates),
        "best_machine": best,
        "missing_inputs": sum(bool(r["unconfirmed"]) for r in rows),
        "consumed_items": sum(
            r["quantity"] for r in rows if r["consumed"] and r.get("unit") != "mB"
        ),
        "consumed_mb": sum(r["quantity"] for r in rows if r["consumed"] and r.get("unit") == "mB"),
        **facts,
    }
    if recipe.category == "gtceu:gas_collector":
        result["conditions_unverified"] = ["dimension"]
    if recipe.category.endswith("_recycling"):
        # Le tri alphabétique pourrait sacrifier un moule ou un hatch avant
        # une plaque du métal recherché. Ne pas inférer leur valeur en EU.
        material = target.removesuffix("_dust")
        forms = {material + suffix for suffix in ("_plate", "_ingot", "_nugget", "_rod")}
        items = [r["spec"] for r in rows if r["consumed"] and r.get("unit") != "mB"]
        result["recycling_input"] = (
            "material_form"
            if material != target and items and forms.issuperset(items)
            else "review"
        )
    if not need:
        readiness = "covered_target"
    elif not guaranteed:
        readiness = "probabilistic"
    elif best is None and recipe.category not in ALWAYS_AVAILABLE:
        readiness = "machine_unconfirmed"
    elif result.get("conditions_unverified") or best and (best["blockers"] or best["unknown"]):
        readiness = "conditions"
    elif result["missing_inputs"]:
        readiness = "missing_inputs"
    else:
        readiness = "candidate"
    result["readiness"] = readiness
    if detail != "summary":
        result.update(
            inputs=rows,
            outputs=produced,
            input_basis="lot unique" if batches is None else "total",
            installed=[
                {"machine": m["b"], "position": position(m.get("p"))} for m in candidates[:4]
            ],
        )
        if detail == "detailed":
            result["machine_types"] = [
                m for m in index.machines.get(recipe.category, ()) if identifier(m)
            ][:32]
    return result


def query(
    index: RecipeIndex,
    item: str,
    quantity: int,
    sort: str,
    stock: dict[str, int],
    base: dict,
    detail: str,
) -> dict:
    limits = index.limits()
    if item.startswith("#"):
        ids = sorted(set(index.members(item)))
        limits.append("Membres visibles dans EMI, listes de variantes parfois raccourcies.")
    elif item not in index.by_output and item not in index.by_id:
        words = re.findall(r"[a-z0-9]+", item.lower())
        ids = [i for i in index.items if identifier(i) and words and all(w in i for w in words)]
        ids.sort(key=lambda i: (i != item, len(i), i))
    else:
        ids = None
    if ids is not None:
        return {
            "summary": f"{len(ids)} identifiants visibles dans EMI.",
            "observations": [
                {"item": i, "recipes": len(index.by_output.get(i, ())), "stock_seen": stock.get(i)}
                for i in ids
            ],
            "diagnosis": [],
            "limitations": limits,
        }
    observed = machines(base)
    rows = []
    if item in index.by_output:
        target = item
        lines = index.by_output[item]
    else:
        lines = [index.by_id[item]]
        target = next((o["item"] for o in outputs(lines[0])), item)
    known = stock.get(target)
    need = max(0, quantity - (known or 0))
    if len(lines) > _MAX_ROWS:
        limits.append(f"Comparaison bornée aux {_MAX_ROWS} premières lignes sur {len(lines)}.")
    stations = {}
    for line in lines[:_MAX_ROWS]:
        recipe = parsed(line)
        if recipe is not None:
            if recipe.category not in stations:
                stations[recipe.category] = [m for m in observed if compatible(index, recipe, m)]
            rows.append(
                _comparison(
                    index, recipe, line, target, need, stock, stations[recipe.category], detail
                )
            )

    def priority(row):
        fit = row["best_machine"]
        if fit is None:
            station = 0 if row["category"] in ALWAYS_AVAILABLE else 3
        else:
            station = 2 if fit["blockers"] else int(bool(fit["unknown"]))
        recycling = row["category"].endswith("_recycling")
        order = {
            "stock": (
                not row["guaranteed_per_batch"],
                row["readiness"] not in ("candidate", "covered_target"),
                recycling and station >= 2,
                row["missing_inputs"],
                station,
                recycling,
                row.get("recycling_input") == "review",
            ),
            "time": row["total_ticks"],
            "energy": row["total_eu"],
            "yield": -row["mean_per_batch"],
            "machines": station,
            "cost": (not row["guaranteed_per_batch"], row["consumed_items"], row["consumed_mb"]),
        }
        value = order.get(sort, row["missing_inputs"])
        return (
            value is None,
            value,
            not row["guaranteed_per_batch"],
            station,
            row["missing_inputs"],
            recycling,
            row["recipe"],
        )

    rows.sort(key=priority)
    if any(row.get("recycling_input") for row in rows):
        limits.append(
            "Le recyclage consomme l’objet d’origine. Vérifier son usage avant de sacrifier un équipement."
        )
    limits.append(
        "Calcul indicatif sur les quantités observées. NBT, conditions, bonus et cadence réelle à vérifier."
    )
    summary = f"{len(rows)} recettes pour {quantity} × {target}."
    if known is not None:
        summary += f" Déjà observé × {known}, reste à couvrir × {need}."
    return {
        "summary": summary,
        "observations": rows,
        "diagnosis": [],
        "limitations": limits,
        "stock_seen": known,
        "target": target,
        "quantity_to_cover": need,
        "sort": sort,
        "readiness_counts": dict(Counter(r["readiness"] for r in rows)),
    }


def routes(index: RecipeIndex, machine: str, item: str, limit: int = 8) -> list[dict]:
    """Transformations candidates. Aucun filtre, transfert ni débit réel n'est déduit."""
    rows = []
    for line in dict.fromkeys(index.consumers(item)):
        recipe = parsed(line)
        if recipe and compatible(index, recipe, {"b": machine}):
            tier = tier_of_machine(machine)
            if recipe.tier is None or tier is None or tier >= recipe.tier:
                rows.append(
                    {
                        "recipe": recipe.recipe_id,
                        "outputs": outputs(line),
                        "inputs": [[i.spec, i.quantity] for i in recipe.inputs],
                        "ticks": recipe.duration,
                        **index.meta(recipe),
                    }
                )
        if len(rows) >= limit:
            break
    return rows


def diagnose(index: RecipeIndex, machine: dict, item: str = "") -> dict:
    """Comparer un inventaire de machine aux recettes du produit ou des entrées observées."""
    contents = quantities(machine.get("ei"))
    fluids = quantities(machine.get("fi"))
    limits = index.limits()
    if item and item in index.by_id and item not in index.by_output:
        candidates = [index.by_id[item]]
    elif item:
        candidates = index.by_output.get(item, ())
    else:
        matches = Counter()
        for key in (contents | fluids).keys():
            matches.update(set(index.consumers(key)))
        candidates = sorted(matches, key=lambda k: (-matches[k], k))
    if len(candidates) > _MAX_ROWS:
        limits.append(f"Recherche bornée à {_MAX_ROWS} recettes sur {len(candidates)} candidates.")
    rows = []
    for line in candidates[:_MAX_ROWS]:
        recipe = parsed(line)
        if recipe is None:
            continue
        compatible_type = compatible(index, recipe, machine)
        # Le même ID peut être déclaré à la fois comme objet et comme fluide.
        # L'export enrichi fixe alors l'unité, le relevé seul ne les additionne jamais.
        stock = {key: n for key, n in contents.items() if key not in index.fluids}
        stock.update({key: n for key, n in fluids.items() if key in index.fluids})
        inputs = list(_input_rows(index, recipe, stock, 1))
        missing = [row for row in inputs if row["unconfirmed"]]
        covered = sum(bool(i["covered"]) for i in inputs)
        if not item and not covered:
            continue
        facts = index.meta(recipe)
        fit = machine_fit(recipe, facts, machine)
        if recipe.category == "gtceu:gas_collector":
            fit["unknown"].append("dimension")
        rows.append(
            {
                "recipe": recipe.recipe_id,
                "category": recipe.category,
                "inputs": inputs,
                "outputs": outputs(line),
                "inputs_covered": not missing,
                "missing_inputs": len(missing),
                "matching_inputs": covered,
                "machine_compatible": compatible_type,
                "nominal_tier": tier_name(recipe.tier),
                "insufficient_tier": "tier" in fit["blockers"],
                "blockers": fit["blockers"],
                "unknown": fit["unknown"],
                **{k: fit[k] for k in ("room", "max_recipe_kelvin") if k in fit},
                **facts,
            }
        )
    rows.sort(
        key=lambda r: (
            r["missing_inputs"],
            -r["matching_inputs"],
            r["machine_compatible"] is not True,
            len(r["blockers"]),
            len(r["unknown"]),
            r["recipe"],
        )
    )
    diagnosis = []
    if rows:
        best = rows[0]
        if best["machine_compatible"] is False:
            diagnosis.append(
                {
                    "cause": "Machine incompatible avec la recette candidate",
                    "confidence": "confirmed" if item and best["inputs_covered"] else "possible",
                    "evidence": [best["recipe"], best["category"], machine.get("b")],
                    "correction": f"Vérifier le Pattern Provider et choisir {best['category']}.",
                    "energy": "Davantage d’énergie ne corrige pas cette incompatibilité.",
                }
            )
        elif best["insufficient_tier"]:
            diagnosis.append(
                {
                    "cause": "Tier nominal insuffisant",
                    "confidence": "probable",
                    "evidence": [best["recipe"], best["nominal_tier"]],
                }
            )
        if "temperature" in best["blockers"]:
            diagnosis.append(
                {
                    "cause": "Température estimée insuffisante",
                    "confidence": "probable",
                    "priority": "P2",
                    "evidence": [best["recipe"], best["max_recipe_kelvin"], best["temperature"]],
                    "correction": "Comparer les coils et le tier de recette avant de modifier les hatches.",
                }
            )
        if "mode" in best["blockers"]:
            diagnosis.append(
                {
                    "cause": "Mode de machine incompatible avec la recette",
                    "confidence": "probable",
                    "priority": "P2",
                    "evidence": [best["recipe"], best["category"], number(machine.get("ra"))],
                    "correction": "Vérifier le mode actif et les autres traitements desservis par ce poste.",
                }
            )
        if "circuit" in best and best["circuit"] != machine.get("ci"):
            diagnosis.append(
                {
                    "cause": "Integrated Circuit à vérifier",
                    "confidence": "possible",
                    "expected": best["circuit"],
                    "observed": number(machine.get("ci")),
                }
            )
        clean = machine.get("clean")
        if best.get("cleanroom") and not (isinstance(clean, dict) and clean.get("ready") is True):
            diagnosis.append(
                {
                    "cause": "Cleanroom requise",
                    "confidence": "possible",
                    "evidence": [best.get("inferred_from", best["recipe"])],
                    "ready": clean.get("ready") if isinstance(clean, dict) else None,
                }
            )
        if not best["inputs_covered"]:
            missing = [i for i in best["inputs"] if i["unconfirmed"]]
            absent_fluids = [i for i in missing if i.get("unit") == "mB"]
            if absent_fluids:
                reason = (
                    "Volume de fluide insuffisant"
                    if any(r["covered"] for r in absent_fluids)
                    else (
                        "Fluide attendu différent du contenu observé"
                        if fluids
                        else "Fluide non observé"
                    )
                )
                diagnosis.append(
                    {
                        "cause": reason,
                        "confidence": "possible",
                        "evidence": absent_fluids,
                        "fluids_seen": dict(fluids),
                    }
                )
            other = [i for i in missing if i not in absent_fluids]
            if other:
                diagnosis.append(
                    {
                        "cause": "Entrées non confirmées ou insuffisantes",
                        "confidence": "possible",
                        "evidence": other,
                    }
                )
        if len([r for r in rows if r["inputs_covered"] and r["machine_compatible"]]) > 1:
            diagnosis.append(
                {
                    "cause": "Plusieurs recettes compatibles avec les entrées",
                    "confidence": "possible",
                    "correction": "Vérifier circuit et mode.",
                }
            )
    if not contents and not fluids:
        limits.append("Aucune entrée lisible pour confirmer une recette active.")
    limits.append(
        "Correspondance par ID et quantité. Les entrées non observées, variantes NBT et l'intention restent à vérifier."
    )
    return {
        "summary": f"{len(rows)} recettes candidates, {len(diagnosis)} pistes.",
        "observations": rows,
        "diagnosis": diagnosis,
        "limitations": limits,
    }
