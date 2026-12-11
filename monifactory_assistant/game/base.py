"""Base complète relevée par le script serveur : machines, recettes, liaisons et débits à plein régime.

Le script serveur relève tous les chunks revendiqués de la base (base.json, écrit par le mod avec les
noms du jeu). La copie du monde (base_memoire.json) garde, pour chaque dimension, le dernier relevé
et les chunks qui n’étaient pas chargés au relevé suivant. Ce module ne lit aucun fichier lui-même :
il calcule ce que chaque machine fabrique à plein régime avec son installation réelle (dernière
recette exécutée, après overclock et parallèles), le bilan matière de la base, les chaînes de
production et leurs goulots, puis met le tout en texte pour l’IA.
"""

import json
import re
import time
import unicodedata
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime

from monifactory_assistant.game.craft_tree import TIERS

BASE_FILE = "base.json"
BASE_MEMORY = "base_memoire.json"
BASE_TEXT = "base.txt"
FACES = ("down", "up", "north", "south", "west", "east")
OFFSETS = {
    "down": (0, -1, 0),
    "up": (0, 1, 0),
    "north": (0, 0, -1),
    "south": (0, 0, 1),
    "west": (-1, 0, 0),
    "east": (1, 0, 0),
}
OPPOSITE = {"down": "up", "up": "down", "north": "south", "south": "north", "west": "east"}
OPPOSITE["east"] = "west"
FACE_FR = {
    "down": "dessous",
    "up": "dessus",
    "north": "nord",
    "south": "sud",
    "west": "ouest",
    "east": "est",
}
STATUS_FR = {
    "WORKING": "en marche",
    "IDLE": "à l’arrêt",
    "WAITING": "en attente",
    "SUSPEND": "en pause",
}
# Pièces et blocs de stockage : ils relient les machines sans rien fabriquer.
_STORAGE = re.compile(r"(?:_drum|super_tank|super_chest|quantum_tank|quantum_chest|_crate)$")
_TRANSFER_COVER = re.compile(r"conveyor|pump|robot_arm|regulator")
_ENERGY_IN = re.compile(r"energy_input_hatch|substation_input|laser_target")
_ENERGY_OUT = re.compile(r"energy_output_hatch|dynamo_hatch|substation_output|laser_source")
LIVE_MS = 15 * 60_000  # au-delà, le relevé n’est plus « en direct »
TARGET_MS = (
    5 * 60_000
)  # au-delà, le bloc regardé à l’ouverture du menu n’est plus celui de la question
OVERVIEW_CHARS = 18_000
CHAIN_CHARS = 7_000
CHAIN_MACHINES = 90
CHAIN_DEPTH = 7
SOLVE_ROUNDS = 400


def _int(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if value != value or value in (float("inf"), float("-inf")):
        return None
    return int(value)


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if value == value and abs(value) != float("inf") else None


def _position(value):
    if not isinstance(value, (list, tuple)) or len(value) < 3:
        return None
    values = tuple(_int(v) for v in value[:3])
    return values if None not in values else None


def _neighbour(position, face):
    dx, dy, dz = OFFSETS[face]
    return position[0] + dx, position[1] + dy, position[2] + dz


def _chunk(position):
    return position[0] // 16, position[2] // 16


def _stamp_text(stamp):
    if isinstance(stamp, (int, float)) and 0 < stamp < 1e16:
        try:
            return datetime.fromtimestamp(stamp / 1000).strftime("%d/%m %H:%M")
        except (ValueError, OverflowError, OSError):
            pass
    return "date inconnue"


def fmt(value):
    """Nombre lisible à la française : 22 000, 566, 42,5, 0,75."""
    if value is None:
        return "?"
    magnitude = abs(value)
    if magnitude >= 100:
        text = f"{value:,.0f}".replace(",", " ")
    elif magnitude >= 10:
        text = f"{value:.1f}".rstrip("0").rstrip(".")
    elif magnitude >= 0.1:
        text = f"{value:.2f}".rstrip("0").rstrip(".")
    elif magnitude > 0:
        text = f"{value:.3g}"
    else:
        text = "0"
    return text.replace(".", ",")


def pretty_id(identifier):
    """« gtceu:raw_gasoline » -> « Raw Gasoline » quand le jeu n’a pas donné de nom."""
    return str(identifier).split(":")[-1].replace("_", " ").strip().title() or str(identifier)


def _entries(value, *, size=2):
    """Liste [[id, n(, x)], ...] lisible ; les entrées mal formées sont ignorées."""
    out = []
    if not isinstance(value, list):
        return out
    for entry in value:
        if not isinstance(entry, list) or len(entry) < 2 or not isinstance(entry[0], str):
            continue
        amount = _number(entry[1])
        if amount is None or amount < 0:
            continue
        extra = _number(entry[2]) if len(entry) > 2 else None
        out.append((entry[0], amount, extra))
    return out


# ---------- Relevé et mémoire par monde ----------


def valid_base(data):
    """Le relevé s’il a la forme attendue (version 1), sinon None."""
    if not isinstance(data, dict) or _int(data.get("v")) != 1:
        return None
    if not isinstance(data.get("dimension"), str) or not isinstance(data.get("machines"), list):
        return None
    return data


def _survey_time(data):
    return _int(data.get("recu")) or _int(data.get("t")) or 0


def merge_surveys(new, old):
    """Le nouveau relevé, complété par l’ancien pour les chunks qu’il n’a pas pu lire.

    Les entrées reprises gardent la date de leur relevé (clé « anc »). Les noms et infobulles des
    deux relevés sont réunis.
    """
    if old is None or old.get("dimension") != new.get("dimension"):
        return new
    read = _chunks(new.get("chunks"))
    missing = _chunks(new.get("non_charges")) | _chunks(new.get("incomplets"))
    missing -= read
    old_time = _survey_time(old)
    merged = dict(new)
    machines = list(new.get("machines") or ())
    seen = {_position(m.get("p")) for m in machines if isinstance(m, dict)}
    for machine in old.get("machines") or ():
        position = _position(machine.get("p")) if isinstance(machine, dict) else None
        if position is None or position in seen or _chunk(position) not in missing:
            continue
        machines.append({**machine, "anc": machine.get("anc") or old_time})
    merged["machines"] = machines
    for key, types_key in (("tuyaux", "types_tuyaux"), ("autres", "types_autres")):
        rows = list(new.get(key) or ())
        types = list(new.get(types_key) or ())
        index = {}
        for i, entry in enumerate(types):
            index[_type_key(entry)] = i
        old_types = old.get(types_key) or []
        for row in old.get(key) or ():
            position = _position(row) if isinstance(row, list) else None
            if position is None or _chunk(position) not in missing:
                continue
            kind = _int(row[3]) if len(row) > 3 else None
            if kind is None or not 0 <= kind < len(old_types):
                continue
            type_entry = old_types[kind]
            type_key = _type_key(type_entry)
            if type_key not in index:
                index[type_key] = len(types)
                types.append(type_entry)
            rows.append([*row[:3], index[type_key], *row[4:]])
        merged[key] = rows
        merged[types_key] = types
    for key in ("me", "covers_tuyaux"):
        entries = list(new.get(key) or ())
        for entry in old.get(key) or ():
            position = _position(entry.get("p")) if isinstance(entry, dict) else None
            if position is not None and _chunk(position) in missing:
                entries.append(entry)
        merged[key] = entries
    for key in ("noms", "infobulles"):
        mapping = dict(old.get(key) or {}) if isinstance(old.get(key), dict) else {}
        if isinstance(new.get(key), dict):
            mapping.update(new[key])
        merged[key] = mapping
    return merged


def _type_key(entry):
    return str(entry.get("b")) if isinstance(entry, dict) else str(entry)


def _chunks(value):
    """Chunks [x, z] lisibles d’une liste du relevé."""
    out = set()
    for chunk in value if isinstance(value, list) else ():
        if isinstance(chunk, list) and len(chunk) == 2:
            x, z = _int(chunk[0]), _int(chunk[1])
            if x is not None and z is not None:
                out.add((x, z))
    return out


def _read(bridge, name):
    read = getattr(bridge, "read", None)
    if not callable(read):
        return None
    try:
        return read(name)
    except (OSError, ValueError, TypeError):
        return None


def read_base(bridge, dimension=None):
    """Relevés de base de ce monde par dimension : {dimension: relevé}, le plus récent d’abord.

    Le relevé du jeu (base.json) est fusionné avec la copie du monde puis enregistré dans celle-ci
    quand il est nouveau. Sans relevé du jeu, la copie du monde sert telle quelle.
    """
    memory = _read(bridge, BASE_MEMORY)
    surveys = {}
    if isinstance(memory, dict) and isinstance(memory.get("dimensions"), dict):
        for dim, survey in memory["dimensions"].items():
            if isinstance(dim, str) and valid_base(survey) is not None:
                surveys[dim] = survey
    fresh = valid_base(_read(bridge, BASE_FILE))
    if fresh is not None:
        old = surveys.get(fresh["dimension"])
        if (
            old is None
            or _survey_time(old) < _survey_time(fresh)
            and old.get("t") != fresh.get("t")
        ):
            surveys[fresh["dimension"]] = merge_surveys(fresh, old)
            memory = {"dimensions": surveys}
            write_text = getattr(bridge, "write_text", None)
            write = getattr(bridge, "write", None)
            try:
                if callable(write_text):
                    write_text(
                        BASE_MEMORY, json.dumps(memory, ensure_ascii=False, separators=(",", ":"))
                    )
                elif callable(write):
                    write(BASE_MEMORY, memory)
            except (OSError, RuntimeError, TypeError, ValueError):
                pass
    order = sorted(
        surveys,
        key=lambda dim: (dim != dimension, -_survey_time(surveys[dim])),
    )
    return {dim: surveys[dim] for dim in order}


# ---------- Modèle de la base ----------


@dataclass
class Machine:
    position: tuple
    block: str
    data: dict
    tier: int | None = None
    controller: tuple | None = None
    parts: list = field(default_factory=list)
    inputs: dict = field(default_factory=dict)  # consommé par seconde à plein régime
    outputs: dict = field(default_factory=dict)  # produit par seconde à plein régime
    kept: object = None  # date d’un relevé ancien (chunk non chargé)

    @property
    def recipe(self):
        recipe = self.data.get("rc")
        return recipe if isinstance(recipe, dict) else None

    @property
    def is_controller(self):
        return "f" in self.data or bool(self.parts)

    @property
    def is_part(self):
        return self.controller is not None

    @property
    def is_storage(self):
        return bool(_STORAGE.search(self.block))

    @property
    def generator(self):
        recipe = self.recipe
        return bool(recipe and recipe.get("gen"))


class BaseModel:
    """Machines, liaisons, recettes et bilan d’un relevé de base (une dimension)."""

    def __init__(self, survey, now_ms=None):
        self.survey = survey
        self.now_ms = time.time() * 1000 if now_ms is None else now_ms
        self.dimension = survey.get("dimension", "?")
        self.names = survey.get("noms") if isinstance(survey.get("noms"), dict) else {}
        self.tips = survey.get("infobulles") if isinstance(survey.get("infobulles"), dict) else {}
        self.fluids = set()
        self.machines = {}
        self.owner = {}  # position d’un bloc -> position du contrôleur ou de la machine
        self.others = {}  # position -> id (coffres, drawers, machines d’autres mods)
        self.me = {}  # position -> entrée AE2
        self._read_machines()
        self._read_others()
        self.pipes = self._read_pipes()
        self.links = defaultdict(set)  # machine -> machines reliées (objets, fluides)
        self.me_links = defaultdict(set)  # machine -> blocs AE2 qui la touchent
        self.pipe_links = defaultdict(list)  # machine -> descriptions de ses liaisons
        self._link()
        self.lines = self._lines()
        self.producers = defaultdict(list)
        self.consumers = defaultdict(list)
        for machine in self.recipe_machines():
            for item in machine.outputs:
                self.producers[item].append(machine)
            for item in machine.inputs:
                self.consumers[item].append(machine)

    # ----- Lecture -----

    @property
    def age_ms(self):
        """Âge du relevé ; les relevés repris de la copie du monde gardent leur date."""
        return self.now_ms - _survey_time(self.survey)

    def name(self, identifier):
        name = self.names.get(identifier)
        return name if isinstance(name, str) and name.strip() else pretty_id(identifier)

    def machine_name(self, machine):
        name = self.name(machine.block)
        tier = machine.tier
        if machine.is_controller:
            tier = _int(machine.data.get("ot"))
        if tier is not None and 0 <= tier < len(TIERS) and TIERS[tier] not in name.split():
            return f"{name} ({TIERS[tier]})"
        return name

    def _read_machines(self):
        for raw in self.survey.get("machines") or ():
            if not isinstance(raw, dict) or not isinstance(raw.get("b"), str):
                continue
            position = _position(raw.get("p"))
            if position is None:
                continue
            machine = Machine(position, raw["b"], raw, _int(raw.get("t")), kept=raw.get("anc"))
            for key in ("fi", "fo", "fl"):
                for fluid, _, _ in _entries(raw.get(key)):
                    if fluid:
                        self.fluids.add(fluid)
            recipe = machine.recipe
            if recipe is not None:
                for key in ("if", "of"):
                    for fluid, _, _ in _entries(recipe.get(key)):
                        self.fluids.add(fluid)
                self._rates(machine, recipe)
            self.machines[position] = machine
        for position, machine in self.machines.items():
            for part in machine.data.get("parts") or ():
                part_position = _position(part)
                if part_position is not None and part_position != position:
                    machine.parts.append(part_position)
        for position, machine in self.machines.items():
            for part_position in machine.parts:
                part = self.machines.get(part_position)
                if part is not None and part.controller is None:
                    part.controller = position
        for position, machine in self.machines.items():
            if machine.controller is None:
                for controller in machine.data.get("ctrl") or ():
                    controller_position = _position(controller)
                    if controller_position in self.machines:
                        machine.controller = controller_position
                        break
            self.owner[position] = machine.controller or position

    @staticmethod
    def _rates(machine, recipe):
        duration = _number(recipe.get("du"))
        if not duration or duration <= 0:
            return
        per_second = 20 / duration
        for key in ("ii", "if"):
            for item, amount, chance in _entries(recipe.get(key)):
                if chance == 0:
                    continue  # circuit, moule, catalyseur : non consommé
                share = chance if chance is not None and 0 < chance <= 1 else 1
                machine.inputs[item] = machine.inputs.get(item, 0) + amount * share * per_second
        for key in ("oi", "of"):
            for item, amount, chance in _entries(recipe.get(key)):
                share = chance if chance is not None and 0 <= chance <= 1 else 1
                machine.outputs[item] = machine.outputs.get(item, 0) + amount * share * per_second

    def _read_others(self):
        types = self.survey.get("types_autres") or []
        for row in self.survey.get("autres") or ():
            position = _position(row) if isinstance(row, list) else None
            kind = _int(row[3]) if position is not None and len(row) > 3 else None
            if kind is None or not 0 <= kind < len(types) or not isinstance(types[kind], str):
                continue
            self.others[position] = types[kind]
            self.owner.setdefault(position, position)
        for entry in self.survey.get("me") or ():
            position = _position(entry.get("p")) if isinstance(entry, dict) else None
            if position is not None and isinstance(entry.get("b"), str):
                self.me[position] = entry

    def _read_pipes(self):
        types = self.survey.get("types_tuyaux") or []
        pipes = {}
        for row in self.survey.get("tuyaux") or ():
            position = _position(row) if isinstance(row, list) else None
            if position is None or len(row) < 5:
                continue
            kind, mask = _int(row[3]), _int(row[4])
            if kind is None or mask is None or not 0 <= kind < len(types):
                continue
            props = types[kind] if isinstance(types[kind], dict) else {}
            pipes[position] = (props, mask)
        self.pipe_covers = {}
        for entry in self.survey.get("covers_tuyaux") or ():
            position = _position(entry.get("p")) if isinstance(entry, dict) else None
            if position is None:
                continue
            for cover in entry.get("cv") or ():
                if isinstance(cover, dict) and cover.get("f") in OFFSETS:
                    self.pipe_covers[(position, cover["f"])] = cover
        return pipes

    def recipe_machines(self):
        return [m for m in self.machines.values() if m.inputs or m.outputs]

    # ----- Liaisons et lignes -----

    def _link(self):
        """Machines reliées par pipes, sorties automatiques et covers ; AE2 noté à part."""
        parent = {}

        def find(a):
            parent.setdefault(a, a)
            while parent[a] != a:
                parent[a] = parent[parent[a]]
                a = parent[a]
            return a

        for position, (props, mask) in self.pipes.items():
            kind = props.get("k")
            if kind not in ("i", "f"):
                continue
            find(position)
            for index, face in enumerate(FACES):
                if mask >> index & 1:
                    other = _neighbour(position, face)
                    other_pipe = self.pipes.get(other)
                    if other_pipe is not None and other_pipe[0].get("k") == kind:
                        parent[find(other)] = find(position)
        networks = defaultdict(lambda: {"ends": set(), "me": set(), "kind": None, "rate": None})
        for position, (props, mask) in self.pipes.items():
            kind = props.get("k")
            if kind not in ("i", "f"):
                continue
            network = networks[find(position)]
            network["kind"] = kind
            rate = (
                _number(props.get("r")) * 64
                if kind == "i" and _number(props.get("r")) is not None
                else _number(props.get("d")) * 20
                if kind == "f" and _number(props.get("d")) is not None
                else None
            )
            if rate is not None:
                network["rate"] = rate if network["rate"] is None else min(network["rate"], rate)
            for index, face in enumerate(FACES):
                if not mask >> index & 1:
                    continue
                other = _neighbour(position, face)
                if other in self.pipes and self.pipes[other][0].get("k") == kind:
                    continue
                if other in self.me:
                    network["me"].add(other)
                    continue
                owner = self.owner.get(other)
                if owner is not None:
                    network["ends"].add(owner)
        self.networks = list(networks.values())
        for network in self.networks:
            ends = network["ends"]
            what = "objets" if network["kind"] == "i" else "fluides"
            rate = network["rate"]
            for end in ends:
                for other in ends:
                    if other != end:
                        self.links[end].add(other)
                for me in network["me"]:
                    self.me_links[end].add(me)
                if len(ends) > 1 or network["me"]:
                    others = [o for o in ends if o != end]
                    text = f"pipe {what}"
                    if rate is not None:
                        unit = "objets/s" if network["kind"] == "i" else "mB/s"
                        text += f" (maillon le plus lent {fmt(rate)} {unit})"
                    text += " vers " + ", ".join(self.label(o) for o in others[:6])
                    if len(others) > 6:
                        text += f" et {len(others) - 6} autres"
                    if network["me"]:
                        text += " ; touche le réseau ME"
                    self.pipe_links[end].append(text)
        for position, machine in self.machines.items():
            owner = self.owner[position]
            for key, what in (("so", "objets"), ("sf", "fluides")):
                output = machine.data.get(key)
                if (
                    isinstance(output, list)
                    and len(output) == 2
                    and output[0] in OFFSETS
                    and output[1] in (1, True)
                ):
                    target = self.owner.get(_neighbour(position, output[0]))
                    if target is not None and target != owner:
                        self.links[owner].add(target)
                        self.links[target].add(owner)
                        self.pipe_links[owner].append(
                            f"sortie auto {what} vers {self.label(target)}"
                        )
            for cover in machine.data.get("cv") or ():
                if not isinstance(cover, dict) or cover.get("f") not in OFFSETS:
                    continue
                if not _TRANSFER_COVER.search(str(cover.get("i") or "")):
                    continue
                target = self.owner.get(_neighbour(position, cover["f"]))
                if target is not None and target != owner:
                    self.links[owner].add(target)
                    self.links[target].add(owner)
            for face in OFFSETS:
                neighbour = _neighbour(position, face)
                if neighbour in self.me:
                    self.me_links[owner].add(neighbour)

    def _lines(self):
        """Composantes de machines reliées (les stockages relient, le ME ne relie pas)."""
        seen, lines = set(), []
        producing = {m.position for m in self.recipe_machines() if not m.is_part}
        for start in sorted(producing):
            if start in seen:
                continue
            stack, component = [start], set()
            while stack:
                node = stack.pop()
                if node in component:
                    continue
                component.add(node)
                stack.extend(self.links.get(node, ()))
            seen |= component
            members = [self.machines[p] for p in component if p in producing]
            if len(members) >= 2:
                lines.append(sorted(members, key=lambda m: m.position))
        lines.sort(key=len, reverse=True)
        self.line_of = {}
        for index, members in enumerate(lines, 1):
            for machine in members:
                self.line_of[machine.position] = index
        return lines

    def label(self, position):
        machine = self.machines.get(position)
        if machine is not None:
            return f"{self.machine_name(machine)} en {position[0]} {position[1]} {position[2]}"
        other = self.others.get(position)
        if other is not None:
            return f"{self.name(other)} en {position[0]} {position[1]} {position[2]}"
        return f"bloc en {position[0]} {position[1]} {position[2]}"

    # ----- Recettes et textes -----

    def amount(self, item, value, *, per_second=False):
        suffix = "/s" if per_second else ""
        if item in self.fluids:
            return f"{fmt(value)} mB{suffix} {self.name(item)}"
        return f"{fmt(value)}{suffix} {self.name(item)}"

    def recipe_text(self, machine, *, rates=True):
        recipe = machine.recipe
        if recipe is None:
            return "aucune recette exécutée connue"
        consumed, kept = [], []
        for key in ("ii", "if"):
            for item, amount, flag in _entries(recipe.get(key)):
                (kept if flag == 0 else consumed).append(self.amount(item, amount))
        made = []
        for key in ("oi", "of"):
            for item, amount, chance in _entries(recipe.get(key)):
                text = self.amount(item, amount)
                if chance is not None and 0 <= chance < 1:
                    text += f" ({fmt(chance * 100)} %)"
                made.append(text)
        text = (" + ".join(consumed) or "rien") + " → " + (" + ".join(made) or "rien")
        if kept:
            text += " [non consommé : " + ", ".join(kept) + "]"
        details = []
        duration = _number(recipe.get("du"))
        if duration:
            details.append(f"cycle {fmt(duration)} t ({fmt(duration / 20)} s)")
        eut = _number(recipe.get("eu"))
        if eut:
            details.append(f"{fmt(eut)} EU/t" + (" produits" if recipe.get("gen") else ""))
        for key, word in (("par", "parallèles"), ("bp", "lots"), ("stp", "sous-tick")):
            value = _int(recipe.get(key))
            if value and value > 1:
                details.append(f"x{value} {word}")
        if details:
            text += " (" + ", ".join(details) + ")"
        if rates and (machine.inputs or machine.outputs):
            text += " ; à plein régime : " + ", ".join(
                [self.amount(i, v, per_second=True) for i, v in machine.inputs.items()]
                + ["→ " + self.amount(i, v, per_second=True) for i, v in machine.outputs.items()]
            )
        return text

    def setup_text(self, machine):
        """Tier, énergie, bobines et pièces d’un multibloc ; tier d’une machine simple."""
        parts = []
        data = machine.data
        if machine.is_controller:
            if data.get("f") in (0, False):
                parts.append("multibloc NON formé")
            energy = defaultdict(int)
            others = defaultdict(int)
            for part_position in machine.parts:
                part = self.machines.get(part_position)
                if part is None:
                    continue
                name = self.machine_name(part)
                if _ENERGY_IN.search(part.block) or _ENERGY_OUT.search(part.block):
                    energy[name] += 1
                elif not re.search(r"maintenance|muffler", part.block):
                    others[name] += 1
            voltage = _int(data.get("ev"))
            tier = _int(data.get("ot"))
            if energy:
                text = ", ".join(f"{n}x {name}" for name, n in energy.items())
                if tier is not None and 0 <= tier < len(TIERS):
                    text += f" → tension {TIERS[tier]}"
                    if voltage:
                        text += f" ({fmt(voltage)} EU/t)"
                parts.append("énergie : " + text)
            coil = data.get("coil")
            if isinstance(coil, list) and coil and isinstance(coil[0], str):
                text = f"bobines {pretty_id(coil[0])}"
                if len(coil) > 1 and _int(coil[1]):
                    text += f" ({fmt(_int(coil[1]))} K)"
                parts.append(text)
            if others:
                parts.append(
                    "pièces : " + ", ".join(f"{n}x {name}" for name, n in sorted(others.items()))
                )
        circuit = _int(data.get("ci"))
        if circuit is not None:
            parts.append(f"circuit {circuit}")
        types = data.get("rt")
        if isinstance(types, list) and len(types) > 1:
            active = _int(data.get("ra"))
            if active is not None and 0 <= active < len(types):
                parts.append(f"mode {pretty_id(types[active])}")
        if data.get("on") in (0, False):
            parts.append("mise en pause dans le jeu")
        return " ; ".join(parts)

    def state_text(self, machine):
        """État au moment du relevé : à n’utiliser que pour un diagnostic."""
        data = machine.data
        parts = []
        status = data.get("s")
        if status:
            text = STATUS_FR.get(status, str(status).lower())
            if status == "WORKING" and _number(data.get("du")):
                text += f" {fmt(100 * (_number(data.get('pr')) or 0) / _number(data['du']))} %"
            if data.get("r"):
                text += f" ({data['r']})"
            parts.append(text)
        energy = data.get("en")
        if isinstance(energy, list) and len(energy) >= 2 and _number(energy[1]):
            parts.append(f"énergie {fmt(_number(energy[0]))}/{fmt(_number(energy[1]))} EU")
        for key, what in (("ei", "entrée"), ("eo", "sortie"), ("o", "contenu")):
            items = _entries(data.get(key))
            if items:
                parts.append(f"{what} : " + ", ".join(self.amount(i, n) for i, n, _ in items[:6]))
        for key, what in (("fi", "réservoirs d’entrée"), ("fo", "réservoirs de sortie")):
            tanks = _entries(data.get(key))
            if tanks:
                parts.append(
                    f"{what} : "
                    + ", ".join(
                        f"{fmt(n)}/{fmt(c)} mB {self.name(i)}" if i else f"vide/{fmt(c)} mB"
                        for i, n, c in tanks[:6]
                    )
                )
        tanks = _entries(data.get("fl"))
        if tanks:
            parts.append(
                "réservoirs : "
                + ", ".join(
                    f"{fmt(n)}/{fmt(c)} mB {self.name(i)}" if i else f"vide/{fmt(c)} mB"
                    for i, n, c in tanks[:6]
                )
            )
        return " ; ".join(parts)

    def balance(self, machines=None):
        """Production et consommation par seconde de chaque produit, toutes machines à fond."""
        made, used = defaultdict(float), defaultdict(float)
        for machine in self.recipe_machines() if machines is None else machines:
            for item, rate in machine.outputs.items():
                made[item] += rate
            for item, rate in machine.inputs.items():
                used[item] += rate
        return made, used

    def main_outputs(self, machine, limit=3):
        outputs = sorted(machine.outputs.items(), key=lambda kv: -kv[1])
        return [self.name(item) for item, _ in outputs[:limit]]


# ---------- Chaînes de production à plein régime ----------


@dataclass
class Chain:
    item: str
    machines: list
    utilisation: dict
    supply: dict
    demand_full: dict
    external: dict
    limits: dict
    made: float
    made_full: float


def solve_chain(model, item, max_machines=CHAIN_MACHINES, depth=CHAIN_DEPTH):
    """Régime permanent de la chaîne qui produit `item`, toutes ses machines installées à fond.

    Les machines de la chaîne sont les producteurs de l’objet et, en remontant, ceux de leurs
    entrées. Les autres consommateurs de ces produits prennent leur part. Un produit qu’aucune
    machine de la base ne fabrique est un apport extérieur (stock, ME, ferme) supposé suffisant.
    Chaque consommateur ralentit en proportion du produit le plus en manque ; on itère jusqu’au
    point fixe.
    """
    producers = model.producers.get(item) or []
    if not producers:
        return None
    chain, items, frontier = {}, {item}, [(m, 0) for m in producers]
    while frontier and len(chain) < max_machines:
        machine, level = frontier.pop(0)
        if machine.position in chain:
            continue
        chain[machine.position] = machine
        if level >= depth:
            continue
        for needed in machine.inputs:
            items.add(needed)
            for producer in model.producers.get(needed, ()):
                if producer.position not in chain:
                    frontier.append((producer, level + 1))
    competitors = {}
    for needed in items:
        for consumer in model.consumers.get(needed, ()):
            if consumer.position not in chain:
                competitors[consumer.position] = consumer
    everyone = {**chain, **competitors}
    utilisation = {position: 1.0 for position in everyone}
    produced = {i for m in everyone.values() for i in m.outputs}
    limits = {}
    for _ in range(SOLVE_ROUNDS):
        supply, demand = defaultdict(float), defaultdict(float)
        for position, machine in everyone.items():
            for i, rate in machine.outputs.items():
                supply[i] += utilisation[position] * rate
            for i, rate in machine.inputs.items():
                demand[i] += utilisation[position] * rate
        changed = 0.0
        for position, machine in everyone.items():
            ratio, limit = None, None
            for i in machine.inputs:
                if i not in produced or demand[i] <= 0:
                    continue
                share = supply[i] / demand[i]
                if ratio is None or share < ratio:
                    ratio, limit = share, i
            target = 1.0 if ratio is None else min(1.0, utilisation[position] * ratio)
            target = max(target, 0.0)
            changed = max(changed, abs(target - utilisation[position]))
            utilisation[position] = target
            # Au point fixe, le produit limitant est juste consommé en entier (rapport 1).
            limits[position] = limit if target < 0.999 else None
        if changed < 1e-7:
            break
    supply, demand_full = defaultdict(float), defaultdict(float)
    for position, machine in everyone.items():
        for i, rate in machine.outputs.items():
            supply[i] += utilisation[position] * rate
    for machine in chain.values():
        for i, rate in machine.inputs.items():
            demand_full[i] += rate
    external = defaultdict(float)
    for machine in chain.values():
        for i, rate in machine.inputs.items():
            if i not in produced:
                external[i] += utilisation[machine.position] * rate
    made = sum(utilisation[m.position] * m.outputs.get(item, 0) for m in producers)
    made_full = sum(m.outputs.get(item, 0) for m in producers)
    return Chain(
        item,
        list(chain.values()),
        utilisation,
        dict(supply),
        dict(demand_full),
        dict(external),
        limits,
        made,
        made_full,
    )


def bottleneck_path(model, chain):
    """Les produits en manque, du produit final vers l’amont : [Toluene, Wood Tar]."""
    path, item = [], chain.item
    for _ in range(CHAIN_DEPTH + 2):
        producers = [m for m in model.producers.get(item, ()) if m.position in chain.utilisation]
        limits = [
            (chain.utilisation[m.position], chain.limits.get(m.position))
            for m in producers
            if chain.limits.get(m.position)
        ]
        if not limits:
            break
        _, limit = min(limits)
        if limit in path or limit == chain.item:
            break
        path.append(limit)
        item = limit
    return path


def describe_chain(model, item, limit=CHAIN_CHARS):
    chain = solve_chain(model, item)
    if chain is None:
        return ""
    name = model.name(item)
    lines = [
        f"Chaîne de {name} à plein régime, calculée par l’assistant : dernière recette de chaque "
        "machine avec son tier, ses overclocks et ses parallèles actuels ; chaque produit est "
        "supposé circuler entre toutes les machines de la base qui le fabriquent et l’utilisent. "
        "L’état du moment (tampons, énergie stockée, machines à l’arrêt) n’entre pas dans ce calcul :"
    ]
    path = bottleneck_path(model, chain)
    head = f"- Production possible : {model.amount(item, chain.made, per_second=True)}"
    if chain.made_full > chain.made * 1.001:
        head += f" ; ses producteurs à 100 % en feraient {fmt(chain.made_full)}" + (
            " mB/s" if item in model.fluids else "/s"
        )
    if path:
        head += ". Facteur limitant : " + " ← ".join(model.name(i) for i in path)
        head += " (le dernier est la cause première)" if len(path) > 1 else ""
    lines.append(head + ".")
    groups = defaultdict(list)
    for machine in chain.machines:
        recipe = machine.recipe or {}
        groups[(machine.block, recipe.get("id"), machine.data.get("ot"))].append(machine)
    order = _upstream_order(model, chain)
    lines.append("- Étapes, de l’amont à l’aval :")
    for key in sorted(groups, key=lambda k: order.get(groups[k][0].position, 0)):
        members = groups[key]
        first = members[0]
        where = ", ".join(" ".join(map(str, m.position)) for m in members[:4])
        if len(members) > 4:
            where += f"… ({len(members)} en tout)"
        setup = model.setup_text(first)
        uses = [chain.utilisation[m.position] for m in members]
        average = sum(uses) / len(uses)
        text = f"  - {len(members)} x {model.machine_name(first)} en {where}"
        if setup:
            text += f" ({setup})"
        text += " : " + model.recipe_text(first, rates=len(members) == 1)
        if len(members) > 1:
            text += f" ; les {len(members)} ensemble à plein régime : " + ", ".join(
                [
                    model.amount(i, v * len(members), per_second=True)
                    for i, v in first.inputs.items()
                ]
                + [
                    "→ " + model.amount(i, v * len(members), per_second=True)
                    for i, v in first.outputs.items()
                ]
            )
        text += f" ; tourne à {fmt(100 * average)} %"
        limit_item = next(
            (chain.limits[m.position] for m in members if chain.limits.get(m.position)), None
        )
        if limit_item is not None and average < 0.999:
            text += f" (manque de {model.name(limit_item)})"
        lines.append(text)
    shown = []
    for i in sorted(chain.demand_full, key=lambda i: -chain.demand_full[i]):
        if i in chain.supply:
            unit = " mB/s" if i in model.fluids else "/s"
            shown.append(
                f"{model.name(i)} : {fmt(chain.supply[i])}{unit} produits, "
                f"{fmt(chain.demand_full[i])}{unit} pour faire tourner ses consommateurs à fond"
            )
    if shown:
        lines.append("- Produits intermédiaires : " + " ; ".join(shown[:12]))
    if chain.external:
        lines.append(
            "- Apports extérieurs (aucune machine de la base ne les fabrique : stock, ME, ferme) : "
            + ", ".join(
                model.amount(i, r, per_second=True)
                for i, r in sorted(chain.external.items(), key=lambda kv: -kv[1])[:10]
            )
        )
    text = "\n".join(lines)
    return (
        text if len(text) <= limit else text[: limit - 40].rsplit("\n", 1)[0] + "\n(chaîne coupée)"
    )


def _upstream_order(model, chain):
    """Rang de chaque machine depuis l’amont : sources d’abord, produit final en dernier."""
    rank = {}
    positions = {m.position: m for m in chain.machines}

    def depth(machine, trail=()):
        if machine.position in rank:
            return rank[machine.position]
        if machine.position in trail:
            return 0
        best = 0
        for needed in machine.inputs:
            for producer in model.producers.get(needed, ()):
                if producer.position in positions:
                    best = max(best, depth(producer, (*trail, machine.position)) + 1)
        rank[machine.position] = best
        return best

    for machine in chain.machines:
        depth(machine)
    return rank


# ---------- Textes pour la question et pour base.txt ----------


def _age_text(model):
    stamp = _survey_time(model.survey)
    if not stamp:
        return "date inconnue"
    seconds = max(0, int((model.now_ms - stamp) / 1000))
    if seconds < 120:
        return f"il y a {seconds} s"
    if seconds < 7200:
        return f"il y a {seconds // 60} min"
    return f"le {_stamp_text(stamp)}"


def machine_count(model):
    return sum(1 for m in model.machines.values() if not m.is_part)


def survey_head(model):
    survey = model.survey
    count = machine_count(model)
    text = (
        f"relevé complet du serveur {_age_text(model)} en {model.dimension} : "
        f"{count} machines GregTech (hors pièces de multibloc)"
    )
    chunks = len(survey.get("chunks") or ())
    if chunks:
        if survey.get("zone") == "claims":
            zone = "tes claims FTB de cette dimension et 5 × 5 chunks autour de toi"
        else:
            zone = "13 × 13 chunks autour de toi, claims FTB illisibles"
        text += f", {chunks} chunks lus ({zone})"
    kept = sum(1 for m in model.machines.values() if m.kept)
    if kept:
        text += (
            f", {kept} machines reprises d’un relevé plus ancien (chunks non chargés ou pas encore"
            " relus)"
        )
    if survey.get("tronque"):
        text += ", relevé tronqué (limite atteinte)"
    return text


def overview(model, limit=OVERVIEW_CHARS):
    """Toute la base en une liste : chaque type de machine, combien, et ce qu’elles fabriquent.

    Les machines viennent d’abord (multiblocs, machines simples, stockages), puis les lignes et
    les manques : si la limite est atteinte, ce sont les rubriques de fin qui sont coupées.
    """
    lines = [f"Ta base ({survey_head(model)}). Liste COMPLÈTE par type :"]
    groups = defaultdict(list)
    for machine in model.machines.values():
        if machine.is_part:
            continue
        groups[machine.block].append(machine)

    def sort_key(block):
        members = groups[block]
        return (not members[0].is_controller, members[0].is_storage, -len(members), block)

    for block in sorted(groups, key=sort_key):
        members = groups[block]
        first = members[0]
        if first.is_controller:
            # Les multiblocs identiques (installation et recette) tiennent sur une ligne.
            same = defaultdict(list)
            for machine in members:
                key = (
                    model.machine_name(machine),
                    model.setup_text(machine),
                    _short_recipe(model, machine),
                )
                same[key].append(machine)
            for (name, setup, recipe), alike in same.items():
                where = ", ".join(" ".join(map(str, m.position)) for m in alike[:4])
                if len(alike) > 4:
                    where += f" et {len(alike) - 4} autres"
                count = f" x{len(alike)}" if len(alike) > 1 else ""
                text = f"- {name}{count} en {where}"
                if setup:
                    text += f" ({setup})"
                text += " : " + recipe
                numbers = sorted(
                    {model.line_of[m.position] for m in alike if m.position in model.line_of}
                )
                if numbers:
                    text += " [ligne " + ", ".join(map(str, numbers[:4])) + "]"
                lines.append(text)
            continue
        recipes = defaultdict(int)
        for machine in members:
            recipes[_short_recipe(model, machine)] += 1
        detail = " ; ".join(
            f"{n} x {what}" if len(members) > 1 else what
            for what, n in sorted(recipes.items(), key=lambda kv: -kv[1])[:8]
        )
        if len(recipes) > 8:
            detail += f" ; {len(recipes) - 8} autres recettes (voir base.txt)"
        lines.append(f"- {model.machine_name(first)} x{len(members)} : {detail}")
    if model.lines:
        lines.append("Lignes de production (machines reliées par pipes, sorties auto ou covers) :")
        for index, members in enumerate(model.lines, 1):
            if index > 25:
                lines.append(f"- … {len(model.lines) - 25} autres lignes dans base.txt")
                break
            lines.append(f"- Ligne {index} : " + _line_summary(model, members))
    deficits = _deficits(model)
    if deficits:
        lines.append(
            "Manques à plein régime (toute la base à fond, produit < demandé) : "
            + " ; ".join(deficits[:12])
        )
    if model.me:
        kinds = defaultdict(int)
        for entry in model.me.values():
            kinds[model.name(entry["b"])] += 1
            for part in entry.get("parts") or ():
                if isinstance(part, list) and len(part) == 2 and isinstance(part[1], str):
                    kinds[model.name(part[1])] += 1
        lines.append(
            "- AE2 : "
            + ", ".join(f"{n}x {k}" for k, n in sorted(kinds.items(), key=lambda kv: -kv[1])[:14])
        )
    if model.others:
        kinds = defaultdict(int)
        for identifier in model.others.values():
            kinds[model.name(identifier)] += 1
        lines.append(
            "- Autres blocs (stockage, autres mods) : "
            + ", ".join(f"{n}x {k}" for k, n in sorted(kinds.items(), key=lambda kv: -kv[1])[:16])
        )
    text = "\n".join(lines)
    if len(text) > limit:
        text = (
            text[: limit - 80].rsplit("\n", 1)[0]
            + "\n(liste coupée : le détail complet est dans base.txt)"
        )
    return text


def _short_recipe(model, machine):
    recipe = machine.recipe
    if recipe is None:
        return "pas de recette connue" if not machine.is_storage else "stockage"
    inputs = [model.name(i) for i, _ in sorted(machine.inputs.items(), key=lambda kv: -kv[1])[:3]]
    outputs = model.main_outputs(machine)
    if machine.generator:
        return "brûle " + (", ".join(inputs) or "?") + f" ({fmt(_number(recipe.get('eu')))} EU/t)"
    text = (", ".join(inputs) + " → " if inputs else "") + (", ".join(outputs) or "rien")
    if len(machine.outputs) > 3:
        text += f" (+{len(machine.outputs) - 3})"
    return text


def _line_summary(model, members):
    made, used = model.balance(members)
    finals = [i for i in made if used.get(i, 0) < made[i] * 0.5]
    sources = [i for i in used if i not in made]
    kinds = defaultdict(int)
    for machine in members:
        kinds[model.machine_name(machine)] += 1
    text = ", ".join(f"{n}x {k}" for k, n in sorted(kinds.items(), key=lambda kv: -kv[1])[:8])
    if finals:
        text += " ; produit " + ", ".join(
            model.amount(i, made[i], per_second=True)
            for i in sorted(finals, key=lambda i: -made[i])[:5]
        )
    if sources:
        text += " ; consomme de l’extérieur " + ", ".join(
            model.name(i) for i in sorted(sources, key=lambda i: -used[i])[:5]
        )
    return text


def _deficits(model):
    made, used = model.balance()
    out = []
    for item in sorted(used, key=lambda i: -(used[i] - made.get(i, 0))):
        produced = made.get(item, 0)
        if produced <= 0 or used[item] <= produced * 1.02:
            continue
        unit = " mB/s" if item in model.fluids else "/s"
        out.append(f"{model.name(item)} produit {fmt(produced)}, demandé {fmt(used[item])}{unit}")
    return out


def find_items(model, question, limit=3):
    """Produits de la base cités dans la question (noms du jeu), les plus longs d’abord."""
    words = _words(question)
    if not words:
        return []
    text = " " + " ".join(words) + " "
    candidates = []
    known = set(model.producers) | set(model.consumers)
    for item in known:
        name_words = _words(model.name(item))
        if not name_words:
            continue
        needle = " " + " ".join(name_words) + " "
        if needle in text:
            candidates.append((len(name_words), item in model.producers, item, needle))
    candidates.sort(key=lambda c: (-c[0], not c[1], c[2]))
    chosen, used = [], []
    for _, produced, item, needle in candidates:
        if not produced:
            continue
        if any(needle.strip() in other for other in used):
            continue
        chosen.append(item)
        used.append(needle.strip())
        if len(chosen) >= limit:
            break
    return chosen


def _words(text):
    if not isinstance(text, str):
        return []
    normalized = "".join(
        c for c in unicodedata.normalize("NFKD", text.lower()) if not unicodedata.combining(c)
    )
    return re.findall(r"[a-z0-9]+", normalized)


def target_text(model, position, detailed):
    """Le bloc regardé à l’ouverture du menu, et sa ligne en détail si la question le désigne."""
    if position is None:
        return ""
    owner = model.owner.get(position)
    if owner is None:
        return ""
    lines = [f"Bloc regardé à l’ouverture du menu : {model.label(owner)}."]
    machine = model.machines.get(owner)
    if machine is not None:
        lines.append(f"- {model.label(owner)} : {model.recipe_text(machine)}")
        if model.pipe_links.get(owner):
            lines.append("- Liaisons : " + " ; ".join(dict.fromkeys(model.pipe_links[owner])))
    line = model.line_of.get(owner)
    if detailed and line:
        lines.append(f"Sa ligne de production (ligne {line}) :")
        for member in model.lines[line - 1][:40]:
            lines.append(f"- {model.label(member.position)} : {model.recipe_text(member)}")
    return "\n".join(lines)


def live_state(model, positions=None, limit=60):
    """États au moment du relevé, pour un diagnostic seulement."""
    machines = [
        m
        for m in model.machines.values()
        if not m.is_part and (positions is None or m.position in positions)
    ]
    # Les machines qui ne tournent pas d’abord : ce sont elles que le diagnostic cherche.
    machines.sort(key=lambda m: (m.data.get("s") == "WORKING", m.position))
    rows = []
    for machine in machines[:limit]:
        state = model.state_text(machine)
        parts = [
            model.state_text(model.machines[p])
            for p in machine.parts
            if p in model.machines and model.state_text(model.machines[p])
        ]
        if parts:
            state += " ; pièces : " + " | ".join(parts[:6])
        if state:
            rows.append(f"- {model.label(machine.position)} : {state}")
    if not rows:
        return ""
    old = " ; ce relevé est ancien, l’état a pu changer" if model.age_ms > LIVE_MS else ""
    return (
        f"État des machines au relevé ({_age_text(model)}{old}), pour le diagnostic demandé :\n"
        + "\n".join(rows)
    )


def base_file(models):
    """Texte complet de base.txt : chaque machine, ses liaisons, son état ; bilan et lignes."""
    out = [
        "Base du joueur relevée par le serveur. Une ligne par machine :",
        "position | machine | installation | recette à plein régime | liaisons | état au relevé",
        "",
    ]
    for model in models:
        out.append(f"== Dimension {model.dimension} : {survey_head(model)}")
        for machine in sorted(
            model.machines.values(), key=lambda m: (m.is_part, m.block, m.position)
        ):
            x, y, z = machine.position
            row = [f"{x} {y} {z}", model.machine_name(machine)]
            if machine.is_part:
                row.append(f"pièce de {model.label(machine.controller)}")
            else:
                row.append(model.setup_text(machine) or "-")
                row.append(model.recipe_text(machine))
                links = list(dict.fromkeys(model.pipe_links.get(machine.position, ())))
                if model.me_links.get(machine.position):
                    links.append("touche le réseau ME")
                row.append(" ; ".join(links) or "aucune liaison relevée")
            state = model.state_text(machine)
            if machine.kept:
                state = (state + " ; " if state else "") + f"relevé du {_stamp_text(machine.kept)}"
            row.append(state or "-")
            out.append(" | ".join(row))
        made, used = model.balance()
        out.append("")
        out.append(
            "Bilan à plein régime (par seconde, toutes les machines à fond) : produit | demandé"
        )
        for item in sorted(set(made) | set(used), key=lambda i: model.name(i)):
            unit = "mB/s" if item in model.fluids else "/s"
            out.append(
                f"{model.name(item)} ({item}) | {fmt(made.get(item, 0))} | {fmt(used.get(item, 0))} {unit}"
            )
        if model.lines:
            out.append("")
            out.append("Lignes de production :")
            for index, members in enumerate(model.lines, 1):
                out.append(f"Ligne {index} : " + _line_summary(model, members))
                for machine in members:
                    out.append(
                        f"  {model.label(machine.position)} : {_short_recipe(model, machine)}"
                    )
        if model.tips:
            out.append("")
            out.append("Infobulles des machines :")
            for identifier, lines in model.tips.items():
                if isinstance(lines, list):
                    out.append(
                        f"{model.name(identifier)} : " + " ; ".join(str(t) for t in lines[:8])
                    )
        out.append("")
    return "\n".join(out)


def world_machines_text(world, live_dimension=None):
    """Sans relevé de base : toutes les machines de la mémoire du monde, groupées par type."""
    try:
        machines = world.machines()
    except (AttributeError, TypeError):
        return ""
    groups = defaultdict(list)
    for machine in machines:
        block = machine.get("bloc")
        if not isinstance(block, str) or machine.get("absent"):
            continue
        if re.search(r"hatch|_bus$|maintenance|muffler", block):
            continue
        groups[(machine.get("dimension"), block)].append(machine)
    if not groups:
        return ""
    lines = [
        "Machines connues (mémoire des relevés autour du joueur ; pas encore de relevé complet de la "
        "base : sans recettes ni liaisons) — liste COMPLÈTE par type :"
    ]
    for (dimension, block), members in sorted(
        groups.items(), key=lambda kv: (kv[0][0] != live_dimension, -len(kv[1]), kv[0][1])
    ):
        positions = ", ".join(
            f"{_int(m.get('x'))} {_int(m.get('y'))} {_int(m.get('z'))}" for m in members[:8]
        )
        more = f" et {len(members) - 8} autres" if len(members) > 8 else ""
        name = next(
            (m["nom"] for m in members if isinstance(m.get("nom"), str) and m["nom"].strip()),
            pretty_id(block),
        )
        lines.append(f"- {name} x{len(members)} ({dimension}) en {positions}{more}")
    return "\n".join(lines)


# ---------- Chargement pour une question ----------

CHAIN_FILE_BUDGET = 4.0  # secondes de calcul des chaînes écrites dans base.txt
CHAIN_FILE_ITEMS = 60


@dataclass
class BaseSnapshot:
    models: list
    text_path: object = None


_CACHE = {}


def chains_text(model, budget=CHAIN_FILE_BUDGET, limit=CHAIN_FILE_ITEMS):
    """Chaînes à plein régime des produits finis de la base, pour base.txt."""
    made, used = model.balance()
    finals = sorted(
        (i for i in made if used.get(i, 0) < made[i] * 0.5),
        key=lambda i: -made[i],
    )[:limit]
    out, start = [], time.perf_counter()
    for item in finals:
        if time.perf_counter() - start > budget:
            out.append("(chaînes suivantes non calculées : temps dépassé)")
            break
        text = describe_chain(model, item)
        if text:
            out.append(text)
    return "\n\n".join(out)


def load_base(bridge, dimension=None, now_ms=None):
    """Relevés de la base, modélisés, avec base.txt écrit pour l’IA ; None sans relevé."""
    surveys = read_base(bridge, dimension)
    if not surveys:
        return None
    key = tuple((dim, _survey_time(s), len(s.get("machines") or ())) for dim, s in surveys.items())
    cached = _CACHE.get(id(bridge))
    now = time.time() * 1000 if now_ms is None else now_ms
    if cached is not None and cached[0] == key and cached[1] is bridge:
        models = cached[2]
        for model in models:
            model.now_ms = now
    else:
        models = [BaseModel(survey, now) for survey in surveys.values()]
        text = base_file(models)
        chains = [chains_text(model) for model in models]
        if any(chains):
            text += "\nChaînes à plein régime des produits finis :\n\n" + "\n\n".join(
                c for c in chains if c
            )
        write_text = getattr(bridge, "write_text", None)
        if callable(write_text):
            try:
                write_text(BASE_TEXT, text)
            except (OSError, RuntimeError, TypeError, ValueError):
                pass
        _CACHE.clear()
        _CACHE[id(bridge)] = (key, bridge, models)
    path = None
    data_path = getattr(bridge, "data_path", None)
    if callable(data_path):
        try:
            path = data_path(BASE_TEXT)
        except (OSError, TypeError, ValueError):
            path = None
    if path is not None and not getattr(path, "is_file", lambda: False)():
        path = None
    return BaseSnapshot(models, path)
