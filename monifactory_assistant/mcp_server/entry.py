"""Entrée absolue pour Codex lancé hors du dépôt, avec python -I -B."""

import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from monifactory_assistant.mcp_server.server import main

    main()
