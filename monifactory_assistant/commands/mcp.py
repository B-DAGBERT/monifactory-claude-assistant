"""Installation facultative du serveur MCP local. Python 3.11 ou 3.12."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
import venv
from pathlib import Path

from monifactory_assistant.config import find_codex, minecraft_dir
from monifactory_assistant.paths import ROOT

NAME = "monifactory"
BEGIN = b"# >>> Monifactory Assistant MCP "
END = b"# <<< Monifactory Assistant MCP"
RUNTIME = ROOT / ".runtime" / "mcp"
LOCK = ROOT / "requirements-mcp.txt"
ENTRY = ROOT / "monifactory_assistant" / "mcp_server" / "entry.py"


def fingerprint(data):
    return hashlib.sha256(data).hexdigest()


def environment():
    version = f"{sys.version_info.major}.{sys.version_info.minor}"
    return RUNTIME / ("env-" + version + "-" + fingerprint(LOCK.read_bytes())[:16])


def interpreter(home):
    return home / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def prepare():
    home = environment()
    home.parent.mkdir(exist_ok=True, parents=True, mode=0o700)
    py = interpreter(home)
    if not py.exists():
        venv.EnvBuilder(with_pip=True).create(home)
    if not (home / ".ready").exists():
        subprocess.run(
            [
                str(py),
                "-I",
                "-m",
                "pip",
                "install",
                "--disable-pip-version-check",
                "--require-hashes",
                "--only-binary=:all:",
                "-r",
                str(LOCK),
            ],
            check=True,
            timeout=240,
        )
    check(py)
    (home / ".ready").touch()
    return py


def check(py):
    subprocess.run([str(py), "-I", "-B", str(ENTRY), "--check"], check=True, timeout=30)


def config_path():
    return Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").expanduser() / "config.toml"


def definition(py):
    return {
        "command": str(py),
        "args": ["-I", "-B", str(ENTRY)],
        "cwd": str(ROOT),
        "startup_timeout_sec": 20,
        "tool_timeout_sec": 30,
    }


def block(py):
    values = definition(py)
    body = "[mcp_servers.monifactory]\n" + "".join(
        f"{k} = {json.dumps(v, ensure_ascii=False)}\n" for k, v in values.items()
    )
    raw = body.encode("utf-8")
    return b"\n" + BEGIN + fingerprint(raw).encode() + b"\n" + raw + END + b"\n"


def split_managed(raw):
    """Les octets hors de notre bloc (commentaires et fins de ligne compris) sont opaques."""
    import tomllib

    doc = tomllib.loads(raw.decode("utf-8"))
    owned = doc.get("mcp_servers", {}).get(NAME)
    if BEGIN not in raw and END not in raw:
        if owned is not None:
            raise ValueError("Entrée Monifactory manuelle, aucune modification.")
        return raw, b""
    if raw.count(BEGIN) != 1 or raw.count(END) != 1:
        raise ValueError("Marqueurs ambigus.")
    before, marker, rest = raw.partition(b"\n" + BEGIN)
    stamp, _, rest = rest.partition(b"\n")
    body, finish, after = rest.partition(END + b"\n")
    if not marker or not finish or fingerprint(body).encode() != stamp:
        raise ValueError("Bloc Monifactory modifié manuellement.")
    original = before + after
    clean = tomllib.loads(original.decode("utf-8"))
    if (
        "monifactory" in clean.get("mcp_servers", {})
        or not owned
        or tomllib.loads(body.decode("utf-8")) != {"mcp_servers": {NAME: owned}}
    ):
        raise ValueError("Configuration imbriquée ou incohérente.")
    return original, marker + stamp + b"\n" + body + finish


def _write_temp(folder, data):
    with tempfile.NamedTemporaryFile(dir=folder, delete=False) as out:
        out.write(data)
        out.flush()
        os.fsync(out.fileno())
        return Path(out.name)


def _read(path):
    if path.is_symlink() or path.exists() and (not path.is_file() or path.stat().st_nlink != 1):
        raise ValueError("Configuration liée refusée.")
    if not path.exists():
        return b""
    if path.stat().st_size > 4 * 1024**2:
        raise ValueError("Configuration trop volumineuse.")
    return path.read_bytes()


def configure(path: Path, py: Path | None, *, rollback=False):
    """Retour arrière limité au bloc que nous avons écrit, même après d'autres éditions."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    old = _read(path)
    other, current = split_managed(old)
    folder = path.parent / "monifactory-backups"
    if folder.is_symlink():
        raise ValueError("Répertoire de sauvegarde lié.")
    if rollback:
        choices = sorted(folder.glob("*.toml"), reverse=True)
        if not choices:
            raise ValueError("Pas de sauvegarde MCP.")
        _, new = split_managed(_read(choices[0]))
    else:
        new = block(py) if py else b""
    if new == current:
        return False
    candidate = other + new
    if split_managed(candidate) != (other, new):
        raise ValueError("Modification hors du bloc Monifactory refusée.")
    folder.mkdir(exist_ok=True, mode=0o700)
    backup = folder / (str(time.time_ns()) + ".toml")
    os.replace(_write_temp(folder, old), backup)
    tmp = _write_temp(path.parent, candidate)
    try:
        if _read(path) != old:
            raise ValueError("Modification concurrente de la configuration.")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
    return True


def doctor():
    """Même transport que Discussion. Aucune inférence ni écriture de session de jeu."""
    from monifactory_assistant.providers.codex_transport import PersistentCodex

    if not find_codex():
        raise RuntimeError("CLI Codex indisponible.")
    client = PersistentCodex()
    folder = minecraft_dir() / "kubejs/assistant"
    print("Instance", "détectée" if folder.is_dir() else "introuvable")
    try:
        thread = client.load_thread(
            None,
            folder if folder.is_dir() else ROOT,
            None,
            "Vérification locale du MCP.",
            ephemeral=True,
        )
        reply = client.request(
            "mcpServerStatus/list",
            {"threadId": thread, "serverName": NAME, "detail": "toolsAndAuthOnly", "limit": 20},
            timeout=35,
        )
        tools = next((x.get("tools") or {} for x in reply["data"] if x.get("name") == NAME), {})
        if "game_status" not in tools:
            raise RuntimeError("Outils MCP non découverts.")
        print("Codex", len(tools), "outils", ", ".join(sorted(tools)))
        result = client.request(
            "mcpServer/tool/call",
            {
                "threadId": thread,
                "server": NAME,
                "tool": "game_status",
                "arguments": {"detail": "summary"},
            },
            timeout=30,
        )
        content = result.get("structuredContent") or {}
        if result.get("isError") or "status" not in content:
            raise RuntimeError("Échec du contrôle game_status.")
        print("Appel game_status PASS", content["status"])
    finally:
        client.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action",
        choices=("install", "configure", "check", "doctor", "update", "uninstall", "rollback"),
    )
    args = parser.parse_args()
    action = args.action
    if sys.version_info < (3, 11):
        parser.error("Python 3.11 ou 3.12 requis.")
    if action == "doctor":
        doctor()
        return
    if action in ("install", "update"):
        py = prepare()
    elif action in ("configure", "check"):
        py = interpreter(environment())
        check(py)
        if action == "check":
            return
    else:
        py = None
    changed = configure(config_path(), py, rollback=action == "rollback")
    print("Configuration Codex modifiée et sauvegardée." if changed else "Configuration inchangée.")
    if action in ("install", "update"):
        doctor()


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, TimeoutError, subprocess.SubprocessError) as exc:
        # Ne jamais réimprimer une erreur du fournisseur contenant son environnement.
        print(
            "Échec MCP",
            type(exc).__name__,
            str(exc)[:180] if type(exc) in (RuntimeError, ValueError) else "",
            "Voir docs/mcp/installation.md.",
            file=sys.stderr,
        )
        raise SystemExit(1)
