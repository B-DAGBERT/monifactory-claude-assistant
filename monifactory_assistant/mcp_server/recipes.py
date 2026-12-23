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
from monifactory_assistant.production import planner
from monifactory_assistant.production import recipes as material
from monifactory_assistant.production.acquisition import capture_stamp

from .multiblocks import CLEANROOM, EBF, THRESHOLD, floor_tier, max_recipe_kelvin

_ID = re.compile(r"[a-z0-9_.-]+:[a-z0-9_./-]+")
_OUTPUT = re.compile(r"(?:(\d{1,12})x )?([a-z0-9_.-]+:[a-z0-9_./-]+)(?: \((\d{1,3})%\))?")
_NOT_RECIPE = re.compile(r"^emi:|^emi_loot:|loot|multiblock_info$|:info$|diagram")
# Only for unextended exports. An exact pack file and matching EMI recipe are both required.
_AE2 = "6b670770bcf3c430502de6d2e94f39f2b890b7c36feb6ce9281bc2c3351bc746"
_GT = "d6560d8b695828a763389d3f45e0210ef70c1892c7b1633ac458544905df1a0d"
_CIRCUITS = "96df6fe26e12795b92c0424878e8d9e24fcf6711143a1ab54f3b8e6ab76b0a70"
_CIRCUIT_TAG = re.compile(r"#gtceu:circuits/(ulv|lv|mv|hv|ev|iv|luv|zpm|uv|uhv|uev)")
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
            if (
                isinstance(pair, list)
                and len(pair) >= 2
                and identifier(pair[0])
                and (amount := number(pair[1])) is not None
            ):
                result[pair[0]] += amount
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


def _detail(raw):
    """Ne pas confondre une condition illisible avec l’absence de condition."""
    meta = {}
    if "cleanroom" in raw and type(raw["cleanroom"]) is bool:
        meta["cleanroom"] = raw["cleanroom"]
    for field in ("temperature", "circuit", "amps"):
        value = number(raw.get(field))
        if value is not None and (value <= 32 if field == "circuit" else value > 0):
            meta[field] = value
    for field, cap, admissible in (
        ("conditions", 32, lambda s: re.fullmatch(r"!?[a-zA-Z0-9_./:-]{1,128}", s)),
        ("catalysts", 32, lambda s: _spec(re.sub(r"^[1-9]\d{0,8}x ", "", s))),
        ("fluids", 64, identifier),
    ):
        values = raw.get(field)
        if isinstance(values, list):
            meta[field] = [s for s in values[:cap] if isinstance(s, str) and admissible(s)]
    if any(
        (key not in meta or value != meta[key]) and not (key == "partial" and value is False)
        for key, value in raw.items()
    ):
        meta["details_incomplete"] = True
    return meta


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
        self.ambiguous = set()
        self.skipped = 0
        self.fluids = {"minecraft:water", "minecraft:lava"}
        self.ae2_rule = self.gt_rule = self.circuit_rule = False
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
            self.circuit_rule = self._matches(
                pack / "kubejs/startup_scripts/registry/item_registry.js", _CIRCUITS
            )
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
        self.ambiguous_tags = {}
        tags = self.tree._tag_table()
        for key, tag_members in tags.items():
            parts = key.split("/", 4)
            if len(parts) != 5:
                continue
            tag = f"#{parts[3]}:{parts[4]}"
            if _spec(tag):
                if parts[2] == "fluid" and tag_members:
                    same_name = tags.get(f"emi:/tag/item/{parts[3]}/{parts[4]}")
                    if same_name:
                        # decrireIngredient n'écrit que la location, sans le registre.
                        self.ambiguous_tags[tag] = sorted(
                            {i for i in (*same_name, *tag_members) if identifier(i)}
                        )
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
        self.declared = number(manifest.get("nombre"))
        self.details_partial = 0 if manifest.get("details") == 1 else None
        if (
            type(manifest.get("version", 1)) is not int
            or type(manifest.get("details", 0)) is not int
            or manifest.get("details", 0) not in (0, 1)
            or "ratees" in manifest
            and self.failed is None
        ):
            raise ValueError("Version ou indicateurs de l’export invalides.")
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

        def details(data):
            if manifest.get("details") != 1:
                return
            if not isinstance(data.get("details"), dict) or data.get("generation") != manifest.get(
                "generation"
            ):
                raise ValueError("Détails de recettes invalides.")
            local_ids = {
                fields[2]
                for line in data["recettes"]
                if isinstance(line, str) and len(fields := line.split(" | ", 3)) >= 3
            }
            for rid, meta in data["details"].items():
                if rid not in local_ids or not isinstance(meta, dict):
                    raise ValueError("Complément sans recette dans sa partie EMI.")
                if not identifier(rid):
                    self.details_partial += 1
                    continue
                detail = _detail(meta)
                if rid in self.details and self.details[rid] != detail:
                    self.ambiguous.add(rid)
                if detail.get("details_incomplete"):
                    self.details_partial += 1
                self.details[rid] = detail

        # Le lecteur commun vérifie aussi la génération de chaque partie et l'effectif.
        for line in super().catalog_lines(manifest_path, visit_part=details):
            category, _, body = line.partition(" | ")
            if len(line) > 16384 or not identifier(category) or " => " not in body:
                self.skipped += 1
                continue
            yield line

    def coverage(self):
        """Cohérence des fragments locaux. Aucune attestation du pack distant."""
        verified = self.catalog.version == 3
        generation_complete = verified and self.failed == 0 and not self.skipped
        return {
            "indexed": True,
            "parts": len(self.catalog.parts),
            "declared": self.declared,
            "failed": self.failed,
            "skipped": self.skipped,
            "details_partial": self.details_partial,
            "ambiguous_ids": len(self.ambiguous),
            "generation_verified": verified,
            "generation_complete": generation_complete,
            "complete": generation_complete and self.details_partial == 0 and not self.ambiguous,
        }

    def publish_provider_catalog(self, folder, lines, machine_lines):
        """Le serveur ne publie aucun fichier. Index inversé des entrées pour les machines IDLE."""
        rejected = set()
        tags = {}
        for line in lines:
            fields = line.split(" | ", 3)
            if len(fields) < 3 or not identifier(fields[2]):
                continue
            tag = fields[0] == "emi:tag"
            if not tag and _NOT_RECIPE.search(fields[0]):
                continue
            lookup = tags if tag else self.by_id
            if fields[2] in lookup and lookup[fields[2]] != line:
                self.ambiguous.add(fields[2])
                rejected.add(lookup[fields[2]])
            if fields[2] in self.ambiguous:
                rejected.add(line)
            lookup[fields[2]] = line
            if fields[0].startswith("gtceu:"):
                left = fields[1].partition(" => ")[0]
                for part in set(left.split(" + ")):
                    spec = part.partition("x ")[2] or part
                    for member in spec.split("|"):
                        if _spec(member):
                            self.by_input[member].append(line)
        # Aucun écrasement par l'ordre des parties. Écarter aussi les variantes
        # des index de recherche, même quand les produits de ces lignes diffèrent.
        if self.ambiguous:
            for rid in self.ambiguous:
                self.by_id.pop(rid, None)
                self.details.pop(rid, None)
            for table in (self.by_output, self.by_category, self.by_input):
                for key, entries in table.items():
                    if not rejected.isdisjoint(entries):
                        table[key] = [line for line in entries if line not in rejected]
        for meta in self.details.values():
            fluids = meta.get("fluids")
            if isinstance(fluids, list):
                self.fluids.update(f for f in fluids[:64] if identifier(f))

    def members(self, spec):
        if spec in self.ambiguous_tags:
            return self.ambiguous_tags[spec]
        return [i for i in self.tree.tag_members(spec) if identifier(i)]

    def universal_hint(self, spec):
        # Le client 24 peut ne publier que trois membres d'un tag. Le registre local
        # décrit le pack de départ, pas les datapacks actifs ni les choix d'AE2.
        if not self.circuit_rule or spec in self.ambiguous_tags:
            return None
        match = _CIRCUIT_TAG.fullmatch(spec)
        if not match:
            return None
        tier = match[1]
        members = self.tree._tag_table().get("emi:/tag/item/gtceu/circuits/" + tier)
        if not members:
            return None
        item = f"kubejs:{tier}_universal_circuit"
        if item in self.fluids:
            return None
        return {
            "item": item,
            "source": "item_registry.js#96df6fe2",
            "visible_in_emi_export": item in members,
        }

    def consumers(self, item):
        for key in [item, *self.tags_by_item.get(item, ())]:
            yield from self.by_input.get(key, ())

    def meta(self, recipe: Recipe) -> dict:
        meta = dict(self.details.get(recipe.recipe_id, {}))
        meta.pop("fluids", None)
        if "circuit" not in meta and any(
            value.split("x ", 1)[-1] == "gtceu:programmed_circuit"
            for value in meta.get("catalysts", ())
        ):
            meta["circuit_unknown"] = True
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
        if self.ambiguous:
            limits.append(f"{len(self.ambiguous)} identifiants EMI contradictoires écartés.")
        if self.details_partial:
            limits.append(f"{self.details_partial} compléments EMI incomplets.")
        if self.catalog.version != 3 or self.failed is None:
            limits.append("Ancien export EMI sans preuve complète de génération.")
        if self.skipped:
            limits.append(f"{self.skipped} lignes EMI invalides ou trop longues ignorées.")
        if not self.details:
            limits.append("Ancien export EMI. Conditions et catalyseurs incomplets.")
        if not self.machine_of:
            limits.append("Correspondance machines_recettes.txt indisponible.")
        return limits


@lru_cache(maxsize=12288)
def parsed(line: str) -> Recipe | None:
    if re.search(r"\d{13}", line):
        return None
    body = line.partition(" | ")[2].partition(" | ")[0]
    left, _, right = body.partition(" => ")
    if left and any(
        not re.fullmatch(r"(?:[0-9]{1,12}x )?\S+(?: \([0-9]{1,3}%\))?", token)
        for token in left.split(" + ")
    ):
        return None
    if right and len(outputs(line)) != len(right.split(" + ")):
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
    keep = Counter()
    facts = index.meta(recipe)
    for value in facts.get("catalysts", ()):
        n, sep, spec = value.partition("x ")
        keep[spec if sep else n] += int(n) if sep else 1
    for part in recipe.inputs:
        if dimension_marker(recipe, part.spec):
            continue
        if part.spec == "gtceu:programmed_circuit" and "circuit" in facts:
            continue
        if part.spec not in keep:
            # Un moule recyclé est la matière détruite. Le suffixe d'outil
            # reconnu par CraftTree ne lui confère pas d'usage illimité.
            yield part, recipe.category in _RECYCLING_TYPES or part.consumed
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

# EMI distingue le broyage des minerais sans modifier le type natif
# du Macerator ni les règles de consommation des outils.
_DISPLAY_TYPES = {**_RECYCLING_TYPES, "gtceu:ore_crushing": "gtceu:macerator"}


def _native_category(recipe):
    kind = _DISPLAY_TYPES.get(recipe.category)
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
    state = machine.get("s")
    if state in ("WORKING", "WAITING", "SUSPEND", "IDLE"):
        row["state"] = state
        current = machine.get("rc")
        if state == "WORKING" and isinstance(current, dict) and identifier(current.get("id")):
            row["busy_with_other_recipe"] = current["id"] != recipe.recipe_id
    if recipe.category == "gtceu:gas_collector":
        unknown.append("dimension")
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
    elif facts.get("circuit_unknown"):
        unknown.append("circuit")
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


def _assign(options, needs, stock):
    """Réaffecter les variantes communes sans multiplier le stock par le nombre de tags."""
    choices = [
        sorted({k for k in members if stock.get(k, 0) > 0}, key=lambda k: (-stock[k], k))
        for members in options
    ]
    free = {k: stock[k] for members in choices for k in members}
    assigned = [Counter() for _ in choices]
    users = defaultdict(set)
    budget = 32_768

    def path(slot, visited):
        # Chercher une augmentation dans le graphe résiduel. Un besoin déjà
        # couvert peut changer de variante uniquement si son total est préservé.
        nonlocal budget
        for key in choices[slot]:
            budget -= 1
            if budget <= 0:
                return None
            if free[key]:
                return free[key], [(slot, key)]
        for key in choices[slot]:
            if key in visited:
                continue
            visited.add(key)
            for other in sorted(users[key]):
                if other in visited:
                    continue
                visited.add(other)
                found = path(other, visited)
                if found:
                    capacity, route = found
                    return min(capacity, assigned[other][key]), [(slot, key), *route]
        return None

    for slot, goal in enumerate(needs):
        while goal and budget > 0:
            found = path(slot, {slot})
            if not found:
                break
            capacity, route = found
            amount = min(goal, capacity)
            goal -= amount
            previous = None
            for current, key in route:
                if previous is not None:
                    assigned[current][previous] -= amount
                    if not assigned[current][previous]:
                        del assigned[current][previous]
                        users[previous].remove(current)
                assigned[current][key] += amount
                users[key].add(current)
                previous = key
            free[previous] -= amount
    return assigned, budget <= 0


def installed_tools(index, recipe, observed):
    """Catalyseurs observés dans un même poste, sans débit du stock général."""
    required = [part for part, consumed in ingredients(index, recipe) if not consumed]
    if not required:
        return {}
    members = [index.members(part.spec) for part in required]
    if any(key in index.fluids for choices in members for key in choices):
        return {}
    needs = [part.quantity for part in required]
    matches = {}
    facts = index.meta(recipe)
    for machine in installed(index, recipe, observed):
        if not machine.get("ei") or machine.get("items_partial"):
            continue
        fit = machine_fit(recipe, facts, machine)
        if fit["blockers"] or not fit["position"]:
            continue
        contents = {k: v for k, v in quantities(machine["ei"]).items() if k not in index.fluids}
        assigned, clipped = _assign(members, needs, contents)
        if not clipped and all(sum(a.values()) == n for a, n in zip(assigned, needs)):
            matches[tuple(fit["position"])] = [k for counts in assigned for k in counts]
    return matches


def _input_rows(index, recipe, stock, batches, *, equipped=False, target=None, seed=0):
    slots = sorted(
        ((index.members(p.spec), p, used) for p, used in ingredients(index, recipe)),
        key=lambda slot: len(slot[0]),
    )
    needs = [
        p.quantity * (batches if used and not (seed and p.spec == target) else min(batches, 1))
        for _, p, used in slots
    ]
    ambiguous = [
        part.spec in index.ambiguous_tags or len({key in index.fluids for key in members}) > 1
        for members, part, _ in slots
    ]
    choices = [
        []
        if conflict or (equipped and not used)
        else [k for k in members if k != target or seed and p.spec == target]
        for (members, p, used), conflict in zip(slots, ambiguous)
    ]
    assigned, clipped = _assign(choices, needs, stock)
    for (members, part, consumed), need, evidence, conflict in zip(
        slots, needs, assigned, ambiguous
    ):
        local = need if equipped and not consumed and not conflict else 0
        line = {
            "spec": part.spec,
            "quantity": need,
            "consumed": consumed,
            "covered": dict(evidence),
            "unconfirmed": need - local - sum(evidence.values()),
        }
        if local:
            line["already_equipped"] = local
        if seed and consumed and part.spec == target and batches > 1:
            line["recycled_from_batches"] = seed * (batches - 1)
            line["quantity"] += line["recycled_from_batches"]
        if clipped:
            line["allocation_partial"] = True
        if conflict:
            line["unit_conflict"] = True
        if len(members) != 1 or members[0] != part.spec:
            line.update(options=members[:12], option_count=len(members))
        else:
            line["stock_seen"] = stock.get(part.spec)
        if not conflict and (
            part.spec in index.fluids or members and all(m in index.fluids for m in members)
        ):
            line["unit"] = "mB"
        yield line


def _seed_batches(index, recipe, target, known, need, seed, guaranteed):
    """Seul Production décide du nombre de cycles en présence d’une amorce."""
    unit = (
        material.Resource("fluid", target, "mB")
        if target in index.fluids
        else material.Resource("item", target, "item")
    )
    projection = material.Recipe(
        recipe.recipe_id,
        recipe.category,
        (material.Ingredient((material.Amount(unit, seed),)),),
        (material.Output(material.Amount(unit, guaranteed)),),
    )
    ledger = planner.StockLedger(
        (planner.StockSource("conditional", (material.Amount(unit, known),)),) if known else ()
    )
    result = planner.plan(
        material.Catalog(1, (projection,)), material.Amount(unit, known + need), ledger
    )
    return result.steps[0].batches


def _stock_batches(index, recipe, stock, batches, rows, *, target, seed, equipped):
    """Lots entiers finançables par l'indice de stock, bornés par la demande."""
    if batches == 0:
        return 0
    if (
        batches is None
        or not rows
        or any(row.get("unit_conflict") or row.get("allocation_partial") for row in rows)
    ):
        return None
    missing = [row for row in rows if row["unconfirmed"]]
    if not missing:
        return batches
    if any(not any(k in stock for k in index.members(row["spec"])) for row in missing):
        # Une clé absente du relevé ne prouve pas une quantité nulle.
        return None
    if batches == 1:
        return 0
    if all("options" not in row for row in rows):
        # CraftTree regroupe les lignes du même ID. Les outils et l'amorce
        # restent nécessaires même pour un seul lot.
        if any(not row["consumed"] or row["spec"] == target for row in missing):
            return 0
        return min(
            (row["quantity"] - row["unconfirmed"]) // (row["quantity"] // batches)
            for row in missing
        )
    if sum(row.get("option_count", 1) for row in rows) > 256 or batches > 10_000_000:
        return None
    # Quand deux tags visent la même pile, ramener chaque quantité au
    # prorata de son affectation initiale perd des solutions. Réaffecter
    # pour le lot testé. Au plus 24 essais pour une requête MCP valide.
    low, high = 0, batches
    while high - low > 1:
        mid = (low + high) // 2
        test = list(
            _input_rows(index, recipe, stock, mid, equipped=equipped, target=target, seed=seed)
        )
        if any(row.get("allocation_partial") for row in test):
            return None
        if any(row["unconfirmed"] for row in test):
            high = mid
        else:
            low = mid
    return low


def _yields(index, produced, batches):
    """Somme sur les lignes d'un même produit. Une chance arrondie n'est pas garantie."""
    guaranteed, mean = Counter(), Counter()
    for entry in produced:
        key = entry["item"]
        if entry["chance"] == 1 and not entry.get("rounded_to_100"):
            guaranteed[key] += entry["amount"]
        mean[key] += entry["amount"] * entry["chance"]
    return [
        {
            "item": key,
            "unit": "mB" if key in index.fluids else "item",
            "minimum": guaranteed[key] * batches,
            "mean": round(average * batches, 6),
        }
        for key, average in mean.items()
    ]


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
    if not need:
        batches = 0
    seed = sum(p.quantity for p, used in ingredients(index, recipe) if used and p.spec == target)
    if seed and need:
        batches = (
            _seed_batches(index, recipe, target, stock.get(target, 0), need, seed, guaranteed)
            if guaranteed > seed
            else None
        )
    candidates = [m for m in observed if _fits_tier(recipe, m) and m.get("f") != 0]
    equipped = installed_tools(index, recipe, candidates)

    def station_rank(pair):
        machine, fit = pair
        state, active = machine.get("s"), machine.get("rc")
        # À compatibilité égale, éviter de détourner un poste déjà occupé.
        same = (
            state == "WORKING" and isinstance(active, dict) and active.get("id") == recipe.recipe_id
        )
        activity = 0 if same or state == "IDLE" else 2 if state in ("WORKING", "WAITING") else 1
        return (
            len(fit["blockers"]),
            len(fit["unknown"]),
            activity,
            tuple(fit["position"] or ()) not in equipped,
            fit["position"] or [],
        )

    fits = [(m, machine_fit(recipe, facts, m)) for m in observed]
    _, best = min(fits, key=station_rank, default=(None, None))
    available = [m for m, fit in fits if not fit["blockers"] and not fit["unknown"]]
    has_tools = bool(best and tuple(best["position"] or ()) in equipped)
    cycles = batches if batches is not None else 1
    rows = list(
        _input_rows(index, recipe, stock, cycles, equipped=has_tools, target=target, seed=seed)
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
        "condition_matches": len(available),
        "idle_matches": sum(m.get("s") == "IDLE" for m in available),
        "equipped_matches": len(equipped),
        "best_machine": best,
        "missing_inputs": sum(bool(r["unconfirmed"]) for r in rows),
        "consumed_items": sum(
            r["quantity"]
            for r in rows
            if r["consumed"] and r.get("unit") != "mB" and not r.get("unit_conflict")
        ),
        "consumed_mb": sum(r["quantity"] for r in rows if r["consumed"] and r.get("unit") == "mB"),
        **facts,
    }
    if any(row.get("unit_conflict") for row in rows):
        result["unit_conflict"] = True
    if cycles > 1:
        # Production ne réinjecte que les amorces de la cible. Un autre
        # contenant retourné exigerait de prouver sa variante et son retour.
        returned = {
            entry["item"]
            for entry in produced
            if entry["item"] != target and entry["chance"] == 1 and not entry.get("rounded_to_100")
        }
        if returned:
            common = sorted(
                {
                    key
                    for row in rows
                    if row["consumed"]
                    for key in index.members(row["spec"])
                    if key in returned
                }
            )
            if common:
                result["returned_inputs_not_credited"] = common
    if not facts.get("details_incomplete"):
        funded = _stock_batches(
            index, recipe, stock, batches, rows, target=target, seed=seed, equipped=has_tools
        )
        if funded is not None:
            result.update(
                stock_batches_for_request=funded,
                stock_net_output=funded * (guaranteed - seed),
                stock_output_unit="mB" if target in index.fluids else "item",
            )
    if seed:
        result.update(startup_required=seed, net_per_batch=guaranteed - seed)
        if guaranteed <= seed:
            result["conditions_unverified"] = ["no_net_growth"]
    if recipe.category == "gtceu:gas_collector":
        result["conditions_unverified"] = ["dimension"]
        result["dimension_markers"] = [
            p.spec for p in recipe.inputs if dimension_marker(recipe, p.spec)
        ]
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
    elif (
        facts.get("details_incomplete")
        or facts.get("circuit_unknown")
        or result.get("conditions_unverified")
        or best
        and (best["blockers"] or best["unknown"])
        or not best
        and (facts.get("conditions") or facts.get("cleanroom"))
    ):
        readiness = "conditions"
    elif result["missing_inputs"]:
        readiness = "missing_inputs"
    else:
        readiness = "candidate"
    result["readiness"] = readiness
    if detail != "summary":
        for row in rows:
            if hint := index.universal_hint(row["spec"]):
                row["universal_candidate"] = hint
        result.update(
            inputs=rows,
            outputs=produced,
            yields=_yields(index, produced, cycles),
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
        if item in index.ambiguous_tags:
            limits.append("Tag homonyme d’objet et de fluide. Registre à confirmer dans EMI.")
    elif item not in index.by_output and item not in index.by_id:
        words = re.findall(r"[a-z0-9]+", item.lower())
        ids = [i for i in index.items if identifier(i) and words and all(w in i for w in words)]
        ids.sort(key=lambda i: (i != item, len(i), i))
    else:
        ids = None
    if ids is not None:
        return {
            "summary": f"{len(ids)} identifiants visibles dans EMI.",
            **(
                {"universal_candidate": hint}
                if item.startswith("#") and (hint := index.universal_hint(item))
                else {}
            ),
            "catalog": index.coverage(),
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
                -min(need, row.get("stock_net_output", 0)),
            ),
            "time": row["total_ticks"],
            "energy": row["total_eu"],
            "yield": -row["mean_per_batch"],
            "machines": station,
            "cost": (
                bool(row.get("unit_conflict")),
                not row["guaranteed_per_batch"],
                row["consumed_items"],
                row["consumed_mb"],
            ),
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
    if any(row.get("unit_conflict") for row in rows):
        limits.append(
            "Unités ambiguës. Les lignes concernées restent hors des coûts en objets et en mB."
        )
    if any(row.get("returned_inputs_not_credited") for row in rows):
        limits.append(
            "Coût brut prudent. Les retours intermédiaires hors cible ne sont pas réaffectés "
            "entre lots sans preuve de variante et de récupération."
        )
    if any(row.get("recycling_input") for row in rows):
        limits.append(
            "Le recyclage consomme l’objet d’origine. Vérifier son usage avant de sacrifier un équipement."
        )
    limits.append(
        "Lots indicatifs sur les seuls ID observés, bornés par la demande. "
        "Vérifier NBT, droits, conditions, bonus et cadence réelle."
    )
    summary = f"{len(rows)} recettes pour {quantity} × {target}."
    if known is not None:
        summary += f" Déjà observé × {known}, reste à couvrir × {need}."
    return {
        "summary": summary,
        "catalog": index.coverage(),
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
        if (
            best.get("circuit_unknown")
            or "circuit" in best
            and best["circuit"] != machine.get("ci")
        ):
            diagnosis.append(
                {
                    "cause": "Integrated Circuit à vérifier",
                    "confidence": "possible",
                    "expected": best.get("circuit"),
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
