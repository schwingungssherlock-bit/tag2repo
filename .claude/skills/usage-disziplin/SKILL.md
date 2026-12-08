---
name: usage-disziplin
description: Schont das 5h-/Wochenkontingent von Claude Code (Claude Pro), GitHub Codespaces Compute/Storage (120/180 Core-Hours, 15/20 GB) und EU-Azure-Runtime-Tokens durch disziplinierte Kontext-, Modell- und Laufzeit-Hygiene.
trigger_keywords: ["usage", "kontingent", "limit", "budget", "tokens", "codespace", "storage", "sparen", "compact", "clear"]
---

# Skill: Usage- & Ressourcen-Disziplin (Claude Pro · Codespaces · Azure Runtime)

Nutze diesen Skill immer, wenn eine Sitzung lang wird, das 5-Stunden-Kontingent geschont werden muss oder Fragen zu Compute, Storage und Tokenkosten auftauchen.

## 1. Claude Code (Claude Pro 5h- & Wochenkontingent)
1. **Standardmodell `sonnet` halten:** Arbeite im Alltag mit `sonnet` (in `.claude/settings.json` voreingestellt). Nutze `haiku` für reine Formatierungen, Zusammenfassungen oder einfache Rückfragen; greife nur bei wirklich kniffligen Architektur-Blockaden gezielt zu `opus`.
2. **Kontext klein halten (jeder Turn zahlt die gesamte Historie neu!):**
   - Nach jeder abgeschlossenen Teilaufgabe sofort `/clear` (oder neuen Chat in der Seitenleiste) starten.
   - Wenn mitten in einem langen Debug-Faden das Fenster wächst, gezielt `/compact` nutzen und den aktuellen Stand mit `/context` bzw. `/usage` prüfen.
3. **Gezielte Kontext-Übergabe statt Repo-Scan:**
   - Übergebe konkrete Dateien mit `@datei` (z. B. `@api-py/flowdesk/sla.py`) und orientiere dich vorab mit `make karte`.
   - Pflege `.claudeignore` (`node_modules/`, `package-lock.json`, `dist/`, `data/traces/`, `*.db`), damit kein Rauschen ins Fenster rutscht.
4. **Plan Mode & Batching:** Bündle zusammengehörige Änderungen in einem klaren Auftrag (Plan Mode vor Multi-File-Edits), statt 15 winzige Hin-und-Her-Nachrichten abzuschicken.
5. **MCP & Skills bewusst schlank halten (Progressive Disclosure):** Jeder aktive MCP-Server injiziert seine Tool-Schemas in jeden Prompt. Halte nur benötigte Server in `.mcp.json` aktiv und schreibe kurze, fokussierte `SKILL.md`-Pakete.

## 2. GitHub Codespaces (Compute & Storage)
1. **Start-/Stop-Ritual:** Starte deinen Codespace im Vermittlungsteil erst ab der Demo/Übung (UE 4), stoppe ihn in der Mittagspause (13:00–13:45) sowie pünktlich um 16:15 über `Codespaces: Stop Current Codespace` und stelle dein Auto-Idle-Timeout auf **15 Minuten**.
2. **Storage aktiv pflegen:** Auch gestoppte Codespaces zählen zum monatlichen GB-Kontingent!
   - Nach Docker-Staging (Tag 13): `docker system prune -f` ausführen.
   - Vor dem Projekt-Kickoff (Tag 14): FlowDesk sauber committen & pushen (`git push`), danach den alten FlowDesk-Codespace **löschen**, bevor du den Projekt-Codespace anlegst.

## 3. EU Azure OpenAI Runtime (App & n8n)
1. **0-€-Standard für Entwicklung & CI:** Arbeite standardmäßig auf `make ki-mock` (`tools/mock_llm.py`) und wechsle nur für gezielte Live-Prüfungen auf `make ki-live`.
2. **Sofort zurückschalten & messen:** Nach jedem Live-Test `make kosten` prüfen und mit `make ki-mock` zurückwechseln. Führe am Tagesende kurz `make sparcheck` aus.
