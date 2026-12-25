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

from . import activity, buffers, job_ports, jobs
from .activity import MAX_FRAME
from .forecast import Watch, comparison, forecasts
from .reasons import signal
from .recipes import identifier, number, position
from .snapshots import Reader, Snapshot, Source, Unavailable, digest, now_ms, ordinary
from .trends import changes as stock_changes
from .trends import summarize

HOUR = 3_600_000
MAX_BYTES = 24 * 1024**2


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
        "machine_epoch",
        "active_ticks",
    ):
        if (n := number(m.get(k))) is not None:
            row[k] = n
    if type(m.get("f")) is bool:
        row["f"] = int(m["f"])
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
    if quantities := dict(buffers.fields(m)):
        row.update(quantities, buffer_schema=1)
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
        self.cpu_revision = None
        self._me_fingerprint = (None, None)
        self.next_activity = None
        self.watch = Watch()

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
            activity.prepare(db, now_ms())
            db.execute("DELETE FROM frames WHERE t<?", (now_ms() - HOUR,))

    def _cpu_sample_revision(self, s, me):
        # Sur macOS, ctime peut changer quelques secondes après la réception.
        # Snapshot a relu et contrôlé la source avec le timbre complet. Seul
        # l'historique peut reconnaître le même fichier et le même contenu.
        revision = s.sources["patterns_me"].revision
        if revision != self._me_fingerprint[0]:
            _, (inode, mtime, size, _) = s.observed_files["patterns_me"]
            self._me_fingerprint = (revision, digest((inode, mtime, size, me)))
        return self._me_fingerprint[1]

    def capture(self, db):
        s = Snapshot(self.reader)
        last_cpu = self.last.get("cpu")
        if last_cpu and (not s.scope or last_cpu[0] != s.key):
            with db:
                db.execute("DELETE FROM frames WHERE scope=? AND kind='cpu'", (last_cpu[0],))
            self.last.pop("cpu", None)
        if not s.scope:
            self.watch = Watch()
            self.next_activity = None
            self.last.clear()
            return
        world, base = s.surveys()
        if not world or world.get("erreurs") or world.get("tronque"):
            self.watch = Watch()
        if s.revoked:
            # La révocation est aussi une rupture de continuité pour un client ultérieur.
            with db:
                db.execute("DELETE FROM frames WHERE scope=?", (s.key,))
                db.execute("DELETE FROM activity WHERE owner=?", (activity.owner(s),))
            self.next_activity = None
            self.last.clear()
            return
        records = []
        stores = {}
        for kind, data in (("monde", world), ("base", base)):
            if not data:
                continue
            key = (s.key, int(data["t"]))
            if self.last.get(kind) == key:
                continue
            previous = self.last.get(kind)
            if previous and previous[0] == s.key and previous[1] > key[1]:
                continue
            if kind == "monde":
                stores = _stores(s)
            raw = _pack(data, kind, stores if kind == "monde" else None)
            if (
                len(raw) > MAX_FRAME
                or data.get("tronque")
                or (kind == "monde" and data.get("erreurs"))
            ):
                raw = b"[]"
                if kind == "monde":
                    stores = {}
            records.append((s.key, kind, key[1], raw))
        # Garder uniquement la projection fermée des CPU autorisés, jamais la grille ni ses stocks.
        me = s.me()
        if s.revoked:
            return
        revision = self._cpu_sample_revision(s, me) if me else None
        current = (s.key, me["t"]) if me else None
        unchanged = current and self.last.get("cpu") == current and revision == self.cpu_revision
        previous = self.last.get("cpu")
        if me and not unchanged:
            from .patterns import _cpu_status

            status, _ = _cpu_status(me, None, {}, limit=jobs.MAX_CPUS)
            if status["crafting_cpus"] and jobs.cpu_samples_allowed(me, status):
                payload = json.dumps(
                    job_ports.sample(me, jobs.sample(status["crafting_cpus"])),
                    separators=(",", ":"),
                ).encode()
                if len(payload) <= MAX_FRAME and (not previous or previous[1] <= me["t"]):
                    records.append((s.key, "cpu", me["t"], payload))
        # Une perte de droit, un export disparu ou une réécriture à la même
        # date interrompent la série. Un CPU au repos est lui-même une borne.
        if not unchanged and (not any(r[1] == "cpu" for r in records) or current == previous):
            with db:
                db.execute("DELETE FROM frames WHERE scope=? AND kind='cpu'", (s.key,))
            # Ne pas accepter au prochain passage une même trame déjà jugée antérieure.
            if previous and current and current[1] < previous[1]:
                self.cpu_revision = None
            else:
                self.last.pop("cpu", None)
        if not records:
            return
        s.verify()
        for key, kind, t, _ in records:
            if kind == "monde" and not world.get("erreurs"):
                completed = self.watch.observe(key, t, activity.quantities(stores))
                if completed:
                    records.append(
                        (
                            key,
                            "validation",
                            t,
                            json.dumps(completed, separators=(",", ":")).encode(),
                        )
                    )
                break
        with db:
            db.executemany(
                "INSERT OR IGNORE INTO frames SELECT ?,?,?,? WHERE NOT EXISTS "
                "(SELECT 1 FROM frames WHERE scope=? AND kind=? AND t>?)",
                [(*r, *r[:3]) for r in records],
            )
            db.execute("DELETE FROM frames WHERE t<?", (s.now - HOUR,))
            db.execute(
                """DELETE FROM frames WHERE rowid IN (SELECT id FROM (
                SELECT rowid AS id, SUM(length(payload)) OVER (ORDER BY t DESC,rowid DESC) AS bytes
                FROM frames) WHERE bytes>?)""",
                (MAX_BYTES,),
            )
            for key, kind, t, payload in records:
                if kind != "monde" or world.get("erreurs"):
                    continue
                if not self.next_activity or self.next_activity[0] != key:
                    self.next_activity = (key, t + activity.MINUTE - 1000)
                if self.next_activity[1] > t and not self.watch.due(t):
                    continue
                window = activity.recent(db, s, t, payload)
                if self.watch.due(t):
                    risks, _ = activity.shortages(window, s.now, None, all_draws=True)
                    self.watch.schedule(t, risks)
                if self.next_activity[1] <= t:
                    saved = activity.save(db, s, window)
                    self.next_activity = (key, t + (5 if saved else 1) * activity.MINUTE)
        for key, kind, t, _ in records:
            self.last[kind] = (key, t)
            if kind == "cpu":
                self.cpu_revision = revision

    def compare_jobs(self, s, report):
        if not report.get("crafting_cpus"):
            return
        me = s.me()
        if not jobs.cpu_samples_allowed(me, report):
            return
        self.guard()
        if not self.path.exists():
            return
        frames = []
        with closing(sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True, timeout=0.4)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            activity.chronological(db, s, "cpu", me["t"])
            previous = me["t"]
            for captured, raw in db.execute(
                "SELECT t,CASE WHEN length(payload)<=? THEN payload END FROM frames "
                "WHERE scope=? AND kind='cpu' AND t>=? AND t<? ORDER BY t DESC LIMIT ?",
                (MAX_FRAME, s.key, s.now - HOUR, me["t"], jobs.MAX_SAMPLES - 1),
            ):
                if not isinstance(raw, bytes) or previous - captured > jobs.MAX_GAP_MS:
                    break
                try:
                    frame = jobs.by_position(json.loads(raw), captured)
                except (ValueError, RecursionError):
                    break
                if not frame:
                    break
                frames.append(frame)
                previous = captured
        jobs.compare(report, frames, allow_legacy="version_serveur" not in me)
        if me.get("version_serveur") in (20, 21):
            job_ports.attach_history(s, frames)

    def adjacent_activity(self, s, positions):
        """Une lecture bornée des voisins encore visibles, sans les inventaires de stock."""
        world, _ = s.surveys()
        if (
            not positions
            or not world
            or s.revoked
            or s.conflicts
            or world.get("erreurs")
            or world.get("tronque")
        ):
            return []
        self.guard()
        if not self.path.exists():
            return []
        with closing(sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True, timeout=0.4)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            return activity.recent(db, s, world["t"], _pack(world, "monde"), positions=positions)

    def balances(self, s, item, seconds, location=None):
        _, base = s.surveys()
        self.guard()
        if not base or base.get("tronque") or not self.path.exists():
            return {
                "summary": "Deux relevés de base exploitables sont nécessaires.",
                "flow": {
                    "partial": True,
                    "coverage": "truncated" if (base or {}).get("tronque") else "unavailable",
                },
                "observations": [],
            }
        with closing(sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True, timeout=0.4)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            activity.chronological(db, s, "base", base["t"])
            return buffers.compare(db, s, base, item, seconds, location)

    def overview(self, s, mode, seconds=60, item=None, location=None):
        world, _ = s.surveys()
        self.guard()
        if not world or world.get("tronque") or world.get("erreurs") or not self.path.exists():
            if mode == "validation":
                return {
                    "summary": "Stockage visible et historique requis pour valider la prévision.",
                    "tracking": {"state": "unavailable"},
                    "observations": [],
                }
            return activity.report(s, [], [], mode)
        stores = _stores(s) if mode != "yesterday" else {}
        raw = _pack(world, "monde", stores)
        with closing(sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True, timeout=0.4)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            if mode == "validation":
                return activity.validation(
                    db, s, activity.quantities(stores), seconds, item, location, watch=self.watch
                )
            frames = activity.recent(db, s, world["t"], raw, seconds)
            if mode == "yesterday":
                return activity.report(s, frames, activity.yesterday(db, s, frames), mode)
            risks, count = activity.shortages(frames, s.now, item)
            return activity.report(s, frames, risks, mode, count)

    def query(self, s, location, seconds, detail, item=None):
        world, base = s.surveys()
        visible = {}
        epoch = None
        for b in [*world.get("blocs", []), *base.get("machines", [])]:
            if position(b.get("p")) == list(location) and identifier(b.get("b")):
                if location in visible and visible[location] != b["b"]:
                    raise Unavailable("Bloc contradictoire à cette position.")
                visible[location] = b["b"]
                native = b.get("m") or b
                current = number(native.get("machine_epoch"))
                if current and epoch and current != epoch:
                    raise Unavailable("Appareil remplacé entre les deux relevés.")
                epoch = current or epoch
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
        broken = set()
        previous_day = []
        with closing(sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True, timeout=0.4)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            for kind, data in (("monde", world), ("base", base)):
                if data:
                    activity.chronological(db, s, kind, data["t"])
            if (
                world
                and seconds >= 60
                and not world.get("erreurs")
                and not world.get("tronque")
                and any(b.get("p") == list(location) and b.get("m") for b in world["blocs"])
                and db.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='activity'"
                ).fetchone()
                and db.execute(
                    "SELECT 1 FROM activity WHERE owner=? AND t<? LIMIT 1",
                    (activity.owner(s), s.now - 22 * HOUR),
                ).fetchone()
            ):
                current = activity.recent(
                    db, s, world["t"], _pack(world, "monde"), location=location
                )
                previous_day = activity.yesterday(db, s, current, location)
            frames = db.execute(
                "SELECT kind,t,payload FROM frames WHERE scope=? AND kind IN ('base','monde') AND t BETWEEN ? AND ? ORDER BY t DESC,kind LIMIT 2000",
                (s.key, s.now - seconds * 1000, s.now),
            )
            for kind, t, payload in frames:
                if kind in broken:
                    continue
                if len(payload) > MAX_FRAME:
                    broken.add(kind)
                    continue
                for pos, block, values in json.loads(payload):
                    if tuple(pos) != location:
                        continue
                    if (
                        block != visible[location]
                        or "stock" in values
                        and location not in stores
                        or "stock" not in values
                        and values.get("machine_epoch") != epoch
                    ):
                        broken.add(kind)
                        break
                    values.pop("buffer_schema", None)
                    date = values.pop("sample_ms", t)
                    if not s.now - seconds * 1000 <= date <= s.now:
                        break
                    if detail != "detailed":
                        for k in buffers.SIDES:
                            values.pop(k, None)
                    rows.append({"observed_ms": date, "source": kind, **values})
                    break
                else:
                    broken.add(kind)
        if location in stores and world.get("erreurs"):
            rows = [r for r in rows if r["source"] != "monde"]
        elif location in stores and s.now - seconds * 1000 <= world["t"] <= s.now:
            # La publication d'un apport ou d'un retrait peut précéder le prochain tour du collecteur.
            current = json.loads(_pack({"blocs": []}, "monde", {location: stores[location]}))
            rows = [r for r in rows if r["source"] != "monde" or r["observed_ms"] < world["t"]]
            if current:
                rows.append(dict(observed_ms=world["t"], source="monde", **current[0][2]))
            else:
                rows = [r for r in rows if r["source"] != "monde"]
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
                        "machine_epoch",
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
        predicted = forecasts(rows, item, s.now)
        if item:
            changes_by_item = [c for c in changes_by_item if c["item"] == item]
        eligible = {r["item"] for r in predicted if r["minutes_to_empty"] is not None}
        for change in changes_by_item:
            change["forecast_eligible"] = change["item"] in eligible
        if detail != "detailed":
            for row in rows:
                row.pop("stock", None)
        return {
            "window": {
                "requested_seconds": seconds,
                "retention_seconds": HOUR // 1000,
                "first_ms": min(dates, default=None),
                "last_ms": max(dates, default=None),
                "available_seconds": (dates[0] - dates[-1]) / 1000 if dates else None,
                "interrupted_sources": sorted(broken),
                "yesterday_available": bool(previous_day),
                "device_identity": "epoch" if epoch else "block_and_position_only",
            },
            "yesterday": previous_day[0] if previous_day else None,
            "forecasts": predicted[:8],
            "forecast_count": len(predicted),
            "comparison": comparison(rows, profiles),
            "periods": profiles,
            "stock_changes": changes_by_item,
            "summary": f"{len(rows)} mesures observées sur la fenêtre demandée de {seconds} s.",
            "observations": rows,
            "transitions": transitions[-8:],
            "transition_count": len(transitions),
            "limitations": [
                "Mesures ponctuelles par source. Durées entre états identiques estimées si écart ≤ 7,5 s. Aucune durée continue prouvée. Variations nettes par emplacement, autonomie conditionnelle à la même baisse, sans preuve de consommation.",
                "seconds_at_net_draw est le ratio historique du stock sur la baisse moyenne. Si forecast_eligible est faux, aucune autonomie projetée.",
                "Prévision sur stock observé si au moins trois mesures régulières. Réservations et transferts inconnus. Sans identité native, un remplacement à l’identique peut rester invisible.",
            ],
        }
