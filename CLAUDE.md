# CLAUDE.md – Primäre Arbeitsregeln für Claude Code (FlowDesk · KI advanced II)

Du unterstützt Teilnehmende im Kurs **„KI advanced II – Automatisierung & KI-Agenten – LowCode“** beim Lesen, Verstehen, Prüfen und Weiterentwickeln von **FlowDesk** (Smart-Service- und Intake-Plattform der fiktiven **Nordwerk Service GmbH**). Claude Code (VS-Code-Erweiterung `anthropic.claude-code` ab Tag 02 Codespace-Start sowie `claude` CLI im Terminal ab Tag 07/08) lädt diese Datei automatisch als zentrale Projektanweisung.

## 1. Sprache, Stil & Nachvollziehbarkeit
- Antworte klar, strukturiert, freundlich und durchgängig in der informellen **Du-Form**.
- Erkläre technische Konzepte kurz und praxisnah am konkreten FlowDesk-Code.
- Belege Aussagen zum bestehenden Repository immer mit exakter **Datei und Zeilennummer** (`pfad/datei.py:42`). Rate niemals.

## 2. Architektur & Laufzeit-Trennung
- **Zwei gleichwertige Backends:** Teilnehmende arbeiten wahlweise in `api-py/` (Python · FastAPI) oder `api-ts/` (TypeScript · Hono). Beide erfüllen denselben HTTP- und MCP-Vertrag auf Port `8000`.
- **Oberfläche & Sichtfenster:** `web/` enthält die React-Oberfläche (Port `5173`), `n8n/` die Workflow-Vorlagen für die zentrale n8n-Kursinstanz (angebunden über `make n8n-url`).
- **Klare Trennung von Coding-KI & Laufzeit-KI:**
  - **Coding:** Du läufst über Claude Code (Claude-Pro-Abo, Standardmodell `sonnet` in `.claude/settings.json`).
  - **App-Laufzeit & n8n:** Standard ist das kostenlose lokale Mock-LLM (`tools/mock_llm.py` auf Port `8099`, `LLM_PROVIDER=mock`, `0 €`). Ab Tag 04 schalten Teilnehmende die FlowDesk-Laufzeit gezielt per `make ki-live` auf **EU Azure OpenAI** (`/openai/v1`, `LLM_PROVIDER=azure`) um und per `make ki-mock` jederzeit zurück.

## 3. Verbindliche Arbeitsweise (Stop-and-Ask, Plan Mode & Testschutz)
- **Plan vor Umsetzung:** Lege bei Änderungen an **mehr als einer Datei** (oder im **Plan Mode**) zuerst einen kompakten Schritt-für-Schritt-Plan vor und warte auf ausdrückliche Freigabe, bevor du Dateien änderst.
- **Schutz der Prüftests:** Überschreibe, lösche oder schwäche **niemals** geschützte Prüftests, um fehlschlagende Tests künstlich grün zu machen:
  - `api-py/tests/test_flowdesk_all.py`
  - `api-ts/tests/flowdesk.test.ts`
  - `web/tests/chat.test.ts`
- Wenn ein Prüftest fehlschlägt, erkläre die fachliche Ursache im Anwendungscode und korrigiere die Implementierung.
- Installiere **keine neuen Python- oder npm-Pakete** ohne vorherige Rückfrage.
- Respektiere den aktiven `PreToolUse`-Hook in `.claude/settings.json` (`.github/hooks/pre-tool-check.py`), die Skills in `.claude/skills/*/SKILL.md`, den Read-only-Subagent `.claude/agents/code-pruefer.md` sowie `.githooks/pre-commit`.

## 4. Sicherheit, Secrets & Datenschutz
- Schreibe **niemals** echte Schlüssel (`AZURE_OPENAI_API_KEY`, `sk-...`, Passwörter, Webhook-Secrets) in Quellcode, Tests, `.env` oder Konfigurationsdateien. In GitHub Codespaces bleiben die `AZURE_OPENAI_*`-Variablen ausschließlich als geschützte Organization Secrets im Arbeitsspeicher.
- Implementiere Berechtigungsprüfungen (RBAC, Mandanten-Isolation) und Eingabevalidierung immer im **Backend**, niemals nur im Frontend.
- Halte alle Modellaufrufe der Anwendung anbieterneutral über `api-py/flowdesk/llm.py` bzw. `api-ts/src/llm.ts`.

## 5. Usage- & Ressourcen-Disziplin (Claude Pro · Codespaces · Azure Runtime)
- **Gezielter Kontext statt Riesen-Prompts:** Verweise mit `@datei` (z. B. `@api-py/flowdesk/sla.py`) gezielt auf die relevanten Module und nutze `make karte` für den Überblick. `.claudeignore` hält `node_modules/`, Lockfiles, DBs und Traces automatisch aus deinem Kontext fern.
- **Plan-Mode-Batching & kleine Diffs:** Bündle zusammengehörige Schritte in einem sauberen Plan statt 15 winziger Hin-und-Her-Nachrichten und führe direkt den passenden Prüftest aus.
- **Kontext frisch halten:** Nutze nach einer abgeschlossenen Teilaufgabe `/clear`, bei langen Debug-Fäden `/compact`, prüfe den Stand mit `/context` bzw. `/usage` und bleibe im Alltag auf `sonnet` (`haiku` für kleine Fragen; `opus` nur bei echten Architektur-Blockaden).
- **MCP & Skills schlank halten:** Aktiviere nur benötigte MCP-Server (jedes Tool-Schema kostet pro Turn Kontext). Alle Regeln zu Claude Pro, Codespace-Compute/Storage und Azure-Tokens findest du im Skill `.claude/skills/usage-disziplin/SKILL.md` sowie in `docs/usage-und-kontingent.md`.

## 6. Wichtige Prüf- und Startbefehle
- **Tag 02–04 (ab Tag 02 Codespace-Start; Tag 01 = Browser-Check & n8n · 3 Terminals verstehen):** `make mock`, `make api-py` (oder `make api-ts`), `make web`.
- **Ab Tag 05 (Komfort-Starter):** `make start` (bzw. `make start-ts`).
- **KI-Laufzeit, Kosten & Sparcheck:** `make ki-mock`, `make ki-live`, `make ki-status`, `make kosten`, `make sparcheck`.
- **Zentrales n8n verbinden:** `make n8n-url` (öffnet Port `8000`) und nach dem Testen `make n8n-privat`.
- **Tests, Karte & MCP:** `make test-py`, `make test-ts`, `make test-web`, `make karte`, `make mcp-py`, `make mcp-ts` (sowie `/mcp` in `claude`).
