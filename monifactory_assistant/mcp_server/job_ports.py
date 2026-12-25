"""Trajets ME candidats, indexés par grille et par face. Aucun ordre envoyé au jeu."""

from __future__ import annotations

from collections import Counter
from itertools import islice

from . import buffers, me_ports
from .pattern_coverage import withheld
from .recipes import number, position
from .snapshots import digest

MAX_BUSES = 8
MAX_WITNESSES = 512


def _amounts(port):
    result = Counter()
    if port.get("contents_partial") is not False:
        return result
    for entry in port.get("contents", ()):
        result[entry["item"], entry["unit"]] += entry["amount"]
    return {k: v for k, v in result.items() if 0 < v < 2**53}


def _fingerprint(port, grids):
    # Le numéro d'ordre d'une grille peut changer entre deux collectes.
    epoch = number(grids[port["grid"]].get("grid_epoch"))
    if not epoch or epoch >= 2**53 or not port.get("port_epoch"):
        return None
    return (
        epoch,
        port["port_epoch"],
        port["position"],
        port["face"],
        port["block"],
        port.get("target"),
    )


def _witnesses(data, topology):
    for port in topology.faces.values():
        key = _fingerprint(port, data["reseaux"])
        if not key or port["kind"] not in ("interface", "provider"):
            continue
        for (item, unit), amount in _amounts(port).items():
            yield digest((key, item, unit, amount)), port["sample_ms"]
        if port.get("config", {}).get("send_pending") is True:
            yield digest((key, "send_pending")), port["sample_ms"]


def sample(data, cpus):
    """Enregistrer une seule fois les empreintes des tampons, jamais leur contenu."""
    if data.get("version_serveur") in (20, 21) and any(c.get("job") for c in cpus):
        stamps = dict(islice(_witnesses(data, me_ports.read(data)), MAX_WITNESSES))
        if stamps:
            cpus[0]["me_buffers"] = stamps
    return cpus


def attach_history(snapshot, frames):
    # Les témoins n'ont de sens qu'au sein des intervalles autorisés de chaque CPU.
    history = []
    for frame in frames:
        marks = next(iter(frame.values())).get("me_buffers")
        if not isinstance(marks, dict) or not marks or len(marks) > MAX_WITNESSES:
            break
        history.append(marks)
    snapshot._me_buffers = history


def _stable(s, cpu, port, *signal):
    trend = cpu.get("trend", {})
    history = getattr(s, "_me_buffers", ())
    if not trend.get("same_job_confirmed") or not history:
        return None
    key = _fingerprint(port, s.me()["reseaux"])
    if not key:
        return None
    token = digest((key, *signal))
    start = end = port["sample_ms"]
    for frame in history[: max(0, trend.get("samples", 1) - 1)]:
        stamp = number(frame.get(token))
        if (
            not stamp
            or not 0 < start - stamp <= 360000
            or end - stamp > trend.get("window_ms", 0) + buffers.MAX_SKEW_MS
        ):
            break
        start = stamp
    return end - start if start < end else None


def _point(port):
    return {
        k: port[k]
        for k in ("kind", "position", "face", "grid", "active", "target", "sample_ms")
        if k in port
    }


def _aligned(port, cpu):
    return abs(port["sample_ms"] - cpu["sample_ms"]) <= buffers.MAX_SKEW_MS


def _block(port, machines):
    target = port.get("target")
    if target:
        block = machines.get(tuple(target["position"]))
        if block and block.get("b") == target["block"] and not withheld(block):
            return block
    return None


def _controllers(block):
    points = block.get("ctrl", []) if block else []
    if not isinstance(points, list) or len(points) > 16:
        return set()
    return {tuple(p) for point in points if (p := position(point))}


def _input_status(port, entry):
    item, unit = entry["item"], entry["unit"]
    support = port.get("accepts", {}).get("item" if unit == "item" else "fluid")
    tests = [
        p["accepted"] for p in port.get("probes", ()) if (p["item"], p["unit"]) == (item, unit)
    ]
    if len(tests) > 1 or tests and support is not True:
        return "unknown"
    if support is False:
        return "no_handler"
    if tests:
        return "one_accepted" if tests[0] else "one_rejected"
    return "untested" if support else "unknown"


def _storage_status(bus, entry):
    if bus.get("active") is False:
        return "inactive"
    if bus.get("config", {}).get("access") in ("READ", "NO_ACCESS"):
        return "write_disabled"
    if me_ports.filter_check(bus, entry["item"], entry["unit"]) == "excluded":
        return "filtered"
    return _input_status(bus, entry)


def _interface(s, cpu, topology, other, inputs, machines):
    view = _point(other)
    amounts = _amounts(other)
    buses = [p for p in topology.by_grid[other["grid"]] if p["kind"] == "storage"]
    view["storage_buses_seen"] = len(buses)
    view["storage_buses_partial"] = topology.partial or len(buses) > MAX_BUSES
    view["storage_buses"] = []
    for bus in buses[:MAX_BUSES]:
        bridge = _point(bus)
        bridge["aligned"] = _aligned(bus, cpu)
        if "config" in bus:
            bridge["config"] = bus["config"]
        bridge["inputs"] = [
            dict(item=i["item"], unit=i["unit"], status=_storage_status(bus, i)) for i in inputs
        ]
        view["storage_buses"].append(bridge)
    for i in inputs:
        key = i["item"], i["unit"]
        if amount := amounts.get(key):
            i["interface_amount"] = amount
            if duration := _stable(s, cpu, other, *key, amount):
                i["interface_unchanged_ms"] = duration
    view["aligned"] = _aligned(other, cpu)
    view["contents_partial"] = other.get("contents_partial", True)
    return view


def _nearby_links(topology, shortlist, machines, cpu):
    """Même contrôleur GT déclaré. Aucun lien déduit d'une simple proximité spatiale."""
    links = []
    for port in topology.faces.values():
        if port["kind"] not in ("import", "export") or not _aligned(port, cpu):
            continue
        block = _block(port, machines)
        if not block or not (common := shortlist & _controllers(block)):
            continue
        if (
            not number(block.get("sample_ms"))
            or abs(block["sample_ms"] - cpu["sample_ms"]) > buffers.MAX_SKEW_MS
        ):
            continue
        if len(links) > MAX_BUSES:
            break
        links.append((port, block, common))
    return links


def _alternatives(topology, p, inputs, row, machines, cpu):
    targets = [p]
    if iface := p.get("interface"):
        targets.extend(iface["storage_buses"])
    ctrls = set()
    for target in targets:
        block = _block(target, machines)
        if (
            block
            and (stamp := number(block.get("sample_ms")))
            and abs(stamp - cpu["sample_ms"]) <= buffers.MAX_SKEW_MS
        ):
            ctrls.update(_controllers(block))
    if not ctrls:
        return
    links = []
    candidates = _nearby_links(topology, ctrls, machines, cpu)
    p["other_buses_partial"] = topology.partial or len(candidates) > MAX_BUSES
    for port, block, common in candidates[:MAX_BUSES]:
        choices = inputs if port["kind"] == "export" else [row]
        for i in choices:
            item, unit = i["item"], i["unit"]
            state = me_ports.filter_check(port, item, unit)
            side = "input" if port["kind"] == "export" else "output"
            amount, basis = next(
                (
                    (dict(values).get(item), buffers.SIDES[field][1])
                    for field, values in buffers.fields(block)
                    if buffers.SIDES[field] in ((unit, side), (unit, "internal"))
                    and dict(values).get(item)
                ),
                (None, None),
            )
            if port["kind"] == "export" and not amount and state != "match":
                continue
            links.append(
                dict(
                    **_point(port),
                    item=item,
                    unit=unit,
                    filter=state,
                    observed_amount=amount,
                    amount_basis=basis,
                    controllers=[list(c) for c in sorted(common)[:4]],
                )
            )
            if len(links) >= MAX_BUSES:
                p["other_buses_partial"] = True
                break
        if len(links) >= MAX_BUSES:
            break
    if links:
        p["other_buses"] = links


def connect(s, survey, cpu, row, machines, provider, batch):
    """La trame de la part décide de la face. Ne jamais tester le dos d'un autre provider."""
    data = s.me()
    if data.get("version_serveur") not in (20, 21):
        return None
    raw = survey.providers[provider["index"]]
    face = raw.get("face", "block")
    if not isinstance(face, str) or face not in me_ports.OFFSETS and face != "block":
        return None
    if not hasattr(s, "_me_topology"):
        s._me_topology = me_ports.read(data)
    topology = s._me_topology
    port = topology.faces.get((tuple(provider["position"]), face))
    if (
        not port
        or port["kind"] != "provider"
        or port["grid"] != cpu["grid"]
        or port["block"] != provider["block"]
    ):
        return None
    result = _point(port)
    result["aligned"] = _aligned(port, cpu)
    result["config"] = port.get("config", {})
    if "accepts" in port:
        result["accepts"] = port["accepts"]
    if result["config"].get("send_pending"):
        result["send_unchanged_ms"] = _stable(s, cpu, port, "send_pending")
    key = row["item"], row["unit"]
    if amount := _amounts(port).get(key):
        result["return_amount"] = amount
        result["return_unchanged_ms"] = _stable(s, cpu, port, *key, amount)
    inputs = []
    for entry in (batch or {}).get("inputs", ()):
        inputs.append(
            {k: entry[k] for k in ("item", "unit", "per_batch")}
            | {"insertion": _input_status(port, entry)}
        )
    result["inputs"] = inputs
    other = topology.opposite(port)
    if other and other["kind"] == "interface":
        result["interface"] = _interface(s, cpu, topology, other, inputs, machines)
    _alternatives(topology, result, inputs, row, machines, cpu)
    return result


CHECKS = {
    "input_kind": "La face GT visée ne présente pas la capacité demandée. Vérifier le pattern et l’alimentation séparée de la machine avant toute modification.",
    "input_rejected": "La face GT a refusé une unité simulée. Contrôler sa place, son filtre, la face et la recette.",
    "provider_inactive": "Vérifier l’alimentation et le canal du provider inactif.",
    "provider_locked": "Contrôler le verrou AE2 du provider et le retour attendu.",
    "provider_send": "Des ingrédients restent à envoyer depuis le provider. Contrôler sa destination et la place en entrée.",
    "provider_return": "La sortie est visible dans le tampon de retour du provider. Vérifier la réinsertion dans sa grille ME.",
    "interface_wait": "Un ingrédient reste visible dans l’interface. Vérifier les Storage Bus de sa grille, leurs filtres et les entrées de machine.",
    "subnet_filter": "Les Storage Bus observés sur cette grille écartent cet ingrédient. Vérifier les filtres et les droits en écriture.",
    "import_filter": "Un Import Bus du même multibloc écarte le produit attendu. Vérifier le filtre et les autres sorties.",
}


def clue(row):
    providers = row.get("routes", {}).get("providers", [])
    if len(providers) != 1:
        return None
    port = providers[0].get("me_port")
    if not port or not port.get("aligned"):
        return None

    def mark(name, point=port, entry=None):
        answer = {
            "check": name,
            "position": point["position"],
            "face": point["face"],
            "grid": point["grid"],
        }
        if entry:
            answer.update(item=entry["item"], unit=entry["unit"])
        return answer

    if row.get("active") and port.get("return_amount"):
        return mark("provider_return")
    if port.get("active") is False:
        return mark("provider_inactive")
    config = port["config"]
    if config.get("lock") not in (None, "NONE") and not (
        config.get("lock") == "LOCK_UNTIL_RESULT" and row.get("active")
    ):
        return mark("provider_locked")
    if config.get("send_pending"):
        return mark("provider_send")
    if row.get("active") and not port.get("other_buses_partial", True):
        returns = [link for link in port.get("other_buses", ()) if link["kind"] == "import"]
        if len(returns) == 1:
            link = returns[0]
            if (
                link["grid"] == row["grid"]
                and link.get("active") is True
                and link.get("filter") == "excluded"
                and link.get("observed_amount")
            ):
                return mark("import_filter", link)
    if row.get("pending") and not row.get("active"):
        for field, code in (("no_handler", "input_kind"), ("one_rejected", "input_rejected")):
            for i in port["inputs"]:
                if i["insertion"] == field:
                    return mark(code, port, i)
    interface = port.get("interface")
    if not interface or not interface.get("aligned"):
        return None
    buses = interface["storage_buses"]
    for i in port["inputs"]:
        key = i["item"], i["unit"]
        if (
            buses
            and not interface["storage_buses_partial"]
            and all(
                b["aligned"]
                and any(
                    (r["item"], r["unit"]) == key and r["status"] in ("write_disabled", "filtered")
                    for r in b["inputs"]
                )
                for b in buses
            )
        ):
            return mark("subnet_filter", interface, i)
        if i.get("interface_unchanged_ms", 0) >= 60000:
            return mark("interface_wait", interface, i)
    return None
