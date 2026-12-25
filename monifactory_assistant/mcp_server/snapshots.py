"""Lectures cohérentes du pont. Aucune commande, attestation active ou restauration."""

from __future__ import annotations

import hashlib
import math
import stat
import time
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

from monifactory_assistant.game.inventory import personal_inventory, recent_state
from monifactory_assistant.game.world import scan_read_masks
from monifactory_assistant.game.world_scope import WorldRouting, scope_file, scope_folder
from monifactory_assistant.paths import ROOT
from monifactory_assistant.production.acquisition import active_scope, capture_stamp, read_capture
from monifactory_assistant.production.knowledge import SourceSnapshot, build_knowledge

from .pattern_coverage import grid_limit_reached, grid_selection, provider_masks
from .recipes import RecipeIndex, identifier, number, position

# Limites de fraîcheur de l'observation, indépendantes de la date de modification du fichier.
WINDOW = {
    "etat": 5000,
    "inventaire_joueur": 2500,
    "monde": 15000,
    "base": 240000,
    "patterns_me": 360000,
    "filons_mod": 0,
}
HISTORIES = {"stockage", "monde_memoire"}
MAX_ROWS = {
    "machines": 4000,
    "tuyaux": 30000,
    "blocs": 18000,
    "patterns": 12000,
    "providers": 4096,
    "reseaux": 128,
    "gisements": 12000,
    "autres": 16000,
    "me": 16000,
}


class Unavailable(ValueError):
    """Message prédéfini, jamais fourni par le serveur de jeu."""


class Replaced(Unavailable):
    """Un export a changé pendant une analyse. La portée doit rester identique."""


def now_ms():
    return time.time_ns() // 1_000_000


def digest(value):
    return hashlib.sha256(str(value).encode()).hexdigest()[:24]


def ordinary(path: Path):
    info = path.lstat()
    if (
        not stat.S_ISREG(info.st_mode)
        or info.st_nlink != 1
        or getattr(info, "st_file_attributes", 0) & 0x400
    ):
        raise Unavailable("Fichier lié ou irrégulier refusé.")


def _check_data(data):
    for k, n in MAX_ROWS.items():
        if k in data and (not isinstance(data[k], list) or len(data[k]) > n):
            raise Unavailable("Structure ou volume non pris en charge.")


class Reader:
    """Cache par instance et par révision. Un propriétaire séquentiel par processus."""

    def __init__(self, directory: Path, root: Path = ROOT):
        self.directory = directory.absolute()
        self.root = root
        self.cache = {}
        self.index = None
        self.view_key = None
        self.knowledge = None

    def guard(self):
        for p in (self.directory, self.directory.parent):
            if p.is_symlink() or p.exists() and getattr(p.lstat(), "st_file_attributes", 0) & 0x400:
                raise Unavailable("Répertoire de données lié refusé.")

    def read(self, name, scope=None):
        folder = self.directory
        if name in HISTORIES:
            folder = scope_folder(self.root if name == "monde_memoire" else folder, scope.world)
        path = scope_file(folder, name + ".json")
        ordinary(path)
        key = (path, capture_stamp(path))
        if self.cache.get(name, (None,))[0] != key:
            data, stamp = read_capture(path, 16 * 1024**2)
            if stamp != key[1]:
                raise Unavailable("Fichier modifié pendant la capture.")
            _check_data(data)
            self.cache[name] = (key, data)
        return self.cache[name][1], key[1]

    def identity(self):
        self.guard()
        if not (self.directory / "identite_monde.json").exists():
            return None
        ordinary(self.directory / "identite_monde.json")
        routing = WorldRouting(self.directory, self.root)
        scope = active_scope(SimpleNamespace(dir=self.directory, routing=routing))
        return (scope, routing.mode) if scope else None

    def catalog(self):
        self.guard()
        if self.index is None or not self.index.valid():
            self.index = None
            self.index = RecipeIndex(self.directory)
        return self.index


@dataclass
class Source:
    name: str
    status: str
    observed_ms: int | None
    age_ms: int | None
    revision: str
    coverage: dict


class Snapshot:
    def __init__(self, reader: Reader):
        self.reader = reader
        self.sources: dict[str, Source] = {}
        self.frames: dict[str, dict] = {}
        self.observed_files = {}
        self.limits = []
        self.conflicts = []
        self.revoked = False
        self.skew_ms = None
        self._surveys = None
        self.scope = None
        self.mode = None
        self.key = None
        self._catalog = None
        self.now = now_ms()
        self.state = {}
        try:
            active = reader.identity()
            if active:
                self.scope, self.mode = active
                state = self.get("etat")
                if (
                    state
                    and isinstance(state.get("joueur"), str)
                    and state["joueur"]
                    and recent_state(state, self.now)
                ):
                    self.state = state
                    self.key = digest((reader.directory, self.scope, state["joueur"]))
                    return
        except (ValueError, OSError, RecursionError, TypeError):
            pass
        self.scope = None
        self.limits.append("Aucune identité Forge et trame joueur actives concordantes.")

    def verify(self):
        if self._catalog and not self._catalog.valid():
            raise Unavailable("Catalogue modifié pendant le calcul.")
        if self.scope:
            active = self.reader.identity()
            state, stamp = self.reader.read("etat")
            if (
                active != (self.scope, self.mode)
                or not self.scope.accepts(state)
                or state.get("dimension") != self.scope.dimension
                or state.get("joueur") != self.state.get("joueur")
                or not recent_state(state, now_ms())
            ):
                raise Unavailable(
                    "Monde, session, joueur ou dimension modifiés. Relancer la lecture."
                )
            current = now_ms()
            if digest(stamp) != self.sources["etat"].revision:
                # La même connexion ne suffit pas si le viseur, la poche ou le menu a changé.
                for field in (
                    "x",
                    "y",
                    "z",
                    "cible",
                    "ecran",
                    "inventaire",
                    "en_main",
                    "machine_ouverte",
                    "coffre_ouvert",
                    "version_script",
                    "version_mod",
                    "versions_chargees",
                ):
                    if self.state.get(field) != state.get(field):
                        raise Replaced("État du joueur remplacé pendant le calcul.")
            for name, src in self.sources.items():
                if name in WINDOW and WINDOW[name] and src.status in ("RECENT", "LIVE"):
                    timestamps = [src.observed_ms, src.coverage.get("received_ms")]
                    if any(t and current - t >= WINDOW[name] for t in timestamps):
                        raise Replaced("Observation périmée pendant le calcul.")
            for path, stamp in self.observed_files.values():
                if capture_stamp(scope_file(path.parent, path.name)) != stamp:
                    raise Replaced("Observation remplacée pendant le calcul. Relancer la lecture.")

    def catalog(self):
        if self._catalog is None:
            try:
                index = self.reader.catalog()
            except (OSError, ValueError, TypeError, KeyError, RecursionError) as error:
                self.sources["recipes"] = Source(
                    "recettes_info.json", "UNKNOWN", None, None, "", {}
                )
                raise Unavailable(
                    "Catalogue EMI absent ou incomplet. Attendre la fin de l’export."
                ) from error
            self.now = now_ms()
            t = index.timestamp
            self.sources["recipes"] = Source(
                "recettes_info.json",
                "HISTORICAL",
                t,
                self.now - t if t and t <= self.now else None,
                digest(index.stamps),
                {**index.coverage(), "scope": "EMI local"},
            )
            self._catalog = index
        return self._catalog

    def get(self, name):
        if name in self.frames:
            return self.frames[name]
        self.frames[name] = {}
        if not self.scope or name in HISTORIES and self.mode != "isolated":
            return {}
        try:
            if name in ("monde", "base", "patterns_me"):
                # Même absente ou périmée, une sonde peut publier un refus avant le rendu.
                try:
                    path = scope_file(self.reader.directory, name + ".json")
                    self.observed_files[name] = (path, capture_stamp(path))
                except (OSError, ValueError):
                    if name != "patterns_me":
                        self.revoked = True
                    raise
            data, stamp = self.reader.read(name, self.scope)
            self.now = now_ms()
            history = name in HISTORIES
            if not history and (
                not self.scope.accepts(data)
                or data.get("dimension", self.scope.dimension) != self.scope.dimension
            ):
                if "monde_actif" in data:
                    self.conflicts.append(
                        name + " hors du monde, de la connexion ou de la dimension."
                    )
                raise Unavailable("Identité absente ou incompatible.")
            t = number(data.get("t"))
            historical = history or name == "filons_mod"
            age = self.now - t if t else None
            receipt = number(data.get("recu"))
            coverage = {}
            if name in ("base", "patterns_me", "monde"):
                if data.get("droits_indisponibles") is not False and name == "monde":
                    self.revoked = True
                    raise Unavailable("Droits de lecture non confirmés.")
                if name == "patterns_me":
                    if provider_masks(data) is None:
                        raise Unavailable("Protections signalées, vue détaillée écartée.")
                elif (
                    data.get("droits_indisponibles")
                    or data.get("masques")
                    or data.get("blocs_masques")
                ):
                    self.revoked = True
                    raise Unavailable("Protections signalées, vue détaillée écartée.")
            if not historical and (
                age is None or age < -1500 or "recu" in data and (not receipt or receipt > self.now)
            ):
                raise Unavailable("Horloge ou réception invalide ou décalée.")
            # KubeJS peut écrire les millisecondes avec « .0 ». Garder la même
            # unité entière que SQLite sans arrondir ni modifier le cache du lecteur.
            if t is not None and type(data["t"]) is float:
                data = {**data, "t": t}
            if receipt:
                coverage["received_ms"] = receipt
            if (
                name in ("base", "patterns_me", "monde")
                and isinstance(data.get("joueur"), str)
                and data["joueur"] != self.state.get("joueur")
            ):
                self.conflicts.append(name + " attribué à un autre joueur.")
                raise Unavailable("Joueur différent.")
            if name in ("base", "patterns_me", "monde"):
                coverage.update(
                    {
                        k: len(data[k]) if isinstance(data[k], list) and k != "zone" else data[k]
                        for k in (
                            "zone",
                            "chunks",
                            "chunks_complets",
                            "non_charges",
                            "incomplets",
                            "tronque",
                            "stock_partiel",
                            "masques",
                        )
                        if k in data
                    }
                )
                if any(
                    coverage.get(k)
                    for k in ("non_charges", "incomplets", "stock_partiel", "tronque")
                ):
                    self.limits.append(name + " incomplet ou tronqué, aucune absence déduite.")
                if data.get("erreurs"):
                    self.limits.append(name + " signale des erreurs de collecte.")
                if name == "monde":
                    scan_read_masks(data, self.scope.dimension, data["zone"])
                    if not isinstance(data.get("blocs"), list):
                        raise Unavailable("Blocs non publiés.")
                if name == "base":
                    if data.get("v") != 1:
                        raise Unavailable("Schéma de base inconnu.")
                    _validate_base(data)
                    coverage["machines"] = len(data["machines"])
                    if data.get("debut"):
                        coverage["start_ms"] = number(data["debut"])
            status = (
                "HISTORICAL"
                if historical
                or age >= WINDOW[name]
                or receipt
                and self.now - receipt >= WINDOW[name]
                else (
                    "LIVE"
                    if name in ("etat", "inventaire_joueur", "monde") and age >= 0
                    else "RECENT"
                )
            )
            if historical:
                coverage["export_ms"] = t
            self.sources[name] = Source(
                name + ".json",
                status,
                None if historical else t,
                None if historical else max(0, age),
                digest(stamp),
                coverage,
            )
            if status == "HISTORICAL" and not historical:
                raise Unavailable("Relevé périmé, exclu de l'analyse courante.")
            if name == "patterns_me" and data.get("masques"):
                self.limits.append(
                    f"{int(data['masques'])} provider(s) exclus par le serveur. "
                    "Comptes limités aux providers et CPU visibles. Stock ME non exploité."
                )
            if name == "patterns_me" and grid_limit_reached(data):
                self.limits.append(
                    (
                        "Plus de 64 grilles ME accessibles. Seules les 64 plus grandes sont retenues. "
                        if data.get("version_serveur") == 21
                        else "Plafond de 16 grilles ME atteint. D’autres réseaux peuvent exister. "
                        if data.get("version_serveur") == 20
                        else "Le serveur ne publie que les quatre plus grandes grilles ME. "
                    )
                    + "Le suivi porte uniquement sur les CPU visibles."
                )
            if (
                name == "inventaire_joueur"
                and personal_inventory(self.state, data, self.now) is self.state
            ):
                raise Unavailable("Inventaire non synchronisé ou autre joueur.")
            if name != "etat":
                self.observed_files[name] = self.reader.cache[name][0]
            self.frames[name] = data
        except (
            ValueError,
            OSError,
            KeyError,
            TypeError,
            AttributeError,
            RecursionError,
            OverflowError,
        ) as error:
            reason = (
                str(error) if isinstance(error, Unavailable) else "Absent, illisible ou invalide."
            )
            self.limits.append(f"{name}.json — {reason}")
            if name not in self.sources or self.sources[name].status != "HISTORICAL":
                self.sources[name] = Source(name + ".json", "UNKNOWN", None, None, "", {})
        return self.frames[name]

    def surveys(self):
        # Un refus du serveur de proximité révoque aussi les anciennes vues de la base.
        if self._surveys is not None:
            return self._surveys
        world = self.get("monde")
        if not self.scope:
            return {}, {}
        base = {} if self.revoked else self.get("base")
        if self.revoked:
            self.limits.append("Accès révoqué ou incertain. Vues de base et ME suspendues.")
            return {}, {}
        if world:
            local = {
                tuple(p): b
                for b in world["blocs"]
                if isinstance(b, dict) and (p := position(b.get("p"))) and identifier(b.get("b"))
            }
            if len(local) != len(world["blocs"]):
                self.conflicts.append("Blocs de proximité invalides ou dupliqués.")
                self.sources["monde"].status = "CONFLICT"
                self._surveys = {}, {}
                return self._surveys
            for m in base.get("machines", []):
                other = local.get(tuple(m["p"]))
                if other and (
                    other["b"] != m["b"]
                    or (
                        isinstance(other.get("m"), dict)
                        and other["m"].get("machine_epoch")
                        and m.get("machine_epoch")
                        and other["m"]["machine_epoch"] != m["machine_epoch"]
                    )
                ):
                    self.conflicts.append(
                        "Bloc remplacé entre monde et base. Graphe de base écarté."
                    )
                    self.sources["base"].status = "CONFLICT"
                    base = {}
                    break
        self._surveys = world, base
        return self._surveys

    def port_details(self):
        from .ports import details

        return details(self)

    def me(self):
        self.surveys()
        if self.revoked:
            return {}
        survey = self.get("patterns_me")
        # Le stock global et les quantités d'entrée des patterns proviennent du même
        # cache AE2. Si un groupe manque de preuve on ne diffuse aucun de ces comptes.
        if survey and (
            not grid_selection(survey)
            or any(
                not isinstance(g, dict) or g.get("node_authorized") is not True
                for g in survey["reseaux"]
            )
        ):
            self.limits.append(
                "ME sans preuve d’accès au nœud local ou sélection de grilles incohérente. Relevé écarté."
            )
            self.sources["patterns_me"].status = "UNKNOWN"
            return {}
        return survey

    def knowledge(self, history=False):
        names = ["etat", "inventaire_joueur"]
        world, _ = self.surveys()
        if world:
            names.append("monde")
        if history and self.mode == "isolated" and world:
            names.extend(sorted(HISTORIES))
        for name in names:
            self.get(name)
        key = (self.key, tuple((n, self.sources[n].revision) for n in names if self.frames[n]))
        if key != self.reader.view_key:
            inputs = []
            for n in names:
                if data := self.frames[n]:
                    src = self.sources[n]
                    receipt = src.coverage.get("received_ms") or src.observed_ms
                    inputs.append(
                        SourceSnapshot(
                            src.name,
                            data,
                            world=self.scope.world if n in HISTORIES else None,
                            received_at_ms=receipt,
                        )
                    )
            self.reader.knowledge = build_knowledge(self.scope, self.now, inputs)
            self.reader.view_key = key
        return self.reader.knowledge

    def time_check(self):
        dates = [
            s.coverage.get("received_ms", s.observed_ms)
            for s in self.sources.values()
            if s.observed_ms and s.status in ("LIVE", "RECENT")
        ]
        if len(dates) > 1:
            self.skew_ms = max(dates) - min(dates)
        if self.skew_ms and self.skew_ms > 15000:
            self.limits.append("Relevés décalés de plus de 15 s. Aucun bilan simultané attesté.")


def _validate_base(data):
    seen = set()

    def check_sample(value):
        if value is not None and (not number(value) or not 0 <= data["t"] - value <= 65000):
            raise Unavailable("Échantillon hors de la période du relevé.")

    check_sample(data.get("debut"))
    for machine in data["machines"]:
        pos = position(machine["p"])
        if not pos or tuple(pos) in seen or not identifier(machine["b"]) or "anc" in machine:
            raise Unavailable("Position machine invalide, historique ou dupliquée.")
        seen.add(tuple(pos))
        check_sample(machine.get("sample_ms"))
    for row in data.get("tuyaux", []):
        if (
            not isinstance(row, list)
            or len(row) < 5
            or not position(row[:3])
            or tuple(row[:3]) in seen
            or number(row[4], 64) > 63
            or len(row) > 5
            and row[5] is not None
            and number(row[5], 64) > 63
            or number(row[3], 99999) >= len(data.get("types_tuyaux", []))
        ):
            raise Unavailable("Tronçon invalide.")
        seen.add(tuple(row[:3]))
        if len(row) > 9:
            check_sample(row[9])
    for key in ("debut", "t"):
        if key in data and (not number(data[key]) or not math.isfinite(data[key])):
            raise Unavailable("Date invalide.")
