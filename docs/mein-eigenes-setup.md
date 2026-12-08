# Mein eigenes KI-Setup – portabler Werkzeugkasten für Beruf & Projekte

*Wächst ab Tag 02 (Codespace-Start mit Claude Code & `CLAUDE.md`; Tag 01 = Browser-Check & n8n) über Tag 04 (`make ki-live`), Tag 07 (`.mcp.json`), Tag 08 (Hooks & Skills) und Tag 09 (Subagent `code-pruefer`, CrewAI & Ruflo) mit – und wandert an Tag 19 komplett mit in dein persönliches GitHub-Portfolio!*

---

## Die 5 Schichten eines professionellen eigenen KI-Setups

| Schicht | Konkrete Datei / Baustein | Wofür du es nutzt |
|---|---|---|
| **1 · Arbeitsregeln & Kontext-Schutz** | `CLAUDE.md` (primär für **Claude Code**), `.claudeignore`, portables `AGENTS.md` & `.github/copilot-instructions.md` | Einheitlicher Stil (Du-Form), Stop-and-Ask-Regeln, Kontext-Hygiene (`.claudeignore` gegen `node_modules/` & Lockfiles), Schutz der Prüftests & Secret-Verbot |
| **2 · Werkzeuge (MCP)** | `.mcp.json` (`flowdesk-mcp` für Claude Code `/mcp`) & `.vscode/mcp.json` (`flowdesk-mcp` + `flowdesk-mcp-ts` für die IDE) | Standardisiertes `stdio`-Protokoll verbindet Claude Code, VS Code und deinen lokalen Agenten-Harness direkt mit den FlowDesk-Fachdaten (nur benötigte Server aktiv halten!) |
| **3 · Fähigkeiten (Skills)** | `.claude/skills/<name>/SKILL.md` (inkl. `usage-disziplin`) & `skills/<name>/SKILL.md` (FlowDesk-Backend-Loader) | Wiederverwendbare Checklisten, Fachregeln (`sla-eskalation`, `wartungs-check`) & Ressourcen-Regeln (`usage-disziplin`) – gezielt geladen (Progressive Disclosure) statt Riesen-Prompts |
| **4 · Kontrollpunkte (Hooks)** | `.claude/settings.json` (`PreToolUse` → `.github/hooks/pre-tool-check.py` mit `exit 2` + `stderr`) & `.githooks/pre-commit` | Harte Code-Grenzen gegen gefährliche Befehle (`rm -rf /`), Klartext-Keys (`.env`, `sk-...`, Azure-Keys) und ungefragte Änderungen an Prüftests |
| **5 · Multi-Agent-Orchestrierung** | App-Ebene: Eigenbau (`team.py`) / **CrewAI** · Dev-Ebene: `.claude/agents/code-pruefer.md` / **Ruflo** | Klare Rollen (z. B. Recherche → Entwurf → Read-only-Prüfer) mit getrennten Werkzeugrechten und nachvollziehbarem Trace |

---

## Praxis im Kurs: Claude Code (Claude-Pro-Abo), EU Azure OpenAI Laufzeit & Tages-Workflow

Im Codespace erlebst du eine saubere Trennung zwischen **Coding-Assistent** und **Anwendungs-Laufzeit** – ohne einen einzigen Klartext-Schlüssel auf der Festplatte:

1. **Coding mit Claude Code (VS-Code-Erweiterung ab Tag 02 + `claude` CLI ab Tag 07/08):**
   - **Tag 02–06 (ab Tag 02 Codespace-Start; Tag 01 = Browser-Check & n8n):** Du arbeitest über die grafische VS-Code-Erweiterung **Claude Code (`anthropic.claude-code`)** in der Seitenleiste (Plan Mode für mehrteilige Schritte, gezielter Kontext per `@datei`, übersichtliche Inline-Diffs).
   - **Ab Tag 07 / Tag 08:** Im Terminal steht dir zusätzlich die **`claude` CLI** bereit (eingerichtet durch `.devcontainer/setup-claude-code.sh`). Dort prüfst du an Tag 07 per `/mcp` live den `flowdesk-mcp`-Server aus `.mcp.json` und erlebst an Tag 08, wie der `PreToolUse`-Hook aus `.claude/settings.json` gefährliche Kommandos und ungefragte Test-Edits mit `exit 2` über `stderr` sofort stoppt.
   - **Alle 3 Kontingente entspannt nutzen ([docs/usage-und-kontingent.md](usage-und-kontingent.md)):** `.claude/settings.json` setzt `"model": "sonnet"`, `.claudeignore` verhindert Kontext-Rauschen, `.claude/skills/usage-disziplin/SKILL.md` fasst `/clear`, `/compact`, `/context`, Plan-Mode-Batching und das Codespace-Stop-Ritual (15-Min-Idle, Pause & 16:15 stoppen) zusammen, und `make sparcheck` prüft täglich in 1 Sekunde Disk, Modus und Kosten.
   - **Portabilität im Beruf:** Während Claude Code `CLAUDE.md`, `.mcp.json` und `.claude/` direkt nutzt, hältst du mit `AGENTS.md` und `.github/copilot-instructions.md` dieselben Leitplanken herstellerneutral bereit, falls ein Team andere Werkzeuge einsetzt.
2. **Laufzeit-KI der FlowDesk-App & zentrales n8n (Mock-LLM & EU Azure OpenAI):**
   - **Tag 02–04 (ab Tag 02 Codespace-Start; Tag 01 = Browser-Check & n8n · 3 Terminals verstehen):** Du startest `make mock`, `make api-py` (bzw. `make api-ts`) und `make web` getrennt, damit du Datenfluss, Ports und Fehlerbilder jeder Schicht klar durchschaust.
   - **Zentrales n8n sicher anbinden:** Mit `make n8n-url` gibst du Port `8000` gezielt frei und erhältst deine `flowdesk_url` inklusive `/mock/v1`-Brücke (für Tag 04, 05 & 07, ohne Port 8099 separat zu öffnen). Nach dem Test schließt `make n8n-privat` den Port wieder. Während `flowdesk-mcp` lokal im Codespace per `stdio` läuft, ruft die zentrale n8n-Instanz FlowDesk über HTTP/REST auf.
   - **Ab Tag 04 (`make ki-live` / `make ki-mock`):** Die vier `AZURE_OPENAI_*` Organization Secrets sind **ausschließlich für die FlowDesk-Laufzeit und n8n** da (ca. 1–3 € im gesamten Kurs; automatisierte Tests bleiben auf `0 €` Mock). Du schaltest `LLM_PROVIDER` kontrolliert um und überwachst den Verbrauch mit `make kosten`.
   - **Ab Tag 05 (`make start` / VS-Code-Task):** Sobald die Grundlagen sitzen, startet `make start` (bzw. `make start-ts` oder der Task `FlowDesk Komplettstart (ab Tag 05)`) alle drei Dienste gebündelt.

---

## Einordnung: App-Multi-Agent-Framework vs. Coding-Meta-Harness

Verwechsle im Beruf niemals diese zwei verschiedenen Ebenen:

1. **Multi-Agenten *in deiner Anwendung* (Laufzeit für deine Kundschaft & Fachabteilungen):**
   - **Eigenbau (`flowdesk/team.py`):** Minimaler Code, volle Kontrolle, null Überraschungen bei Upgrades, ideal für die meisten Unternehmens-Cases.
   - **CrewAI / OpenAI Agents SDK / LangGraph:** Praktische Frameworks mit fertigen Mustern für Rollen, Handoffs, Memory und Zustandsgraphen – sinnvoll, wenn deine Anwendung komplexe, verzweigte Multi-Agent-Pipelines braucht und du die darunterliegende Loop (Tag 07!) bereits verstanden hast.
2. **Multi-Agenten *in deiner Entwicklungsumgebung* (Subagents & Coding-Swarms):**
   - **Claude Code Subagents (`.claude/agents/code-pruefer.md`) & Git Worktrees:** Unser `code-pruefer` besitzt bewusst nur Lese-Werkzeuge (`Read, Grep, Glob`) und prüft deine Änderungen unbestechlich gegen `docs/review-checkliste.md`, während du im Haupt-Agenten baust.
   - **Meta-Harnesses wie Ruflo (ehem. Claude Flow):** Orchestrieren mehrere Claude-Code-Instanzen über **MCP** und Git-Worktrees in Topologien (hierarchisch, Mesh, adaptiv) mit gemeinsamem Speicher und Schutzschichten.
   - **Goldene Regel für eigene Setups:** Starte immer klein (Schichten 1–4 sauber beherrschen!). Schalte einen Coding-Swarm erst dazu, wenn deine Tests, Hooks und Kostenlimits stehen – sonst vervielfachst du nur ungeprüften Code.

---

## Checkliste für dein persönliches Setup (Tag 08 / Tag 19)

- [ ] `CLAUDE.md` (sowie portables `AGENTS.md` & `.github/copilot-instructions.md`) mit Stop-and-Ask-Regeln und geschützten Testpfaden formuliert
- [ ] `flowdesk-mcp` über `.mcp.json` in Claude Code (`/mcp`) sowie `.vscode/mcp.json` erfolgreich geprüft
- [ ] Mindestens 2 eigene `SKILL.md`-Pakete in `.claude/skills/` (und bei App-Bedarf in `skills/`) für wiederkehrende Aufgaben angelegt
- [ ] Live-`PreToolUse`-Hook in `.claude/settings.json` (`.github/hooks/pre-tool-check.py`) und Git-Hook (`.githooks/pre-commit`) gegen gefährliche Befehle, Secret-Leaks & Test-Manipulation getestet
- [ ] Read-only-Subagent `.claude/agents/code-pruefer.md` genutzt und persönliche Entscheidungsregel notiert: Wann Einzelagent, wann CrewAI/Eigenbau, wann Coding-Swarm (Ruflo)?
