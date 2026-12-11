"""Mémoire durable de l’IA de Discussion, par monde.

Deux fichiers dans le dossier du monde (fichiers du pont, isolés par monde quand l’isolation est
active) :
- memoire_ia.json : les notes que l’IA garde d’une session à l’autre (lignes de production, objectifs,
  préférences et corrections du joueur). L’IA les ajoute avec l’action « retenir » et retire une note
  devenue fausse avec « oublier ». Ce sont ses propres notes : les autres mémoires (lieux, coffres,
  filons, réglages) restent hors de portée de la discussion.
- discussion_memoire.json : les derniers échanges livrés, rappelés au début d’une nouvelle session du
  moteur (10 questions, 4 h sans question, redémarrage de l’assistant). « Nouvelle conversation »
  les efface ; les notes restent.
"""

import re
import time
import unicodedata

NOTES_FILE = "memoire_ia.json"
EXCHANGES_FILE = "discussion_memoire.json"
MAX_NOTES = 60
NOTE_CHARS = 300
MAX_EXCHANGES = 12
RECALL_EXCHANGES = 6
QUESTION_CHARS = 600
ANSWER_CHARS = 1500


def _clean(text, limit):
    if not isinstance(text, str):
        return ""
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _key(text):
    normalized = "".join(
        c for c in unicodedata.normalize("NFKD", text.lower()) if not unicodedata.combining(c)
    )
    return " ".join(re.findall(r"[a-z0-9]+", normalized))


def valid_note(text):
    """Texte d’une note acceptable : non vide et raisonnable ; il est raccourci à l’écriture."""
    return isinstance(text, str) and bool(text.strip()) and len(text) <= 4 * NOTE_CHARS


class AiMemory:
    """Notes et derniers échanges de l’IA, lus et écrits par le pont du jeu."""

    def __init__(self, bridge, clock=None):
        self.bridge = bridge
        self.clock = clock or time.time

    def _read(self, name):
        read = getattr(self.bridge, "read", None)
        if not callable(read):
            return None
        try:
            return read(name)
        except (OSError, ValueError, TypeError):
            return None

    def _write(self, name, data):
        write = getattr(self.bridge, "write", None)
        if not callable(write):
            return False
        try:
            write(name, data)
            return True
        except (OSError, RuntimeError, TypeError, ValueError):
            return False

    # ----- Notes -----

    def notes(self):
        data = self._read(NOTES_FILE)
        notes = data.get("notes") if isinstance(data, dict) else None
        if not isinstance(notes, list):
            return []
        return [n for n in notes if isinstance(n, dict) and valid_note(n.get("texte"))]

    def remember(self, text):
        """Ajoute une note ; une note déjà connue (même texte normalisé) n’est pas doublée."""
        if not valid_note(text):
            return False
        text = "".join(" " if ord(c) < 32 or ord(c) == 127 else c for c in text)
        text = _clean(text, NOTE_CHARS)
        notes = self.notes()
        if any(_key(n["texte"]) == _key(text) for n in notes):
            return True
        notes.append({"texte": text, "t": int(self.clock() * 1000)})
        return self._write(NOTES_FILE, {"notes": notes[-MAX_NOTES:]})

    def forget(self, numbers):
        """Retire les notes de ces numéros (1 = la première de la liste montrée à l’IA)."""
        notes = self.notes()
        drop = {n - 1 for n in numbers if isinstance(n, int) and 1 <= n <= len(notes)}
        if not drop:
            return 0
        kept = [note for index, note in enumerate(notes) if index not in drop]
        return len(drop) if self._write(NOTES_FILE, {"notes": kept}) else 0

    def forget_texts(self, texts):
        """Retire les notes de ces textes (fixés quand l’IA a désigné leurs numéros)."""
        keys = {_key(text) for text in texts if isinstance(text, str)}
        notes = self.notes()
        kept = [note for note in notes if _key(note["texte"]) not in keys]
        if len(kept) == len(notes):
            return 0
        return len(notes) - len(kept) if self._write(NOTES_FILE, {"notes": kept}) else 0

    def notes_text(self):
        notes = self.notes()
        if not notes:
            return ""
        lines = [
            "Ta mémoire (tes notes durables sur ce joueur et sa base, la plus ancienne d’abord) :"
        ]
        lines += [f"{index}. {note['texte']}" for index, note in enumerate(notes, 1)]
        return "\n".join(lines)

    # ----- Derniers échanges -----

    def record_exchange(self, question, answer, world=None):
        question, answer = _clean(question, QUESTION_CHARS), _clean(answer, ANSWER_CHARS)
        if not question or not answer:
            return False
        data = self._read(EXCHANGES_FILE)
        exchanges = data.get("echanges") if isinstance(data, dict) else None
        exchanges = [e for e in exchanges or () if isinstance(e, dict)]
        exchanges.append(
            {"q": question, "r": answer, "t": int(self.clock() * 1000), "monde": world}
        )
        return self._write(EXCHANGES_FILE, {"echanges": exchanges[-MAX_EXCHANGES:]})

    def clear_exchanges(self):
        return self._write(EXCHANGES_FILE, {"echanges": []})

    def recent_exchanges(self, world, count=RECALL_EXCHANGES):
        """Les derniers échanges livrés dans ce monde, du plus ancien au plus récent."""
        if not world:
            return []
        data = self._read(EXCHANGES_FILE)
        exchanges = data.get("echanges") if isinstance(data, dict) else None
        if not isinstance(exchanges, list):
            return []
        return [
            (e["q"], e["r"])
            for e in exchanges
            if isinstance(e, dict)
            and isinstance(e.get("q"), str)
            and isinstance(e.get("r"), str)
            and e.get("monde") == world
        ][-count:]
