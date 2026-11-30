"""Réseau relevé autour du bloc visé : ce qui est posé, relié à quoi, par quel pipe et quel débit.

Le script serveur suit les pipes, câbles et covers GregTech (reseau.json, écrit par le mod avec les
infobulles du jeu). Ce module ne lit aucun fichier : il met le relevé en phrases pour l’IA et
calcule les débits utiles (pipe, cover, consommation et production d’une recette en cours).
"""

import time

from monifactory_assistant.game.craft_tree import TIERS, parse_recipe
from monifactory_assistant.game.world import machine_status

FACES = ("down", "up", "north", "south", "west", "east")
OPPOSITE = {
    "down": "up",
    "up": "down",
    "north": "south",
    "south": "north",
    "west": "east",
    "east": "west",
}
OFFSETS = {
    "down": (0, -1, 0),
    "up": (0, 1, 0),
    "north": (0, 0, -1),
    "south": (0, 0, 1),
    "west": (-1, 0, 0),
    "east": (1, 0, 0),
}
FACE_FR = {
    "down": "dessous",
    "up": "dessus",
    "north": "nord",
    "south": "sud",
    "west": "ouest",
    "east": "est",
}
KINDS = {"i": "objets", "f": "fluides", "e": "énergie", "x": "autre"}
GROUP_TITLE = {
    "i": "Réseau d’objets",
    "f": "Réseau de fluides",
    "e": "Réseau d’énergie (câbles)",
    "x": "Réseau d’un autre type",
}
MAX_AGE_MS = 180_000
MAX_CHARS = 12_000
_recipe_cache = {}


def _int(value):
    return int(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _position(node):
    p = node.get("p") if isinstance(node, dict) else None
    if not isinstance(p, list) or len(p) != 3:
        return None
    values = [_int(v) for v in p]
    return tuple(values) if None not in values else None


def _neighbour(position, face):
    dx, dy, dz = OFFSETS[face]
    return position[0] + dx, position[1] + dy, position[2] + dz


def _tier(index):
    index = _int(index)
    return TIERS[index] if index is not None and 0 <= index < len(TIERS) else None


def _number(value):
    return f"{value:g}" if isinstance(value, float) else str(value)


def valid_network(data, now_ms=None):
    """Le relevé s’il est lisible et récent (3 min), sinon None."""
    if not isinstance(data, dict) or _int(data.get("v")) != 1:
        return None
    if not isinstance(data.get("noeuds"), list) or not isinstance(data.get("dimension"), str):
        return None
    received = _int(data.get("recu")) or _int(data.get("t"))
    now_ms = time.time() * 1000 if now_ms is None else now_ms
    if received is None or not 0 <= now_ms - received < MAX_AGE_MS:
        return None
    return data


def recipe_line(recipes, recipe_id):
    """Ligne du catalogue d’une recette GregTech par son id (catégorie = préfixe de l’id)."""
    if recipes is None or not isinstance(recipe_id, str) or not recipe_id:
        return None
    cache = _recipe_cache.setdefault(id(recipes), {})
    if recipe_id in cache:
        return cache[recipe_id]
    marker = f" | {recipe_id}"
    by_category = getattr(recipes, "by_category", {}) or {}
    category = recipe_id.split("/", 1)[0]
    found = None
    for line in by_category.get(category, ()):
        if marker + " |" in line or line.endswith(marker):
            found = line
            break
    if found is None:
        for lines in by_category.values():
            for line in lines:
                if marker + " |" in line or line.endswith(marker):
                    found = line
                    break
            if found is not None:
                break
    if len(cache) > 2000:
        cache.clear()
    cache[recipe_id] = found
    return found


class NetworkText:
    def __init__(self, data, recipes, now_ms):
        self.data = data
        self.recipes = recipes
        self.now_ms = now_ms
        self.tips = data.get("infobulles") if isinstance(data.get("infobulles"), dict) else {}
        self.props = data.get("props") if isinstance(data.get("props"), dict) else {}
        self.nodes = {}
        for node in data["noeuds"]:
            position = _position(node)
            if position is not None:
                self.nodes[position] = node
        self.labels = {}

    def name(self, block_id):
        tip = self.tips.get(block_id)
        if isinstance(tip, dict) and isinstance(tip.get("nom"), str) and tip["nom"]:
            return f"{tip['nom']} ({block_id})"
        return str(block_id)

    def is_pipe(self, node):
        return node.get("k") in KINDS

    def label(self, position):
        node = self.nodes.get(position)
        if node is None:
            return f"bloc non relevé en {position[0]} {position[1]} {position[2]}"
        return f"#{self.labels[position]}" if position in self.labels else self.name(node.get("b"))

    # ---------- Pipes ----------

    def pipe_groups(self):
        """Composantes de pipes du même type reliées entre elles."""
        parent = {}

        def find(a):
            while parent[a] != a:
                parent[a] = parent[parent[a]]
                a = parent[a]
            return a

        pipes = [p for p, n in self.nodes.items() if self.is_pipe(n)]
        for p in pipes:
            parent[p] = p
        for p in pipes:
            node = self.nodes[p]
            for face in node.get("c") or ():
                if face not in OFFSETS:
                    continue
                q = _neighbour(p, face)
                other = self.nodes.get(q)
                if other is not None and self.is_pipe(other) and other.get("k") == node.get("k"):
                    parent[find(q)] = find(p)
        groups = {}
        for p in pipes:
            groups.setdefault(find(p), []).append(p)
        return list(groups.values())

    def describe_pipe_group(self, positions):
        kind = self.nodes[positions[0]].get("k")
        counts = {}
        for p in positions:
            block = self.nodes[p].get("b")
            counts[block] = counts.get(block, 0) + 1
        materials = []
        bottleneck = None
        for block, n in sorted(counts.items(), key=lambda kv: -kv[1]):
            prop = self.props.get(block) if isinstance(self.props.get(block), dict) else {}
            detail = ""
            if kind == "i" and isinstance(prop.get("r"), (int, float)):
                rate = prop["r"] * 64
                detail = (
                    f", {_number(prop['r'])} stack/s = {rate:g} objets/s, "
                    f"priorité {prop.get('pr')}"
                )
                bottleneck = rate if bottleneck is None else min(bottleneck, rate)
            elif kind == "f" and isinstance(prop.get("d"), (int, float)):
                detail = (
                    f", {_number(prop['d'])} mB/t ({prop['d'] * 20:g} mB/s)"
                    + (f" x{prop['ch']} canaux" if _int(prop.get("ch")) and prop["ch"] > 1 else "")
                    + f", max {prop.get('tmax')} K"
                    + ("" if prop.get("gaz") else ", NE TIENT PAS les gaz")
                    + (", acides OK" if prop.get("acide") else ", PAS les acides")
                )
                bottleneck = prop["d"] if bottleneck is None else min(bottleneck, prop["d"])
            elif kind == "e" and isinstance(prop.get("v"), (int, float)):
                tier = next((t for i, t in enumerate(TIERS) if prop["v"] <= 8 * 4**i), "?")
                detail = (
                    f", {prop['v']} V ({tier}) max {prop.get('a')} A, perte {prop.get('perte')} "
                    "EU/bloc/A" + (", supraconducteur" if prop.get("sc") else "")
                )
                bottleneck = prop["a"] if bottleneck is None else min(bottleneck, prop["a"])
            materials.append(f"{n}x {self.name(block)}{detail}")
        ends, covers, loose = [], [], []
        for p in positions:
            node = self.nodes[p]
            pipe_covers = {c.get("f"): c for c in node.get("cv") or () if isinstance(c, dict)}
            for face in node.get("c") or ():
                if face not in OFFSETS:
                    continue
                q = _neighbour(p, face)
                other = self.nodes.get(q)
                if other is not None and self.is_pipe(other) and other.get("k") == kind:
                    continue
                if other is None or other.get("masque"):
                    loose.append(f"{q[0]} {q[1]} {q[2]}")
                    continue
                ends.append(f"{self.label(q)} (face {FACE_FR[OPPOSITE[face]]})")
                if face in pipe_covers:
                    covers.append(
                        f"sur le pipe en {p[0]} {p[1]} {p[2]} côté {self.label(q)} : "
                        + self.describe_cover(pipe_covers[face])
                    )
            for face, cover in pipe_covers.items():
                q = _neighbour(p, face) if face in OFFSETS else None
                if q is None or q in self.nodes and not self.is_pipe(self.nodes[q]):
                    continue
                covers.append(
                    f"sur le pipe en {p[0]} {p[1]} {p[2]} : " + self.describe_cover(cover)
                )
        title = GROUP_TITLE.get(kind, "Réseau")
        head = f"{title} ({len(positions)} blocs) : " + " ; ".join(materials)
        parts = [head]
        if ends:
            parts.append("  relie " + ", ".join(dict.fromkeys(ends)))
        if bottleneck is not None:
            unit = {"i": "objets/s", "f": "mB/t", "e": "A"}.get(kind, "")
            parts.append(f"  débit du maillon le plus faible : {bottleneck:g} {unit}")
        for text in dict.fromkeys(covers):
            parts.append("  cover " + text)
        if loose:
            parts.append("  continue vers des blocs non relevés : " + ", ".join(loose[:6]))
        return "\n".join(parts)

    @staticmethod
    def describe_cover(cover):
        what = cover.get("i") or "cover"
        parts = [str(what)]
        io = cover.get("io")
        if io:
            parts.append(
                {
                    "IN": "import : tire depuis le bloc voisin vers le bloc qui porte le cover",
                    "OUT": "export : pousse du bloc qui porte le cover vers le bloc voisin",
                }.get(io, f"sens {io}")
            )
        rate = cover.get("r")
        if isinstance(rate, (int, float)):
            unit = "mB/s" if "pump" in str(what) or cover.get("unite") else "objets/s"
            parts.append(f"débit réglé {rate:g} {unit}")
        if cover.get("tm"):
            limit = f" limite {cover.get('lim')}" if cover.get("lim") else ""
            parts.append(f"mode {cover['tm']}{limit}")
        if cover.get("mode"):
            parts.append(f"distribution {cover['mode']}")
        if cover.get("man") and cover["man"] != "DISABLED":
            parts.append(f"I/O manuel {cover['man']}")
        if cover.get("filtre"):
            parts.append(f"filtre {cover['filtre']}")
        if cover.get("on") is False:
            parts.append("DÉSACTIVÉ")
        return ", ".join(parts)

    # ---------- Machines et stockages ----------

    def describe_machine(self, position, node):
        x, y, z = position
        parts = [f"#{self.labels[position]} {self.name(node.get('b'))} en {x} {y} {z}"]
        tier = _tier(node.get("tier"))
        if tier:
            parts.append(f"tier {tier}")
        if node.get("fa"):
            parts.append(f"face avant {FACE_FR.get(node['fa'], node['fa'])}")
        state = node.get("m") if isinstance(node.get("m"), dict) else {}
        if node.get("k") == "m":
            parts.append(machine_status({"etat": state}))
        for key, what in (("so", "objets"), ("sf", "fluides")):
            out = node.get(key)
            if isinstance(out, list) and len(out) == 2 and out[0] in OFFSETS:
                target = _neighbour(position, out[0])
                where = self.label(target) if target in self.nodes else "rien de relevé"
                parts.append(
                    f"sortie {what} face {FACE_FR[out[0]]} vers {where} "
                    + ("(auto-output ACTIF)" if out[1] else "(auto-output coupé)")
                )
        recipe = self.describe_recipe(node, state)
        if recipe:
            parts.append(recipe)
        energy = node.get("en")
        if (
            isinstance(energy, list)
            and len(energy) >= 4
            and all(_int(v) is not None for v in energy[:4])
        ):
            stored, capacity, voltage, amperage = (int(v) for v in energy[:4])
            text = f"énergie {stored}/{capacity} EU"
            if voltage:
                text += f", entrée {voltage} V x {amperage} A"
            if len(energy) >= 6 and _int(energy[4]):
                text += f", sortie {int(energy[4])} V x {int(energy[5])} A"
            parts.append(text)
        for key, what in (("ei", "tampon d’entrée"), ("eo", "tampon de sortie"), ("o", "contenu")):
            items = node.get(key)
            if isinstance(items, list):
                listed = [f"{int(n)}x {i}" for i, n in items if _int(n)]
                parts.append(f"{what} : " + (", ".join(listed[:8]) if listed else "vide"))
        for key, what in (
            ("fi", "réservoirs d’entrée"),
            ("fo", "réservoirs de sortie"),
            ("fl", "réservoirs"),
        ):
            tanks = node.get(key)
            if isinstance(tanks, list) and tanks:
                listed = [
                    f"{int(t[1])}/{int(t[2])} mB {t[0]}" if t[0] else f"vide (0/{t[2]} mB)"
                    for t in tanks
                    if isinstance(t, list) and len(t) == 3
                ]
                parts.append(f"{what} : " + ", ".join(listed[:6]))
        covers = [
            f"{FACE_FR.get(c.get('f'), c.get('f'))} = " + self.describe_cover(c)
            for c in node.get("cv") or ()
            if isinstance(c, dict)
        ]
        if covers:
            parts.append("covers : " + " ; ".join(covers))
        members = [self.label(tuple(q)) for q in node.get("parts") or () if _position({"p": q})]
        if members:
            parts.append("pièces du multibloc : " + ", ".join(members[:24]))
        return " ; ".join(parts)

    def describe_recipe(self, node, state):
        recipe_id = node.get("rc")
        if not isinstance(recipe_id, str):
            return ""
        line = recipe_line(self.recipes, recipe_id)
        recipe = parse_recipe(line) if line else None
        duration = _int(state.get("du")) or (recipe.duration if recipe else None)
        parallel = max(1, _int(node.get("par")) or 1)
        if recipe is None:
            cycle = f", {duration} t par cycle" if duration else ""
            return f"dernière recette {recipe_id}{cycle}"
        text = (
            f"dernière recette {recipe_id} : "
            + " + ".join(f"{i.quantity}x {i.spec}" for i in recipe.inputs)
            + " => "
            + " + ".join(f"{n}x {item}" for item, n in recipe.outputs)
        )
        if recipe.duration or recipe.eut:
            text += f" (base {recipe.duration} t à {recipe.eut} EU/t)"
        if duration:
            per_second = 20 / duration * parallel
            text += f" ; réel {duration} t par cycle"
            if parallel > 1:
                text += f" x{parallel} en parallèle"
            flows = [
                f"{i.quantity * per_second:.3g}/s {i.spec}" for i in recipe.inputs if i.consumed
            ]
            made = [f"{n * per_second:.3g}/s {item}" for item, n in recipe.outputs]
            text += " ; consomme " + ", ".join(flows) + " ; produit " + ", ".join(made)
        return text

    def describe(self):
        # Numérotation : le bloc visé, puis machines et stockages par distance au joueur.
        target = _position({"p": self.data.get("cible")}) if self.data.get("cible") else None
        player = _position({"p": self.data.get("joueur")}) or (0, 0, 0)
        ends = [p for p, n in self.nodes.items() if not self.is_pipe(n) and not n.get("masque")]
        ends.sort(
            key=lambda p: (
                p != target,
                self.nodes[p].get("k") != "m",
                max(abs(a - b) for a, b in zip(p, player)),
            )
        )
        for index, p in enumerate(ends, 1):
            self.labels[p] = index
        received = _int(self.data.get("recu")) or _int(self.data.get("t")) or self.now_ms
        age = max(0, int((self.now_ms - received) / 1000))
        head = f"Réseau relevé par le serveur il y a {age} s autour "
        if target is not None:
            node = self.nodes.get(target)
            head += (
                f"du bloc visé {self.name(node.get('b'))} en {target[0]} {target[1]} {target[2]}"
                if node is not None
                else f"du bloc visé en {target[0]} {target[1]} {target[2]} (sans interface)"
            )
        else:
            head += "du joueur (aucun bloc visé)"
        head += f" : {len(self.nodes)} blocs."
        lines = [head]
        machines = [p for p in ends if self.nodes[p].get("k") == "m"]
        storages = [p for p in ends if self.nodes[p].get("k") != "m"]
        if machines:
            lines.append("Machines :")
            lines.extend("- " + self.describe_machine(p, self.nodes[p]) for p in machines)
        if storages:
            lines.append("Stockages et autres blocs :")
            lines.extend("- " + self.describe_machine(p, self.nodes[p]) for p in storages)
        groups = self.pipe_groups()
        if groups:
            lines.append("Liaisons (pipes et câbles) :")
            lines.extend(self.describe_pipe_group(g) for g in sorted(groups, key=len, reverse=True))
        masked = sum(1 for n in self.nodes.values() if n.get("masque"))
        if masked:
            lines.append(f"{masked} blocs protégés (claims) non lus.")
        if self.data.get("tronque"):
            lines.append(
                "Relevé incomplet : réseau plus grand que la limite ou chunks non chargés."
            )
        tips = []
        for block_id, tip in list(self.tips.items())[:40]:
            if isinstance(tip, dict) and isinstance(tip.get("lignes"), list):
                text = " ; ".join(str(t) for t in tip["lignes"][:8] if str(t).strip())
                if text:
                    tips.append(f"- {tip.get('nom') or block_id} : {text}")
        if tips:
            lines.append("Infobulles du jeu pour ces blocs :")
            lines.extend(tips)
        text = "\n".join(lines)
        if len(text) > MAX_CHARS:
            text = text[: MAX_CHARS - 50].rsplit("\n", 1)[0] + "\n(relevé coupé pour la longueur)"
        return text


def describe_network(data, recipes=None, now_ms=None):
    """Texte du réseau pour l’IA, ou chaîne vide si le relevé manque ou date de plus de 3 min."""
    now_ms = time.time() * 1000 if now_ms is None else now_ms
    data = valid_network(data, now_ms)
    if data is None or not data["noeuds"]:
        return ""
    return NetworkText(data, recipes, now_ms).describe()
