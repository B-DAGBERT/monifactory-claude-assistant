"""Lecture et mise en forme des observations jointes à une question."""

import re
import time
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from monifactory_assistant.game.context import (
    QuestionContext,
    describe_state,
    describe_storage,
    question_context,
)
from monifactory_assistant.game.craft_tree import describe_trees, possessions_from, wants_tree
from monifactory_assistant.game.network import describe_network
from monifactory_assistant.game.patterns import describe_patterns, wants_patterns
from monifactory_assistant.game.recipes import RecipeIndex
from monifactory_assistant.game.storage import Storage
from monifactory_assistant.game.veins import describe_veins
from monifactory_assistant.game.world import World, describe_machines, describe_world


@dataclass(frozen=True)
class QuestionContextSources:
    """Les lectures sont différées jusqu'à la section qui les utilise."""

    read_recipe_index: Callable[[], RecipeIndex]
    read_world_hint: Callable[[], str | None]
    read_game: Callable[[], dict | None]
    read_storage: Callable[[], Storage]
    read_veins: Callable[[], list[dict]]
    read_world: Callable[[], World]
    read_journal: Callable[[int], str]
    read_places: Callable[[], dict[str, dict]]
    read_guide: Callable[[], dict | None]
    read_removed_chests: Callable[[], list[tuple[float, dict, bool]]]
    # Réseau du bloc visé (reseau.json, déjà validé par le pont) ; absent hors du jeu.
    read_network: Callable[[], dict | None] = field(default=lambda: None)
    # Patterns AE2 relevés (patterns_me.json, sinon la dernière copie de ce monde).
    read_patterns: Callable[[], dict | None] = field(default=lambda: None)


def _words(question):
    normalized = "".join(
        c for c in unicodedata.normalize("NFKD", question.lower()) if not unicodedata.combining(c)
    )
    return re.findall(r"[a-z0-9]+", normalized)


def craft_trees(question, recipes, sources, skip=frozenset()):
    """Arbres complets des objets cités quand la question porte sur une fabrication."""
    if not isinstance(question, str) or recipes is None or not wants_tree(_words(question)):
        return ""
    items = [
        item
        for item in recipes.items_in(question, limit=3)
        if (recipes.by_output.get(item) or recipes.knows_item(item)) and item not in skip
    ]
    if not items:
        return ""
    possessions = possessions_from(
        sources.read_game(), sources.read_storage(), sources.read_world()
    )
    return describe_trees(items, recipes, possessions)


def pattern_check(question, recipes, sources):
    """Vérification des patterns AE2 quand la question en parle : (texte, objets couverts)."""
    if not isinstance(question, str) or recipes is None or not wants_patterns(_words(question)):
        return "", set()
    # « pattern provider » désigne le bloc, pas un objet dont vérifier la chaîne.
    items = [
        item
        for item in recipes.items_in(question, limit=3)
        if "pattern" not in item.partition(":")[2]
    ]
    possessions = possessions_from(
        sources.read_game(), sources.read_storage(), sources.read_world()
    )
    return describe_patterns(sources.read_patterns(), recipes, possessions, items)


def build_question_context(
    sources: QuestionContextSources,
    shot: Path | str | None,
    *,
    with_storage: bool,
    question: str | None,
) -> str:
    """Matérialise le texte au fil des lectures, sans retenir les observations mutables."""
    recipes = sources.read_recipe_index() if with_storage else None
    selection = (
        question_context(question, recipes)
        if with_storage and question is not None
        else QuestionContext()
    )
    parts = []
    hint = sources.read_world_hint()
    if hint is not None:
        parts.append(hint)
    if sources.read_game():
        parts.append(describe_state(sources.read_game(), items=selection.items))
    if with_storage:
        if selection.profile != "reglage":
            parts.append(describe_storage(sources.read_storage(), items=selection.items))
            prefix = "Machines ciblées. " if selection.machines is not None else ""
            parts.append(
                prefix + describe_machines(sources.read_storage(), machine_ids=selection.machines)
            )
            parts.append(describe_veins(sources.read_veins(), sources.read_game()))
        world = describe_world(sources.read_world(), machine_ids=selection.machines)
        if world:
            parts.append(world)
        if selection.profile != "reglage":
            network = describe_network(sources.read_network(), recipes)
            if network:
                parts.append(network)
            patterns, covered = pattern_check(question, recipes, sources)
            if patterns:
                parts.append(patterns)
            # Un objet déjà automatisé est suivi par la vérification de sa chaîne de patterns.
            trees = craft_trees(question, recipes, sources, skip=covered)
            if trees:
                parts.append(trees)
        if recipes.catalog is not None and selection.profile != "reglage":
            parts.append(recipes.catalog_context)
        if selection.focused:
            parts.append(
                "Contexte ciblé pour cette question ; les autres stocks et événements ne sont pas détaillés. "
                "Si une information manque, consulte les fichiers locaux en lecture seule "
                "(stockage.txt, inventaire_joueur.json). "
                "Ne conclus pas qu'un objet absent de cet extrait n'existe pas. "
                "Ajoute « contexte complet » dans une question pour joindre le contexte étendu à ce tour."
            )
    if with_storage and not selection.focused:
        journal = sources.read_journal(25)
        if journal:
            parts.append(journal)
    if sources.read_places() and selection.profile != "reglage":
        parts.append(
            "Lieux mémorisés : "
            + " ; ".join(
                f"{name} ({p['x']} {p['y']} {p['z']}, {p['dimension']})"
                for name, p in sources.read_places().items()
            )
        )
    if sources.read_guide():
        parts.append(f"Guidage en cours vers : {sources.read_guide()['label']}")
    removed = [
        f"{int(c['x'])} {int(c['y'])} {int(c['z'])} (il y a {int((time.time() - t) / 60)} min)"
        for t, c, broken in sources.read_removed_chests()
        if broken
    ]
    if removed:
        parts.append(
            "Coffres retirés automatiquement de la mémoire (cassés) : " + ", ".join(removed)
        )
    if shot:
        parts.append(
            f"Capture de mon écran : {shot} (lis-la avec view_image SEULEMENT si ma question porte sur ce que "
            "je vois : « ça », « ce bloc », « cet écran »… ; sinon ne l'ouvre pas, ça ralentit)"
        )
    return "\n".join(parts)
