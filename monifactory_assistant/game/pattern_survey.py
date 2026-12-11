"""Relevé des patterns AE2 écrit par le mod, et sa copie par monde.

Le relevé du jeu (patterns_me.json) n’est accepté que pour le monde, la session et la dimension
courants. La copie (patterns_me_memoire.json, dans le dossier du monde) garde le dernier relevé
valide : il reste consultable après une reconnexion ou dans une autre dimension.
"""

PATTERNS_FILE = "patterns_me.json"
PATTERNS_MEMORY = "patterns_me_memoire.json"


def _read(bridge, name):
    read = getattr(bridge, "read", None)
    if not callable(read):
        return None
    try:
        return read(name)
    except (OSError, ValueError, TypeError):
        return None


def _stamp(data):
    return (data.get("t"), data.get("recu")) if isinstance(data, dict) else None


def remember_patterns(bridge, survey):
    """Garde la copie du monde à jour : réécrite seulement quand le relevé change."""
    if _stamp(_read(bridge, PATTERNS_MEMORY)) == _stamp(survey):
        return
    write = getattr(bridge, "write", None)
    if callable(write):
        try:
            write(PATTERNS_MEMORY, survey)
        except (OSError, RuntimeError, TypeError, ValueError):
            pass


def read_patterns(bridge):
    """Le relevé du jeu s’il vaut pour ce monde, sinon la dernière copie de ce monde."""
    survey = _read(bridge, PATTERNS_FILE)
    if isinstance(survey, dict) and isinstance(survey.get("patterns"), list):
        remember_patterns(bridge, survey)
        return survey
    remembered = _read(bridge, PATTERNS_MEMORY)
    return remembered if isinstance(remembered, dict) else None
