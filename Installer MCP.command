#!/bin/zsh
set -eu
cd -- "${0:A:h}"
if [[ ! -x .venv/bin/python ]]; then
    print -u2 'Lance d’abord Installer Mac.command dans ce dossier.'
    exit 1
fi
exec .venv/bin/python -m monifactory_assistant.commands.mcp install
