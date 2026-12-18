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
    item: Id | None = None


class Production(Page):
    item: Id
    quantity: Count = 1


class Transport(Located):
    kind: Literal["item", "fluid"] = "item"
    item: Id | None = None
    depth: int = Field(default=48, ge=1, le=128)


class Mining(Page):
    item: Term = ""


class History(Located):
    seconds: int = Field(default=60, ge=1, le=3600)


TOOLS = {
    "game_status": (
        Page,
        "Connexion, versions, erreurs de collecte, cible et face.",
    ),
    "machines": (
        Machines,
        "Inspecter le bloc visé, colonne, groupe, voisins, arrêts. item = résultat attendu pour diagnostiquer une recette.",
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
        "Contrôler les patterns AE2, providers, machines cibles, doublons, CPU observés et dépendances par ID de sortie.",
    ),
    "multiblocks": (
        Structures,
        "Contrôleurs, hatches, coils, Cleanroom, maintenance et overclock. Simuler un remplacement de hatches.",
    ),
    "transport": (
        Transport,
        "Simuler le trajet objet ou fluide depuis position ou cible. Faces, filtres, sorties et transformations possibles.",
    ),
    "production": (
        Production,
        "Planifier une quantité par ID EMI, comparer aux derniers cycles installés, débits et goulots théoriques.",
    ),
    "mining": (
        Mining,
        "Trouver les filons GregTech mémorisés dans la dimension active par matériau anglais, triés par état et distance.",
    ),
    "audit": (
        Page,
        "Relevé global, priorités, stocks, arrêts groupés et risques électriques.",
    ),
    "history": (
        History,
        "États, arrêts, énergie et stocks par position, 1 à 3600 s. Intervalles et lacunes.",
    ),
}


def parse(name, arguments):
    if name not in TOOLS or not isinstance(arguments, dict):
        raise ValueError("Outil inconnu.")
    raw = json.dumps(arguments, allow_nan=False)
    if len(raw) > 24000:
        raise ValueError("Requête trop grande.")
    return TOOLS[name][0].model_validate_json(raw, strict=True, extra="forbid")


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
