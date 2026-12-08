#!/usr/bin/env bash
set -euo pipefail

WORKSPACE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

echo "--- Claude Code & Git-Hooks einrichten ---"

# 1. Claude Code CLI (@anthropic-ai/claude-code) bei Bedarf global per npm installieren (nicht-fatal bei Offline-Betrieb)
if ! command -v claude >/dev/null 2>&1; then
  if command -v npm >/dev/null 2>&1; then
    echo "Installiere @anthropic-ai/claude-code global über npm ..."
    if ! npm install -g @anthropic-ai/claude-code --no-audit --no-fund >/dev/null 2>&1; then
      echo "Warnung: @anthropic-ai/claude-code konnte nicht per npm installiert werden (z. B. offline). Du kannst es später mit 'npm install -g @anthropic-ai/claude-code' nachholen."
    fi
  else
    echo "Warnung: npm wurde nicht auf dem PATH gefunden – überspringe @anthropic-ai/claude-code CLI-Installation."
  fi
fi

# 2. Lokalen Pre-Commit-Schutz (.githooks) aktivieren, falls ein Git-Repository vorliegt
if [ -f "${WORKSPACE_DIR}/.githooks/pre-commit" ]; then
  chmod +x "${WORKSPACE_DIR}/.githooks/pre-commit" 2>/dev/null || true
fi
if [ -e "${WORKSPACE_DIR}/.git" ] && command -v git >/dev/null 2>&1; then
  git -C "${WORKSPACE_DIR}" config core.hooksPath .githooks || true
fi

# 3. Freundlicher Start-Hinweis für Claude Pro & Laufzeit-KI
echo "Hinweis (Coding-KI): Melde dich einmalig mit deinem Claude-Pro-Konto in der VS-Code-Seitenleiste 'Claude Code' an (oder ab Tag 07/08 im Terminal per 'claude')."
echo "Hinweis (Laufzeit-KI): Für die FlowDesk-App & n8n läuft lokal das 0-€-Mock-LLM; EU Azure OpenAI bleibt per 'make ki-live' / 'make ki-mock' jederzeit startklar."
