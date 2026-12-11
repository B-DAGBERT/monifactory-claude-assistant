"""Arbre de fabrication complet, calculé localement sur le catalogue validé du tour.

Aucune IA ici : pour chaque objet, l’arbre retient la recette la plus simple avec les machines
connues du joueur, descend jusqu’aux matières premières et relève ce qui bloque plus loin
(tension pas encore atteinte, machine jamais vue, matière sans recette ni stock, boucle).
"""

import functools
import heapq
import math
import re
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

TIERS = ("ULV", "LV", "MV", "HV", "EV", "IV", "LuV", "ZPM", "UV", "UHV", "UEV", "UIV", "UXV")
_TIER_INDEX = {tier.lower(): index for index, tier in enumerate(TIERS)}
_TIER_PREFIX = re.compile(r"^gtceu:(ulv|lv|mv|hv|ev|iv|luv|zpm|uv|uhv|uev|uiv|uxv)_")
_STEAM = re.compile(r"^gtceu:(lp|hp)_steam_")
_DURATION = re.compile(r"\b([0-9]+)t\b")
_EUT = re.compile(r"\b([0-9]+)EU/t\b")
_TOKEN = re.compile(r"^(?:([0-9]+)x )?(\S+?)(?: \([0-9.]+%\))?$")
# Toujours disponibles sans machine dédiée à trouver dans le monde.
ALWAYS_AVAILABLE = frozenset(
    {
        "minecraft:crafting",
        "minecraft:smelting",
        "minecraft:campfire_cooking",
        "minecraft:smoking",
        "minecraft:blasting",
        "minecraft:stonecutting",
        "minecraft:smithing",
    }
)
# Pseudo-catégories d’EMI ou recettes qui ne fabriquent rien d’utile pour un arbre.
_IGNORED_CATEGORY = re.compile(r"^emi:|_recycling$|multiblock_info$|:info$|diagram")
# Outils, moules, lentilles et circuits de réglage : requis une fois, jamais consommés.
_NOT_CONSUMED = re.compile(
    r"^#(?:gtceu|forge|minecraft):tools/|_mold$|_shape$|^gtceu:programmed_circuit$"
    r"|_lens$|^#forge:lenses/|^gtceu:\w+_marker$"
)
# Ressources prises dans le monde (pompe, collecteur, minage) même si une recette en produit.
NATURAL_RESOURCES = frozenset(
    {
        "minecraft:water",
        "minecraft:lava",
        "gtceu:air",
        "gtceu:nether_air",
        "gtceu:ender_air",
        "minecraft:cobblestone",
        "minecraft:stone",
        "minecraft:dirt",
        "minecraft:sand",
        "minecraft:gravel",
        "minecraft:netherrack",
        "minecraft:end_stone",
        "minecraft:clay_ball",
    }
)
# Marqueurs de dimension du Gas Collector : une condition de lieu, pas un ingrédient.
_CONDITION = re.compile(r"^gtceu:\w+_marker$")
MAX_DEPTH = 9
MAX_LINES = 140
MAX_CHARS = 9000
INFINITE = 10**6
NATURAL = 3  # minerai, bois, fluide naturel : à récolter
ONLY_RECYCLED = 100_000  # seul un recyclage le produit : introuvable sans stock
UNEXPLORED = 5  # au-delà de la zone explorée : coût moyen
SOLVE_DEPTH = 10
SOLVE_ITEMS = 8000
MAX_CANDIDATES = 40
MAX_MEMBERS = 8
FULL_STOCK = 64  # au-delà, le stock observé suffit pour estimer le coût à zéro


def tier_name(index):
    return TIERS[index] if index is not None and 0 <= index < len(TIERS) else "?"


def tier_of_eut(eut):
    """Plus petit tier dont la tension couvre cette consommation (8 EU/t = ULV, 30 = LV)."""
    if not eut or eut <= 0:
        return None
    for index in range(len(TIERS)):
        if eut <= 8 * 4**index:
            return index
    return len(TIERS) - 1


@functools.lru_cache(maxsize=4096)
def tier_of_machine(machine_id):
    """Tier électrique d’une machine GregTech, 0/1 pour la vapeur basse/haute pression."""
    match = _TIER_PREFIX.match(machine_id)
    if match:
        return _TIER_INDEX[match[1]]
    steam = _STEAM.match(machine_id)
    if steam:
        return 0 if steam[1] == "lp" else 1
    return None


def electric_tier(machine_id):
    """Tier d’une machine électrique GregTech (gtceu:mv_bender → 2), None pour le reste."""
    return tier_of_machine(machine_id) if _TIER_PREFIX.match(machine_id) else None


@dataclass(frozen=True)
class Ingredient:
    spec: str  # id, #tag ou variantes a|b
    quantity: int

    @property
    def consumed(self):
        return not _NOT_CONSUMED.search(self.spec)


@dataclass(frozen=True)
class Recipe:
    category: str
    inputs: tuple[Ingredient, ...]
    outputs: tuple[tuple[str, int], ...]
    recipe_id: str
    duration: int | None
    eut: int | None

    @property
    def tier(self):
        return tier_of_eut(self.eut)

    def produced(self, item):
        return sum(n for output, n in self.outputs if output == item)


def _tokens(text):
    for raw in text.split(" + "):
        raw = raw.strip()
        words = raw.split()
        # Cas courants sans expression régulière : « id » ou « 12x id ». Le reste (chance,
        # espaces inattendus) passe par _TOKEN, qui fait foi.
        if len(words) == 1:
            yield raw, 1
            continue
        if (
            len(words) == 2
            and raw == f"{words[0]} {words[1]}"
            and words[0].endswith("x")
            and words[0][:-1].isascii()
            and words[0][:-1].isdigit()
        ):
            yield words[1], int(words[0][:-1])
            continue
        match = _TOKEN.match(raw)
        if match and match[2]:
            yield match[2], int(match[1] or 1)


def parse_recipe(line):
    """« catégorie | entrées => sorties | id | 100t 30EU/t », ou None si la ligne est illisible."""
    parts = line.split(" | ")
    if len(parts) < 3 or " => " not in parts[1]:
        return None
    left, _, right = parts[1].partition(" => ")
    merged = {}
    for spec, quantity in _tokens(left):
        merged[spec] = merged.get(spec, 0) + quantity
    outputs = {}
    for spec, quantity in _tokens(right):
        if ":" in spec and not spec.startswith("#") and "|" not in spec:
            outputs[spec] = outputs.get(spec, 0) + quantity
    extra = " | ".join(parts[3:])
    duration, eut = _DURATION.search(extra), _EUT.search(extra)
    return Recipe(
        parts[0],
        tuple(Ingredient(spec, n) for spec, n in merged.items()),
        tuple(outputs.items()),
        parts[2],
        int(duration[1]) if duration else None,
        int(eut[1]) if eut else None,
    )


@dataclass(frozen=True)
class Possessions:
    """Ce que l’assistant a observé : objets (poches et coffres) et machines posées."""

    stock: Mapping[str, int] = field(default_factory=dict)
    machines: frozenset[str] = frozenset()

    @property
    def tier(self):
        """Tension maximale atteinte d’après les machines électriques observées (ULV en vapeur)."""
        electric = [tier_of_machine(m) for m in self.machines if _TIER_PREFIX.match(m)]
        if electric:
            return max(electric)
        return 0 if any(_STEAM.match(m) for m in self.machines) else None


def possessions_from(game, storage, world):
    """Rassemble les observations locales sans rien relire du disque."""
    stock = {}
    for item, n in ((game or {}).get("inventaire") or {}).items():
        if isinstance(item, str) and isinstance(n, (int, float)) and n > 0:
            stock[item] = stock.get(item, 0) + int(n)
    for container in getattr(storage, "containers", ()) or ():
        for entry in container.get("objets", ()) or ():
            item, n = entry.get("item"), entry.get("n")
            if isinstance(item, str) and isinstance(n, (int, float)) and n > 0:
                stock[item] = stock.get(item, 0) + int(n)
    machines = {m.get("bloc") for m in getattr(storage, "machines", ()) or ()}
    try:
        machines |= {m.get("bloc") for m in world.machines()} if world is not None else set()
    except (AttributeError, TypeError):
        pass
    return Possessions(stock, frozenset(m for m in machines if isinstance(m, str)))


class CraftTree:
    """Arbre de fabrication d’un objet sur un index de recettes déjà validé."""

    def __init__(self, recipes, possessions):
        self.index = recipes
        self.owned = possessions
        self.reached = possessions.tier
        self._parsed = {}
        self._tags = None
        self._cost = {}
        self._via = {}
        self._status = {}

    # ---------- Catalogue ----------

    def recipes_for(self, item):
        if item not in self._parsed:
            parsed = []
            for line in self.index.by_output.get(item, ()):
                recipe = parse_recipe(line)
                if (
                    recipe is not None
                    and not _IGNORED_CATEGORY.search(recipe.category)
                    and recipe.produced(item) > 0
                ):
                    parsed.append(recipe)
            self._parsed[item] = parsed
        return self._parsed[item]

    def _tag_table(self):
        if self._tags is None:
            self._tags = {}
            for line in getattr(self.index, "by_category", {}).get("emi:tag", ()):
                parts = line.split(" | ")
                if len(parts) >= 3 and parts[2].startswith("emi:/tag/"):
                    members = parts[1].partition(" => ")[0].strip()
                    self._tags[parts[2]] = [m for m in members.split("|") if m]
        return self._tags

    def tag_members(self, spec):
        """Membres d’un tag (#gtceu:circuits/lv) ou de variantes (a|b), d’après EMI."""
        if "|" in spec:
            return [m for m in spec.split("|") if m]
        if not spec.startswith("#"):
            return [spec]
        tags = self._tag_table()
        namespace, _, path = spec[1:].partition(":")
        for kind in ("item", "fluid"):
            members = tags.get(f"emi:/tag/{kind}/{namespace}/{path}")
            if members:
                return members
        return []

    def tool_items(self):
        """Objets des tags d’outils (#gtceu:tools/…) : rendus après un craft, jamais consommés."""
        return frozenset(
            member
            for key, members in self._tag_table().items()
            if "/tools/" in key
            for member in members
        )

    # ---------- Choix d’une recette ----------

    def machine_status(self, recipe):
        """("ok" | "machine" | "tension", machine conseillée ou None)."""
        key = (recipe.category, recipe.tier)
        if key not in self._status:
            self._status[key] = self._machine_status(*key)
        return self._status[key]

    def _machine_status(self, category, tier):
        if category in ALWAYS_AVAILABLE:
            return "ok", None
        candidates = list(dict.fromkeys(self.index.machines.get(category, ())))
        owned = [m for m in candidates if m in self.owned.machines]
        for machine in owned:
            own_tier = tier_of_machine(machine)
            if own_tier is None:
                # Multibloc ou machine sans tier : sa tension est celle de tes hatches.
                own_tier = self.reached if self.reached is not None else len(TIERS)
            if tier is None or own_tier >= tier:
                return "ok", machine
        if tier is not None and self.reached is not None and tier > self.reached:
            return "tension", self._advised_machine(candidates, tier)
        if tier is not None and self.reached is None and tier > 1:
            return "tension", self._advised_machine(candidates, tier)
        return "machine", self._advised_machine(candidates, tier)

    @staticmethod
    def _advised_machine(candidates, tier):
        """Machine du plus petit tier qui suffit, sinon la première connue."""
        ranked = sorted(
            candidates,
            key=lambda m: (
                tier_of_machine(m) is None,
                (tier_of_machine(m) or 0) < (tier or 0),
                tier_of_machine(m) or 0,
                len(m),
            ),
        )
        return ranked[0] if ranked else None

    # Coût estimé d’un objet : étapes jusqu’aux matières premières, machines manquantes et
    # tensions non atteintes comptent fort, un objet en stock ne coûte rien.
    _PENALTY = {"ok": 0, "machine": 8, "tension": 1000}

    def solve(self, *roots):
        """Coût minimal de chaque objet atteignable depuis les racines (Dijkstra sur graphe ET/OU).

        Une recette vaut 1 + pénalité + la somme de ses ingrédients : elle coûte toujours plus
        que chacun d’eux, donc les objets se figent par coût croissant. Un chemin qui repasse
        par une boucle (poudre ↔ petite poudre, lingot ↔ fluide) n’est jamais le moins cher.
        Plusieurs racines (les patterns d’un réseau ME) partagent un seul calcul.
        """
        frontier = list(dict.fromkeys(roots))
        seen, expanded = set(frontier), []
        for _ in range(SOLVE_DEPTH):
            following = []
            for item in frontier:
                if (
                    self.owned.stock.get(item, 0) >= FULL_STOCK
                    or _CONDITION.search(item)
                    or item in NATURAL_RESOURCES
                ):
                    continue
                expanded.append(item)
                for recipe in self.recipes_for(item)[:MAX_CANDIDATES]:
                    for ingredient in recipe.inputs:
                        for member in self.tag_members(ingredient.spec)[:MAX_MEMBERS]:
                            if member not in seen and len(seen) < SOLVE_ITEMS:
                                seen.add(member)
                                following.append(member)
            frontier = following
            if not frontier:
                break
        users, pending, heap, tentative = defaultdict(list), [], [], {}

        def offer(item, value, recipe):
            if value < tentative.get(item, INFINITE):
                tentative[item] = value
                self._via[item] = recipe
                heapq.heappush(heap, (value, item))

        for item in expanded:
            for recipe in self.recipes_for(item)[:MAX_CANDIDATES]:
                slots = [self.tag_members(i.spec)[:MAX_MEMBERS] for i in recipe.inputs]
                if any(not members for members in slots):
                    continue
                status, _ = self.machine_status(recipe)
                entry = [item, recipe, 1 + self._PENALTY[status], len(slots), [None] * len(slots)]
                if not slots:
                    offer(item, entry[2], recipe)
                for slot, members in enumerate(slots):
                    for member in dict.fromkeys(members):
                        users[member].append((len(pending), slot))
                pending.append(entry)
        for item in seen:
            if self.owned.stock.get(item, 0) >= FULL_STOCK or _CONDITION.search(item):
                offer(item, 0, None)
            elif item in NATURAL_RESOURCES:
                offer(item, NATURAL, None)
            elif not self.recipes_for(item):
                offer(item, ONLY_RECYCLED if self.only_recycled(item) else NATURAL, None)
            elif item in frontier:
                offer(item, UNEXPLORED, None)
        final = {}
        while heap:
            value, item = heapq.heappop(heap)
            if item in final:
                continue
            final[item] = value
            for index, slot in users.get(item, ()):
                entry = pending[index]
                if entry[4][slot] is None:
                    entry[4][slot] = value
                    entry[3] -= 1
                    if entry[3] == 0:
                        offer(entry[0], entry[2] + sum(entry[4]), entry[1])
        self._cost.update({item: final.get(item, INFINITE) for item in seen})

    def cost(self, item):
        return self._cost.get(item, UNEXPLORED)

    def chosen(self, item):
        """Recette retenue par le calcul de coûts, None pour un objet en stock ou de base."""
        return self._via.get(item)

    def only_recycled(self, item):
        """Seules des recettes de recyclage le produisent (les diagrammes de filons non)."""
        lines = self.index.by_output.get(item, ())
        return bool(lines) and all(
            line.partition(" | ")[0].endswith("_recycling") for line in lines
        )

    def _consumed_members(self, recipe):
        members = set()
        for ingredient in recipe.inputs:
            if ingredient.consumed:
                members.update(self.tag_members(ingredient.spec))
        return members

    def _ingredient_cost(self, member, banned):
        """Coût d’un ingrédient sans repasser par les objets en cours de fabrication."""
        if member in banned:
            return INFINITE
        value = self.cost(member)
        via = self._via.get(member)
        if via is None or not (self._consumed_members(via) & banned):
            return value
        # Son chemin le moins cher repasse par un objet en cours : autre recette, un étage.
        others = [
            self.recipe_value(r)
            for r in self.recipes_for(member)[:MAX_CANDIDATES]
            if not (self._consumed_members(r) & banned)
        ]
        return min(others, default=ONLY_RECYCLED)

    def recipe_value(self, recipe, banned=frozenset()):
        status, _ = self.machine_status(recipe)
        total = 1 + self._PENALTY[status]
        for ingredient in recipe.inputs:
            members = self.tag_members(ingredient.spec)[:MAX_MEMBERS]
            if not members:
                return INFINITE
            if banned:
                total += min(self._ingredient_cost(m, banned) for m in members)
            else:
                total += min(self.cost(m) for m in members)
            if total >= INFINITE:
                return INFINITE
        return total

    def best(self, item, ancestors):
        """Recette la moins coûteuse sans boucle vers un objet en cours de fabrication."""
        usable = []
        for recipe in self.recipes_for(item):
            members = set()
            for spec in (i.spec for i in recipe.inputs if i.consumed):
                members.update(self.tag_members(spec))
            if item in members or members & ancestors:
                continue
            usable.append(recipe)
        if not usable:
            return None
        return min(
            usable,
            key=lambda r: (
                self.recipe_value(r, frozenset(ancestors | {item})),
                len(r.inputs),
                r.tier or 0,
                r.eut or 0,
                -r.produced(item),
                r.recipe_id,
            ),
        )

    def pick_member(self, spec, quantity):
        """Membre d’un tag : déjà en stock d’abord, sinon le moins coûteux à fabriquer."""
        members = self.tag_members(spec)[:MAX_MEMBERS]
        if not members:
            return None
        in_stock = [m for m in members if self.owned.stock.get(m, 0) >= quantity]
        if in_stock:
            return in_stock[0]
        return min(members, key=lambda m: (self.cost(m), m))

    # ---------- Parcours ----------

    def build(self, item, quantity=1):
        self.solve(item)
        lines, blockers, raws, machines = [], {}, {}, {}
        expanded = set()
        state = {"truncated": False}

        def note(kind, key, text):
            blockers.setdefault((kind, key), text)

        def walk(spec, need, depth, ancestors, tool):
            if len(lines) >= MAX_LINES:
                state["truncated"] = True
                return
            pad = "  " * depth
            item_id, via = spec, ""
            if spec.startswith("#") or "|" in spec:
                item_id = self.pick_member(spec, need)
                if item_id is None:
                    lines.append(f"{pad}- {spec} x{need} : tag sans membre connu")
                    note("inconnu", spec, f"{spec} : aucun objet connu pour ce tag")
                    return
                via = f" (pour {spec})"
            if _CONDITION.search(item_id):
                lines.append(f"{pad}- {item_id} : condition de dimension pour cette machine")
                return
            if item_id in NATURAL_RESOURCES:
                lines.append(f"{pad}- {item_id} x{need} : ressource naturelle (pompe, collecte)")
                return
            have = self.owned.stock.get(item_id, 0)
            label = (
                f"{pad}- {item_id} x{need}{via}" + (" (outil, non consommé)" if tool else "")
            )
            if have >= need:
                lines.append(f"{label} : en stock ({have})")
                return
            remaining = need - have
            stock_note = f", {have} en stock" if have else ""
            if item_id in ancestors:
                lines.append(f"{label} : boucle de recettes{stock_note}")
                note("boucle", item_id, f"{item_id} : ses recettes repassent par lui-même")
                return
            recipe = self.best(item_id, ancestors)
            if recipe is None:
                raws[item_id] = raws.get(item_id, 0) + remaining
                if self.only_recycled(item_id):
                    lines.append(f"{label} : seul un recyclage le produit{stock_note}")
                    note(
                        "source",
                        item_id,
                        f"{item_id} : pas assez en stock et aucune recette hors recyclage",
                    )
                else:
                    lines.append(f"{label} : matière première à récolter{stock_note}")
                return
            if item_id in expanded:
                lines.append(f"{label} : même recette que plus haut{stock_note}")
                return
            if depth >= MAX_DEPTH:
                lines.append(f"{label} : profondeur maximale atteinte{stock_note}")
                state["truncated"] = True
                return
            expanded.add(item_id)
            runs = math.ceil(remaining / recipe.produced(item_id))
            status, machine = self.machine_status(recipe)
            where = recipe.category
            detail = []
            if recipe.eut:
                detail.append(f"{tier_name(recipe.tier)} {recipe.eut} EU/t")
            if recipe.duration:
                detail.append(f"{recipe.duration / 20:g} s")
            if runs > 1:
                detail.append(f"{runs} fois")
            verdict = {
                "ok": f"machine présente : {machine}" if machine else "fabricable à la main",
                "machine": f"MACHINE JAMAIS VUE, la plus simple : {machine or '?'}",
                "tension": f"BLOQUÉ, tension {tier_name(recipe.tier)} pas encore atteinte",
            }[status]
            lines.append(
                f"{label} ← {where}"
                + (f" ({', '.join(detail)})" if detail else "")
                + f" [{verdict}]{stock_note} · recette {recipe.recipe_id}"
            )
            if status != "ok":
                machines.setdefault(recipe.category, (status, machine, recipe.tier))
            if status == "tension":
                note(
                    "tension",
                    recipe.category,
                    f"{item_id} demande {tier_name(recipe.tier)} ({recipe.eut} EU/t) dans "
                    f"{recipe.category} ; tension maximale observée : {tier_name(self.reached)}",
                )
            for ingredient in recipe.inputs:
                consumed = ingredient.consumed
                amount = ingredient.quantity * runs if consumed else 1
                walk(ingredient.spec, amount, depth + 1, ancestors | {item_id}, not consumed)

        walk(item, quantity, 0, frozenset(), False)
        return TreeResult(item, quantity, lines, blockers, raws, machines, self, state["truncated"])


@dataclass
class TreeResult:
    item: str
    quantity: int
    lines: list
    blockers: dict
    raws: dict
    machines: dict
    tree: CraftTree
    truncated: bool

    def describe(self):
        tree = self.tree
        head = (
            f"Arbre de fabrication complet calculé par l’assistant pour {self.quantity}x "
            f"{self.item} (catalogue du tour ; recette la plus simple avec tes machines à chaque "
            f"étage ; tension maximale observée : "
            + (
                f"{tier_name(tree.reached)} d’après tes machines"
                if tree.reached is not None
                else "aucune machine électrique vue"
            )
            + ") :"
        )
        if not tree.recipes_for(self.item) and self.item in self.raws:
            return (
                f"{head}\n- {self.item} : aucune recette de fabrication dans le catalogue "
                "(minerai, drop, fluide naturel, structure ou objet de quête)."
            )
        parts = [head, *self.lines]
        if self.truncated:
            parts.append("(arbre coupé : trop grand ; les branches restantes sont à vérifier)")
        missing_raw = [
            f"{n}x {item}"
            for item, n in sorted(self.raws.items(), key=lambda kv: -kv[1])
            if tree.owned.stock.get(item, 0) < n
        ]
        if missing_raw:
            parts.append(
                "Matières premières à réunir (pas assez en stock) : " + ", ".join(missing_raw[:25])
            )
        if self.machines:
            parts.append(
                "Machines à obtenir : "
                + " ; ".join(
                    f"{category} → {machine or '?'} "
                    f"({tier_name(tier) if tier is not None else 'sans tension'}"
                    + (", tension non atteinte" if status == "tension" else "")
                    + ")"
                    for category, (status, machine, tier) in self.machines.items()
                )
            )
        if self.blockers:
            parts.append(
                "Blocages trouvés : " + " ; ".join(list(self.blockers.values())[:12])
            )
        else:
            parts.append("Blocages trouvés : aucun dans le catalogue (vérifie les stocks anciens).")
        text = "\n".join(parts)
        if len(text) > MAX_CHARS:
            text = text[: MAX_CHARS - 40].rsplit("\n", 1)[0] + "\n(arbre coupé pour la longueur)"
        return text


_FEASIBILITY_WORDS = frozenset(
    {
        "faire",
        "fabriquer",
        "fabrique",
        "crafter",
        "craft",
        "crafte",
        "recette",
        "recettes",
        "realisable",
        "faisable",
        "possible",
        "peux",
        "peut",
        "pourrais",
        "obtenir",
        "produire",
        "arbre",
        "bloque",
        "bloquer",
        "bloquant",
        "manque",
        "manquer",
        "automatiser",
        "assembler",
        "necessaire",
        "besoin",
    }
)


def wants_tree(words: Iterable[str]):
    return bool(_FEASIBILITY_WORDS & set(words))


def describe_trees(items, recipes, possessions, limit=2):
    """Arbres complets des objets cités, dans l’ordre de la question."""
    tree = CraftTree(recipes, possessions)
    texts = []
    for item in list(dict.fromkeys(items))[:limit]:
        texts.append(tree.build(item).describe())
    return "\n".join(texts)
