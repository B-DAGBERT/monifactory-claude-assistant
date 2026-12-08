"""Durable inbox: reserve before dispatch, acknowledge after, never replay uncertain actions."""

import json
import time
from bisect import bisect_right
from pathlib import Path

from monifactory_assistant.persistence import atomic_json


class CommandQueue:
    LIMIT = 128
    MAX_AGE_MS = 45_000

    def __init__(self, directory, *, clock=time.time):
        self.directory = Path(directory)
        self.inbox = self.directory / "demandes"
        self.receipt = self.directory / "reponses_demandes.json"
        self.clock = clock
        self.valid = False
        self.error = ""
        self.rows = {}
        self.last = {}
        self.pending = 0
        self._resume_after = None
        self._retry_load = True
        self._load_history(allow_missing=True)

    def _load_history(self, *, allow_missing=False):
        try:
            rows = json.loads(self.receipt.read_text(encoding="utf-8"))
            if not isinstance(rows, dict):
                raise ValueError("Historique invalide")
            if any(
                not isinstance(v, dict)
                or isinstance(v.get("n"), bool)
                or not isinstance(v.get("n"), int)
                or not 0 <= v["n"] <= 2**53 - 1
                for v in rows.values()
            ):
                raise ValueError("Confirmations invalides")
        except FileNotFoundError:
            if not allow_missing:
                return False
            rows = {}
        except OSError:
            self.error = "Historique des confirmations inaccessible ; nouvelle lecture en attente."
            return False
        except ValueError:
            self._retry_load = False
            self.error = (
                "Historique des confirmations illisible ; demandes conservées sans réexécution."
            )
            return False
        self.rows = rows
        self.last = max(rows.values(), key=lambda row: row["n"], default={})
        self.valid = True
        self.error = ""
        return True

    def ensure_ready(self):
        return self.valid or (self._retry_load and self._load_history())

    def last_question(self):
        rows = (row for row in reversed(self.rows.values()) if "question" in row)
        return max(rows, key=lambda row: row["n"], default={}).get("question", {})

    def _save(self, ident, row):
        # Entries older than the accepted request window can never execute again.
        cutoff = self.clock() * 1000 - 120_000
        rows = {
            k: v for k, v in self.rows.items() if isinstance(v, dict) and v.get("n", 0) >= cutoff
        }
        rows[ident] = row
        atomic_json(self.receipt, rows, backup=False)
        self.rows = rows

    def _process(self, request, dispatch, restore):
        if not isinstance(request, dict):
            raise ValueError("Demande invalide")
        ident, n = request.get("requete"), request.get("n")
        if (
            not isinstance(ident, str)
            or not ident
            or len(ident) > 80
            or isinstance(n, bool)
            or not isinstance(n, int)
            or not 0 <= n <= 2**53 - 1  # Exact JSON/JavaScript integer milliseconds.
        ):
            raise ValueError("Identifiant invalide")
        age = self.clock() * 1000 - n
        row = self.rows.get(ident)
        if row is not None:
            if row.get("etat") == "traitement":
                row = {
                    "n": n,
                    "etat": "interrompue",
                    "message": "Résultat incertain après interruption. Vérifie l’action avant de la redemander.",
                }
                self._save(ident, row)
        elif not -5000 <= age <= self.MAX_AGE_MS:
            row = {
                "n": n,
                "etat": "expiree",
                "message": "Demande expirée ; renouvelle ton action.",
            }
            self._save(ident, row)
        else:
            self._save(ident, {"n": n, "etat": "traitement"})
            try:
                row = {"n": n, **dispatch(request)}
            except Exception:
                row = {
                    "n": n,
                    "etat": "interrompue",
                    "message": "Action interrompue. Vérifie son résultat avant de réessayer.",
                }
            self._save(ident, row)
        restore(request, row)
        self.last = {"id": ident, **row}

    def accept_legacy(self, request, dispatch, restore=lambda request, result: None):
        """Use the same receipt when a client has not yet discovered protocol 2."""
        if not self.ensure_ready():
            return False
        if not isinstance(request, dict):
            raise ValueError("Demande invalide")
        # Current clients already carry their UUID on the old channel. Keep it if a retry
        # later arrives through the durable inbox; older clients identify clicks by n.
        request = {"requete": "legacy-" + str(request.get("n")), **request}
        try:
            self._process(request, dispatch, restore)
        except OSError:
            self.error = "File momentanément inaccessible ; aucune action renvoyée."
            raise
        self.error = ""
        return True

    def poll(self, dispatch, restore=lambda request, result: None):
        if not self.ensure_ready():
            return False
        if not self.inbox.exists():
            self.pending = 0
            return False
        files = sorted(self.inbox.glob("*.json"))
        self.pending = min(len(files), self.LIMIT + 1)
        # A batch of locked files must still leave a turn for later requests.
        start = bisect_right(files, self._resume_after) if self._resume_after else 0
        if start == len(files):
            start = 0
        self._resume_after = None
        changed = False
        error = ""
        for path in files[start : start + 8]:
            try:
                if path.stat().st_size > 262_144:
                    raise ValueError("Demande trop volumineuse")
                request = json.loads(path.read_text(encoding="utf-8"))
                try:
                    self._process(request, dispatch, restore)
                except OSError:
                    # The receipt is shared by all requests.
                    error = "File momentanément inaccessible ; aucune action renvoyée."
                    break
                path.unlink(missing_ok=True)
                self.pending -= 1
                changed = True
            except (ValueError, UnicodeError):
                error = "Demande illisible dans la file ; fichier conservé."
                # A complete but malformed file cannot block later valid requests.
                try:
                    path.replace(path.with_suffix(".invalide"))
                except OSError:
                    self._resume_after = path
            except OSError:
                error = (
                    "Fichier de demande momentanément inaccessible ; nouvelle lecture en attente."
                )
                self._resume_after = path
        self.error = error
        return changed

    def view(self):
        return {
            "protocole": 2,
            "en_attente": self.pending,
            "derniere": self.last,
            "erreur": self.error,
        }
