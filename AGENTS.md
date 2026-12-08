# AGENTS.md – Herstellerneutrale Arbeitsregeln für KI-Coding-Assistenten (FlowDesk)

Du unterstützt Teilnehmende im Kurs **„KI advanced II – Automatisierung & KI-Agenten – LowCode“** beim Lesen, Verstehen, Prüfen und Weiterentwickeln von **FlowDesk** (Smart-Service- und Intake-Plattform der fiktiven **Nordwerk Service GmbH**).

> **Hinweis zur Portabilität (Tag 08 – „Mein eigenes Setup“):** Im Kurs-Codespace arbeitest du primär mit **Claude Code** (über dein Claude-Pro-Abo), das [`CLAUDE.md`](CLAUDE.md) samt `.mcp.json` und `.claude/` nativ lädt. Diese `AGENTS.md` spiegelt dieselben Leitplanken im offenen `AGENTS.md`-Format, damit du dein Regelwerk im Berufsalltag ohne Umbau auch in anderen Assistenten und Editoren weiterverwenden kannst.

## 1. Sprache & Kommunikationsstil
- Antworte klar, strukturiert und durchgängig in der informellen **Du-Form**.
- Erkläre technische Begriffe kurz und praxisnah am konkreten FlowDesk-Code.
- Nenne bei Faktenfragen zum Repository immer die exakte **Datei und Zeilennummer** als Beleg. Rate niemals.

## 2. Architektur & Projektüberblick
- **Zwei gleichwertige Backends:** Teilnehmende arbeiten wahlweise in `api-py/` (Python · FastAPI) oder `api-ts/` (TypeScript · Hono). Beide erfüllen denselben HTTP- und MCP-Vertrag auf Port `8000`.
- **Oberfläche & Sichtfenster:** `web/` enthält die React-Oberfläche (Port `5173`), `n8n/` die Workflow-Vorlagen für die zentrale n8n-Kursinstanz (angebunden über `make n8n-url`).
- **KI-Laufzeit der Anwendung:** Standard ist das kostenlose lokale Mock-LLM (`tools/mock_llm.py` auf Port `8099`, `LLM_PROVIDER=mock`). Ab Tag 04 wird die FlowDesk-Laufzeit bei Bedarf per `make ki-live` auf **EU Azure OpenAI** (`/openai/v1`, `LLM_PROVIDER=azure`) umgeschaltet.

## 3. Verbindliche Arbeitsweise (Stop-and-Ask & Testschutz)
- Zeige bei Änderungen an **mehr als einer Datei** zuerst einen kompakten Plan in klaren Schritten und warte auf ausdrückliche Freigabe, bevor du Dateien änderst.
- **Ändere niemals bestehende Prüftests**, um einen fehlschlagenden Test künstlich grün zu machen! Geschützte Prüftest-Dateien sind:
  - `api-py/tests/test_flowdesk_all.py`
  - `api-ts/tests/flowdesk.test.ts`
  - `web/tests/chat.test.ts`
- Wenn ein Prüftest unklar wirkt oder fehlschlägt, erkläre die fachliche Ursache im Anwendungscode und frage bei Bedarf nach.
- Installiere **keine neuen Pakete oder externen Abhängigkeiten** ohne vorherige Rückfrage.

## 4. Sicherheit, Secrets & Datenschutz
- Schreibe **niemals** echte API-Keys (insbesondere `AZURE_OPENAI_API_KEY`, `sk-...`), Passwörter oder Webhook-Secrets in Quellcode, Tests oder `.env`!
- In GitHub Codespaces werden `AZURE_OPENAI_API_KEY`, `AZURE_OPENAI_BASE_URL`, `AZURE_OPENAI_MODEL` und `AZURE_OPENAI_EMBEDDING_MODEL` für die FlowDesk-Laufzeit sicher über Organization Secrets im Arbeitsspeicher bereitgestellt.
- Prüfe Berechtigungen (RBAC, Mandanten-Isolation) und Eingabeschemata immer im **Backend**, niemals nur im Frontend.
- Halte alle Modellaufrufe der Anwendung anbieterneutral über die zentrale LLM-Schicht (`api-py/flowdesk/llm.py` bzw. `api-ts/src/llm.ts`).

## 5. Wichtige Prüf- und Startbefehle
- **Tag 02–04 (erster Codespace-Start ab Tag 02; Einzeldienste verstehen):** `make mock`, `make api-py` (oder `make api-ts`), `make web` in drei getrennten Terminals.
- **Ab Tag 05 (Komfort-Starter):** `make start` (bzw. `make start-ts`).
- **KI-Modus & Kosten (ab Tag 04):** `make ki-mock`, `make ki-live`, `make ki-status`, `make kosten`.
- **Zentrales n8n verbinden:** `make n8n-url` (öffnet Port `8000`) und nach dem Testen `make n8n-privat`.
- **Tests ausführen:** `make test-py`, `make test-ts`, `make test-web`.
