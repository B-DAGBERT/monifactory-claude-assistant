"""Lecture et mise en forme des observations jointes à une question."""

import re
import time
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace

from monifactory_assistant.game.base import (
    TARGET_MS,
    BaseSnapshot,
    describe_chain,
    find_items,
    live_state,
    machine_count,
    overview,
    target_text,
    world_machines_text,
)
from monifactory_assistant.game.context import (
    QuestionContext,
    describe_state,
    describe_storage,
    question_context,
)
from monifactory_assistant.game.craft_tree import describe_trees, possessions_from, wants_tree
from monifactory_assistant.game.patterns import describe_patterns, wants_patterns
from monifactory_assistant.game.recipes import RecipeIndex
from monifactory_assistant.game.storage import Storage
from monifactory_assistant.game.veins import describe_veins
from monifactory_assistant.game.world import (
    World,
    describe_machines,
    describe_players,
    describe_world,
)

# Mots d’une question sur l’état du moment : seuls ceux-là joignent l’état des machines.
DIAGNOSTIC_WORDS = frozenset(
    {
        "arret",
        "arrete",
        "arretee",
        "arretees",
        "arretes",
        "bloque",
        "bloquee",
        "bloquees",
        "bloques",
        "coince",
        "coincee",
        "coincees",
        "coinces",
        "panne",
        "marche",
        "marchent",
        "fonctionne",
        "fonctionnent",
        "tourne",
        "tournent",
        "etat",
        "vide",
        "vides",
        "plein",
        "pleine",
        "pleins",
        "pleines",
        "actuellement",
        "maintenant",
        "moment",
        "attente",
        "attend",
        "attendent",
        "erreur",
    }
)
ORE_WORDS = frozenset(
    {"filon", "filons", "minerai", "minerais", "ore", "ores", "vein", "veins", "gisement"}
)
ORE_WORDS |= {"gisements", "miner", "minage", "prospection", "trouver"}
# « ça », « cette machine », « ici » : la question désigne le bloc regardé.
DEICTIC_WORDS = frozenset(
    {"ca", "cette", "cet", "ce", "ici", "celle", "celui", "ligne", "chaine", "setup"}
)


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
    # Patterns AE2 relevés (patterns_me.json, sinon la dernière copie de ce monde).
    read_patterns: Callable[[], dict | None] = field(default=lambda: None)
    # Base complète relevée par le serveur (base.json et sa copie du monde) ; absente hors du jeu.
    read_base: Callable[[], BaseSnapshot | None] = field(default=lambda: None)
    # Notes durables de l’IA (memoire_ia.json), déjà mises en texte.
    read_memory: Callable[[], str] = field(default=lambda: "")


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


def base_context(sources, question, words, diagnostic):
    """Toute la base : liste complète, chaînes des produits cités, bloc regardé, état si demandé."""
    snapshot = sources.read_base()
    game = sources.read_game() or {}
    if snapshot is None or not snapshot.models:
        # Pas encore de relevé complet : la mémoire des relevés autour du joueur, en entier.
        world = sources.read_world()
        known = world_machines_text(world, game.get("dimension"))
        storage = sources.read_storage()
        try:
            seen = {
                (m.get("x"), m.get("y"), m.get("z"), m.get("dimension")) for m in world.machines()
            }
        except (AttributeError, TypeError):
            seen = set()
        # Les machines ouvertes déjà listées par la mémoire du monde ne sont pas répétées.
        opened = [
            m
            for m in getattr(storage, "machines", ()) or ()
            if (m.get("x"), m.get("y"), m.get("z"), m.get("dimension")) not in seen
        ]
        parts = [known]
        if opened or not known:
            parts.append(describe_machines(SimpleNamespace(machines=opened), limit=150))
        if diagnostic:
            parts.append(describe_world(world, players=False))
        return "\n".join(p for p in parts if p)
    models = snapshot.models
    # La base où se trouve le joueur, puis toute autre base d’au moins 10 machines.
    shown = [m for i, m in enumerate(models) if i == 0 or machine_count(m) >= 10]
    parts = [overview(model) for model in shown]
    for other in models:
        if other not in shown:
            parts.append(
                f"Autre relevé en {other.dimension} : {machine_count(other)} machines "
                "(détail dans base.txt)."
            )
    if snapshot.text_path is not None:
        parts.append(
            f"Détail complet de la base dans {snapshot.text_path} : une ligne par machine (position, "
            "installation, recette exacte, débits à plein régime, liaisons, état au relevé), le bilan "
            "matière de toute la base, ses lignes et les chaînes de ses produits finis. Cherche dedans "
            "(Grep) avant d’affirmer qu’une machine ou une recette manque."
        )
    chained = {}
    for model in models:
        for item in find_items(model, question) if isinstance(question, str) else []:
            if item in chained:
                continue
            chain = describe_chain(model, item)
            if chain:
                parts.append(chain)
                chained[item] = model
    here = models[0] if models[0].dimension == game.get("dimension") else None
    # Le bloc regardé ne vaut que pour un relevé demandé à l’ouverture récente du menu.
    recent = here is not None and here.age_ms <= TARGET_MS
    target = here.survey.get("cible") if recent else None
    position = tuple(target) if isinstance(target, list) and len(target) == 3 else None
    deictic = bool(DEICTIC_WORDS & set(words))
    if here is not None:
        text = target_text(here, position, detailed=deictic)
        if text:
            parts.append(text)
    if diagnostic:
        for model in shown:
            positions = None
            owner = model.owner.get(position) if model is here and position is not None else None
            line = model.line_of.get(owner) if owner is not None else None
            if deictic and line:
                positions = {m.position for m in model.lines[line - 1]}
            elif any(m is model for m in chained.values()):
                positions = set()
                for item, chain_model in chained.items():
                    if chain_model is not model:
                        continue
                    for producer in model.producers.get(item, ()):
                        positions.add(producer.position)
                        for needed in producer.inputs:
                            positions |= {m.position for m in model.producers.get(needed, ())}
            state = live_state(model, positions)
            if state:
                parts.append(state)
    return "\n".join(p for p in parts if p)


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
    words = _words(question) if isinstance(question, str) else []
    # « contexte complet » joint tout, comme une question sans texte.
    expanded = question is None or "contexte complet" in " ".join(words)
    diagnostic = expanded or bool(DIAGNOSTIC_WORDS & set(words))
    parts = []
    hint = sources.read_world_hint()
    if hint is not None:
        parts.append(hint)
    memory = sources.read_memory()
    if memory:
        parts.append(memory)
    if sources.read_game():
        parts.append(describe_state(sources.read_game(), items=selection.items))
    if with_storage:
        if selection.profile != "reglage":
            parts.append(describe_storage(sources.read_storage(), items=selection.items))
            base = base_context(sources, question, words, diagnostic)
            if base:
                parts.append(base)
            if expanded or ORE_WORDS & set(words) or wants_tree(words):
                parts.append(describe_veins(sources.read_veins(), sources.read_game()))
        players = describe_players(sources.read_world())
        if players:
            parts.append(players)
        if selection.profile != "reglage":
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
                "(base.txt, stockage.txt, inventaire_joueur.json). "
                "Ne conclus pas qu'un objet absent de cet extrait n'existe pas. "
                "Ajoute « contexte complet » dans une question pour joindre le contexte étendu à ce tour."
            )
    if with_storage and not selection.focused and diagnostic:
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
