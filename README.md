# FlowDesk – Kurs-Repository „KI advanced II – Automatisierung & KI-Agenten – LowCode“

**FlowDesk** ist die Smart-Service- und Intake-Plattform der fiktiven **Nordwerk Service GmbH** (Gebäude-, Klima-, Energie- und Arbeitsplatztechnik). Im Kurs baust du diese Anwendung über **14 Vermittlungstage** (19-Tage-Lauf inkl. 5-tägiger Abschlussprojektwoche) Schritt für Schritt aus – vom ersten n8n→API-Durchstich über RAG, MCP-Server, Harness, Hooks, Skills, Agenten-Team (Eigenbau + Vergleich zu CrewAI & Ruflo) bis zur abgesicherten, dokumentierten KI-Anwendung mit eigener Oberfläche, Datenbank und Container-Staging.

Du arbeitest wahlweise im **Python-Backend (`api-py`)** oder im **TypeScript-Backend (`api-ts`)**. Beide erfüllen denselben API-Vertrag; die Oberfläche (`web`) funktioniert mit beiden. Die zentrale **n8n-Kursinstanz** bleibt dabei dein visuelles Sichtfenster.

## Vorkonfigurierte KI-Umgebung im Codespace (Claude Code + EU Azure OpenAI Laufzeit)

- **Claude Code über dein Claude-Pro-Abo (Coding ohne API-Token-Kosten):**
  - **Tag 02–06 (ab Tag 02 Codespace-Start; Tag 01 = Browser-Check & n8n):** Du arbeitest direkt in der grafischen VS-Code-Erweiterung **Claude Code (`anthropic.claude-code`)** in der Seitenleiste (übersichtliche Inline-Diffs, `@datei`-Kontext, Plan Mode).
  - **Ab Tag 07 / Tag 08:** Du nutzt ergänzend die **`claude` CLI** im integrierten Terminal (vorinstalliert durch `.devcontainer/setup-claude-code.sh`). `.claude/settings.json` setzt `"model": "sonnet"` als ressourcenschonenden Standard für dein 5-Stunden-Kontingent und aktiviert den Live-`PreToolUse`-Hook auf `.github/hooks/pre-tool-check.py`.
- **EU Azure OpenAI für die FlowDesk-Laufzeit & zentrales n8n:** Die vier `AZURE_OPENAI_*` GitHub Organization Secrets dienen ausschließlich den Laufzeit-Aufrufen deiner FlowDesk-Anwendung und n8n (ca. 1–3 € pro Person im gesamten Kurs; alle automatisierten Prüftests laufen für `0 €` gegen das lokale Mock-LLM). `AZURE_OPENAI_API_KEY` bleibt ausschließlich im Arbeitsspeicher und landet **niemals** in `.env`.
- **Klare Arbeitsregeln & Kontext-Schutz (`CLAUDE.md`, `.claudeignore`, `AGENTS.md`):** Claude Code liest [`CLAUDE.md`](CLAUDE.md) nativ ein – inklusive Stop-and-Ask-Pflicht, Schutz der Prüftests (`api-py/tests/test_flowdesk_all.py`, `api-ts/tests/flowdesk.test.ts`, `web/tests/chat.test.ts`), Kontext-Filter (`.claudeignore`) und dem Ressourcen-Skill `.claude/skills/usage-disziplin/SKILL.md` (Kompakt-Leitfaden: [`docs/usage-und-kontingent.md`](docs/usage-und-kontingent.md), Schnellcheck: `make sparcheck`).
- **MCP-Server (Tag 07):** `.mcp.json` bindet `flowdesk-mcp` per `stdio` direkt an Claude Code (`/mcp`) an; `.vscode/mcp.json` sowie `make mcp-py` und `make mcp-ts` stehen zusätzlich für die IDE und unseren lokalen Agenten-Harness bereit. Die zentrale n8n-Instanz spricht FlowDesk über HTTP/REST (Port-8000-Brücke) an.
- **Mein eigenes Setup & Coding-Harness-Experiment (Tag 08):** [`docs/mein-eigenes-setup.md`](docs/mein-eigenes-setup.md) bündelt deine Regeln (`CLAUDE.md` & `AGENTS.md`), `.mcp.json`, Skills (`.claude/skills/*/SKILL.md` & `skills/*/SKILL.md`), Hooks (`.claude/settings.json` → `.github/hooks/pre-tool-check.py`, `.githooks/pre-commit`) und den Read-only-Subagent `.claude/agents/code-pruefer.md`. In [`experiments/tag08_harness_vergleich/`](experiments/tag08_harness_vergleich/AUFTRAG.md) vergleichst du denselben Auftrag über 3 isolierte Setups (`make exp-nackt`, `make exp-harness`, `make exp-team`, `make exp-auswerten`, `make exp-reset`).
- **5-Ausführer-Arena & Multi-Agent-Vergleich (Tag 09):** [`experiments/tag09_ausfuehrer_arena/`](experiments/tag09_ausfuehrer_arena/README.md) und `make vergleich-py` (bzw. `make vergleich-stresstest`, `make vergleich-ts`, `make crewai-demo`) schicken exakt dieselben 3 Nordwerk-Tickets durch `1_code_regel`, `2_single_prompt`, `3_harness_agent`, `4_eigenbau_team` (`team.py`) und echtes `5_crewai_team` (`crewai`, im Codespace über `api-py/requirements-crewai.txt` vorinstalliert) – und grenzen dies klar von Coding-Swarms wie **Ruflo** ab.

## Schnellstart im GitHub Codespace (Didaktische Progression)

1. **Codespace starten (ab Tag 02; Tag 01 = Browser-Check & n8n ohne Codespace):** Grüner Button **Code → Codespaces → Create codespace**. Das Setup läuft automatisch (`.devcontainer/setup.sh`), legt `.env` mit dem kostenlosen Mock-LLM (`LLM_PROVIDER=mock`) an und richtet Claude Code samt Git-Hooks ein. Melde dich einmalig in der VS-Code-Seitenleiste **Claude Code** mit deinem **Claude-Pro-Konto** an.
2. **Tag 02–04 (ab Tag 02 Codespace-Start; Tag 01 = Browser-Check & n8n) – Drei getrennte Terminals öffnen (Architektur verstehen):**
   ```bash
   make mock        # Terminal 1: lokales Mock-LLM auf Port 8099 (0 € Kosten)
   make api-py      # Terminal 2: Python-Backend auf Port 8000 (ODER: make api-ts)
   make web         # Terminal 3: React-Oberfläche auf Port 5173
   ```
3. **Zentrale n8n-Kursinstanz verbinden (`make n8n-url`):**
   ```bash
   make n8n-url     # Öffnet Port 8000 im Codespace & zeigt deine flowdesk_url + /mock/v1-Brücke
   curl -s http://localhost:8000/health
   make n8n-privat  # Nach dem n8n-Test: stellt Port 8000 wieder sicher auf privat
   ```
4. **Ab Tag 04 – Zwischen 0-€-Mock und echtem EU Azure OpenAI wechseln:**
   ```bash
   make ki-live     # Schaltet LLM_PROVIDER=azure in .env aktiv (ohne Key auf der Festplatte!)
   make ki-mock     # Schaltet jederzeit zurück auf das kostenlose Mock-LLM
   make ki-status   # Prüft aktuellen KI-Modus und gesetzte Azure-Umgebungsvariablen
   make kosten      # Zeigt Token- und Kostenprotokoll aus kosten.jsonl
   ```
5. **Ab Tag 05 (Werkstatt Woche 1) – Komfort-Starter für alle drei Dienste:**
   Sobald du das Zusammenspiel von Mock-LLM, API und Web sicher beherrschst, startest du alles gebündelt in einem Terminal (oder über **Terminal → Run Task → `FlowDesk Komplettstart (ab Tag 05)`**):
   ```bash
   make start       # Startet [mock] + [api-py] + [web] gemeinsam (Strg+C beendet alle sauber)
   make start-ts    # Variante mit TypeScript-Backend [api-ts]
   ```
6. **Prüftests eines Kurstags ausführen:**
   ```bash
   cd api-py && pytest -m tag01 -v           # Variante Standard
   cd api-py && pytest -m tag01_pro -v       # Variante Fortgeschritten
   # TypeScript:
   cd api-ts && npm run test:tag01
   cd api-ts && npm run test:tag01-pro
   ```

## Zwei Varianten an jedem Tag

- **Standard (Low-Code & KI-geführt):** Du liest die bestehende Struktur, arbeitest mit klaren Specs für **Claude Code**, prüfst jeden Diff anhand von `docs/review-checkliste.md` und machst die `tagNN`-Prüftests grün.
- **Fortgeschritten (Deep-Dive & Edge-Cases):** Du implementierst zusätzliche Härtungen, Edge-Cases und Architektur-Erweiterungen und schaltest auch `tagNN_pro` bzw. `test:tagNN-pro` grün.

## Aufholen & Zurücksetzen bei Bedarf

- **Datenbank frisch aufsetzen:** Mit `make db-reset` stellst du Schema, Migrationen und Nordwerk-Seed-Daten jederzeit sauber wieder her.
- **Referenz bei Rückstand:** Da GitHub-Template-Repositories bewusst mit einem sauberen `main`-Branch starten, stellt dir das Dozententeam bei Bedarf gezielte Referenzstände aus `flowdesk-musterloesung` bereit, damit du ohne Reibungsverlust am aktuellen Kurstag weiterbauen kannst.

## Datenschutz & Secrets

Alle Firmen, Konten (`@nordwerk-service.example`, `@beispielkunde.example`), Verträge und Vorgänge sind **frei erfunden**. Dennoch gilt von Tag 1 an: **Niemals echte API-Keys (`AZURE_OPENAI_API_KEY`, `sk-...`), Passwörter oder reale Personendaten committen, in `.env` speichern oder ungeprüft in Prompts einfügen!** Unser `.claude/settings.json`-PreToolUse-Hook und `.githooks/pre-commit` prüfen jede Aktion automatisch.
