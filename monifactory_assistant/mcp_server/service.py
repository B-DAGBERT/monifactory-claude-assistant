"""Dispatch pur, vérification de portée en sortie, références de preuve et budgets."""

from __future__ import annotations

import json
import math
import re
import sqlite3
from dataclasses import asdict

from . import chains, inspection, multiblocks, patterns, power, recipes, stock, transport
from .history import History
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
    elif not rows and not (
        s.scope
        and (
            name == "audit"
            and "states" in report
            or name == "machines"
            and report.get("coverage_count")
        )
    ):
        status = "UNKNOWN"
    elif name == "game_status" and s.scope and not limits:
        status = "LIVE"
    elif name in ("history", "mining"):
        status = "HISTORICAL"
    elif estimated:
        status = "ESTIMATED"
    elif limits:
        status = "PARTIAL"
    else:
        status = "RECENT" if "RECENT" in states else "LIVE"
    # La pagination dépend du contenu et des paramètres, jamais d'un chemin fourni par le client.
    signature = digest(
        (
            s.key,
            name,
            q.model_dump(exclude={"cursor", "limit", "expected_proof"}),
            digest(encode(rows)),
            digest(encode((diag, report)))
            if name in ("audit", "power", "stock", "patterns", "production", "game_status")
            else None,
        )
    )
    if q.expected_proof and q.expected_proof != signature:
        raise Unavailable("Les observations ont changé depuis cette preuve.")
    start = 0
    if q.cursor:
        expected, offset = q.cursor.split(":")
        start = int(offset)
        if expected != signature or not 0 < start < len(rows):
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
    if len(encode(out)) > budget * 0.65:
        for key in sorted(report, key=lambda k: len(encode(out.get(k))), reverse=True):
            if len(encode(out)) <= budget * 0.65:
                break
            if len(encode(out.get(key))) > 240 and key not in ("waiting_outputs", "compatibility"):
                out.pop(key, None)
                cuts.add("Détails")
        while out["diagnosis"] and len(encode(out)) > budget * 0.72:
            out["diagnosis"].pop()
            cuts.add("Diagnostics")
    remaining = budget - len(encode(out)) - 320
    page = []
    for row in rows[start : start + q.limit]:
        rec = _clean(row, cuts)
        width = len(encode(rec)) + 1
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
        next_cursor=signature + ":" + str(offset) if offset < len(rows) else None,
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
        if (
            name in ("recipes", "production", "patterns")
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
        s = Snapshot(self.reader)
        if self.history and s.scope:
            self.history.start()
        standalone = (
            name == "multiblocks"
            and q.position is None
            and q.simulation
            and q.simulation.compare_cleanroom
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
            return inspection.audit(s, q.detail)
        if name == "mining":
            return inspection.veins(s, q.item)
        if name in ("transport", "history"):
            pos = q.position or tuple((inspection.target(s) or {}).get("position", ()))
            if not pos:
                raise Unavailable("Une position ou une cible réelle est nécessaire.")
            if name == "history":
                if self.history is None:
                    raise Unavailable("Historique désactivé.")
                return self.history.query(s, pos, q.seconds, q.detail)
            index = s.catalog() if q.item else None
            return transport.query(s.surveys()[1], pos, q.kind, q.item, q.depth, q.detail, index)
        if name in ("power", "multiblocks"):
            base = s.surveys()[1]
            if not base and not (
                name == "multiblocks" and q.simulation and q.simulation.compare_cleanroom
            ):
                return {"summary": "Relevé de base indisponible pour cette session."}
            return (power if name == "power" else multiblocks).query(
                base, q.position, q.detail, q.simulation
            )
        if name in ("recipes", "production", "patterns"):
            base = s.surveys()[1]
            if name == "patterns":
                try:
                    index = s.catalog()
                except Unavailable as exc:
                    s.limits.append(str(exc))
                    index = None
                report = patterns.query(index, s.me(), q.item, base, q.detail)
                if self.history:
                    try:
                        self.history.compare_jobs(s, report)
                    except (Unavailable, OSError, sqlite3.Error):
                        s.limits.append("Historique CPU indisponible.")
                return report
            index = s.catalog()
            available = stock.indicative(s, index)
            if name == "recipes":
                return recipes.query(index, q.item, q.quantity, q.sort, available, base, q.detail)
            return chains.query(index, q.item, q.quantity, available, base, q.detail, s.me())
        raise Unavailable("Outil inconnu.")
