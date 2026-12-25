"""Contrats des douze outils. Les mêmes objets servent au schéma et au décodage strict."""

from __future__ import annotations

import json
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from .multiblocks import MultiblockSimulation
from .power import PowerSimulation

Coordinate = Annotated[int, Field(ge=-30_000_000, le=30_000_000)]
Point = tuple[Coordinate, Coordinate, Coordinate]
Term = Annotated[str, Field(max_length=128, pattern=r"^[a-zA-Z0-9_ #./:'-]*$")]
Id = Annotated[str, Field(max_length=192, pattern=r"^[a-z0-9_.-]+:[a-z0-9_-][a-z0-9_./-]*$")]
Count = Annotated[int, Field(ge=1, le=10_000_000)]


class Page(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=False)
    detail: Literal["summary", "normal", "detailed"] = "normal"
    limit: int = Field(default=12, ge=1, le=50)
    cursor: str | None = Field(default=None, pattern=r"^[0-9a-f]{24}:[0-9]{1,7}$")
    expected_proof: str | None = Field(default=None, pattern=r"^[0-9a-f]{24}$")


class Located(Page):
    position: Point | None = None


class Machines(Located):
    mode: Literal["target", "column", "group", "nearby", "nearest", "blocked", "idle"] = "target"
    search: Term = ""
    radius: int = Field(default=24, ge=1, le=256)
    item: Id | None = None


class Stock(Located):
    item: (
        Annotated[str, Field(max_length=192, pattern=r"^#?[a-z0-9_.-]+:[a-z0-9_-][a-z0-9_./-]*$")]
        | None
    ) = None
    source: Literal["personal", "all", "machine", "container", "history", "me"] = "all"
    quantity: Count | None = None


class Power(Located):
    simulation: PowerSimulation | None = None


class Structures(Located):
    simulation: MultiblockSimulation | None = None


class Recipes(Page):
    item: Term = Field(min_length=1)
    quantity: Count = 1
    sort: Literal["stock", "time", "energy", "cost", "machines", "yield"] = "stock"


class Patterns(Page):
    mode: Literal[
        "analysis", "coverage", "jobs", "diagnosis", "variants", "networks", "ports", "specific"
    ] = "analysis"
    grid: int | None = Field(default=None, ge=0, le=63, strict=True)
    item: Id | None = None
    position: Point | None = None
    component: Id | None = None
    quantity: Count = 1


Rate = Annotated[float, Field(ge=0, le=1_000_000_000, allow_inf_nan=False)]


class Supply(BaseModel):
    """Total commun à tous les consommateurs de la ressource, avant priorité."""

    item: Id
    unit: Literal["item", "mB"]
    per_min: Rate
    priority_per_min: Rate = 0
    buffer: int = Field(default=0, ge=0, le=10**12)
    external: bool = Field(
        default=False,
        description="Simuler cet intrant livré de l'extérieur à la limite indiquée, sans ses producteurs.",
    )


class Production(Located):
    item: Id | None = None
    quantity: Count = 1
    target_per_min: float | None = Field(default=None, ge=0.001, le=10_000_000, allow_inf_nan=False)
    horizon_minutes: int | None = Field(default=None, ge=1, le=1440)
    supplies: list[Supply] = Field(default_factory=list, max_length=32)
    max_eut: int | None = Field(default=None, ge=0, le=10**12)
    max_additions: int = Field(default=64, ge=0, le=256)
    stock_only: bool = False
    keep_tier: bool = True
    avoid_dimension: Id | None = None
    use_target: bool = False


class Transport(Located):
    kind: Literal["item", "fluid"] = "item"
    item: Id | None = None
    depth: int = Field(default=48, ge=1, le=128)


class Mining(Page):
    item: Term = ""
    intent: Literal["mine", "obtain"] = "mine"


class Balance(BaseModel):
    unit: Literal["item", "mB"]
    usable: int = Field(ge=0, le=10**12)
    received_per_min: Rate
    consumed_per_min: Rate
    capacity: int | None = Field(default=None, ge=0, le=10**12)


class History(Located):
    mode: Literal["position", "shortages", "yesterday", "validation", "buffers"] = "position"
    seconds: int = Field(default=60, ge=1, le=3600)
    item: Id | None = None
    simulation: Balance | None = None


class Audit(Page):
    iv_target: Id | None = None
    actions: int = Field(default=3, ge=1, le=10)


TOOLS = {
    "game_status": (
        Page,
        "Connexion, versions, erreurs de collecte, cible et face.",
    ),
    "machines": (
        Machines,
        "Inspecter le bloc visé, colonne, groupe, voisins, arrêts. En détail, peinture et Distinct des bus et hatches. item = résultat attendu pour diagnostiquer une recette.",
    ),
    "stock": (
        Stock,
        "Stock par ID, #tag ou position. Sources, disponibilité et évolution.",
    ),
    "recipes": (
        Recipes,
        "Rechercher un objet, #tag ou ID EMI. Comparer durées, énergie, machines, rendements et besoins pour quantity.",
    ),
    "power": (
        Power,
        "Tracer le réseau EU par position, diodes, pertes et branches. Simuler charges EU/t, démarrage simultané ou changement d’ampères.",
    ),
    "patterns": (
        Patterns,
        "AE2. diagnosis explique un autocraft bloqué (item final, position du CPU ou component), ses trajets et tendances. networks liste les grilles, ports leurs faces et filtres (grid, position ou item). jobs liste les CPU, coverage les écarts, specific les cartes à NBT sans le contenu des tags, analysis les recettes, variants les alternatives.",
    ),
    "multiblocks": (
        Structures,
        "Contrôleurs, hatches, coils, Cleanroom, maintenance et overclock. En détail, couleurs, Distinct et groupes d’entrées et sorties. Simuler un remplacement de hatches.",
    ),
    "transport": (
        Transport,
        "Simuler le trajet objet ou fluide depuis position ou cible. Faces, filtres, sorties et transformations possibles.",
    ),
    "production": (
        Production,
        "Quantité par ID EMI ou poste. Comparer les ajouts pour target_per_min à 20 TPS, apports et contraintes explicités.",
    ),
    "mining": (
        Mining,
        "Trouver les filons GregTech mémorisés dans la dimension active par matériau anglais, triés par état et distance.",
    ),
    "audit": (
        Audit,
        "Optimiser la base. Trois actions prioritaires si justifiées, preuves et contrôles. IV en détail. iv_target facultatif pour une machine gtceu:iv_*.",
    ),
    "history": (
        History,
        "Position sur 1 à 3600 s, mode shortages pour pénuries à 15/30/60 min ou yesterday pour comparer à hier, validation pour les écarts mesurés, buffers avec item pour les tampons. Simulation séparée.",
    ),
}


def parse(name, arguments):
    if name not in TOOLS or not isinstance(arguments, dict):
        raise ValueError("Outil inconnu.")
    raw = json.dumps(arguments, allow_nan=False)
    if len(raw) > 24000:
        raise ValueError("Requête trop grande.")
    q = TOOLS[name][0].model_validate_json(raw, strict=True, extra="forbid")
    if name == "production":
        if not (q.item or q.position or q.use_target) or q.position and q.use_target:
            raise ValueError("Indiquer un produit ou un poste.")
        if q.target_per_min is not None and "quantity" in arguments:
            raise ValueError("Quantité et cadence sont des objectifs distincts.")
        if q.target_per_min is None and (
            q.supplies
            or q.stock_only
            or q.max_eut is not None
            or q.avoid_dimension
            or "max_additions" in arguments
            or "keep_tier" in arguments
        ):
            raise ValueError("Les contraintes demandent une cadence cible.")
        if len({s.item for s in q.supplies}) != len(q.supplies):
            raise ValueError("Une enveloppe commune par ressource.")
    if name == "history" and q.mode == "buffers":
        if not q.item or q.simulation:
            raise ValueError("ID requis pour comparer les tampons.")
        if "seconds" not in arguments:
            q.seconds = 600
    elif name == "history" and q.mode != "position":
        if (
            (q.position and q.mode != "validation")
            or q.simulation
            or (q.mode == "yesterday" and (q.item or q.seconds != 60))
            or (q.mode == "shortages" and not 6 <= q.seconds <= 60)
        ):
            raise ValueError("Mode global incompatible avec ce filtre ou cette durée.")
    if name == "history" and q.simulation:
        b = q.simulation
        if q.position or "seconds" in arguments or b.capacity is not None and b.usable > b.capacity:
            raise ValueError("Bilan incompatible avec la fenêtre ou la capacité.")
    if (
        name == "audit"
        and q.iv_target
        and (
            q.detail != "detailed"
            or not q.iv_target.startswith("gtceu:iv_")
            or q.iv_target == "gtceu:iv_"
        )
    ):
        raise ValueError("ID GregTech IV et détail requis.")
    if name == "patterns":
        if q.mode != "diagnosis" and q.component is not None:
            raise ValueError("Composant réservé au mode diagnosis.")
        if q.mode not in ("diagnosis", "ports", "specific") and q.position is not None:
            raise ValueError(
                "Position réservée au CPU de diagnosis ou au bloc de ports ou specific."
            )
        if q.mode not in ("networks", "ports", "specific") and q.grid is not None:
            raise ValueError("Indice de grille réservé aux modes networks, ports et specific.")
        if q.mode == "variants" and not q.item:
            raise ValueError("Indiquer une sortie AE2 pour ses variantes.")
        if q.mode in ("coverage", "networks") and q.item:
            raise ValueError("Ce mode concerne tous les objets.")
        if "quantity" in arguments and (not q.item or q.mode != "analysis"):
            raise ValueError("Indiquer une sortie AE2 en mode analysis.")
    return q


def schema(model):
    data = model.model_json_schema()

    def compact(node):
        if isinstance(node, dict):
            node.pop("title", None)
            if node.get("type") == "object":
                node["additionalProperties"] = False
            for value in node.values():
                compact(value)
        if isinstance(node, list):
            for value in node:
                compact(value)

    compact(data)
    return data


OUTPUT = {
    "type": "object",
    "required": [
        "status",
        "summary",
        "observations",
        "diagnosis",
        "limitations",
        "sources",
        "total",
        "returned",
        "truncated",
        "next_cursor",
    ],
    "properties": {
        "status": {"type": "string"},
        "summary": {"type": "string"},
        "observations": {"type": "array"},
        "sources": {"type": "array"},
        "diagnosis": {"type": "array"},
        "limitations": {"type": "array"},
        "total": {"type": "integer"},
        "returned": {"type": "integer"},
        "truncated": {"type": "boolean"},
        "next_cursor": {"type": ["string", "null"]},
    },
}
