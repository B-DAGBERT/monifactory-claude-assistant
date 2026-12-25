"""Dispatch pur, vérification de portée en sortie, références de preuve et budgets."""

from __future__ import annotations

import json
import math
import re
import sqlite3
from copy import copy
from dataclasses import asdict

from . import (
    capacity,
    chains,
    crafting_status,
    forecast,
    inspection,
    job_diagnosis,
    jobs,
    me_ports,
    multiblocks,
    patterns,
    ports,
    power,
    recipes,
    specific_patterns,
    stock,
    transport,
)
from .history import History
from .line_graph import infer_product
from .snapshots import Reader, Replaced, Snapshot, Unavailable, digest

SIZES = {"summary": 6000, "normal": 14500, "detailed": 32000}
CALCULATED = {"power", "recipes", "production", "transport"}


def encode(data):
    return json.dumps(
        data, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":")
    ).encode()


def _clean(value, cuts, depth=0):
    """Refuser NBT, caractères de contrôle et contenus non bornés. Ne jamais rendre un fichier."""
    if depth > 10:
        cuts.add("Profondeur")
        return None
    if isinstance(value, str):
        if len(value) > 400:
            cuts.add("Texte")
        return re.sub(r"[\x00-\x1f\u202a-\u202e\u2066-\u2069]", " ", value[:400])
    if isinstance(value, dict):
        if len(value) > 80:
            cuts.add("Champs")
        return {
            str(k)[:192]: _clean(v, cuts, depth + 1)
            for k, v in list(value.items())[:80]
            if str(k).lower()
            not in (
                "nbt",
                "tag_data",
                "pages",
                "text",
                "lore",
                "customname",
                "joueur",
                "token",
                "password",
            )
        }
    if isinstance(value, (list, tuple)):
        if len(value) > 40:
            cuts.add("Listes imbriquées")
        return [_clean(v, cuts, depth + 1) for v in value[:40]]
    if value is None or type(value) in (bool, int) or type(value) is float and math.isfinite(value):
        return value
    return None


def error(message):
    return {
        "status": "UNKNOWN",
        "summary": message,
        "observations": [],
        "diagnosis": [],
        "limitations": [message],
        "sources": [],
        "total": 0,
        "returned": 0,
        "truncated": False,
        "next_cursor": None,
    }


def envelope(name, q, s, report, estimated):
    s.time_check()
    rows = report.pop("observations", [])
    summary = report.pop("summary")
    diag = report.pop("diagnosis", [])
    for finding in diag:
        finding.setdefault("priority", "P2" if finding.get("confidence") == "observed" else "INFO")
    limits = list(dict.fromkeys([*s.limits, *report.pop("limitations", [])]))
    states = {src.status for src in s.sources.values()}
    s.conflicts.extend(v for v in limits if v.startswith("CONFLICT"))
    if s.conflicts:
        status = "CONFLICT"
    elif name == "mining" and not rows and report.get("first_check") == "stock":
        status = "PARTIAL"
    elif not rows and not (
        s.scope
        and (
            name == "audit"
            and "states" in report
            or name == "machines"
            and report.get("coverage_count")
            or name == "patterns"
            and (
                report.get("pattern_coverage", {}).get("complete")
                or getattr(q, "mode", None) in ("jobs", "diagnosis")
                and not getattr(q, "component", None)
                and report.get("job_tracking", {}).get("cpu_coverage_complete")
            )
        )
    ):
        status = "UNKNOWN"
    elif name == "game_status" and s.scope and not limits:
        status = "LIVE"
    elif name == "history" and getattr(q, "simulation", None):
        status = "ESTIMATED"
    elif name in ("history", "mining"):
        status = "HISTORICAL"
    elif estimated:
        status = "ESTIMATED"
    elif limits:
        status = "PARTIAL"
    else:
        status = "RECENT" if "RECENT" in states else "LIVE"
    # La pagination dépend du contenu et des paramètres, jamais d'un chemin fourni par le client.
    content = (
        s.key,
        name,
        q.model_dump(exclude={"cursor", "limit", "expected_proof"}),
        digest(encode(rows)),
        digest(encode((diag, report))),
    )
    sources = tuple((k, v.revision, v.status) for k, v in sorted(s.sources.items()) if k != "etat")
    signature = digest((*content, sources))
    if q.expected_proof and q.expected_proof != signature:
        raise Unavailable("Les observations ont changé depuis cette preuve.")
    cursor_signature = signature
    if (
        name == "patterns"
        and not s.conflicts
        and s.frames.get("monde")
        and s.frames.get("patterns_me")
    ):
        # Le voisinage contrôle les droits à chaque page, mais ne fournit pas les cartes.
        # Sa seule rotation ne doit pas rendre un grand réseau impossible à parcourir.
        # La preuve explicite reste liée à toutes les révisions, y compris le voisinage.
        cursor_signature = digest(
            (
                *content,
                tuple(src for src in sources if src[0] != "monde"),
                s.frames["monde"].get("v"),
            )
        )
    start = 0
    if q.cursor:
        expected, offset = q.cursor.split(":")
        start = int(offset)
        if expected != cursor_signature or not 0 < start < len(rows):
            raise Unavailable("Page périmée ou incorrecte. Recommencer sans cursor.")
    cuts = set()
    out = _clean(
        {
            "status": status,
            "summary": summary,
            "analysis": "ESTIMATED" if estimated else "OBSERVATION",
            "scope": {
                "world": digest(s.scope.world),
                "dimension": s.scope.dimension,
                "connection": s.key,
            }
            if s.scope
            else None,
            "sources": [asdict(v) for v in s.sources.values()],
            "source_skew_ms": s.skew_ms,
            "diagnosis": diag[: 5 if q.detail == "summary" else 10],
            "conflicts": s.conflicts[:5],
            "limitations": limits[:16],
            "total": len(rows),
            "proof": signature,
            **report,
        },
        cuts,
    )
    if len(out["diagnosis"]) < len(diag):
        cuts.add("Diagnostics")
    if len(limits) > 16:
        cuts.add("Limites")
    budget = SIZES[q.detail]
    # Préserver le verdict et les hypothèses avant de réserver la place des lignes paginées.
    for key in ("simulation", "production_graph", "interventions", "autocraft", "start_comparison"):
        value = out.get(key)
        if isinstance(value, list):
            while len(value) > 1 and len(encode(value)) > budget * 0.32:
                value.pop()
                cuts.add("Détails")
        if not isinstance(value, dict) or len(encode(value)) < budget * 0.32:
            continue
        if key == "simulation" and isinstance(value.get("cost"), dict):
            cost = value["cost"]
            for name in ("steps", "materials", "unconfirmed"):
                if len(cost.get(name, [])) > 4:
                    cost.setdefault(name + "_count", len(cost[name]))
                    cost[name] = cost[name][:4]
                    cuts.add("Coûts")
            for field in (
                "all_inputs_per_min",
                "changes",
                "startup",
                "limits_per_min",
                "requirements_per_min",
                "extra_per_min",
                "limits_before",
                "next_limits",
            ):
                if len(encode(value)) > budget * 0.36 and field in value:
                    value.pop(field)
                    cuts.add("Dimensionnement")
            if len(encode(value)) > budget * 0.36:
                value["cost"] = {
                    k: cost.get(k) for k in ("partial", "unconfirmed_count", "steps_count")
                }
                cuts.add("Coûts")
        if key == "production_graph":
            for field in ("links", "buffers", "stages", "consumers"):
                if len(encode(value)) > budget * 0.32 and field in value:
                    value.pop(field)
                    cuts.add("Graphe")
    if len(encode(out)) > budget * 0.65:
        for key in sorted(
            report,
            key=lambda k: (
                k
                not in (
                    "interventions",
                    "simulation",
                    "autocraft",
                    "progression_iv",
                    "production_graph",
                    "start_comparison",
                ),
                len(encode(out.get(k))),
            ),
            reverse=True,
        ):
            if len(encode(out)) <= budget * 0.65:
                break
            if len(encode(out.get(key))) > 240 and key not in (
                "waiting_outputs",
                "pattern_coverage",
                "job_tracking",
                "autocraft",
                "compatibility",
                "iv_project",
                "readiness",
                "simulation",
                "interventions",
                "start_comparison",
            ):
                out.pop(key, None)
                cuts.add("Détails")
        while out["diagnosis"] and len(encode(out)) > budget * 0.72:
            out["diagnosis"].pop()
            cuts.add("Diagnostics")
    for action in out.get("interventions", []):
        if action.get("proof_index", -1) >= len(out["diagnosis"]):
            action["proof_index"] = None
    remaining = budget - len(encode(out)) - 320
    page = []
    for row in rows[start : start + q.limit]:
        rec = _clean(row, cuts)
        if name in ("machines", "multiblocks") and q.detail == "detailed":
            ports.add_ages(rec, s.now)
        width = len(encode(rec)) + 1
        if (
            name == "patterns"
            and not page
            and width > remaining
            and rec.get("routes", {}).get("providers")
        ):
            # Le détail de chaque bus dispose de sa propre pagination via le mode ports.
            for provider in rec["routes"]["providers"]:
                if port := provider.get("me_port"):
                    port.pop("other_buses", None)
                    interface = port.get("interface", {})
                    for bus in interface.get("storage_buses", ()):
                        bus.pop("inputs", None)
                        bus.pop("config", None)
                    port["details_omitted"] = True
            width = len(encode(rec)) + 1
            if width > remaining:
                for provider in rec["routes"]["providers"]:
                    if port := provider.get("me_port"):
                        port.pop("inputs", None)
                        port.get("interface", {}).pop("storage_buses", None)
                width = len(encode(rec)) + 1
            cuts.add("Trajets ME condensés, lire les faces en mode ports")
        if width > remaining:
            if page:
                break
            rec = {
                k: rec[k]
                for k in (
                    "position",
                    "item",
                    "machine",
                    "block",
                    "recipe",
                    "output",
                    "type",
                    "state",
                    "step",
                    "provider_index",
                    "definition_index",
                    "input_index",
                    "option_count",
                    "offset",
                    "occurrences",
                    "gap",
                    "reason_counts",
                )
                if k in rec
            }
            rec["omitted"] = "Ligne volumineuse. Préciser le filtre ou demander detailed."
            width = len(encode(rec)) + 1
            cuts.add("Ligne")
        page.append(rec)
        remaining -= width
    offset = start + len(page)
    if cuts:
        out["limitations"].append(", ".join(sorted(cuts)) + " — contenu limité.")
    out.update(
        observations=page,
        returned=len(page),
        truncated=bool(cuts) or offset < len(rows),
        next_cursor=cursor_signature + ":" + str(offset) if offset < len(rows) else None,
    )
    if len(encode(out)) > budget:
        raise Unavailable("Enveloppe trop grande. Préciser la demande ou choisir detailed.")
    return out


class Service:
    def __init__(self, reader: Reader, history=True):
        self.reader = reader
        self.history = History(reader.directory, reader.root) if history else None

    def close(self):
        if self.history:
            self.history.close()

    def call(self, name, q):
        # Sur un réseau vide ou inaccessible, éviter de construire tout l'index EMI.
        # Si la construction est nécessaire, reprendre les droits après le chargement.
        s = None
        prepare_patterns = (
            name == "patterns"
            and getattr(q, "mode", "analysis") == "analysis"
            and (self.reader.index is None or not self.reader.index.valid())
        )
        if prepare_patterns:
            s = Snapshot(self.reader)
            prepare_patterns = bool(s.scope and s.me().get("patterns"))
        if (
            name in ("recipes", "production")
            or prepare_patterns
            or name == "audit"
            and q.detail == "detailed"
            or name in ("transport", "machines")
            and q.item
            or name == "stock"
            and (q.item or "").startswith("#")
        ):
            # L'index de l'instance n'a pas besoin de l'identité de la partie. Charger
            # la génération lente avant de capturer les trames à durée de vie courte.
            try:
                self.reader.catalog()
            except (OSError, ValueError, TypeError, KeyError, RecursionError):
                # La capture qualifie l'absence de source. Les CPU et providers
                # autorisés restent consultables pendant l'export des recettes.
                pass
            s = None
        if s is None:
            s = Snapshot(self.reader)
        if self.history and s.scope:
            self.history.start()
        standalone = (
            name == "history"
            and getattr(q, "simulation", None)
            or (
                name == "multiblocks"
                and q.position is None
                and q.simulation
                and q.simulation.compare_cleanroom
            )
        )
        if not s.scope and name not in ("game_status", "recipes", "production") and not standalone:
            return envelope(name, q, s, {"summary": "Pas de session active vérifiée."}, False)
        try:
            report = self._run(name, q, s)
        except Unavailable as exc:
            s.limits.append(str(exc))
            report = {"summary": str(exc)}
        result = envelope(
            name, q, s, report, name in CALCULATED or bool(getattr(q, "simulation", None))
        )
        try:
            s.verify()
        except Replaced:
            # Un export périodique peut avoir changé pendant l'indexation EMI à froid.
            # Recalculer une fois avec le cache seulement au sein de la même connexion.
            newer = Snapshot(self.reader)
            if newer.key != s.key:
                raise
            report = self._run(name, q, newer)
            result = envelope(
                name, q, newer, report, name in CALCULATED or bool(getattr(q, "simulation", None))
            )
            newer.verify()
        return result

    def _run(self, name, q, s):
        if name == "game_status":
            return inspection.player(s)
        if name == "stock":
            report = stock.query(s, q.item, q.position, q.source, q.quantity)
            if self.history and q.detail == "detailed" and q.source in ("all", "container"):
                locations = {
                    tuple(r["position"])
                    for r in report["observations"]
                    if r.get("source") == "container" and not r.get("ineligible")
                }
                if len(locations) == 1:
                    try:
                        location = locations.pop()
                        trend = self.history.query(s, location, 300, "normal")
                        report["recent_changes"] = [
                            dict(r, position=location)
                            for r in trend["stock_changes"]
                            if not q.item or q.item == r["item"]
                        ]
                        report["limitations"].extend(trend["limitations"])
                    except (Unavailable, OSError, sqlite3.Error):
                        s.limits.append("Historique de stock indisponible.")
            return report
        if name == "machines":
            report = inspection.machines(
                s, q.mode, q.position, q.search, q.radius, q.item, q.detail
            )
            if (
                self.history
                and q.mode == "target"
                and report.get("observations")
                and q.detail != "summary"
            ):
                try:
                    timeline = self.history.query(s, tuple(report["center"]), 300, "normal")
                    report["recent_activity"] = {
                        kind: {
                            k: v
                            for k, v in values.items()
                            if k
                            in (
                                "stops_seen",
                                "working_samples",
                                "samples",
                                "unobserved_ms",
                                "estimated_wait_ms",
                                "falling_while_working",
                            )
                        }
                        for kind, values in timeline["periods"].items()
                    }
                    if any(
                        values["stops_seen"] > 1 for values in report["recent_activity"].values()
                    ):
                        report["diagnosis"].append(
                            {
                                "cause": "Arrêts répétés sur cinq minutes",
                                "priority": "P2",
                                "confidence": "observed",
                                "evidence": [report["center"], report["recent_activity"]],
                                "correction": "Comparer les motifs natifs et les variations du stock avec history.",
                            }
                        )
                except (Unavailable, OSError, sqlite3.Error):
                    s.limits.append("Historique de la machine indisponible.")
            return report
        if name == "audit":
            risks = None
            if self.history:
                try:
                    risks = self.history.overview(s, "shortages")
                except (Unavailable, OSError, sqlite3.Error):
                    s.limits.append("Historique local indisponible pour les pénuries.")
            return inspection.audit(
                s, q.detail, getattr(q, "actions", 3), risks, getattr(q, "iv_target", None)
            )
        if name == "mining":
            return inspection.veins(s, q.item, getattr(q, "intent", "mine"))
        if name in ("transport", "history"):
            if name == "history" and getattr(q, "simulation", None):
                return forecast.simulate(q.item, q.simulation)
            pos = q.position or tuple((inspection.target(s) or {}).get("position", ()))
            if name == "history":
                if self.history is None:
                    raise Unavailable("Historique désactivé.")
                try:
                    if getattr(q, "mode", None) == "buffers":
                        return self.history.balances(s, q.item, q.seconds, q.position)
                    if getattr(q, "mode", None) in ("shortages", "yesterday", "validation"):
                        return self.history.overview(s, q.mode, q.seconds, q.item, q.position)
                    if not pos:
                        raise Unavailable("Une position ou une cible réelle est nécessaire.")
                    return self.history.query(s, pos, q.seconds, q.detail, q.item)
                except (sqlite3.Error, OSError) as exc:
                    # Un autre client peut encore préparer le schéma SQLite à l’ouverture.
                    raise Unavailable(
                        "Historique local indisponible ou en cours d’initialisation."
                    ) from exc
            if not pos:
                raise Unavailable("Une position ou une cible réelle est nécessaire.")
            index = s.catalog() if q.item else None
            return transport.query(s.surveys()[1], pos, q.kind, q.item, q.depth, q.detail, index)
        if name in ("power", "multiblocks"):
            base = s.surveys()[1]
            if not base and not (
                name == "multiblocks" and q.simulation and q.simulation.compare_cleanroom
            ):
                return {"summary": "Relevé de base indisponible pour cette session."}
            try:
                if name == "power":
                    return power.query(base, q.position, q.detail, q.simulation)
                return multiblocks.query(
                    base,
                    q.position,
                    q.detail,
                    q.simulation,
                    ports=s.port_details() if q.detail == "detailed" else None,
                )
            except power.RunningLoad as exc:
                return {"summary": str(exc), "limitations": [str(exc)]}
        if name in ("recipes", "production", "patterns"):
            base = s.surveys()[1]
            if name == "patterns":
                data = s.me()
                mode = getattr(q, "mode", "analysis")
                survey = None
                if mode == "coverage":
                    return patterns.coverage(data, q.detail)
                if mode == "variants":
                    return patterns.variants(data, q.item)
                if mode in ("jobs", "diagnosis", "networks", "ports", "specific"):
                    if mode != "jobs":
                        version = data.get("version_serveur")
                        if version and any(
                            v is not None and v != version
                            for v in (s.surveys()[0].get("v"), base.get("version_serveur"))
                        ):
                            s.conflicts.append(
                                "Versions serveur différentes entre ME et les machines."
                            )
                        if s.conflicts:
                            return {
                                "summary": "Relevés incompatibles. Attendre une nouvelle mesure."
                            }
                    if mode == "specific":
                        return specific_patterns.query(
                            data, patterns.survey_of(data, validate_counts=False), q
                        )
                    survey = patterns.survey_of(data)
                    if mode in ("networks", "ports"):
                        return me_ports.query(data, survey, q)
                    if not survey:
                        return patterns.query(None, data, q.item, base, q.detail)
                    by_grid = patterns._by_grid(survey)
                    status, limits = patterns._cpu_status(
                        data, q.item, by_grid, limit=jobs.MAX_CPUS
                    )
                    if mode == "diagnosis":
                        component = getattr(q, "component", None)
                        status["crafting_cpus"] = [
                            cpu
                            for cpu in status["crafting_cpus"]
                            if (q.position is None or tuple(cpu["position"]) == q.position)
                            and (
                                not component
                                or any(
                                    r["item"] == component
                                    for r in crafting_status.components(cpu.get("job", {}))
                                )
                            )
                        ]
                    report = {**status, "limitations": limits, "diagnosis": []}
                else:
                    try:
                        index = s.catalog() if data.get("patterns") else None
                    except Unavailable as exc:
                        s.limits.append(str(exc))
                        index = None
                    report = patterns.query(
                        index, data, q.item, base, q.detail, getattr(q, "quantity", 1)
                    )
                if self.history:
                    try:
                        self.history.compare_jobs(s, report)
                    except (Unavailable, OSError, sqlite3.Error):
                        s.limits.append("Historique CPU indisponible.")
                jobs.annotate_jobs(report, data, survey)
                if mode == "diagnosis":
                    return job_diagnosis.diagnose(s, survey, report, by_grid, q, self.history)
                crafting_status.compact(report)
                return jobs.only(report) if mode == "jobs" else report
            index = s.catalog()
            available = stock.indicative(s, index)
            if name == "recipes":
                return recipes.query(index, q.item, q.quantity, q.sort, available, base, q.detail)
            request = copy(q)
            if getattr(q, "use_target", False):
                hit = inspection.target(s)
                if not hit:
                    raise Unavailable("Aucune cible de production confirmée.")
                request.position = tuple(hit["position"])
            if not q.item:
                request.item = infer_product(index, base, request.position)
                if not request.item:
                    raise Unavailable("Sortie absente ou multiple. Préciser item et le poste.")
            report = chains.query(
                index, request.item, q.quantity, available, base, q.detail, s.me()
            )
            if base:
                report.update(capacity.analyse(index, base, available, request, s.scope.dimension))
                if (
                    self.history
                    and q.detail == "detailed"
                    and not getattr(q, "target_per_min", None)
                ):
                    try:
                        changes = self.history.balances(s, request.item, 600)
                        if changes["observations"]:
                            report["buffer_changes"] = {
                                "window": changes["window"],
                                "seen": len(changes["observations"]),
                                "examples": changes["observations"][:4],
                            }
                            if changes.get("flow"):
                                report["buffer_changes"]["flow"] = changes["flow"]
                            report["limitations"].extend(changes["limitations"])
                    except (Unavailable, OSError, sqlite3.Error):
                        s.limits.append("Historique des tampons indisponible.")
                scenario = report.get("simulation")
                if scenario:
                    line = report.get("installed_line")
                    if line and scenario.get("single_power") == "limited":
                        # Le plafond matière V2 ignore la branche commune contrôlée en V3.
                        line["nominal_extra_station_gain_per_min"] = line[
                            "extra_station_gain_per_min"
                        ]
                        line["extra_station_gain_per_min"] = None
                        for diagnosis in report["diagnosis"]:
                            if "gain_per_min" in diagnosis:
                                diagnosis.update(
                                    cause="Marge électrique insuffisante pour un poste supplémentaire",
                                    gain_per_min=None,
                                    correction="Vérifier la branche et les charges simultanées avant tout achat.",
                                )
                    result = scenario.get("after_per_min")
                    # Les listes détaillées peuvent être retirées du résumé pour
                    # respecter le budget. Conserver l'hypothèse avec la cadence.
                    external = report["production_graph"].get("external_inputs")
                    hypothesis = ""
                    if external:
                        scenario["external_supply_count"] = len(external)
                        hypothesis = "Sous apport externe hypothétique, producteurs amont exclus. "
                    report["summary"] = (
                        hypothesis
                        + f"{request.item} · cible {q.target_per_min:g}/min. "
                        + (
                            f"Plafond conditionnel {scenario['before_per_min']:g} → {result:g}/min, "
                            f"{scenario['additions']} ajout(s)."
                            if result is not None
                            else "Cadence non validée. Vérifier la chaîne et la branche électrique."
                        )
                    )
                    report["limitations"].append(
                        "Même tier et mêmes cycles. Hors concurrence non chiffrée, pose et transport. "
                        "La cadence remplace la cible du plan unitaire pour le dimensionnement."
                    )
                    if not report["observations"] and result is not None:
                        report["observations"] = [
                            {"item": request.item, "basis": "simulation", "per_min": result}
                        ]
                    if q.detail == "detailed" and "cost" in scenario:
                        costs = scenario["cost"]
                        for field in ("unconfirmed", "materials", "steps"):
                            entries = costs.get(field, [])
                            if len(entries) > 8:
                                report["observations"].extend(
                                    dict(row, basis="investment_" + field) for row in entries
                                )
                                costs[field] = entries[:8]
                                costs["details_in_observations"] = True
            elif getattr(q, "target_per_min", None):
                report["simulation"] = {
                    "status": "missing_survey",
                    "target_met": None,
                    "feasible_confirmed": False,
                }
                report["summary"] = "Relevé de base absent. Catalogue seul, cadence inconnue."
            return report
        raise Unavailable("Outil inconnu.")
