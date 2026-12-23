"""Diagnostic GregTech à partir d'une seule trame. Aucune action, aucun accès disque.

Les câbles et les hatches sont des sommets distincts. Un flot maximal avec capacité
par sommet modélise les tronçons partagés et les dérivations. C'est une enveloppe
électrique, pas une simulation de l'ordonnanceur des paquets de GregTech.
"""

from __future__ import annotations

from collections import Counter, defaultdict, deque
from dataclasses import dataclass, field

from monifactory_assistant.game.base import FACES, OFFSETS
from monifactory_assistant.game.craft_tree import tier_of_machine

from . import electrical, multiblocks
from .multiblocks import (
    BLOCK,
    CLEANROOM,
    EBF,
    FREEZER,
    NAMES,
    VOLTAGES,
    Hatch,
    Pos,
    StrictBool,
    StrictInt,
    coords,
    cycle,
    input_hatch,
    machines,
    number,
    profile,
)

MAX_DEPTH = 256
MAX_VISITS = 1_500_000
UNLIMITED = 1 << 84
DIODES = (1, 2, 4, 8, 16)


@dataclass(frozen=True)
class AmpChange:
    """Position exacte de la Diode ou de l'Energy Input Hatch à remplacer virtuellement."""

    __pydantic_config__ = {"extra": "forbid"}
    position: Pos
    amps: StrictInt

    def __post_init__(self):
        if not coords(self.position) or number(self.amps) not in DIODES:
            raise ValueError("Position ou réglage électrique invalide")


@dataclass(frozen=True)
class Load:
    """Demande hypothétique à une machine, en EU/t après overclock."""

    __pydantic_config__ = {"extra": "forbid"}
    position: Pos
    eut: StrictInt

    def __post_init__(self):
        if not coords(self.position) or number(self.eut, 2**40) is None:
            raise ValueError("Position ou demande invalide")


class RunningLoad(ValueError):
    """Un démarrage différé ne peut modifier le passé d'une charge en marche."""


@dataclass(frozen=True)
class Start:
    """Dernière recette à démarrer, délai en ticks depuis le début de la simulation."""

    __pydantic_config__ = {"extra": "forbid"}
    position: Pos
    delay_ticks: StrictInt = 0

    def __post_init__(self):
        if not coords(self.position) or number(self.delay_ticks, 72000) is None:
            raise ValueError("Position ou délai hors de la fenêtre de 72 000 ticks")


@dataclass(frozen=True)
class PowerSimulation:
    """Les demandes explicites remplacent les dernières recettes aux positions indiquées."""

    __pydantic_config__ = {"extra": "forbid"}
    amps: list[AmpChange] = field(default_factory=list)
    demand: list[Load] = field(default_factory=list)
    simultaneous: StrictBool = False
    supply_eut: StrictInt | None = None
    reserve_eu: StrictInt | None = None
    extra_machine_eut: StrictInt | None = None
    starts: list[Start] = field(default_factory=list)

    def __post_init__(self):
        if len(self.starts) > 16 or self.starts and self.simultaneous:
            raise ValueError("Choisir jusqu’à 16 départs ciblés ou le démarrage général")
        for entries, kind in ((self.amps, AmpChange), (self.demand, Load), (self.starts, Start)):
            if len(entries) > 64 or not all(isinstance(e, kind) for e in entries):
                raise ValueError("64 changements maximum par liste")
            if len({tuple(e.position) for e in entries}) != len(entries):
                raise ValueError("Deux hypothèses sur la même position")
        if not isinstance(self.simultaneous, bool):
            raise ValueError("Démarrage simultané invalide")
        for value in (self.supply_eut, self.reserve_eu, self.extra_machine_eut):
            if value is not None and number(value) is None:
                raise ValueError("Quantité d'énergie invalide")
        if self.extra_machine_eut == 0:
            raise ValueError("Consommation supplémentaire nulle")


@dataclass(slots=True)
class Node:
    kind: str
    block: str
    in_v: int | None = None
    in_a: int | None = None
    out_v: int | None = None
    out_a: int | None = None
    inputs: int = 0
    outputs: int = 0
    blocked: int = 0
    stored: int | None = None
    storage: int | None = None
    loss: int | None = None
    average_a: float | None = None
    average_eut: float | None = None
    average_v: float | None = None
    sample_ms: int | None = None
    inferred_faces: bool = False
    conflict: bool = False
    mixed: bool = False
    feed_v: int | None = None
    demand: int | None = None
    source: bool = False
    consumer: bool = False
    upgrade: dict | None = None

    @property
    def limit(self) -> int:
        """Plafond sans surintensité. Un câble ne régule pas physiquement le débit."""
        if self.kind == "controller":
            return UNLIMITED
        values = []
        if self.in_v and self.in_a is not None:
            values.append(min(self.in_v, self.feed_v or self.in_v) * self.in_a)
        if self.out_v and self.out_a is not None:
            values.append(self.out_v * self.out_a)
        if self.kind == "cable" and self.feed_v:
            return min(self.in_v, self.feed_v) * self.in_a
        return min(values, default=UNLIMITED)


def _mean(value: object) -> float | None:
    if type(value) in (float, int) and 0 <= value < 2**63:
        return round(value, 3)
    return None


def _device(m: dict) -> Node | None:
    """Utiliser d'abord les masques natifs. Repli borné aux règles du JAR inspecté."""
    b, en = m["b"], m.get("en")
    if "f" in m:
        return (
            Node("controller", b, sample_ms=number(m.get("sample_ms")))
            if number(m.get("f"), 1) == 1
            else None
        )
    if isinstance(en, list) and len(en) == 6 and all(number(x) is not None for x in en):
        stored, storage, vi, ai, vo, ao = en
    else:
        stored = storage = vi = ai = vo = ao = None
    conflict = False
    if b.endswith(("_diode", "_machine_hull")):
        kind = "diode" if b.endswith("_diode") else "hull"
        tier = tier_of_machine(b)
        if tier is not None:
            vi = vo = VOLTAGES[tier]
        if kind == "diode":
            # 1 A à la construction n'est pas une lecture. getAmps fait foi.
            value = number(m.get("amps"))
            conflict = value in DIODES and ai is not None and (ai != value or ao != value)
            ai = ao = value if value in DIODES and not conflict else None
        else:
            ai = ao = 1
    elif not vi and not vo:
        return None
    elif "transformer" in b:
        kind = "transformer"
    elif "battery_buffer" in b:
        kind = "battery"
    elif any(token in b for token in ("energy_input_hatch", "substation_input_hatch")):
        kind = "input_hatch"
    elif any(
        token in b for token in ("energy_output_hatch", "substation_output_hatch", "dynamo_hatch")
    ):
        kind = "output_hatch"
    elif vi and vo:
        kind = "relay"
    elif vo:
        kind = "generator"
    else:
        kind = "machine"
    n = Node(
        kind,
        b,
        vi,
        ai,
        vo,
        ao,
        stored=stored,
        storage=storage,
        sample_ms=number(m.get("sample_ms")),
        consumer=kind == "machine",
        conflict=conflict,
        source=kind in ("generator", "battery", "output_hatch"),
    )
    front = 1 << FACES.index(m["fa"]) if m.get("fa") in FACES else 0
    down = kind == "transformer" and vi and vo and vi > vo
    # Une machine simple sans restriction reçoit de chaque côté connecté au câble.
    for incoming in (True, False):
        if not (vi if incoming else vo):
            continue
        mask = number(m.get("in_faces" if incoming else "out_faces"), 63)
        if mask is None:
            n.inferred_faces = True
            if kind == "machine":
                mask = 63
            elif not front or kind == "relay":
                mask = 0
            elif incoming:
                mask = front if kind == "input_hatch" or down else 63 ^ front
            else:
                mask = 63 ^ front if down else front
        if incoming:
            n.inputs = mask
        else:
            n.outputs = mask if m.get("on") != 0 else 0
    return n


def _cables(base: dict, nodes: dict[Pos, Node]) -> None:
    types = base.get("types_tuyaux", [])
    pipes = base.get("tuyaux", [])
    if not isinstance(types, list) or not isinstance(pipes, list) or len(pipes) > 30_000:
        raise ValueError("Relevé de câbles invalide")
    for row in pipes:
        if not isinstance(row, list) or len(row) < 5:
            continue
        pos, index = coords(row[:3]), number(row[3], len(types) - 1)
        if pos is None or index is None:
            continue
        props = types[index]
        if not isinstance(props, dict) or props.get("k") != "e":
            continue
        if pos in nodes:
            raise ValueError("Plusieurs blocs électriques à la même position")
        v, a, mask = number(props.get("v")), number(props.get("a")), number(row[4], 63)
        b = props.get("b")
        if not v or not a or mask is None or not isinstance(b, str) or not BLOCK.fullmatch(b):
            continue
        blocked, _, raw_a, raw_eut, sample = (row[5:10] + [None] * 5)[:5]
        if blocked is not None and number(blocked, 63) is None:
            continue
        mask &= ~(blocked or 0)
        # GTCEu 7.5.3, CableBlockEntity.incrementAmperage(A, V) incrémente
        # averageVoltageCounter de A × V. Les deux compteurs couvrent 20 ticks.
        # Leur quotient pondéré par le courant ne révèle aucune pointe isolée.
        avg_a, avg_eut = _mean(raw_a), _mean(raw_eut)
        avg_v = round(avg_eut / avg_a, 9) if avg_a and avg_eut else None
        nodes[pos] = Node(
            "cable",
            b,
            v,
            a,
            v,
            a,
            mask,
            mask,
            blocked=blocked or 0,
            loss=number(props.get("perte")),
            average_a=avg_a,
            average_eut=avg_eut,
            average_v=avg_v,
            sample_ms=number(sample),
        )


def _demand(m: dict, node: Node, simultaneous: bool) -> int | None:
    if not node.consumer or m.get("on") == 0:
        return None
    if not simultaneous and m.get("s") != "WORKING":
        return None
    if m["b"] == CLEANROOM:
        clean = m.get("clean")
        if not isinstance(clean, dict) or type(clean.get("ready")) is not bool:
            return None
        tier = number(clean.get("tier", m.get("ot")), len(NAMES) - 1)
        if tier is not None:
            costs = cycle(tier, None, None, None, None)
            return costs["maintenance_eut" if clean["ready"] else "cleaning_eut"]
    rc = m.get("rc")
    if isinstance(rc, dict) and not rc.get("gen"):
        return number(rc.get("eu")) or None
    return None


def _upgrade(m: dict, node: Node, inputs: list[dict], changes: dict[Pos, int]) -> None:
    """Extrapoler un seul palier d'OC à partir du cycle réellement modifié, sous conditions."""
    before, after = [], []
    for part in inputs:
        old = input_hatch(part)
        if not old:
            node.demand = None
            return
        before.append(old)
        after.append(Hatch(old.voltage, changes.get(tuple(part["p"]), old.amps)))
    room = m["b"] == CLEANROOM
    new = profile(after, room)
    old = profile(before, room)
    node.upgrade = {"before": old, "after": new}
    if not node.demand:
        return
    if room:
        clean = m.get("clean") or {}
        costs = cycle(NAMES.index(new["recipe_tier"]), None, None, None, None)
        node.demand = costs["maintenance_eut" if clean.get("ready") else "cleaning_eut"]
        return
    delta = NAMES.index(new["overclock_tier"]) - NAMES.index(old["overclock_tier"])
    rc = m.get("rc") or {}
    if delta == 0 and old["recipe_tier"] == new["recipe_tier"]:
        return
    if (
        m["b"] not in (EBF, FREEZER)
        or delta != 1
        or old["recipe_tier"] != new["recipe_tier"]
        or not number(rc.get("du"))
        or rc["du"] < 4
        or any(rc.get(k, 1) != 1 for k in ("par", "bp", "stp"))
        or node.demand * 4 > new["equivalent_voltage"]
    ):
        node.demand = None
        return
    node.upgrade["additional_oc_assumed"] = 1
    node.upgrade["previous_eut"] = node.demand
    node.demand *= 4


class Circuit:
    """Un graphe dirigé par relevé. Les contrôleurs sont reliés par leurs seules pièces électriques."""

    def __init__(self, base: dict, sim: PowerSimulation):
        self.machines = machines(base)
        self.nodes = {p: n for p, m in self.machines.items() if (n := _device(m)) is not None}
        self.next = defaultdict(set)
        self.prev = defaultdict(set)
        self.missing = set()
        self.contacts = defaultdict(set)
        self.open_faces = defaultdict(list)
        self.asymmetric = {}
        self.coverage_partial = any(
            base.get(k)
            for k in (
                "non_charges",
                "incomplets",
                "tronque",
                "masques",
                "droits_indisponibles",
            )
        )
        self.partial = self.coverage_partial or bool(base.get("erreurs"))
        self.sim = sim
        self.starts = {tuple(start.position): start.delay_ticks for start in sim.starts}
        _cables(base, self.nodes)
        changes = {tuple(c.position): c.amps for c in sim.amps}
        for p, amps in changes.items():
            n = self.nodes.get(p)
            if n and n.kind == "diode":
                n.in_a = n.out_a = amps
            elif n and n.kind == "input_hatch" and input_hatch(self.machines[p]):
                Hatch(n.in_v, amps)
                n.in_a = amps
            else:
                raise ValueError("Changement hors Diode ou Energy Input Hatch observé")
        for p, n in self.nodes.items():
            if n.kind == "controller":
                self._controller(p, n, changes)
            else:
                self._connections(p, n)
                if n.consumer:
                    n.demand = _demand(self.machines[p], n, sim.simultaneous or p in self.starts)
        for p, delay in self.starts.items():
            if p not in self.nodes or not self.nodes[p].consumer:
                raise ValueError("Départ hors consommateur observé ou contrôleur non formé")
            if delay and self.machines[p].get("s") == "WORKING":
                raise RunningLoad(
                    "Impossible de retarder une charge déjà en marche. Garder son délai à zéro."
                )
        for override in sim.demand:
            n = self.nodes.get(tuple(override.position))
            if not n or not n.consumer:
                raise ValueError("La demande doit cibler un consommateur observé")
            if not override.eut and tuple(override.position) in self.starts:
                raise ValueError("Un démarrage ciblé nécessite une charge positive")
            n.demand = override.eut

    def _link(self, start: Pos, end: Pos):
        self.next[start].add(end)
        self.prev[end].add(start)

    def _connections(self, p: Pos, n: Node):
        for i, (dx, dy, dz) in enumerate(OFFSETS.values()):
            if not (n.outputs | n.inputs) & (1 << i):
                continue
            q = (p[0] + dx, p[1] + dy, p[2] + dz)
            other = self.nodes.get(q)
            opposite = 1 << (i ^ 1)
            if other and other.kind == "cable" and not other.inputs & opposite:
                # La face absente est celle du câble voisin, pas celle de la machine.
                if n.kind == "cable":
                    self.asymmetric[p, q] = FACES[i ^ 1]
                    self.missing.update((p, q))
                else:
                    self.open_faces[p].append((q, i))
            if other and n.outputs & (1 << i) and other.inputs & opposite:
                # Ne pas créer un contact direct entre deux machines sur la seule proximité.
                if "cable" in (n.kind, other.kind) or not (
                    n.inferred_faces or other.inferred_faces
                ):
                    self._link(p, q)
                    if "cable" not in (n.kind, other.kind) and n.out_v:
                        other.mixed |= other.feed_v not in (None, n.out_v)
                        other.feed_v = max(other.feed_v or 0, n.out_v)
                else:
                    self.contacts[q].add(p)
            if n.kind == "cable" and (not other or not (other.inputs | other.outputs) & opposite):
                self.missing.add(p)

    def _controller(self, p: Pos, n: Node, changes: dict[Pos, int]):
        m = self.machines[p]
        parts = m.get("parts")
        if not isinstance(parts, list) or m.get("parts_partial") or len(parts) > 64:
            return
        if len({coords(raw) for raw in parts}) != len(parts):
            self.missing.add(p)
            return
        inputs = []
        outputs = []
        for raw in parts[:64]:
            q = coords(raw)
            if q not in self.machines:
                self.missing.add(p)
            other = self.nodes.get(q)
            if other and other.kind == "input_hatch":
                self._link(q, p)
                inputs.append(self.machines[q])
            if other and other.kind == "output_hatch":
                self._link(p, q)
                other.source = False
                outputs.append(q)
        n.source = bool(outputs)
        n.consumer = bool(inputs and not outputs)
        n.demand = _demand(m, n, self.sim.simultaneous or p in self.starts)
        if any(tuple(part["p"]) in changes for part in inputs):
            _upgrade(m, n, inputs, changes)

    def components(self, position: Pos | None):
        seen = set()
        starts = [position] if position is not None else sorted(self.nodes)
        for start in starts:
            if start not in self.nodes or start in seen:
                continue
            seen.add(start)
            queue = [start]
            for p in queue:
                for q in sorted(self.next[p] | self.prev[p]):
                    if q not in seen:
                        seen.add(q)
                        queue.append(q)
            node = self.nodes[start]
            # Un compteur local reste exploitable même sans voisin réciproque relevé.
            measured = node.average_a is not None or node.average_eut is not None
            if (
                position is not None
                or len(queue) > 1
                or measured
                or (
                    node.kind in ("diode", "transformer", "machine", "generator")
                    and (start in self.open_faces or node.consumer)
                )
            ):
                yield queue

    def feeds(self, positions: list[Pos]) -> set[str]:
        """Propager la tension d'émission par sous-réseau de câbles, sans traverser une Diode."""
        limits = set()
        seen = set()
        for start in positions:
            if self.nodes[start].kind != "cable" or start in seen:
                continue
            seen.add(start)
            cables = [start]
            sources, receivers = set(), set()
            for p in cables:
                for q in self.prev[p]:
                    if self.nodes[q].kind == "cable":
                        if q not in seen:
                            seen.add(q)
                            cables.append(q)
                    else:
                        sources.add(q)
                receivers.update(q for q in self.next[p] if self.nodes[q].kind != "cable")
            voltages = {self.nodes[q].out_v for q in sources}
            if len(voltages) > 1:
                limits.add(
                    "Plusieurs tensions d'émission sur le même câble. Bilan en ampères indéterminé."
                )
            if not voltages:
                continue
            v = max(voltages)
            for q in [*cables, *receivers]:
                n = self.nodes[q]
                n.mixed |= len(voltages) > 1 or n.feed_v not in (None, v)
                n.feed_v = max(n.feed_v or 0, v)
        return limits

    def branch(self, start: Pos) -> tuple[list[Pos], set[Pos]]:
        """Localiser les machines sur la même distribution, jusqu'aux premiers émetteurs.

        Un transformateur ou une Diode a deux côtés distincts. En le ciblant, on
        demande sa branche aval. La pression sur le tronc reste étudiée séparément.
        """
        group = [start]
        seen = {start}
        sources = set()
        for p in group:
            node = self.nodes[p]
            if node.kind != "cable" and node.outputs:
                sources.add(p)
                neighbors = self.next[p] if p == start else ()
            elif node.kind == "controller" and node.source:
                neighbors = self.next[p] if p == start else ()
            else:
                neighbors = self.prev[p] | {
                    q
                    for q in self.next[p]
                    if self.nodes[q].kind == "cable"
                    or self.nodes[q].consumer
                    or self.nodes[q].kind == "input_hatch"
                }
            for q in sorted(neighbors):
                if q not in seen:
                    seen.add(q)
                    group.append(q)
        return group, sources

    def trace(self, start: Pos, max_sources: int) -> tuple[list[dict], bool]:
        """Une route courte par source accessible. Les câbles adjacents sont regroupés."""
        paths = []
        children = {start: None}
        queue = deque([(start, 0)])
        truncated = False
        while queue:
            p, depth = queue.popleft()
            if self.nodes[p].source:
                if len(paths) == max_sources:
                    truncated = True
                    break
                path = []
                step = p
                while step is not None:
                    path.append(step)
                    step = children[step]
                paths.append(
                    {"type": "path", "source": p, "to": start, "route": self._segments(path)}
                )
            if depth >= MAX_DEPTH:
                truncated = True
                continue
            for other in sorted(self.prev[p]):
                if other not in children:
                    children[other] = p
                    queue.append((other, depth + 1))
        return paths, truncated

    def _segments(self, path: list[Pos]) -> list[dict]:
        segments = []
        voltage = None
        for p in path:
            n = self.nodes[p]
            if n.kind != "cable":
                segments.append(
                    {"block": n.block, "position": p, "output_v": n.out_v, "output_a": n.out_a}
                )
                voltage = n.out_v
            else:
                if not segments or "cables" not in segments[-1]:
                    segments.append({"cables": 0, "from": p, "max_a": n.in_a, "loss_eu_per_amp": 0})
                s = segments[-1]
                s["to"] = p
                s["cables"] += 1
                s["max_a"] = min(s["max_a"], n.in_a)
                loss = s["loss_eu_per_amp"]
                s["loss_eu_per_amp"] = (
                    loss + n.loss if loss is not None and n.loss is not None else None
                )
                voltage = (
                    max(0, voltage - n.loss) if voltage is not None and n.loss is not None else None
                )
                s["delivery_v_without_overvoltage"] = voltage
        return segments


class _BudgetExceeded(Exception):
    pass


class Flow:
    """Edmonds-Karp itératif borné. Chaque bloc n'offre sa capacité qu'une fois."""

    SOURCE, SINK = -1, -2

    def __init__(
        self,
        grid: Circuit,
        component: list[Pos],
        sources: set[Pos],
        *,
        ignore_cables: bool = False,
        source_limits: dict[Pos, int] | None = None,
        line_voltage: int | None = None,
    ):
        self.edges: dict[int, dict[int, int]] = defaultdict(dict)
        self.index = {p: 2 * i for i, p in enumerate(component)}
        self.visits = 0
        for p, i in self.index.items():
            n = grid.nodes[p]
            limit = n.limit
            if n.kind == "cable":
                if ignore_cables:
                    limit = UNLIMITED
                elif line_voltage:
                    limit = min(limit, line_voltage * n.in_a)
            self.add(i, i + 1, limit)
            if p in sources:
                self.add(self.SOURCE, i, UNLIMITED if source_limits is None else source_limits[p])
            for q in sorted(grid.next[p]):
                if q in self.index:
                    self.add(i + 1, self.index[q], UNLIMITED)

    def add(self, start: int, end: int, capacity: int):
        self.edges[start][end] = self.edges[start].get(end, 0) + capacity
        self.edges[end].setdefault(start, 0)

    def solve(self, sinks: dict[Pos, int]) -> tuple[int, list[Pos]]:
        """Conserver le résidu pour mesurer une marge sans priver les charges déjà alimentées."""
        for p, demand in sinks.items():
            self.add(self.index[p] + 1, self.SINK, demand)
        delivered = 0
        while True:
            prev = {self.SOURCE: self.SOURCE}
            queue = deque([(self.SOURCE, 0)])
            while queue and self.SINK not in prev:
                cur, depth = queue.popleft()
                self.visits += len(self.edges[cur])
                if self.visits > MAX_VISITS or depth > 2 * MAX_DEPTH + 4:
                    raise _BudgetExceeded
                for dest, remaining in self.edges[cur].items():
                    if remaining > 0 and dest not in prev:
                        prev[dest] = cur
                        queue.append((dest, depth + 1))
            if self.SINK not in prev:
                cut = [p for p, i in self.index.items() if i in prev and i + 1 not in prev]
                return delivered, cut
            cur = self.SINK
            amount = UNLIMITED
            while cur != self.SOURCE:
                amount = min(amount, self.edges[prev[cur]][cur])
                cur = prev[cur]
            cur = self.SINK
            while cur != self.SOURCE:
                self.edges[prev[cur]][cur] -= amount
                self.edges[cur][prev[cur]] += amount
                cur = prev[cur]
            delivered += amount


def _buffer(grid: Circuit, loads: dict[Pos, int]) -> int | None:
    """Une réserve n'est partageable ni entre machines ni entre plusieurs rapports."""
    holders = set()
    for p, demand in loads.items():
        if not demand:
            continue
        if grid.nodes[p].kind == "controller":
            holders.update(grid.prev[p])
        else:
            holders.add(p)
    amounts = [
        n.stored
        if n.storage is not None and n.stored is not None and n.stored <= n.storage
        else None
        for n in (grid.nodes[q] for q in holders)
    ]
    return sum(amounts) if amounts and None not in amounts else None


def _injection(grid: Circuit, position: Pos) -> set[Pos]:
    n = grid.nodes[position]
    if n.kind == "controller" and n.consumer:
        return {q for part in grid.prev[position] for q in grid.prev[part]}
    if n.consumer or n.kind == "input_hatch":
        return grid.prev[position]
    return {position}


def _radial_losses(
    grid: Circuit, group: list[Pos], source: Pos, loads: dict[Pos, int]
) -> dict | None:
    """Une seule route par charge. Ramener les EU/t à chaque émetteur en conservant
    les ampères dans les câbles. Les diodes et transformateurs réémettent à leur tension.
    """
    allowed = set(group)
    parent = {source: None}
    voltage = {source: grid.nodes[source].out_v}
    if not voltage[source]:
        return None
    order = [source]
    distance = {source: 0}
    for p in order:
        for q in sorted(grid.next[p] & allowed):
            if q == parent[p]:
                continue
            n = grid.nodes[q]
            if q in parent or distance[p] >= MAX_DEPTH:
                return None
            parent[q] = p
            distance[q] = distance[p] + 1
            order.append(q)
            if n.kind == "cable":
                if n.loss is None or voltage[p] <= n.loss:
                    return None
                voltage[q] = voltage[p] - n.loss
            else:
                voltage[q] = n.out_v or voltage[p]
    if not loads.keys() <= parent.keys():
        return None
    required = Counter(loads)
    fraction, limiting = 1.0, None
    for q in reversed(order):
        if not required[q]:
            continue
        n = grid.nodes[q]
        p = parent[q]
        if p is not None and n.kind == "cable":
            required[q] *= voltage[p] / voltage[q]
        if p is not None:
            required[p] += required[q]
        limit = n.limit
        if p is not None and n.in_a and n.kind != "cable":
            limit = min(limit, n.in_a * voltage[p])
        ratio = limit / required[q]
        if ratio < fraction:
            fraction, limiting = ratio, q
    demand = sum(loads.values())
    return {
        "source_required_eut": round(required[source], 3),
        "full_load_loss_eut": round(required[source] - demand, 3),
        "uniform_service_fraction": round(fraction, 6),
        "uniform_shortfall_eut": round((1 - fraction) * demand, 3),
        "limiting_position": limiting,
    }


def _meters(grid: Circuit, group: list[Pos]) -> dict:
    """Compteurs de réserve des extrémités, en excluant les relais et le stockage."""
    receivers, emitters = set(), set()
    for p in group:
        node = grid.nodes[p]
        if node.consumer:
            receivers.update(grid.prev[p] if node.kind == "controller" else [p])
        elif node.kind == "generator":
            emitters.add(p)
        elif node.kind == "controller" and node.source and node.block != "gtceu:power_substation":
            emitters.update(grid.next[p])
    result = {}
    for points, label in ((receivers, "consumers"), (emitters, "generators")):
        values = [
            value
            for p in points
            if (value := number(grid.machines[p].get("out_per_sec"))) is not None
        ]
        if values:
            result[label] = {
                "observed": len(values),
                "total": len(points),
                "sum_buffer_draw_eut_20t": sum(values) / 20,
            }
    return result


def _balance(
    grid: Circuit,
    group: list[Pos],
    position: Pos | None,
    limits: set[str],
    alerts: list,
    supply: int | None,
    emitters: set[Pos] | None = None,
) -> dict:
    loads = {p: grid.nodes[p].demand for p in group if grid.nodes[p].demand is not None}
    demand = sum(loads.values()) if loads else None
    consumers = [p for p in group if grid.nodes[p].consumer]
    sources = emitters if emitters is not None else {p for p in group if grid.nodes[p].source}
    internal = _buffer(grid, loads)
    unknown = [p for p in group if grid.nodes[p].kind == "diode" and grid.nodes[p].in_a is None]
    unpriced = [
        p
        for p in consumers
        if p not in loads
        and (
            p in grid.starts
            or grid.sim.simultaneous
            or grid.machines[p].get("s") in ("WORKING", "WAITING")
        )
    ]
    if unpriced:
        limits.add(
            "Certaines recettes ou demandes sont inconnues. Le bilan ne porte que sur les charges chiffrées."
        )
    row = {
        "type": "branch" if emitters is not None else "network",
        "anchor": min(group),
        "nodes": len(group),
        "sources": len(sources),
        "consumers": len(consumers),
        "loads": len(loads),
        "unknown_loads": len(unpriced),
        "recipe_demand_eut": demand,
        "internal_loaded_eu": internal,
        "nominal_ceiling_eut": None,
        "deficit_eut": None,
        "observed_instant_eut": None,
    }
    if emitters is None:
        row.update(electrical.topology(grid, group))
    if measured := _meters(grid, group):
        row["meters"] = measured
        limits.add(
            "Somme de variations de réserve sur fenêtres natives de 20 ticks, horaires distincts. Aucune émission nette attestée."
        )
    cables = [grid.nodes[p] for p in group if grid.nodes[p].kind == "cable"]
    lossy = any(n.loss != 0 for n in cables)
    high = any(
        n.in_v and max(n.feed_v or 0, n.average_v or 0) > n.in_v
        for n in (grid.nodes[p] for p in group)
    )
    overloaded = any(n.average_a is not None and n.average_a > n.in_a for n in cables)
    mixed = any(grid.nodes[p].mixed for p in group)
    if mixed:
        limits.add(
            "Tensions d'entrée différentes. La puissance calculée utilise la tension maximale comme borne haute."
        )
    if any(grid.nodes[p].conflict for p in group):
        limits.add("CONFLICT entre le conteneur électrique et le réglage lu sur la Diode.")
    uncertain = grid.partial or not grid.missing.isdisjoint(group)
    if uncertain:
        limits.add("Connexion interrompue, face contraire absente ou extrémité non relevée.")
    if any(n.inferred_faces for n in (grid.nodes[p] for p in group)):
        limits.add(
            "Certaines faces des machines sont déduites du type et de la façade. Connexions des câbles exigées."
        )
    if lossy:
        limits.add(
            "Pertes indiquées par trajet. Le flot sans pertes est une borne haute, le déficit une borne basse."
        )
    if unknown:
        limits.add("Réglage réel de Diode absent. Aucune valeur par défaut appliquée.")
        alerts.append(
            {
                "code": "unknown_diode",
                "priority": "INFO",
                "cause": "Réglage de Diode inconnu",
                "confidence": "unknown",
                "evidence": unknown[:8],
                "missing_evidence": ["getAmps()"],
            }
        )
        return row
    if not sources or not consumers:
        limits.add("Émetteur ou consommateur absent du sous-graphe accessible.")
        return row
    # Plafond sur les arrivées des lignes, hors limite propre de chaque consommateur.
    feeders = {q for p in consumers for q in _injection(grid, p)}
    try:
        cap, nominal_cut = Flow(grid, group, sources).solve({q: UNLIMITED for q in sorted(feeders)})
        if not cap or cap >= UNLIMITED:
            limits.add("Pas de trajet orienté complet chiffrable.")
            return row
        row["nominal_ceiling_eut"] = cap
        if nominal_cut:
            row["limiting_segments"] = nominal_cut[:8]
            row["limiting_count"] = len(nominal_cut)
        if (grid.sim.amps or grid.sim.simultaneous or grid.starts) and not uncertain:
            # Au démarrage, les tampons vides peuvent accepter bien plus que la
            # recette. Tester séparément la limite sûre et la demande physiquement
            # possible à travers les hatches et toutes les branches communes.
            sinks = {p: UNLIMITED for p in consumers}
            rated, cut = Flow(grid, group, sources).solve(sinks)
            peak, _ = Flow(grid, group, sources, ignore_cables=True).solve(sinks)
            if peak < UNLIMITED:
                row["empty_buffers_peak_eut"] = peak
                cables_at_risk = [p for p in cut if grid.nodes[p].kind == "cable"]
                if rated < peak and cables_at_risk:
                    alerts.append(
                        {
                            "code": "recharge_overload",
                            "priority": "P2",
                            "cause": "Surcharge possible lors de la recharge simultanée des tampons",
                            "confidence": "estimated",
                            "evidence": [
                                {"cables": cables_at_risk[:8], "rated_eut": rated, "peak_eut": peak}
                            ],
                            "correction": "Contrôler le calibre de la branche avant de relever la limite de courant.",
                        }
                    )
        if demand is None:
            return row
        if lossy and not high and len(sources) == 1 and demand:
            estimate = _radial_losses(grid, group, next(iter(sources)), loads)
            if estimate:
                row["radial_losses"] = estimate
                limits.add(
                    "Pertes sur trajet unique avec charge répartie proportionnellement, sans modéliser l'ordre des paquets."
                )
        # Le premier calcul inclut les limites locales de chaque consommateur.
        flow = Flow(grid, group, sources)
        served, cut = flow.solve(loads)
        deficit = demand - served
        row["deficit_eut"] = deficit
        row["modeled_delivery_eut"] = served
        if deficit:
            if internal is not None:
                row["buffer_upper_ticks"] = round(internal / deficit, 2)
            for p in cut[:8]:
                n = grid.nodes[p]
                if uncertain and n.kind == "cable":
                    limits.add(
                        "Une dérivation peut manquer. Déficit du seul graphe visible, surcharge non établie."
                    )
                    continue
                alerts.append(
                    {
                        "code": "diode_limit" if n.kind == "diode" else "distribution_limit",
                        "priority": "P2",
                        "consumers": len(loads),
                        "cause": "Risque de surintensité sur le câble"
                        if n.kind == "cable"
                        else "Capacité électrique limitante",
                        "confidence": "estimated",
                        "evidence": [
                            n.block,
                            p,
                            {"segment_eut": n.limit, "network_deficit_eut": deficit},
                        ],
                        "correction": "Réduire le démarrage simultané ou dimensionner la branche complète.",
                    }
                )
        if supply is not None:
            continuous = min(served, supply)
            row.update(assumed_supply_eut=supply, continuous_deficit_eut=demand - continuous)
            if grid.sim.reserve_eu is not None and continuous < served:
                issues = _reserve_limits(grid, group, row)
                if issues:
                    row["reserve_limits"] = issues
                    limits.add("Autonomie non établie sur cette distribution. Voir reserve_limits.")
                else:
                    row["upstream_reserve_ticks"] = round(
                        grid.sim.reserve_eu / (served - continuous), 2
                    )
                    row["reserve_basis"] = "assumed_usable_upstream"
            if continuous < served:
                alerts.append(
                    {
                        "code": "supply_limit",
                        "priority": "P2",
                        "cause": "Production supposée insuffisante même avec le câblage actuel",
                        "confidence": "estimated",
                        "evidence": [{"supply_eut": supply, "routable_eut": served}],
                    }
                )
        if (
            position is not None
            and not deficit
            and not (unpriced or high or overloaded or mixed or lossy or uncertain)
        ):
            targets = _injection(grid, position)
            if targets:
                margin, _ = flow.solve({p: UNLIMITED for p in sorted(targets)})
                if supply is not None:
                    margin = min(margin, max(0, supply - demand))
                if margin < UNLIMITED:
                    row["extra_at_branch_eut"] = margin
                    voltages = {
                        grid.nodes[p].feed_v
                        if grid.nodes[p].kind == "cable"
                        else grid.nodes[p].out_v
                        for p in targets
                    }
                    if len(voltages) == 1 and (v := next(iter(voltages))):
                        row["extra_average_amps_at_voltage"] = {
                            "voltage": v,
                            "amps": round(margin / v, 3),
                        }
                    if grid.sim.extra_machine_eut:
                        row["additional_machines_upper"] = margin // grid.sim.extra_machine_eut
    except _BudgetExceeded:
        limits.add(
            "Calcul de flot interrompu à la limite de profondeur ou de travail. Aucune extrapolation."
        )
    return row


def _reserve_limits(grid: Circuit, group: list[Pos], balance: dict) -> list[str]:
    """Une réserve en amont ne court-circuite ni les pertes ni les limites de distribution."""
    reasons = set()
    if not balance.get("sources") or balance.get("deficit_eut") is None:
        reasons.add("path")
    elif balance["deficit_eut"]:
        reasons.add("distribution")
    if balance.get("unknown_loads"):
        reasons.add("unknown_load")
    if grid.partial or not grid.missing.isdisjoint(group):
        reasons.add("incomplete")
    for p in group:
        n = grid.nodes[p]
        if n.kind == "cable" and n.loss != 0:
            reasons.add("losses")
        if n.kind == "diode" and n.in_a is None:
            reasons.add("diode")
        if n.in_v and max(n.feed_v or 0, n.average_v or 0) > n.in_v:
            reasons.add("overvoltage")
        if n.average_a is not None and n.average_a > n.in_a:
            reasons.add("overcurrent")
        if n.mixed or n.conflict:
            reasons.add("conflict")
        if n.stored is not None and n.storage is not None and n.stored > n.storage:
            reasons.add("buffer_conflict")
        if n.consumer and n.demand is None and grid.machines[p].get("s") not in ("IDLE", "SUSPEND"):
            reasons.add("unknown_load")
    return sorted(reasons)


def _first_cycle(grid: Circuit, group: list[Pos], reasons: list[str]) -> dict:
    """Un cycle complet par départ, sans relance, recharge ni partage arbitraire.

    Un flot suffisant pour la charge continue couvre tous les sous-ensembles.
    Sinon, vérifier à nouveau les branches à chaque début ou fin de cycle.
    """
    issues = set(reasons) - {"distribution", "reserve", "supply"}
    durations = {}
    overrides = {tuple(entry.position) for entry in grid.sim.demand}
    for p in grid.starts:
        machine = grid.machines[p]
        recipe = machine.get("rc")
        if (
            machine.get("s") != "IDLE"
            or machine.get("pr", 0) != 0
            or p in overrides
            or grid.nodes[p].upgrade
            or grid.nodes[p].block == CLEANROOM
            or not isinstance(recipe, dict)
            or recipe.get("partial")
            or not (duration := number(recipe.get("du"), 1_000_000))
        ):
            issues.add("duration")
            continue
        durations[p] = duration
    verify = "distribution" in reasons
    if verify and len(group) > 512:
        issues.add("flow_limit")
    if issues:
        return {"issues": sorted(issues)}
    background = {
        p: grid.nodes[p].demand for p in group if p not in grid.starts and grid.nodes[p].demand
    }
    sources = {p for p in group if grid.nodes[p].source}
    rate, reserve = grid.sim.supply_eut, grid.sim.reserve_eu
    visits = 0

    def profile(offsets):
        nonlocal visits
        ends = {p: start + durations[p] for p, start in offsets.items()}
        events = sorted({0, *offsets.values(), *ends.values()})
        peak = required = deficit = 0
        for t, end in zip(events, events[1:]):
            loads = {
                **background,
                **{p: grid.nodes[p].demand for p, start in offsets.items() if start <= t < ends[p]},
            }
            demand = sum(loads.values())
            peak = max(peak, demand)
            if rate is not None:
                required += max(0, demand - rate) * (end - t)
            if verify and demand:
                flow = Flow(grid, group, sources)
                served, _ = flow.solve(loads)
                visits += flow.visits
                if visits > MAX_VISITS:
                    raise _BudgetExceeded
                deficit = max(deficit, demand - served)
        gap = None
        if rate is not None and (reserve is not None or not required):
            gap = max(0, required - (reserve or 0))
        return {
            "ticks": events[-1],
            "peak_eut": peak,
            "required_reserve_eu": required if rate is not None else None,
            "reserve_gap_eu": gap,
            "distribution_deficit_peak_eut": deficit,
            "charges_covered": False if deficit else gap == 0 if gap is not None else None,
        }

    try:
        return {
            "starts_eu": sum(grid.nodes[p].demand * duration for p, duration in durations.items()),
            "simultaneous": profile(dict.fromkeys(grid.starts, 0)),
            "staggered": profile(grid.starts),
        }
    except _BudgetExceeded:
        return {"issues": ["flow_limit"]}


def _start_comparison(
    base: dict, grid: Circuit, group: list[Pos], balance: dict, checks: list
) -> dict:
    """Les charges persistent entre phases. Le déficit croît, donc le dernier flot borne les autres."""
    original = Circuit(base, PowerSimulation())
    original.feeds(group)
    current = _balance(original, group, None, set(), [], None)
    reasons = _reserve_limits(grid, group, balance)
    if any("controller_conflict" in check["unknown"] for check in checks):
        reasons.append("controller_conflict")
    if any(check["blockers"] for check in checks) or any(
        grid.machines[p].get("on") == 0 or grid.machines[p].get("s") == "SUSPEND"
        for p in grid.starts
    ):
        reasons.append("recipe_conditions")
    if reasons:
        balance.pop("upstream_reserve_ticks", None)
        balance.pop("reserve_basis", None)
    if grid.sim.supply_eut is None:
        reasons.append("supply")
    total = balance["recipe_demand_eut"] if "unknown_load" not in reasons else None
    rate = grid.sim.supply_eut
    steady = max(0, total - rate) if total is not None and rate is not None else None
    if grid.sim.reserve_eu is None and steady != 0:
        reasons.append("reserve")
    if reasons:
        balance["reserve_limits"] = reasons
    remaining = None if reasons else grid.sim.reserve_eu
    simultaneous = round(remaining / steady, 2) if remaining is not None and steady else None
    phases, exhaustion, whole_ticks = [], None, None
    offsets = sorted({0, *grid.starts.values()})
    for i, t in enumerate(offsets):
        later = [p for p, start in grid.starts.items() if start > t]
        active = None if total is None else total - sum(grid.nodes[p].demand for p in later)
        deficit = max(0, active - rate) if active is not None and rate is not None else None
        phases.append(
            {
                "tick": t,
                "starts": sorted(p for p, start in grid.starts.items() if start == t),
                "demand_eut": active,
                "deficit_eut": deficit,
                "reserve_at_start_eu": remaining,
            }
        )
        if remaining is not None and deficit:
            if i + 1 == len(offsets) or deficit * (offsets[i + 1] - t) > remaining:
                exhaustion = t + remaining / deficit
                whole_ticks = t + remaining // deficit
                remaining = None
            else:
                remaining -= deficit * (offsets[i + 1] - t)
    return {
        "first_cycle": _first_cycle(grid, group, reasons),
        "current": {
            k: current[k] for k in ("loads", "recipe_demand_eut", "unknown_loads", "deficit_eut")
        },
        "simultaneous": {"demand_eut": total, "deficit_eut": steady, "reserve_ticks": simultaneous},
        "phases": phases,
        "staggered_reserve_ticks": round(exhaustion, 2) if exhaustion is not None else None,
        "staggered_seconds_at_20tps": round(exhaustion / 20, 3) if exhaustion is not None else None,
        "whole_ticks_covered": whole_ticks,
        "all_starts_covered": None if reasons else whole_ticks is None or whole_ticks > offsets[-1],
        "distribution_deficit_eut": balance["deficit_eut"],
        "steady_deficit_eut": max(steady, balance["deficit_eut"])
        if steady is not None and balance["deficit_eut"] is not None
        else None,
        "supply_deficit_eut": steady,
        "accepted_generation_eut": None,
        "reserve_limits": reasons,
        "controller_checks": checks,
    }


def _compact_starts(report: dict, detail: str, limits: set[str]) -> dict:
    """Réduire seulement la présentation, après le calcul sur l’ensemble des départs."""
    checks = report["controller_checks"]
    maximum = {"summary": 3, "normal": 8}.get(detail, 16)
    if len(checks) > maximum:
        report["controller_count"] = len(checks)
        report["controller_checks"] = sorted(
            checks, key=lambda row: (not row["blockers"], row["position"])
        )[:maximum]
        report["details_limited"] = True
    phases = report.get("phases", [])
    if detail == "summary" and len(phases) > 3:
        report["phases_count"] = len(phases)
        report["phases"] = [*phases[:2], phases[-1]]
        report["details_limited"] = True
    if report.get("details_limited"):
        limits.add("Départs ou contrôles abrégés. Demander detailed pour la liste complète.")
    return report


class ExtensionCheck:
    """Réutiliser la topologie d'une trame, jamais le flot résiduel d'une autre hypothèse."""

    def __init__(self, base: dict):
        self.grid = Circuit(base, PowerSimulation())
        self.by_point = {}
        self.groups = {}
        for group in self.grid.components(None):
            anchor = group[0]
            self.groups[anchor] = group
            self.by_point.update(dict.fromkeys(group, anchor))
            self.grid.feeds(group)

    def __call__(
        self,
        additions: dict[Pos, int],
        *,
        existing: set[Pos] | None = None,
        existing_loads: dict[Pos, int] | None = None,
    ) -> dict:
        """Les reprises incluses dans le total traversent leur propre entrée. Les ajouts en ont une autre."""
        existing = existing or set()
        existing_loads = existing_loads or {}
        if (
            not additions
            or len(additions) > 64
            or not existing <= additions.keys()
            or not existing.isdisjoint(existing_loads)
            or any(
                not coords(p) or not number(amount, 2**53 - 1) for p, amount in additions.items()
            )
            or any(
                p not in additions or not number(amount, additions[p])
                for p, amount in existing_loads.items()
            )
        ):
            raise ValueError("Un à 64 ajouts positifs en EU/t, regroupés par position")
        installed = {**{p: additions[p] for p in existing}, **existing_loads}
        grid = self.grid
        result = {
            "status": "unknown",
            "requested_eut": sum(additions.values()),
            "routable_eut": None,
            "shortfall_eut": None,
            "limiting_segments": [],
            "assumption": "same_taps_supplied",
            "accepted_generation_eut": None,
        }
        by_network, uncertain = defaultdict(dict), set()
        for p, amount in additions.items():
            if p not in self.by_point or not grid.nodes[p].consumer:
                uncertain.add("connection")
                result.setdefault("position", p)
                continue
            if p in installed and (
                grid.machines[p].get("s") != "IDLE" or grid.machines[p].get("on") == 0
            ):
                uncertain.add("existing_unavailable")
                result.setdefault("position", p)
                continue
            by_network[self.by_point[p]][p] = amount
        if len(by_network) > 16:
            return {**result, "issues": ["network_limit"]}
        total, cut, shortfall = 0, [], 0
        for anchor, changes in sorted(by_network.items()):
            group = self.groups[anchor]
            sources = {p for p in group if grid.nodes[p].source}
            issues = _reserve_limits(grid, group, {"sources": len(sources), "deficit_eut": 0})
            if issues:
                uncertain.update(issues)
                result.setdefault("anchor", anchor)
                # Même la borne sans pertes et sans les charges inconnues peut exclure un ajout.
                if set(issues) - {"losses", "unknown_load"}:
                    continue
            loads = {p: grid.nodes[p].demand for p in group if grid.nodes[p].demand is not None}
            try:
                flow = Flow(grid, group, sources)
                served, blocking = flow.solve(loads)
                if served < sum(loads.values()):
                    return {
                        **result,
                        "status": "limited",
                        "issues": ["existing_deficit"],
                        "existing_deficit_eut": sum(loads.values()) - served,
                        "limiting_segments": blocking[:8],
                        "anchor": anchor,
                    }
                # Deux puits distincts pour une reprise et ses ajouts au même endroit.
                # Les hatches existants ne sont contournés que par les nouvelles machines.
                for i, (p, amount) in enumerate(sorted(changes.items())):
                    resumed = installed.get(p, 0)
                    if resumed:
                        flow.add(flow.index[p] + 1, flow.SINK, resumed)
                    if amount == resumed:
                        continue
                    taps = _injection(grid, p)
                    if not taps:
                        uncertain.add("connection")
                        result.setdefault("position", p)
                        break
                    sink = -3 - i
                    for tap in sorted(taps):
                        flow.add(flow.index[tap] + 1, sink, UNLIMITED)
                    flow.add(sink, flow.SINK, amount - resumed)
                else:
                    routed, blocking = flow.solve({})
                    total += routed
                    if routed < sum(changes.values()):
                        shortfall += sum(changes.values()) - routed
                        cut.extend(blocking)
            except _BudgetExceeded:
                uncertain.add("flow_limit")
                result.setdefault("anchor", anchor)
        if uncertain:
            result.update(issues=sorted(uncertain))
            if shortfall:
                result.update(
                    status="limited", shortfall_lower_eut=shortfall, limiting_segments=cut[:8]
                )
            return result
        result.update(
            status="limited" if shortfall else "conditional",
            networks=len(by_network),
            routable_eut=total,
            shortfall_eut=shortfall,
            limiting_segments=cut[:8],
            inferred_faces=any(
                grid.nodes[p].inferred_faces for a in by_network for p in self.groups[a]
            ),
        )
        return result


def extension_margin(
    base: dict,
    additions: dict[Pos, int],
    *,
    existing: set[Pos] | None = None,
    existing_loads: dict[Pos, int] | None = None,
) -> dict:
    return ExtensionCheck(base)(additions, existing=existing, existing_loads=existing_loads)


def _reading(grid: Circuit, p: Pos, detail: str) -> dict:
    n = grid.nodes[p]
    row = {"type": n.kind, "position": p, "block": n.block}
    if n.kind == "cable":
        row.update(
            voltage_rating=n.in_v,
            max_amps=n.in_a,
            loss_per_block=n.loss,
            avg_a_20t=n.average_a,
            avg_eut_20t=n.average_eut,
            avg_v_20t=n.average_v,
        )
    else:
        m = grid.machines[p]
        if n.kind == "diode":
            row["observed_amps"] = m.get("amps") if number(m.get("amps")) in DIODES else None
        if n.in_v:
            row.update(input_v=n.in_v, input_a=n.in_a)
        if n.out_v:
            row.update(output_v=n.out_v, output_a=n.out_a)
        if n.stored is not None:
            row.update(stored_eu=n.stored, capacity_eu=n.storage)
        if n.demand is not None:
            row["recipe_demand_eut"] = n.demand
        if n.upgrade:
            row["simulation"] = n.upgrade
        bank = m.get("bank")
        if (
            isinstance(bank, list)
            and len(bank) == 2
            and all(
                isinstance(s, str) and s.isascii() and s.isdigit() and len(s) <= 60 for s in bank
            )
        ):
            row.update(bank_stored_eu=bank[0], bank_capacity_eu=bank[1])
        for key, label in (
            ("in_per_sec", "buffer_gain_eut_20t"),
            ("out_per_sec", "buffer_draw_eut_20t"),
        ):
            if (value := number(m.get(key))) is not None:
                row[label] = value / 20
    if n.sample_ms is not None:
        row["sample_ms"] = n.sample_ms
    if detail == "detailed":
        row.update(upstream=sorted(grid.prev[p])[:64], downstream=sorted(grid.next[p])[:64])
    return row


def query(
    base: dict,
    position: Pos | None = None,
    detail: str = "normal",
    simulation: PowerSimulation | None = None,
) -> dict:
    """Bilan de chaque composante ou traçage depuis une machine, un hatch ou un câble."""
    simulation = simulation or PowerSimulation()
    if simulation.starts:
        selected = {tuple(s.position) for s in simulation.starts}
        controllers = [
            row
            for row in multiblocks.query(base, detail="summary")["observations"]
            if row["position"] in selected and "last_recipe_check" in row
        ]
        checks = [{"position": row["position"], **row["last_recipe_check"]} for row in controllers]
        if any(not row["formed"] or not row.get("estimated") for row in controllers):
            limits = {
                "Contrôler la formation et les pièces de chaque Controller avant de calculer la demande simultanée."
            }
            comparison = _compact_starts(
                {
                    "controller_checks": checks,
                    "reserve_limits": ["controller"],
                    "staggered_reserve_ticks": None,
                    "all_starts_covered": None,
                },
                detail,
                limits,
            )
            return {
                "summary": "Démarrage à vérifier. Formation ou Energy Input Hatches non confirmés.",
                "observations": [{"type": "controller", **row} for row in controllers],
                "start_comparison": comparison,
                "limitations": sorted(limits),
            }
    limits = {
        "ESTIMATED à partir des charges connues. Limites nominales et réserves ne prouvent aucun débit soutenu."
    }
    alerts, rows = [], []
    grid = Circuit(base, simulation)
    if grid.starts and position is None:
        position = min(grid.starts)
    groups = list(grid.components(position))
    if not groups:
        limits.add("Aucun réseau correspondant dans la zone accessible.")
    if len(groups) != 1 and (
        simulation.supply_eut is not None or simulation.reserve_eu is not None
    ):
        raise ValueError("Préciser une seule branche pour attribuer une production ou réserve")
    if position is not None:
        group = set(groups[0]) if groups else set()
        if any(
            tuple(entry.position) not in group
            for entry in [*simulation.amps, *simulation.demand, *simulation.starts]
        ):
            raise ValueError("Une hypothèse vise un autre réseau")
    if simulation.reserve_eu is not None and simulation.supply_eut is None:
        limits.add("Production non chiffrée, autonomie de la réserve amont inconnue.")
    if simulation.simultaneous:
        limits.add("Départ simultané supposé des dernières recettes connues, même à l'arrêt.")
    if any(n.upgrade for n in grid.nodes.values()):
        limits.add(
            "Remplacement virtuel. Pour un palier d'OC supplémentaire, hypothèse de même recette hors sous-tick et parallèles."
        )
    extra = {}
    for group in groups:
        limits.update(grid.feeds(group))
        local = set()
        if position is not None:
            near, emitters = grid.branch(position)
            local = set(near)
            if len(near) < len(group) and emitters and any(grid.nodes[q].consumer for q in near):
                limits.add(
                    "Branche locale calculée avec ses premiers émetteurs alimentés. Vérifier aussi le bilan amont."
                )
                rows.append(_balance(grid, near, position, limits, alerts, None, emitters))
        balance = _balance(grid, group, position, limits, alerts, simulation.supply_eut)
        rows.append(balance)
        if grid.starts:
            extra["start_comparison"] = _compact_starts(
                _start_comparison(base, grid, group, balance, checks), detail, limits
            )
            limits.add(
                "Départs ciblés à 20 TPS, dernières recettes poursuivies en continu. "
                "Réserve supposée utilisable en amont, sans crédit sur les excédents antérieurs."
            )
            if "controller_conflict" in extra["start_comparison"]["reserve_limits"]:
                limits.add("CONFLICT Tension du Controller incompatible avec les hatches relevés.")
            if "issues" not in extra["start_comparison"]["first_cycle"]:
                limits.add(
                    "first_cycle suppose un cycle par départ et les autres charges continues, "
                    "hors pics de recharge. Vérifier les intrants, les conditions et le câblage."
                )
        samples = []
        if position is not None and detail != "summary":
            max_sources = 16 if detail == "detailed" else 2
            paths, truncated = grid.trace(position, max_sources)
            rows.extend(paths)
            if truncated:
                limits.add(f"Traçage limité à {max_sources} sources et 256 blocs de profondeur.")
        for p in group:
            n = grid.nodes[p]
            if n.sample_ms:
                samples.append(n.sample_ms)
            overload = n.kind == "cable" and n.average_a is not None and n.average_a > n.in_a
            high = n.in_v and max(n.feed_v or 0, n.average_v or 0) > n.in_v
            if (
                detail == "detailed"
                or p == position
                or n.upgrade
                or overload
                or high
                or (
                    detail != "summary"
                    and (
                        n.kind == "diode"
                        and (position is None or p in local)
                        or p in balance.get("limiting_segments", ())
                        or p in local
                        and len(local) < 128
                        and (n.demand is not None or n.source)
                    )
                )
            ):
                rows.append(_reading(grid, p, detail))
        if samples:
            balance["sample_span_ms"] = max(samples) - min(samples)
            if balance["sample_span_ms"] > 1000:
                limits.add(
                    "Observations étalées sur plus de 20 ticks nominaux. Mesures non simultanées."
                )
        if len(samples) < len(group):
            limits.add("Horodatage individuel incomplet. Les mesures ne sont pas synchronisées.")
    electrical.diagnose(grid, groups, detail, alerts, rows, limits)
    alerts = electrical.ranked(alerts, detail)
    if any(r["type"] == "charging" for r in rows):
        # La simulation doit rester visible avant les nombreuses lignes bloc par bloc.
        rows.sort(
            key=lambda r: {"branch": 0, "network": 1, "charging": 2, "path": 3}.get(r["type"], 4)
        )
    summary = f"{len(groups)} réseau(x), {len(alerts)} signalement(s)."
    if len(groups) == 1:
        row = rows[0]
        if row["recipe_demand_eut"] is not None:
            scope = "sur la branche locale" if row["type"] == "branch" else "sur le réseau"
            summary += f" Demande chiffrée {scope} de {row['recipe_demand_eut']} EU/t."
        if row["deficit_eut"] is not None:
            summary += f" Déficit modélisé de {row['deficit_eut']} EU/t hors pertes."
        elif any(a["cause"] == "Réglage de Diode inconnu" for a in alerts):
            summary += " Réglage de Diode inconnu, déficit non établi."
        if row["type"] == "branch":
            upstream = rows[1]
            if upstream["deficit_eut"] is None:
                summary += " Capacité amont non confirmée."
            elif upstream["deficit_eut"] > (row["deficit_eut"] or 0):
                summary += f" Déficit du réseau complet de {upstream['deficit_eut']} EU/t."
    if grid.starts:
        comparison = extra["start_comparison"]
        if comparison["reserve_limits"]:
            summary += " Départs ciblés, autonomie à confirmer."
        elif comparison["staggered_reserve_ticks"] is not None:
            summary += f" En continu, réserve supposée épuisée après {comparison['staggered_reserve_ticks']} ticks."
        elif comparison["steady_deficit_eut"] == 0:
            summary += (
                " Demande couverte par l’apport supposé, sous réserve des conditions de recette."
            )
        cycle = comparison["first_cycle"]
        if (
            "staggered" in cycle
            and cycle["staggered"]["charges_covered"]
            and not cycle["simultaneous"]["charges_covered"]
        ):
            summary += (
                f" Sur un seul cycle par poste, le décalage ramène la pointe à "
                f"{cycle['staggered']['peak_eut']} EU/t avec "
                f"{cycle['staggered']['required_reserve_eu']} EU de réserve, hors recharge."
            )
    return {
        **extra,
        "summary": summary,
        "observations": rows,
        "diagnosis": alerts,
        "limitations": sorted(limits),
    }
