#!/bin/bash
# Installiert passcli isoliert per pipx (empfohlen), Fallback: venv + Symlink.
set -e
cd "$(dirname "$0")"

if command -v pipx >/dev/null 2>&1; then
    echo "Installiere mit pipx..."
    pipx install --force .
    echo "Fertig. Aufruf einfach mit: passcli"
    exit 0
fi

echo "pipx nicht gefunden, installiere venv unter ~/.passcli-venv ..."
python3 -m venv "$HOME/.passcli-venv"
"$HOME/.passcli-venv/bin/pip" install --upgrade pip >/dev/null
"$HOME/.passcli-venv/bin/pip" install .

mkdir -p "$HOME/.local/bin"
ln -sf "$HOME/.passcli-venv/bin/passcli" "$HOME/.local/bin/passcli"

echo "Fertig. Falls 'passcli' nicht gefunden wird, füge ~/.local/bin zu deinem PATH hinzu:"
echo '  echo '"'"'export PATH="$HOME/.local/bin:$PATH"'"'"' >> ~/.zshrc && source ~/.zshrc'
