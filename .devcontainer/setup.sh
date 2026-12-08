#!/usr/bin/env bash
set -euo pipefail

echo "=== FlowDesk Codespace Setup (KI advanced II · cimdata) ==="

if [ ! -f .env ]; then
  cp .env.example .env
  echo "Standard-.env mit kostenlosem Mock-LLM angelegt."
fi

echo "--- Python-Backend einrichten ---"
python -m pip install --upgrade pip -q
pip install -r api-py/requirements.txt -q
if [ -f api-py/requirements-crewai.txt ]; then
  echo "--- CrewAI für Tag-09-Ausführer-Arena installieren ---"
  pip install -r api-py/requirements-crewai.txt -q || echo "Hinweis: CrewAI konnte nicht vorinstalliert werden (optional nachholen mit: pip install -r api-py/requirements-crewai.txt)."
fi

echo "--- TypeScript-Backend einrichten ---"
(cd api-ts && npm install --no-audit --no-fund)

echo "--- Web-Oberfläche einrichten ---"
(cd web && npm install --no-audit --no-fund)

echo "--- Datenbank mit Nordwerk-Seed-Daten initialisieren ---"
(cd api-py && python -m flowdesk.db --reset)

bash .devcontainer/setup-claude-code.sh

echo "=== Setup abgeschlossen. Starte an Tag 02–04 in 3 Terminals: make mock, make api-py (oder make api-ts) und make web (ab Tag 05: make start) ==="
