"""Bilans de matière par cycle attesté. Une même opération ne produit ses coproduits qu'une fois."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from fractions import Fraction
from math import ceil

from . import buffers, recipes
from .reasons import signal
from .recipes import identifier, number, position, quantities
from .throughput import _cycle

MAX_GROUPS = 32
MAX_EDGES = 160


class Unresolved(ValueError):
    """Branche dont les ratios ne peuvent pas être déterminés sans hypothèse supplémentaire."""

    def __init__(self, reason, *, required_seed=None, alternative_item=None):
        super().__init__(reason)
        self.required_seed = required_seed
        self.alternative_item = alternative_item


def dec(value):
    return round(float(value), 6)


def ratios(amounts, rate=1):
    return {k: dec(v * rate) for k, v in sorted(amounts.items())}


@dataclass
class Stage:
    recipe: str
    block: str
    ticks: int
    eut: int | None
    inputs: dict
    products: dict
    seed: dict
    basis: str
    running: list = field(default_factory=list)
    idle: list = field(default_factory=list)
    stopped: list = field(default_factory=list)
    cycles: Fraction = Fraction()
    selection: dict | None = None

    @property
    def stations(self):
        return len(self.running)

    @property
    def per_station(self):
        # Déjà après OC et parallèles. Débit en unités du produit final.
        return Fraction(1200, self.ticks) / self.cycles

    @property
    def anchor(self):
        if self.selection is not None:
            return self.selection["p"]
        return (self.running or self.idle or self.stopped)[0]["p"]

    def row(self, stock, detail):
        m = self.selection or (self.running or self.idle or self.stopped)[0]
        r = {
            "recipe": self.recipe,
            "machine": self.block,
            "position": self.anchor,
            "basis": self.basis,
            "stations": self.stations,
            "idle_same_cycle": len(self.idle),
            "unavailable": len(self.stopped),
            "ticks": self.ticks,
            "eut": self.eut,
            "parallel": number(m["rc"].get("par")),
            "inputs": self.inputs,
            "outputs": self.products,
            "startup": self.seed,
            "target_equivalent_per_min": dec(self.per_station * self.stations),
            "active_ticks_at_anchor": number(m.get("active_ticks")),
            "measured_per_min": None,
            "nominal_per_min": ratios(self.products, Fraction(1200 * self.stations, self.ticks)),
            "stock_seen": {k: stock.get(k) for k in self.products},
            "sample_ms": number(m.get("sample_ms")),
            "waiting": dict(Counter(signal(b) or "unknown" for b in self.stopped)),
        }
        if detail == "detailed":
            r["positions"] = [b["p"] for b in self.running[:12]]
            r["output_buffers"] = {}
            for item in self.products:
                counts = [
                    n
                    for b in self.running
                    for k, values in buffers.fields(b)
                    if k in ("eo", "fo") and (n := dict(values).get(item)) is not None
                ]
                r["output_buffers"][item] = {
                    "observed": counts[0] if len(counts) == 1 else None,
                    "largest_view": max(counts, default=None),
                    "seen": len(counts),
                }
        return r


def _reaction(index, rc):
    if not isinstance(rc, dict):
        return
    cycle = _cycle(index, rc)
    if not cycle:
        return
    primary, amount, inputs, basis = cycle
    seed = Counter()
    products = Counter()
    if basis == "machine":
        for key in ("oi", "of"):
            for pair in rc.get(key, []):
                if (
                    not isinstance(pair, list)
                    or len(pair) < 2
                    or not identifier(pair[0])
                    or not number(pair[1])
                ):
                    return
                if len(pair) == 2 or pair[2] == 1:
                    products[pair[0]] += number(pair[1])
        for key in ("ii", "if"):
            for pair in rc.get(key, []):
                if len(pair) not in (2, 3) or len(pair) == 3 and type(pair[2]) not in (int, float):
                    return
                if len(pair) > 2 and pair[2] == 0:
                    seed[pair[0]] += number(pair[1])
    else:
        line = index.by_id[rc["id"]]
        for out in recipes.outputs(line):
            if out["chance"] == 1 and not out.get("rounded_to_100"):
                products[out["item"]] += out["amount"]
        for part, consumed in recipes.ingredients(index, recipes.parsed(line)):
            if not consumed:
                seed[part.spec] += part.quantity
    if products[primary] < amount:
        return
    # Amorçage distinct du flux net. Un contenant rendu ne crée pas une source.
    for item in inputs.keys() & products.keys():
        seed[item] += inputs[item]
        both = min(inputs[item], products[item])
        products[item] -= both
        inputs[item] -= both
        if not inputs[item]:
            del inputs[item]
        if not products[item]:
            del products[item]
    if not inputs or not products:
        return
    return dict(inputs), dict(products), dict(seed), basis


def infer_product(index, base, pos):
    for m in recipes.machines(base):
        if tuple(m.get("p", ())) == pos:
            reaction = _reaction(index, m.get("rc"))
            if reaction and len(reaction[1]) == 1:
                return next(iter(reaction[1]))
    return None


def _components(sequence, chosen):
    """Composantes fortement connexes dans l'ordre de propagation des besoins.

    Le premier parcours fournit le postordre. Ce second parcours emprunte
    les arcs inverses, du fournisseur vers les consommateurs déjà sélectionnés.
    """
    buyers = defaultdict(list)
    for stage in sequence:
        for item in stage.inputs.keys() & chosen.keys():
            buyers[id(chosen[item])].append(stage)
    done = set()
    for stage in reversed(sequence):
        if id(stage) in done:
            continue
        group, pending = [], [stage]
        while pending:
            member = pending.pop()
            if id(member) not in done:
                done.add(id(member))
                group.append(member)
                pending.extend(buyers[id(member)])
        yield group


def _input_batch(stage, item, unit):
    """Une seule entrée témoin, jamais la somme de deux vues d'un même bus."""
    for m in stage.running:
        if m.get("items_partial") or m.get("parts_partial"):
            continue
        rows = m.get("ei" if unit == "item" else "fi")
        if not isinstance(rows, list) or len(rows) > 256:
            continue
        matches = [r for r in rows if isinstance(r, list) and r and r[0] == item]
        # Le producteur agrège les objets une fois par ID. Pour un fluide,
        # on retient au plus une cuve, de capacité cohérente si elle est publiée.
        if unit == "item" and len(matches) != 1:
            continue
        for pair in matches:
            if len(pair) != (2 if unit == "item" else 3) or not (amount := number(pair[1])):
                continue
            if unit == "mB" and pair[2] is not None and number(pair[2], 0) < amount:
                continue
            yield amount, item, m["p"]


@dataclass(frozen=True)
class Circulation:
    """Anneau à un lot par étape. L'appoint remplace les pertes avant le tour suivant."""

    returns: dict
    batch: int
    ticks: int
    cycles: Fraction
    unit: str
    seed: tuple

    @property
    def ceiling(self):
        # Un lot reste mobilisé pendant la somme des durées, même avec plusieurs postes.
        return Fraction((self.seed[0] // self.batch) * 1200, self.ticks) / self.cycles

    @property
    def makeup(self):
        return {k: self.batch - n for k, n in self.returns.items() if n < self.batch}

    def row(self, rate):
        return {
            "round_trip_ticks": self.ticks,
            "batch": self.batch,
            "unit": self.unit,
            "returned_per_cycle": self.returns,
            "makeup_per_cycle": self.makeup,
            "seed_seen": self.seed[0],
            "seed_item": self.seed[1],
            "input_position": self.seed[2],
            "required_at_target": ceil(self.ticks * self.cycles * Fraction(str(rate)) / 1200)
            * self.batch
            if rate
            else None,
            "ceiling_per_min": dec(self.ceiling),
            "assumption": "single_input_zero_transfer_time",
        }


class Network:
    def __init__(self, index, base):
        self.stages = []
        self.by_output = defaultdict(list)
        self.by_input = defaultdict(list)
        self.fluids = set(index.fluids)
        self.unresolved = Counter()
        self.loops = []
        self.consumers_limited = False
        self.unknown_outputs = set()
        members = recipes.machines(base)
        self.members = members
        items = set()
        for m in members:
            for key in ("ei", "eo", "fi", "fo"):
                if key in m:
                    (items if key.startswith("e") else self.fluids).update(quantities(m[key]))
            rc = m.get("rc")
            if not isinstance(rc, dict):
                continue
            for key in ("ii", "oi", "if", "of"):
                (items if key.endswith("i") else self.fluids).update(quantities(rc.get(key)))
        self.ambiguous = items & self.fluids
        grouped = {}
        for m in sorted(members, key=lambda m: m["p"]):
            rc = m.get("rc")
            if not isinstance(rc, dict) or not position(m.get("p")):
                continue
            reaction = _reaction(index, rc)
            if not reaction or any(self.ambiguous.intersection(part) for part in reaction[:3]):
                if m.get("s") == "WORKING":
                    self.unresolved["cycle_or_unit"] += 1
                self.unknown_outputs.update(quantities(rc.get("oi")))
                self.unknown_outputs.update(quantities(rc.get("of")))
                continue
            inputs, products, seed, basis = reaction
            key = (
                rc["id"],
                m["b"],
                number(rc["du"]),
                number(rc.get("eu")),
                tuple(sorted(inputs.items())),
                tuple(sorted(products.items())),
                tuple(sorted(seed.items())),
            )
            if key not in grouped:
                stage = Stage(*key[:4], inputs, products, seed, basis)
                grouped[key] = stage
                self.stages.append(stage)
                for product in products:
                    self.by_output[product].append(stage)
                for feed in inputs:
                    self.by_input[feed].append(stage)
            stage = grouped[key]
            if basis == "emi_exact_id":
                stage.basis = basis
            if m.get("on") == 0 or m.get("f") == 0 or m.get("maintenance"):
                stage.stopped.append(m)
            elif m.get("s") == "WORKING":
                stage.running.append(m)
            elif m.get("s") == "IDLE" and not m.get("idle_reasons"):
                stage.idle.append(m)
            else:
                stage.stopped.append(m)

    def _circulation(self, members, feeds, chosen):
        # Un seul circuit simple. Ni duplication du support, ni autre sortie
        # possible sans matière extérieure, ni changement d'unité implicite.
        batch_sizes = {g.inputs[k] for g in members for k in g.inputs.keys() & feeds}
        units = {self.unit(k) for k in feeds}
        if (
            len(feeds) != len(members)
            or len(batch_sizes) != 1
            or len(units) != 1
            or None in units
            or any(len(g.inputs.keys() & feeds) != 1 for g in members)
            or any(len(g.products.keys() & feeds) != 1 for g in members)
            or not any(g.inputs.keys() - feeds for g in members)
        ):
            raise Unresolved("cycle")
        batch = batch_sizes.pop()
        unit = units.pop()
        returned = {k: chosen[k].products[k] for k in sorted(feeds)}
        if any(n > batch for n in returned.values()):
            raise Unresolved("cycle")
        witness = max(
            (
                row
                for g in members
                for k in g.inputs.keys() & feeds
                for row in _input_batch(g, k, unit)
            ),
            default=None,
        )
        if not witness or witness[0] < batch:
            raise Unresolved(
                "cycle",
                required_seed={"amount": batch, "unit": unit, "one_of": sorted(feeds)},
            )
        return Circulation(
            returned, batch, sum(g.ticks for g in members), members[0].cycles, unit, witness
        )

    def circulation_caps(self):
        return {"circulation/" + loop.seed[1]: loop.ceiling for loop in self.loops}

    def upstream(self, target, pos=None, *, external_inputs=frozenset()):
        """Postordre borné puis propagation inverse. Addition avant division, même sur un diamant."""
        sequence = []
        visiting = set()
        done = set()
        chosen = {}
        edge_count = 0
        self.loops.clear()

        def visit(item):
            nonlocal edge_count
            # La simulation remplace toute la fourniture de cet intrant. Son
            # besoin brut reste propagé puis plafonné une fois pour la ligne.
            if item != target and item in external_inputs:
                return
            if item in chosen:
                return
            candidates = self.by_output.get(item, [])
            if item == target and pos is not None:
                candidates = [
                    g
                    for g in candidates
                    if any(tuple(m["p"]) == pos for m in g.running + g.idle + g.stopped)
                ]
                if not candidates:
                    raise Unresolved("position_or_product")
            active = [g for g in candidates if g.running]
            if len(active or candidates) > 1:
                raise Unresolved("alternative_recipes", alternative_item=item)
            if not candidates:
                if item == target or item in self.ambiguous:
                    raise Unresolved("missing_or_partial_cycle")
                return
            stage = (active or candidates)[0]
            if item == target and pos is not None:
                stage.selection = next(
                    m for m in stage.running + stage.idle + stage.stopped if tuple(m["p"]) == pos
                )
            key = id(stage)
            chosen[item] = stage
            if key in done or key in visiting:
                return
            edge_count += len(stage.inputs) + len(stage.products) + len(stage.seed)
            if len(visiting) + len(done) >= MAX_GROUPS or edge_count > MAX_EDGES:
                raise Unresolved("graph_limit")
            visiting.add(key)
            for feed in sorted(stage.inputs):
                visit(feed)
            visiting.remove(key)
            done.add(key)
            sequence.append(stage)

        visit(target)
        need = Counter({target: Fraction(1)})
        seed_ids = {k for g in sequence for k in g.seed}
        for group in _components(sequence, chosen):
            ids = {id(g) for g in group}
            internal = {k for g in group for k in g.inputs if k in chosen and id(chosen[k]) in ids}
            if internal.intersection(need) or internal.intersection(seed_ids):
                raise Unresolved("cycle")
            turns = max(
                need[k] / q
                for g in group
                for k, q in g.products.items()
                if chosen.get(k) is g and k not in internal
            )
            for stage in group:
                stage.cycles = turns
                for ingredient, qty in stage.inputs.items():
                    if ingredient in internal:
                        continue
                    need[ingredient] += stage.cycles * qty
                    if not Fraction(1, 10**24) <= need[ingredient] <= 10**24:
                        raise Unresolved("ratio_limit")
            if internal:
                loop = self._circulation(group, internal, chosen)
                self.loops.append(loop)
                for item, amount in loop.makeup.items():
                    need[item] = amount * turns
        external = {k: v for k, v in need.items() if k not in chosen}
        for loop in self.loops:
            external.update({k: need[k] for k in loop.makeup})
        return sequence, dict(need), external, edge_count

    def unit(self, item):
        if item in self.ambiguous:
            return None
        return "mB" if item in self.fluids else "item"

    def chance_output(self, item, location):
        """Espérance conditionnelle des coproduits des seuls cycles complets en marche."""
        if item in self.ambiguous:
            return
        field = "of" if item in self.fluids else "oi"
        count, mean = 0, Fraction()
        for stage in self.stages:
            if item in stage.inputs or item in stage.products or item in stage.seed:
                continue
            for m in stage.running:
                if m["rc"].get("partial") or (location is not None and tuple(m["p"]) != location):
                    continue
                # Le cycle natif tient déjà compte des opérations en parallèle.
                expected = sum(
                    int(pair[1]) * Fraction(str(pair[2]))
                    for pair in m["rc"].get(field, [])
                    if len(pair) == 3 and pair[0] == item and 0 < pair[2] < 1
                )
                if expected:
                    count += 1
                    mean += Fraction(1200, stage.ticks) * expected
        if count:
            return {
                "stations": count,
                "nominal_mean_per_min": dec(mean),
                "guaranteed_per_min": 0,
                "basis": "working_chance_outputs",
            }

    def buffers(self, item):
        """Les entrées et sorties visibles restent des stocks, même avec une recette active."""
        found = []
        for m in self.members:
            for key, values in buffers.fields(m):
                unit, side = buffers.SIDES[key]
                amount = dict(values).get(item)
                if amount is None:
                    continue
                if len(found) == 12:
                    return found, True
                found.append(
                    {
                        "position": m["p"],
                        "machine": m["b"],
                        "state": m.get("s"),
                        "side": side,
                        "amount": amount,
                        "unit": unit,
                        "sample_ms": number(m.get("sample_ms")),
                        "circuit": number(m.get("ci")),
                        "delivered_per_min": None,
                    }
                )
        return found, False

    def consumers(self, resources, selected):
        result = []
        member_ids = {id(g) for g in selected}
        for item in sorted(resources):
            for g in self.by_input.get(item, ()):
                if id(g) in member_ids or not g.running:
                    continue
                result.append(
                    {
                        "item": item,
                        "recipe": g.recipe,
                        "position": g.anchor,
                        "stations": g.stations,
                        "nominal_per_min": dec(
                            Fraction(g.inputs[item] * 1200 * g.stations, g.ticks)
                        ),
                        "received_per_min": None,
                        "unit": self.unit(item),
                    }
                )
                if len(result) >= 16:
                    self.consumers_limited = True
                    return result
        return result
