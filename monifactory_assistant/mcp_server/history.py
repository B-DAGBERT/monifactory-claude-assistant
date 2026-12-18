"""Historique par session. Un verrou système élit le seul collecteur de l'instance."""

from __future__ import annotations

import json
import logging
import os
import sqlite3
import threading
from contextlib import closing, contextmanager
from pathlib import Path

from monifactory_assistant.game.world_scope import scope_file

from .reasons import signal
from .recipes import identifier, number, position
from .snapshots import Reader, Snapshot, Source, Unavailable, digest, now_ms, ordinary
from .trends import changes as stock_changes
from .trends import summarize

HOUR = 3_600_000
MAX_BYTES = 24 * 1024**2
MAX_FRAME = 1024**2


@contextmanager
def leader(path):
    if path.exists():
        ordinary(path)
    with path.open("a+b") as lock:
        try:
            if os.name == "nt":
                import msvcrt

                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            yield False
        else:
            yield True


def _sample(m):
    """Liste fermée. Aucun nom personnalisé, motif d'attente libre, joueur ou NBT."""
    row = {}
    if m.get("s") in ("IDLE", "WORKING", "SUSPEND", "WAITING"):
        row["state"] = m["s"]
    if m.get("r") or m.get("reason_key"):
        row["reason"] = signal(m)
    for k in (
        "pr",
        "du",
        "ci",
        "amps",
        "in_per_sec",
        "out_per_sec",
        "maintenance",
        "f",
        "sample_ms",
    ):
        if (n := number(m.get(k))) is not None:
            row[k] = n
    if isinstance(m.get("en"), list) and len(m["en"]) >= 2:
        row["stored_eu"] = number(m["en"][0])
        row["capacity_eu"] = number(m["en"][1])
    if m.get("fa") in ("north", "south", "west", "east", "up", "down"):
        row["front"] = m["fa"]
    if m.get("on") in (0, 1):
        row["enabled"] = bool(m["on"])
    rc = m.get("rc")
    if isinstance(rc, dict) and identifier(rc.get("id")):
        row.update(last_recipe=rc["id"], recipe_eut=number(rc.get("eu")))
    for field in ("ei", "fi", "eo", "fo"):
        if isinstance(m.get(field), list):
            row[field] = [
                [p[0], number(p[1])]
                for p in m[field][:4]
                if isinstance(p, list) and len(p) > 1 and identifier(p[0])
            ]
    return row


def _stores(s):
    if s.revoked or not s.frames.get("monde") or s.frames["monde"].get("tronque"):
        return {}
    return {
        row.position: row.value
        for row in s.knowledge().stock_observations()
        if row.kind == "storage" and row.position is not None
    }


def _pack(data, kind, stores=None):
    rows = []
    for block in data["machines" if kind == "base" else "blocs"]:
        m = block if kind == "base" else block.get("m")
        if not m or not identifier(block.get("b")) or not position(block.get("p")):
            continue
        row = _sample(m)
        if row:
            rows.append([position(block["p"]), block["b"], row])
    for pos, value in (stores or {}).items():
        items = {
            k: n
            for k, n in list(value["items"].items())[:32]
            if identifier(k) and number(n) is not None
        }
        if items and identifier(value.get("block")):
            rows.append([pos, value["block"], {"stock": items}])
    return json.dumps(rows, separators=(",", ":"), allow_nan=False).encode()


class History:
    def __init__(self, directory: Path, root: Path):
        self.reader = Reader(directory, root)
        self.folder = root / ".runtime" / "mcp" / ("samples-" + digest(directory))
        self.path = self.folder / "history.sqlite"
        self.stop = threading.Event()
        self.thread = None
        self.last = {}

    def start(self):
        if self.thread is None:
            self.thread = threading.Thread(target=self._loop, daemon=True, name="mcp-releves")
            self.thread.start()

    def close(self):
        self.stop.set()
        if self.thread:
            self.thread.join(timeout=3)

    def guard(self):
        for p in (self.folder, self.folder.parent, self.folder.parent.parent):
            if p.is_symlink():
                raise Unavailable("Répertoire technique lié.")
        for suffix in ("", "-journal", "-wal", "-shm"):
            path = scope_file(self.folder, self.path.name + suffix)
            if path.exists():
                ordinary(path)

    def _loop(self):
        while not self.stop.is_set():
            try:
                self.guard()
                self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
                with leader(scope_file(self.folder, "collector.lock")) as elected:
                    if elected:
                        with closing(sqlite3.connect(self.path, timeout=0.5)) as db:
                            self.prepare(db)
                            while not self.stop.is_set():
                                try:
                                    self.capture(db)
                                except (
                                    Unavailable,
                                    OSError,
                                    ValueError,
                                    TypeError,
                                    KeyError,
                                    RecursionError,
                                ):
                                    pass
                                self.stop.wait(2)
            except (OSError, ValueError, sqlite3.Error):
                logging.warning("Historique local indisponible.")
            self.stop.wait(10)

    @staticmethod
    def prepare(db):
        with db:
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA max_page_count=8192")
            db.execute(
                "CREATE TABLE IF NOT EXISTS frames (scope TEXT, kind TEXT, t INTEGER, payload BLOB, PRIMARY KEY(scope,kind,t))"
            )
            db.execute("DELETE FROM frames WHERE t<?", (now_ms() - HOUR,))

    def capture(self, db):
        s = Snapshot(self.reader)
        if not s.scope:
            return
        world, base = s.surveys()
        if s.revoked:
            return
        records = []
        for kind, data in (("monde", world), ("base", base)):
            if not data or data.get("tronque"):
                continue
            key = (s.key, int(data["t"]))
            if self.last.get(kind) == key:
                continue
            raw = _pack(data, kind, _stores(s) if kind == "monde" else None)
            if 2 < len(raw) <= MAX_FRAME:
                records.append((s.key, kind, key[1], raw))
        # Garder uniquement la projection fermée des CPU autorisés, jamais la grille ni ses stocks.
        me = s.me()
        if (
            me
            and not (me.get("tronque") or me.get("erreurs"))
            and self.last.get("cpu") != (s.key, int(me["t"]))
        ):
            from .patterns import _cpu_status

            status, _ = _cpu_status(me, None, {})
            if status["crafting_cpus"] and not status["cpus_truncated"]:
                records.append(
                    (
                        s.key,
                        "cpu",
                        int(me["t"]),
                        json.dumps(status["crafting_cpus"], separators=(",", ":")).encode(),
                    )
                )
        if s.revoked:
            return
        if not records:
            return
        s.verify()
        with db:
            db.executemany("INSERT OR IGNORE INTO frames VALUES (?,?,?,?)", records)
            db.execute("DELETE FROM frames WHERE t<?", (s.now - HOUR,))
            db.execute(
                """DELETE FROM frames WHERE rowid IN (SELECT id FROM (
                SELECT rowid AS id, SUM(length(payload)) OVER (ORDER BY t DESC,rowid DESC) AS bytes
                FROM frames) WHERE bytes>?)""",
                (MAX_BYTES,),
            )
        for key, kind, t, _ in records:
            self.last[kind] = (key, t)

    def compare_jobs(self, s, report):
        cpus = report.get("crafting_cpus")
        if not cpus:
            return
        me = s.me()
        if not me or me.get("tronque") or me.get("erreurs"):
            return
        self.guard()
        if not self.path.exists():
            return
        with closing(sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True, timeout=0.4)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            previous = db.execute(
                "SELECT payload FROM frames WHERE scope=? AND kind='cpu' AND t>=? AND t<? ORDER BY t DESC LIMIT 1",
                (s.key, s.now - HOUR, int(me["t"])),
            ).fetchone()
        if not previous or len(previous[0]) > MAX_FRAME:
            return
        rows = json.loads(previous[0])
        for cpu in cpus:
            for old in rows:
                if old["position"] != cpu["position"] or old["grid"] != cpu["grid"]:
                    continue
                if not all(r.get("active") and r.get("busy") and r.get("job") for r in (old, cpu)):
                    continue
                a, b = old["job"], cpu["job"]
                if not all(
                    a.get(k) is not None and a[k] == b.get(k) for k in ("item", "total", "amount")
                ):
                    continue
                if not all(
                    number(job.get(k)) is not None
                    for job in (a, b)
                    for k in ("progress", "elapsed_ms")
                ):
                    continue
                span = cpu["sample_ms"] - old["sample_ms"]
                if (
                    not 0 < span <= 360000
                    or b["elapsed_ms"] <= a["elapsed_ms"]
                    or b["progress"] < a["progress"]
                ):
                    continue
                moved = b["progress"] - a["progress"]
                cpu["trend"] = {
                    "status": "advanced" if moved else "unchanged_samples",
                    "span_ms": span,
                    "progress_delta": moved,
                    "same_job_confirmed": None,
                }
                if not moved and span >= 60000 and b["progress"] < b["total"]:
                    report["diagnosis"].append(
                        {
                            "cause": "Progression CPU identique sur deux relevés",
                            "priority": "P2",
                            "confidence": "possible",
                            "evidence": [cpu["position"], b["item"], span],
                            "correction": "Contrôler les entrées, la machine desservie et le retour du produit.",
                            "risk": "Deux tâches successives peuvent viser le même produit. Éviter de relancer en double.",
                        }
                    )
                break

    def query(self, s, location, seconds, detail):
        world, base = s.surveys()
        visible = {}
        for b in [*world.get("blocs", []), *base.get("machines", [])]:
            if position(b.get("p")) == list(location) and identifier(b.get("b")):
                if location in visible and visible[location] != b["b"]:
                    raise Unavailable("Bloc contradictoire à cette position.")
                visible[location] = b["b"]
        if s.revoked or location not in visible:
            raise Unavailable("Bloc non visible dans la portée actuelle.")
        stores = (
            _stores(s)
            if any(b.get("p") == list(location) and "o" in b for b in world.get("blocs", []))
            else {}
        )
        self.guard()
        if not self.path.exists():
            raise Unavailable("Historique en attente de sa première capture.")
        rows = []
        with closing(sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True, timeout=0.4)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            frames = db.execute(
                "SELECT kind,t,payload FROM frames WHERE scope=? AND kind IN ('base','monde') AND t BETWEEN ? AND ? ORDER BY t DESC,kind LIMIT 2000",
                (s.key, s.now - seconds * 1000, s.now),
            )
            for kind, t, payload in frames:
                if len(payload) > MAX_FRAME:
                    continue
                for pos, block, values in json.loads(payload):
                    if tuple(pos) == location and block == visible[location]:
                        if "stock" in values and location not in stores:
                            break
                        date = values.pop("sample_ms", t)
                        if not s.now - seconds * 1000 <= date <= s.now:
                            break
                        if detail != "detailed":
                            for k in ("ei", "eo", "fi", "fo"):
                                values.pop(k, None)
                        rows.append({"observed_ms": date, "source": kind, **values})
                        break
        rows.sort(key=lambda r: r["observed_ms"], reverse=True)
        dates = [r["observed_ms"] for r in rows]
        transitions = []
        for kind in ("base", "monde"):
            stream = [r for r in reversed(rows) if r["source"] == kind]
            for a, b in zip(stream, stream[1:]):
                changes = [
                    k
                    for k in (
                        "state",
                        "last_recipe",
                        "reason",
                        "amps",
                        "ci",
                        "front",
                        "enabled",
                        "capacity_eu",
                    )
                    if k in a and k in b and a[k] != b[k]
                ]
                if changes:
                    transitions.append(
                        {"between": [a["observed_ms"], b["observed_ms"]], "changed": changes}
                    )
        if dates:
            s.sources["history"] = Source(
                "history.sqlite",
                "HISTORICAL",
                dates[0],
                s.now - dates[0],
                digest(dates),
                {
                    "first_ms": dates[-1],
                    "max_gap_ms": max((a - b for a, b in zip(dates, dates[1:])), default=None),
                },
            )
        profiles = summarize(rows, s.now, seconds)
        changes_by_item = stock_changes(rows)
        if detail != "detailed":
            for row in rows:
                row.pop("stock", None)
        return {
            "periods": profiles,
            "stock_changes": changes_by_item,
            "summary": f"{len(rows)} mesures observées sur la fenêtre demandée de {seconds} s.",
            "observations": rows,
            "transitions": transitions[-8:],
            "transition_count": len(transitions),
            "limitations": [
                "Mesures ponctuelles par source. Durées entre états identiques estimées si écart ≤ 7,5 s. Aucune durée continue prouvée. Variations nettes par emplacement, autonomie conditionnelle à la même baisse, sans preuve de consommation."
            ],
        }
