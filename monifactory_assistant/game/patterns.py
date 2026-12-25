"""Patterns AE2 du réseau ME comparés à la meilleure voie accessible au joueur.

En solo, le mod relève les patterns encodés du réseau ME proche sur le serveur intégré ; sur un
serveur dédié, c’est le script serveur. Les deux lisent les Pattern Providers (AE2, ExtendedAE)
et les ME Pattern Buffers de GregTech, avec la machine que chacun alimente et le stock ME. Le
mod ajoute les noms affichés et écrit patterns_me.json.

Ce module ne lit aucun fichier. Pour chaque pattern, il retrouve la recette encodée dans le
catalogue du tour et la compare aux autres recettes du même objet faisables avec la progression
du joueur : tension atteinte, machines possédées ou fabricables. Il suit aussi la chaîne sous
chaque voie jusqu’aux stocks : patterns du joueur d’abord, recette la plus simple sinon.
"""

import math
import re
import time
from dataclasses import dataclass

from monifactory_assistant.game.craft_tree import (
    ALWAYS_AVAILABLE,
    FULL_STOCK,
    MAX_MEMBERS,
    NATURAL_RESOURCES,
    ONLY_RECYCLED,
    CraftTree,
    Possessions,
    electric_tier,
    parse_recipe,
    tier_name,
)

KINDS = {
    "ae2:crafting_pattern": "crafting",
    "ae2:processing_pattern": "processing",
    "ae2:smithing_table_pattern": "smithing",
    "ae2:stonecutting_pattern": "stonecutting",
}
PATTERN_WORDS = frozenset(
    {
        "pattern",
        "patterns",
        "patern",
        "paterns",
        "patron",
        "patrons",
        "autocraft",
        "autocrafts",
        "autocrafting",
        "provider",
        "providers",
    }
)
MAX_PATTERNS = 400  # patterns comparés au plus pour « vérifie mes patterns »
MAX_CHAIN = 80  # patterns d’une chaîne demandée pour un objet
MAX_CHAIN_DEPTH = 8
MAX_LISTED = 40
MAX_CHARS = 10_000
MAX_WALK = 200  # objets retenus sous une voie ; au-delà, deux voies ne se départagent plus
MAX_WALK_DEPTH = 24
MIN_SAVING = 0.10  # entrées : économie minimale signalée
MIN_STEPS = 2  # chaîne : écart minimal signalé
MIN_SPEEDUP = 2  # vitesse : gain minimal signalé
INGOT_MB = 144
# Pseudo-recettes d’EMI (infos, diagrammes, butin de coffre) : jamais la voie d’un pattern.
_NOT_A_RECIPE = re.compile(r"^emi:|^emi_loot:|loot|multiblock_info$|:info$|diagram")
# Rendus après le craft : outils d’un pattern de crafting, circuits, moules, formes, lentilles.
# Les tags d’outils du catalogue complètent cette liste.
_KEPT = re.compile(
    r"_(?:hammer|mining_hammer|file|wrench|saw|buzzsaw|chainsaw|screwdriver|wire_cutter|mortar"
    r"|knife|butchery_knife|crowbar|mallet|plunger|scythe|rolling_pin)$"
    r"|_mold$|_shape$|_lens$|^gtceu:programmed_circuit$"
)
# Gardés par la machine GregTech : un pattern processing qui les pousse en remet un à chaque
# craft, et ils s’entassent dans la machine.
_STAYS_IN_MACHINE = re.compile(r"_mold$|_shape$|_lens$|^gtceu:programmed_circuit$")
# Formes GregTech d’un matériau, en unités de matière (1 = un lingot, une poudre ou une gemme).
# Les préfixes passent avant la forme simple : tiny_steel_dust est de l’acier, pas « tiny_steel ».
_FORMS = (
    ("tiny_", "_dust", 1 / 9),
    ("small_", "_dust", 1 / 4),
    ("", "_dust", 1),
    ("hot_", "_ingot", 1),
    ("", "_ingot", 1),
    ("", "_nugget", 1 / 9),
    ("double_", "_plate", 2),
    ("dense_", "_plate", 9),
    ("", "_plate", 1),
    ("long_", "_rod", 1),
    ("", "_rod", 1 / 2),
    ("", "_bolt", 1 / 8),
    ("", "_screw", 1 / 8),
    ("", "_ring", 1 / 4),
    ("small_", "_gear", 1),
    ("", "_gear", 4),
    ("", "_foil", 1 / 4),
    ("", "_round", 1 / 9),
    ("small_", "_spring", 1 / 4),
    ("", "_spring", 1),
    ("", "_single_wire", 1 / 2),
    ("", "_double_wire", 1),
    ("", "_quadruple_wire", 2),
    ("", "_octal_wire", 4),
    ("", "_hex_wire", 8),
    ("fine_", "_wire", 1 / 8),
    ("", "_frame", 2),
    ("", "_block", 9),
    ("chipped_", "_gem", 1 / 4),
    ("flawed_", "_gem", 1 / 2),
    ("flawless_", "_gem", 2),
    ("exquisite_", "_gem", 4),
    ("", "_gem", 1),
)
_VANILLA = {
    "minecraft:redstone": ("redstone", 1),
    "minecraft:glowstone_dust": ("glowstone", 1),
    "minecraft:diamond": ("diamond", 1),
    "minecraft:emerald": ("emerald", 1),
    "minecraft:lapis_lazuli": ("lapis", 1),
    "minecraft:quartz": ("nether_quartz", 1),
    "minecraft:coal": ("coal", 1),
    "minecraft:amethyst_shard": ("amethyst", 1),
}
MISSING = (
    "Patterns AE2 : aucun relevé lisible. Il se fait à l’ouverture du menu de l’assistant, près "
    "du réseau ME : par le mod en solo, par le script serveur à jour sur un serveur dédié. "
    "Dis-le au joueur au lieu de deviner ses patterns."
)


def wants_patterns(words):
    return bool(PATTERN_WORDS & set(words))


def _int(value):
    return int(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _number(value):
    """1, 0.5, 0.125 : sans zéros inutiles."""
    return f"{value:.3g}" if value != int(value) else str(int(value))


@dataclass(frozen=True)
class Pattern:
    kind: str
    recipe_id: str | None
    inputs: tuple  # ((variante, …), quantité par craft) ; la première variante est encodée
    outputs: tuple  # ((id, quantité), …) ; la première sortie est la principale
    providers: tuple  # indices dans Survey.providers
    in_me: tuple = ()  # par entrée : stock ME de toutes ses variantes, ou None

    @property
    def primary(self):
        return self.outputs[0][0]

    @property
    def made(self):
        return self.outputs[0][1]

    def stocked(self, index):
        return self.in_me[index] if index < len(self.in_me) else None


def parse_pattern(raw):
    """Pattern du relevé, ou None s’il est illisible ou sans sortie."""
    if not isinstance(raw, dict):
        return None
    outputs = {}
    for entry in raw.get("o") if isinstance(raw.get("o"), list) else ():
        if isinstance(entry, list) and len(entry) == 2 and isinstance(entry[0], str):
            amount = _int(entry[1])
            if ":" in entry[0] and amount and amount > 0:
                outputs[entry[0]] = outputs.get(entry[0], 0) + amount
    if not outputs:
        return None
    inputs = {}
    for entry in raw.get("i") if isinstance(raw.get("i"), list) else ():
        if (
            not isinstance(entry, list)
            or len(entry) not in (2, 3)
            or not isinstance(entry[0], list)
        ):
            continue
        variants = tuple(dict.fromkeys(v for v in entry[0] if isinstance(v, str) and ":" in v))
        amount = _int(entry[1])
        if not variants or not amount or amount <= 0:
            continue
        stocked = _int(entry[2]) if len(entry) == 3 else None
        known = inputs.setdefault(variants, [0, None])
        known[0] += amount
        if stocked is not None and stocked >= 0:
            known[1] = max(known[1] or 0, stocked)
    definition = raw.get("d") if isinstance(raw.get("d"), str) else ""
    recipe_id = raw.get("r") if isinstance(raw.get("r"), str) and raw.get("r") else None
    indices = raw.get("pv") if isinstance(raw.get("pv"), list) else []
    providers = tuple(dict.fromkeys(p for p in map(_int, indices) if p is not None and p >= 0))
    return Pattern(
        KINDS.get(definition, definition.rpartition(":")[2] or "inconnu"),
        recipe_id,
        tuple((variants, amount) for variants, (amount, _) in inputs.items()),
        tuple(outputs.items()),
        providers,
        tuple(stocked for _, stocked in inputs.values()),
    )


@dataclass
class Survey:
    patterns: list
    providers: list
    stock: dict  # stock ME : objets des patterns et gros stocks
    names: dict
    fluids: frozenset
    age_s: int
    grids: int
    masked: int
    truncated: bool
    dimension: str


def read_survey(data, now_ms=None):
    """Le relevé patterns_me.json mis en forme, ou None s’il est illisible."""
    if not isinstance(data, dict) or _int(data.get("v")) != 1:
        return None
    if not isinstance(data.get("patterns"), list) or not isinstance(data.get("providers"), list):
        return None
    received = _int(data.get("recu")) or _int(data.get("t"))
    if received is None or not isinstance(data.get("dimension"), str):
        return None
    now_ms = time.time() * 1000 if now_ms is None else now_ms
    grids = data.get("reseaux") if isinstance(data.get("reseaux"), list) else []
    stock = {}
    for grid in grids:
        items = grid.get("stock") if isinstance(grid, dict) else None
        for item, amount in (items or {}).items() if isinstance(items, dict) else ():
            amount = _int(amount)
            if isinstance(item, str) and amount is not None and amount > 0:
                stock[item] = max(stock.get(item, 0), amount)
    names = data.get("noms") if isinstance(data.get("noms"), dict) else {}
    fluids = data.get("fluides") if isinstance(data.get("fluides"), list) else []
    return Survey(
        [p for p in map(parse_pattern, data["patterns"]) if p is not None],
        [p if isinstance(p, dict) else {} for p in data["providers"]],
        stock,
        {k: v.strip() for k, v in names.items() if isinstance(v, str) and v.strip()},
        frozenset(f for f in fluids if isinstance(f, str)),
        max(0, int((now_ms - received) / 1000)),
        len(grids),
        _int(data.get("masques")) or 0,
        data.get("tronque") is True or bool(data.get("specific_patterns")),
        data["dimension"],
    )


@dataclass(frozen=True)
class Walk:
    """Chaîne sous une voie, jusqu’aux stocks : patterns du joueur d’abord, recette la plus
    simple sinon."""

    made: frozenset = frozenset()  # objets fabriqués en chemin, patterns compris
    todo: frozenset = frozenset()  # dont ceux sans pattern ni stock (64+), et matières à réunir
    machines: tuple = ()  # ((catégorie, machine conseillée), …) à obtenir
    blocked: str | None = None  # objet hors de portée à ta progression


_EMPTY = Walk()


def _capped(items):
    return frozenset(sorted(items)[:MAX_WALK]) if len(items) > MAX_WALK else frozenset(items)


def _merge(walks, made=(), todo=(), machine=None):
    all_made, all_todo, machines, blocked = set(made), set(todo), {}, None
    for walk in walks:
        all_made |= walk.made
        all_todo |= walk.todo
        machines.update(walk.machines)
        blocked = blocked or walk.blocked
    if machine is not None:
        machines.setdefault(*machine)
    return Walk(_capped(all_made), _capped(all_todo), tuple(machines.items()), blocked)


@dataclass
class Finding:
    """Meilleure voie trouvée pour un pattern, avec ses raisons et leur poids."""

    pattern: Pattern
    recipe: object
    status: str
    machine: str | None
    reasons: list
    tradeoffs: list
    score: float


class PatternCheck:
    """Compare chaque pattern relevé aux autres recettes du même objet, avec la progression."""

    def __init__(self, survey, recipes, possessions):
        self.survey = survey
        self.recipes = recipes
        stock = dict(possessions.stock)
        for item, amount in survey.stock.items():
            stock[item] = max(stock.get(item, 0), amount)
        machines = set(possessions.machines)
        machines.update(p["m"] for p in survey.providers if isinstance(p.get("m"), str))
        self.owned = Possessions(stock, frozenset(machines))
        self.outside = possessions.stock  # poches et coffres, hors du réseau ME
        self.tree = CraftTree(recipes, self.owned)
        self.by_output = {}
        for pattern in survey.patterns:
            for item, _ in pattern.outputs:
                self.by_output.setdefault(item, []).append(pattern)
        self._candidates = {}
        self._material = {}
        self._fabricable = {}
        self._identified = {}
        self._categories = None
        self._tools = None
        self._walks = {}
        self._walking = set()

    # ---------- Noms ----------

    def name(self, item):
        known = self.survey.names.get(item)
        return f"{known} [{item}]" if known else item

    def names(self, items, limit=5):
        ordered = sorted(items)
        more = f" et {len(ordered) - limit} autres" if len(ordered) > limit else ""
        return ", ".join(self.name(i) for i in ordered[:limit]) + more

    def amount(self, item, quantity):
        fluid = item in self.survey.fluids or self.recipes_fluid(item)
        return (
            f"{_number(quantity)} mB {self.name(item)}"
            if fluid
            else (f"{_number(quantity)}x {self.name(item)}")
        )

    def recipes_fluid(self, item):
        check = getattr(self.recipes, "material_fluid", None)
        return bool(check(item)) if callable(check) else False

    def category_name(self, category):
        if self._categories is None:
            self._categories = {}
            for jobs in (getattr(self.recipes, "machine_of", {}) or {}).values():
                for job in jobs:
                    self._categories.setdefault(job[0], job[1])
        known = self._categories.get(category)
        return f"{known} ({category})" if known else category

    def recipe_text(self, recipe, item):
        made = " + ".join(self.amount(o, n) for o, n in recipe.outputs if o == item) or item
        ingredients = " + ".join(
            self.amount(i.spec, i.quantity) + ("" if i.consumed else " (rendu)")
            for i in recipe.inputs
        )
        timing = ""
        if recipe.duration or recipe.eut:
            parts = []
            if recipe.duration:
                parts.append(f"{recipe.duration / 20:g} s")
            if recipe.eut:
                parts.append(f"{recipe.eut} EU/t {tier_name(recipe.tier)}")
            timing = f" ({', '.join(parts)})"
        return (
            f"{self.category_name(recipe.category)} · {recipe.recipe_id} : "
            f"{ingredients or 'rien'} → {made}{timing}"
        )

    def pattern_text(self, pattern):
        ingredients = " + ".join(
            self.amount(variants[0], amount) + (" (rendu)" if self.kept(variants[0]) else "")
            for variants, amount in pattern.inputs
        )
        made = " + ".join(self.amount(o, n) for o, n in pattern.outputs)
        return f"{ingredients or 'rien'} → {made}"

    def where(self, pattern):
        """Machines alimentées par les providers du pattern."""
        places = []
        for index in pattern.providers:
            if 0 <= index < len(self.survey.providers):
                provider = self.survey.providers[index]
                machine = provider.get("m")
                label = provider.get("nom") or machine or provider.get("b") or "provider"
                places.append(
                    f"{label} [{machine}]" if machine and label != machine else str(label)
                )
        places = list(dict.fromkeys(places))
        if not places:
            return ""
        more = f" et {len(places) - 3} autres" if len(places) > 3 else ""
        return ", ".join(places[:3]) + more

    def kept(self, item):
        """Outil, moule, circuit ou lentille : rendu après le craft, jamais consommé."""
        if self._tools is None:
            self._tools = self.tree.tool_items()
        return bool(_KEPT.search(item)) or item in self._tools

    # ---------- Recette d’un pattern ----------

    def candidates(self, item):
        """Recettes du catalogue qui produisent l’objet, recyclage compris."""
        if item not in self._candidates:
            found = []
            for line in self.recipes.by_output.get(item, ()):
                recipe = parse_recipe(line)
                if (
                    recipe is not None
                    and recipe.produced(item) > 0
                    and not _NOT_A_RECIPE.search(recipe.category)
                ):
                    found.append(recipe)
            self._candidates[item] = found
        return self._candidates[item]

    def machines_of(self, pattern):
        """Catégories de recettes des machines que ses providers alimentent (None : inconnues)."""
        categories = set()
        machine_of = getattr(self.recipes, "machine_of", {}) or {}
        for index in pattern.providers:
            if 0 <= index < len(self.survey.providers):
                machine = self.survey.providers[index].get("m")
                if isinstance(machine, str):
                    categories.update(job[0] for job in machine_of.get(machine, ()))
        return categories or None

    def match_score(self, pattern, recipe, categories):
        """Ressemblance du pattern à une recette (≥ 1 : c’est elle), None si incompatible."""
        factor = pattern.made / recipe.produced(pattern.primary)
        used, score = set(), 1.0
        for ingredient in recipe.inputs:
            members = set(self.tree.tag_members(ingredient.spec)) or {ingredient.spec}
            slot = next(
                (
                    index
                    for index, (variants, _) in enumerate(pattern.inputs)
                    if index not in used and members & set(variants)
                ),
                None,
            )
            if slot is None:
                if ingredient.consumed:
                    return None
                continue
            used.add(slot)
            expected = ingredient.quantity * factor if ingredient.consumed else None
            if expected is not None and abs(pattern.inputs[slot][1] - expected) > 1e-6 * expected:
                score -= 0.25
        for index, (variants, _) in enumerate(pattern.inputs):
            if index not in used and not self.kept(variants[0]):
                score -= 0.3
        made = {item for item, _ in recipe.outputs}
        score -= 0.2 * sum(1 for item, _ in pattern.outputs[1:] if item not in made)
        # La machine alimentée départage deux recettes proches ; une recette identique
        # reste reconnue même si le provider alimente une autre machine.
        if categories is not None:
            score += 0.5 if recipe.category in categories else -0.2
        if recipe.category.endswith("_recycling"):
            score -= 0.05
        return score

    def identify(self, pattern):
        """Recette du catalogue encodée par le pattern, ou None (recette absente ou modifiée)."""
        key = id(pattern)
        if key not in self._identified:
            self._identified[key] = self._identify(pattern)
        return self._identified[key]

    def _identify(self, pattern):
        candidates = self.candidates(pattern.primary)
        if pattern.recipe_id:
            for recipe in candidates:
                if recipe.recipe_id == pattern.recipe_id:
                    return recipe
        categories = self.machines_of(pattern)
        best, best_score = None, 0.75
        for recipe in candidates:
            score = self.match_score(pattern, recipe, categories)
            if score is not None and score > best_score:
                best, best_score = recipe, score
        return best

    # ---------- Matière consommée ----------

    def material(self, item):
        """(matière, unités) : une forme GregTech se ramène à sa matière, le reste à lui-même."""
        if item in self._material:
            return self._material[item]
        found = _VANILLA.get(item)
        namespace, _, path = item.partition(":")
        if found is None and namespace in ("gtceu", "minecraft"):
            for prefix, suffix, units in _FORMS:
                if path.startswith(prefix) and path.endswith(suffix):
                    material = path[len(prefix) : len(path) - len(suffix)]
                    if material and self.is_material(material):
                        found = (material, units)
                        break
            if found is None and namespace == "gtceu" and self.is_material(path):
                found = (path, 1 / INGOT_MB)  # fluide du matériau, en mB
        self._material[item] = found or (item, 1)
        return self._material[item]

    def is_material(self, name):
        by_name = getattr(self.recipes, "by_name", None) or {}
        return any(
            f"gtceu:{name}_{form}" in by_name.get(f"{name}_{form}", ())
            or f"gtceu:{name}_{form}" in self.recipes.by_output
            for form in ("dust", "ingot", "gem")
        )

    def consumption(self, pairs, made):
        """Matière consommée par objet produit : {matière: unités}."""
        totals = {}
        for item, quantity in pairs:
            if item in NATURAL_RESOURCES or self.kept(item):
                continue
            key, units = self.material(item)
            totals[key] = totals.get(key, 0) + units * quantity / made
        return totals

    def pattern_consumption(self, pattern):
        return self.consumption(
            ((variants[0], amount) for variants, amount in pattern.inputs), pattern.made
        )

    def recipe_consumption(self, recipe, item):
        pairs = []
        for ingredient in recipe.inputs:
            if ingredient.consumed:
                member = self.tree.pick_member(ingredient.spec, ingredient.quantity)
                if member is not None:
                    pairs.append((member, ingredient.quantity))
        return self.consumption(pairs, recipe.produced(item))

    @staticmethod
    def savings(better, worse):
        """[(économie, matière)] si better n’emploie que des matières de worse, jamais plus.

        Les matières GregTech passent avant les autres entrées (eau distillée, lubrifiant).
        """
        for key, units in better.items():
            if key not in worse or units > worse[key] * (1 + 1e-9):
                return []
        found = []
        for key, units in worse.items():
            gain = 1 - better.get(key, 0) / units if units > 0 else 0
            if gain >= MIN_SAVING:
                found.append((gain, key))
        return sorted(found, key=lambda g: (":" in g[1], -g[0], g[1]))

    def material_label(self, key):
        if ":" in key:
            return self.name(key)
        return f"{key.replace('_', ' ').title()} (en équivalent lingot)"

    # ---------- Chaîne sous une voie ----------

    def pattern_needs(self, pattern):
        """Entrées consommées d’un pattern : (variantes, stock ME de l’entrée, seuil)."""
        return [
            (variants, pattern.stocked(index), FULL_STOCK)
            for index, (variants, _) in enumerate(pattern.inputs)
            if not self.kept(variants[0])
        ]

    def recipe_needs(self, recipe):
        """Entrées d’une recette, outils et moules absents compris ; None si un tag est vide."""
        needs = []
        for ingredient in recipe.inputs:
            members = tuple(self.tree.tag_members(ingredient.spec)[:MAX_MEMBERS])
            if not members:
                return None
            # Un outil ou un moule se fabrique une fois : un seul exemplaire suffit.
            needs.append((members, None, FULL_STOCK if ingredient.consumed else 1))
        return needs

    def walk_needs(self, needs):
        walks = []
        for variants, stocked, threshold in needs:
            if any(v in NATURAL_RESOURCES for v in variants):
                continue
            if (stocked or 0) >= threshold or any(
                self.owned.stock.get(v, 0) >= threshold for v in variants
            ):
                continue
            with_pattern = [v for v in variants if v in self.by_output]
            item = (
                with_pattern[0]
                if with_pattern
                else min(variants, key=lambda v: (self.tree.cost(v), v))
            )
            walks.append(self.walk(item))
        return _merge(walks)

    def walk(self, item):
        known = self._walks.get(item)
        if known is not None:
            return known
        if item in self._walking or len(self._walking) >= MAX_WALK_DEPTH:
            return _EMPTY  # boucle de patterns ou chaîne trop profonde : pas comptée
        self._walking.add(item)
        try:
            result = self._walk(item)
        finally:
            self._walking.discard(item)
        self._walks[item] = result
        return result

    def _walk(self, item):
        if item in NATURAL_RESOURCES or self.owned.stock.get(item, 0) >= FULL_STOCK:
            return _EMPTY
        patterns = self.by_output.get(item)
        if patterns:
            return _merge([self.walk_needs(self.pattern_needs(patterns[0]))], made=(item,))
        recipe = self.tree.chosen(item)
        if recipe is not None and _NOT_A_RECIPE.search(recipe.category):
            return Walk(todo=frozenset({item}))  # butin ou autre source à réunir
        if recipe is None:
            if self.tree.cost(item) >= ONLY_RECYCLED:
                return Walk(
                    todo=frozenset({item}),
                    blocked=f"{self.name(item)} (aucune source hors recyclage)",
                )
            # Matière à réunir, ou chaîne au-delà de la zone calculée : un maillon, sans plus.
            made = frozenset({item}) if self.tree.recipes_for(item) else frozenset()
            return Walk(made=made, todo=frozenset({item}))
        status, machine = self.tree.machine_status(recipe)
        if status == "tension":
            return Walk(
                made=frozenset({item}),
                todo=frozenset({item}),
                blocked=f"{self.name(item)} (tension {tier_name(recipe.tier)} pas atteinte)",
            )
        needs = self.recipe_needs(recipe) or []
        return _merge(
            [self.walk_needs(needs)],
            made=(item,),
            todo=(item,),
            machine=(recipe.category, machine) if status == "machine" else None,
        )

    # ---------- Vitesse et machines ----------

    def pattern_tier(self, pattern):
        tiers = [
            electric_tier(self.survey.providers[i].get("m") or "")
            for i in pattern.providers
            if 0 <= i < len(self.survey.providers)
        ]
        tiers = [t for t in tiers if t is not None]
        return max(tiers) if tiers else None

    def category_tiers(self, category):
        """((tier, machine) possédée la plus rapide, (tier, machine) fabricable la plus rapide)."""
        owned = fabricable = (None, None)
        reached = self.tree.reached
        for machine in dict.fromkeys(self.recipes.machines.get(category, ())):
            tier = electric_tier(machine)
            if tier is None:
                continue
            if machine in self.owned.machines:
                if owned[0] is None or tier > owned[0]:
                    owned = (tier, machine)
            elif reached is not None and tier <= reached:
                if fabricable[0] is None or tier > fabricable[0]:
                    fabricable = (tier, machine)
        return owned, fabricable

    def best_tier(self, category):
        owned, fabricable = self.category_tiers(category)
        tiers = [t for t in (owned[0], fabricable[0]) if t is not None]
        return max(tiers) if tiers else None

    @staticmethod
    def unit_ticks(recipe, item, tier):
        """Ticks par objet produit sur une machine du tier donné (overclock : 2x par tier)."""
        if not recipe.duration or tier is None or (recipe.tier or 0) > tier:
            return None
        return recipe.duration / 2 ** (tier - (recipe.tier or 0)) / recipe.produced(item)

    def fabricable(self, machine):
        """Machine qu’on peut fabriquer maintenant : sa tension est atteinte."""
        if machine is None:
            return False
        if machine not in self._fabricable:
            tier = electric_tier(machine)
            if tier is not None:
                reached = self.tree.reached
                ok = reached is not None and tier <= reached
            else:
                recipe = self.tree.best(machine, frozenset())
                ok = recipe is not None and self.tree.machine_status(recipe)[0] != "tension"
            self._fabricable[machine] = ok
        return self._fabricable[machine]

    # ---------- Comparaison ----------

    def compare(self, pattern, current):
        """Meilleure autre recette pour la sortie du pattern, ou None."""
        item = pattern.primary
        mine = self.pattern_consumption(pattern)
        my_walk = self.walk_needs(self.pattern_needs(pattern))
        my_tier = self.pattern_tier(pattern)
        my_ticks = self.unit_ticks(current, item, my_tier) if current is not None else None
        others = {
            found.recipe_id
            for other in self.by_output.get(item, ())
            if other is not pattern and (found := self.identify(other)) is not None
        }
        best = None
        for recipe in self.tree.recipes_for(item):
            if current is not None and recipe.recipe_id == current.recipe_id:
                continue
            if _NOT_A_RECIPE.search(recipe.category):
                continue
            status, machine = self.tree.machine_status(recipe)
            if status == "tension" or status == "machine" and not self.fabricable(machine):
                continue
            needs = self.recipe_needs(recipe)
            if needs is None:
                continue
            walk = self.walk_needs(needs)
            # Hors de portée plus bas, ou repasse par l’objet lui-même : pas une meilleure voie.
            if walk.blocked or item in walk.made:
                continue
            reasons, tradeoffs, score = [], [], 0.0
            theirs = self.recipe_consumption(recipe, item)
            gains = self.savings(theirs, mine)
            if gains:
                reasons.append(
                    f"entrées moins chères par {self.name(item)} : "
                    + ", ".join(
                        f"{self.material_label(key)} {_number(mine[key])} → "
                        f"{_number(theirs.get(key, 0))} (−{gain:.0%})"
                        for gain, key in gains[:3]
                    )
                )
                materials = [gain for gain, key in gains if ":" not in key]
                score += 10 * materials[0] if materials else 4 * gains[0][0]
            else:
                worse = [
                    key
                    for key, units in theirs.items()
                    if units > mine.get(key, 0) * (1 + MIN_SAVING)
                ]
                if worse:
                    tradeoffs.append(
                        "consomme autre chose ou davantage : "
                        + ", ".join(
                            f"{self.material_label(k)} {_number(theirs[k])} par objet"
                            for k in worse[:3]
                        )
                    )
            if my_walk.blocked:
                reasons.append(
                    f"ta voie actuelle bute sur {my_walk.blocked} ; celle-ci est faisable à ta "
                    "progression"
                )
                score += 5
            avoided = my_walk.todo - walk.todo
            if avoided and len(walk.todo) < len(my_walk.todo):
                reasons.append(
                    f"évite {len(avoided)} maillon{'s' if len(avoided) > 1 else ''} sans pattern "
                    f"ni stock : {self.names(avoided)}"
                )
                score += 3 + len(avoided)
            shorter = len(my_walk.made) - len(walk.made)
            if shorter >= MIN_STEPS:
                reasons.append(
                    f"chaîne plus courte : {len(walk.made)} fabrications intermédiaires au lieu "
                    f"de {len(my_walk.made)} jusqu’à tes stocks"
                )
                score += shorter
            ticks = self.unit_ticks(recipe, item, self.best_tier(recipe.category))
            if my_ticks and ticks and my_ticks / ticks >= MIN_SPEEDUP:
                reasons.append(
                    f"machine plus rapide : {my_ticks / 20:.3g} s → {ticks / 20:.3g} s par "
                    f"objet (x{my_ticks / ticks:.3g})"
                )
                score += 2 * math.log2(my_ticks / ticks)
            elif my_ticks and ticks and ticks / my_ticks >= MIN_SPEEDUP:
                tradeoffs.append(f"plus lent : {ticks / 20:.3g} s par objet")
            extra = walk.todo - my_walk.todo
            if extra:
                tradeoffs.append(f"à automatiser ou stocker en plus : {self.names(extra)}")
            mine_machines = {m for _, m in my_walk.machines}
            machines = {m for _, m in walk.machines if m and m not in mine_machines}
            machines.discard(machine)
            if machines:
                tradeoffs.append(f"machines à obtenir aussi plus bas : {self.names(machines)}")
            if recipe.recipe_id in others:
                tradeoffs.append(
                    "tu as déjà un pattern de cette recette : donne-lui la priorité ou retire "
                    "l’autre"
                )
            if reasons and (best is None or score > best.score):
                best = Finding(pattern, recipe, status, machine, reasons, tradeoffs, score)
        return best

    def faster_machines(self, patterns):
        """Même recette sur une machine d’un tier au-dessus : gain par machine alimentée."""
        by_machine = {}
        machine_of = getattr(self.recipes, "machine_of", {}) or {}
        for pattern in patterns:
            for index in pattern.providers:
                if not 0 <= index < len(self.survey.providers):
                    continue
                machine = self.survey.providers[index].get("m")
                tier = electric_tier(machine) if isinstance(machine, str) else None
                if tier is None:
                    continue
                by_machine.setdefault(machine, (tier, []))[1].append(pattern)
        lines = []
        for machine, (tier, users) in by_machine.items():
            best = None
            for category, _, _ in machine_of.get(machine, ()):
                owned, fabricable = self.category_tiers(category)
                for candidate, how in ((owned, "déjà posée"), (fabricable, "fabricable")):
                    if candidate[0] is not None and candidate[0] > tier:
                        if best is None or candidate[0] > best[0]:
                            best = (candidate[0], candidate[1], how)
            if best is None:
                continue
            outputs = list(dict.fromkeys(self.name(p.primary) for p in users))
            how = (
                best[2]
                if best[2] == "déjà posée"
                else f"fabricable, tension {tier_name(self.tree.reached)} atteinte"
            )
            lines.append(
                f"- {self.name(machine)} ({len(outputs)} patterns : "
                + ", ".join(outputs[:4])
                + ("…" if len(outputs) > 4 else "")
                + f") → {self.name(best[1])} ({how}) : jusqu’à x{2 ** (best[0] - tier)} plus "
                "rapide par overclock, pour 4x plus d’EU/t par tier"
            )
        return lines

    def gaps(self, patterns):
        """Entrées sans pattern ni stock ME suffisant : l’autocraft s’y arrête."""
        missing = {}
        for pattern in patterns:
            for index, (variants, amount) in enumerate(pattern.inputs):
                if any(v in self.by_output for v in variants):
                    continue
                stocked = pattern.stocked(index)
                in_me = (
                    stocked
                    if stocked is not None
                    else max(self.survey.stock.get(v, 0) for v in variants)
                )
                kept = self.kept(variants[0])
                need = 1 if kept else amount
                if in_me >= need:
                    continue
                entry = missing.setdefault(variants[0], [need, in_me, [], kept])
                entry[0] = max(entry[0], need)
                entry[2].append(pattern.primary)
        lines = []
        for item, (amount, in_me, users, kept) in list(missing.items())[:MAX_LISTED]:
            outside = self.outside.get(item, 0)
            text = (
                f"- {self.amount(item, amount)} par craft de "
                + ", ".join(dict.fromkeys(self.name(u) for u in users[:3]))
                + f" : {in_me} dans le réseau ME"
                + (f", {outside} dans tes poches ou coffres hors ME" if outside else "")
            )
            if kept:
                text += " ; rendu après chaque craft : un exemplaire à ranger dans le réseau ME"
            elif item in NATURAL_RESOURCES:
                text += " ; ressource à amener dans le réseau (pompe, collecte)"
            else:
                recipe = self.tree.best(item, frozenset())
                if recipe is None:
                    text += " ; aucune recette hors recyclage : matière à récolter"
                else:
                    status, machine = self.tree.machine_status(recipe)
                    verdict = {
                        "ok": f"machine présente : {machine}" if machine else "à l’établi",
                        "machine": f"machine à obtenir : {machine or '?'}",
                        "tension": f"tension {tier_name(recipe.tier)} pas encore atteinte",
                    }[status]
                    text += f" ; pattern à créer : {self.recipe_text(recipe, item)} [{verdict}]"
            lines.append(text)
        return lines

    def pushed_into_machine(self, patterns):
        """Patterns processing qui poussent à chaque craft un objet que GregTech garde."""
        lines = []
        for pattern in patterns:
            if pattern.kind != "processing":
                continue
            kept = [v[0] for v, _ in pattern.inputs if _STAYS_IN_MACHINE.search(v[0])]
            if kept:
                lines.append(
                    f"- {self.name(pattern.primary)} : pousse {self.names(kept)} à chaque craft"
                )
        return lines

    def duplicates(self, patterns):
        lines = []
        seen = set()
        for pattern in patterns:
            item = pattern.primary
            if item in seen:
                continue
            seen.add(item)
            others = [p for p in self.by_output.get(item, ()) if p.primary == item]
            variants = {(p.kind, p.recipe_id, p.inputs) for p in others}
            if len(variants) > 1:
                lines.append(
                    f"- {self.name(item)} : {len(variants)} patterns différents ; AE2 prend "
                    "d’abord celui du provider de plus haute priorité"
                )
        return lines

    # ---------- Texte ----------

    def select(self, items):
        """Patterns à comparer : tous, ou ceux d’un objet et de sa chaîne d’ingrédients."""
        if not items:
            return list(self.survey.patterns[:MAX_PATTERNS]), []
        selected, missing, seen = [], [], set()
        queue = [(item, 0) for item in items]
        while queue and len(selected) < MAX_CHAIN:
            item, depth = queue.pop(0)
            patterns = self.by_output.get(item, [])
            if not patterns and depth == 0:
                missing.append(item)
            for pattern in patterns:
                if id(pattern) in seen:
                    continue
                seen.add(id(pattern))
                selected.append(pattern)
                if depth < MAX_CHAIN_DEPTH:
                    queue.extend((variants[0], depth + 1) for variants, _ in pattern.inputs)
        return selected, missing

    def describe(self, items=()):
        survey = self.survey
        patterns, missing = self.select(list(items))
        # Un seul calcul de coûts pour tous les patterns comparés et leurs ingrédients.
        roots = [p.primary for p in patterns]
        roots += [variants[0] for p in patterns for variants, _ in p.inputs]
        if roots:
            self.tree.solve(*roots)
        kinds = {}
        for pattern in survey.patterns:
            kinds[pattern.kind] = kinds.get(pattern.kind, 0) + 1
        reached = self.tree.reached
        head = (
            f"Vérification des patterns AE2 calculée par l’assistant (relevé il y a "
            f"{_duration(survey.age_s)}, dimension {survey.dimension}) : "
            f"{len(survey.patterns)} patterns ("
            + ", ".join(f"{n} {kind}" for kind, n in sorted(kinds.items()))
            + f") dans {len(survey.providers)} providers, {survey.grids} réseau(x) ME ; "
            + (
                f"tension atteinte : {tier_name(reached)} d’après tes machines"
                if reached is not None
                else "aucune machine électrique vue"
            )
            + ". Seules les recettes faisables à ta progression sont proposées ; chaque voie "
            "est suivie jusqu’à tes stocks (64+ en ME ou sur toi), par tes patterns d’abord."
        )
        parts = [head]
        if not survey.patterns:
            parts.append(
                "Aucun pattern encodé dans les providers relevés (Pattern Provider, ME Pattern "
                "Buffer) autour du joueur."
            )
            return "\n".join(parts)
        if survey.truncated:
            parts.append(
                "Relevé incomplet : réseau plus grand que la limite ou chunks non chargés."
            )
        if survey.masked:
            parts.append(f"{survey.masked} providers protégés (claims) non lus.")
        for item in missing:
            parts.append(
                f"Aucun pattern de ton réseau ne produit {self.name(item)} : AE2 ne sait pas "
                "le fabriquer."
            )
        identified, findings, unknown, fine = {}, [], [], []
        for pattern in patterns:
            current = self.identify(pattern)
            identified[id(pattern)] = current
            if current is None:
                unknown.append(pattern)
            finding = self.compare(pattern, current)
            if finding is not None:
                findings.append(finding)
            else:
                fine.append(pattern)
        if items and patterns:
            parts.append("Chaîne demandée, pattern par pattern :")
            for pattern in patterns[:MAX_LISTED]:
                current = identified[id(pattern)]
                where = self.where(pattern)
                parts.append(
                    f"- {self.name(pattern.primary)} : pattern {pattern.kind} "
                    + (
                        f"({self.recipe_text(current, pattern.primary)})"
                        if current is not None
                        else f"({self.pattern_text(pattern)}, recette absente du catalogue)"
                    )
                    + (f" ; alimente {where}" if where else "")
                )
        findings.sort(key=lambda f: -f.score)
        if findings:
            parts.append("Meilleures voies trouvées (du gain le plus net au plus faible) :")
            for finding in findings[:MAX_LISTED]:
                parts.append(self.finding_text(finding, identified[id(finding.pattern)]))
            if len(findings) > MAX_LISTED:
                parts.append(f"(et {len(findings) - MAX_LISTED} autres améliorations plus faibles)")
        else:
            parts.append(
                "Aucune meilleure recette trouvée pour ces patterns avec ta progression actuelle."
            )
        sections = (
            ("Mêmes recettes, machine d’un tier au-dessus disponible :", self.faster_machines),
            ("Maillons sans pattern ni stock ME suffisant (l’autocraft s’arrête là) :", self.gaps),
            (
                "Patterns processing qui poussent un objet que la machine garde (il s’y entasse) : "
                "mets-le à demeure dans la machine ou l’inventaire partagé du ME Pattern Buffer, et "
                "retire-le du pattern :",
                self.pushed_into_machine,
            ),
            ("Plusieurs patterns pour un même objet :", self.duplicates),
        )
        for title, section in sections:
            lines = section(patterns)
            if lines:
                parts.append(title)
                parts.extend(lines[:MAX_LISTED])
        if unknown:
            parts.append(
                f"Patterns dont la recette n’est pas dans le catalogue (comparés sur leurs "
                f"entrées et sorties) : {len(unknown)} ("
                + ", ".join(self.name(p.primary) for p in unknown[:8])
                + ("…" if len(unknown) > 8 else "")
                + ")"
            )
        if fine and not items:
            parts.append(
                f"Sans meilleure voie trouvée : {len(fine)} patterns ("
                + ", ".join(dict.fromkeys(self.name(p.primary) for p in fine[:12]))
                + ("…" if len(fine) > 12 else "")
                + ")"
            )
        if len(survey.patterns) > len(patterns) and not items:
            parts.append(
                f"(seuls les {len(patterns)} premiers patterns ont été comparés ; cite un objet "
                "pour vérifier sa chaîne)"
            )
        text = "\n".join(parts)
        if len(text) > MAX_CHARS:
            text = (
                text[: MAX_CHARS - 50].rsplit("\n", 1)[0]
                + "\n(vérification coupée pour la longueur)"
            )
        return text

    def finding_text(self, finding, current):
        pattern = finding.pattern
        mine = (
            f"recette {current.recipe_id}, {self.pattern_text(pattern)}"
            if current is not None
            else self.pattern_text(pattern)
        )
        where = self.where(pattern)
        if finding.status == "machine":
            verdict = f"machine à fabriquer : {self.name(finding.machine)}"
        elif finding.machine and finding.recipe.category not in ALWAYS_AVAILABLE:
            verdict = f"machine présente : {self.name(finding.machine)}"
        else:
            verdict = "à l’établi (Molecular Assembler pour AE2)"
        return (
            f"- {self.name(pattern.primary)} : ton pattern {pattern.kind} ({mine}"
            + (f", dans {where}" if where else "")
            + f"). Mieux : {self.recipe_text(finding.recipe, pattern.primary)} "
            f"[{verdict}]. Raisons : "
            + " ; ".join(finding.reasons)
            + (". À savoir : " + " ; ".join(finding.tradeoffs) if finding.tradeoffs else "")
        )


def _duration(seconds):
    if seconds < 120:
        return f"{seconds} s"
    if seconds < 7200:
        return f"{seconds // 60} min"
    if seconds < 172_800:
        return f"{seconds // 3600} h"
    return f"{seconds // 86_400} jours"


def describe_patterns(data, recipes, possessions, items=(), now_ms=None):
    """Texte de la vérification pour l’IA et objets couverts par un pattern."""
    survey = read_survey(data, now_ms)
    if survey is None or recipes is None:
        return MISSING, set()
    check = PatternCheck(survey, recipes, possessions)
    covered = {item for item in items if item in check.by_output}
    return check.describe(items), covered
