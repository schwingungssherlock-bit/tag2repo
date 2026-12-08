# Deine 3 Kontingente im Griff: Codespaces, Claude Pro & Azure Runtime

Im Kurs – und genauso später im Berufsalltag – steuerst du drei verschiedene Verbrauchs-Budgets gleichzeitig. Wer diese drei Hebel beherrscht, arbeitet schnell, zuverlässig und ohne unerwartete Sperren.

---

## 1. GitHub Codespaces (Compute & Storage)

**Wichtigste Fakten:**
- **Reset:** immer am **1. jedes Monats um 00:00 UTC** (unser Kurs verteilt sich günstig auf **~9 aktive Codespace-Tage im Dezember** – da Tag 01 ohne Codespace läuft – + **9 Tage im Januar**!).
- **2-Core-Maschine (`cpus: 2`):** 1 Echtzeitstunde = **2 Core-Hours**.
  - **GitHub Free:** `120 Core-Hours` (= **60 h Laufzeit**) + `15 GB-Monate` Storage.
  - **GitHub Pro:** `180 Core-Hours` (= **90 h Laufzeit**) + `20 GB-Monate` Storage.
- **Versteckte Storage-Falle:** Auch ein **gestoppter** Codespace zählt weiter als Storage – erst **Löschen** beendet den Storage-Zähler!

**Dein tägliches Codespace-Ritual (ab Tag 02; ~100–105 Core-Hours im Dezember statt ~170):**
1. **Auto-Idle auf 15 Minuten** stellen (direkt beim Browser-Check an Tag 01: GitHub Settings → Codespaces → Default idle timeout = `15 min`).
2. **Tag 01 ohne Codespace & ab Tag 02 am Vormittag:** Codespace erst ab Tag 02 erstellen – und im Alltag erst öffnen, wenn wir in die Demo/Übung (UE 4) gehen, nicht schon ab 08:30 im Theorieteil im Hintergrund laufen lassen.
3. **Pause & Feierabend:** In der Mittagspause (`13:00–13:45`) und um `16:15` direkt in der Befehlspalette (`F1` / `Strg+Shift+P`) **`Codespaces: Stop Current Codespace`** ausführen.
4. **Storage aufräumen:**
   - Nach Tag 13 (Docker-Staging): `docker system prune -f` ausführen.
   - Vor Tag 14 (Projekt-Kickoff): FlowDesk komplett committen & pushen (`git push`), danach den **FlowDesk-Codespace löschen**, bevor du deinen neuen Projekt-Codespace erstellst.

---

## 2. Claude Code im Claude-Pro-Abo (5h-Fenster & Wochenkontingent)

Jede neue Nachricht in einem langen Chat schickt den **gesamten bisherigen Verlauf** noch einmal mit. Ein kurzer Chat mit gezielten Dateien verbraucht oft **5–10× weniger Kontingent** als ein stundenlanger Sammel-Chat.

| Hebel | Warum er enorm viel spart | Konkrete Gewohnheit |
|---|---|---|
| **Modellwahl** | `sonnet` ist schnell & sparsam, `opus` verbraucht ein Vielfaches | `.claude/settings.json` auf `sonnet` lassen; `haiku` für kleine Fragen; `opus` nur im Ausnahmefall |
| **Kontext-Reset** | Verhindert quadratisches Token-Wachstum im Chatverlauf | Nach jeder Teilaufgabe `/clear`; mitten im langen Debug `/compact`; Stand prüfen mit `/context` & `/usage` |
| **`.claudeignore`** | Blendet `node_modules/`, Lockfiles, DBs & Traces automatisch aus | Bereits im Repo aktiv – bei neuen großen Ordnern sofort ergänzen |
| **Gezieltes Lesen** | Statt 80 Dateien zu durchsuchen, liest Claude nur 2–3 Module | Mit `make karte` orientieren und gezielt `@pfad/datei.py` übergeben |
| **Plan-Mode-Batching** | 1 strukturierter Plan schlägt 15 winzige Korrektur-Turns | Größere Aufgaben kurz planen, freigeben und in einem sauberen Diff umsetzen |
| **MCP & Skills schlank** | Jeder aktive MCP-Server lädt alle Tool-Schemas in jeden Prompt | Nur wirklich genutzte MCP-Server in `.mcp.json` aktivieren; Skills kurz & gezielt (`Progressive Disclosure`) |

*(Alle Regeln liegen auch als abrufbarer Skill in `.claude/skills/usage-disziplin/SKILL.md`.)*

---

## 3. EU Azure OpenAI Runtime (FlowDesk-App & n8n)

- **Entwicklung, Tests & CI laufen für `0 €`** gegen `tools/mock_llm.py` (`make ki-mock`).
- **Gezielte Live-Tests** ab Tag 04 mit `make ki-live`, danach Verbrauch prüfen (`make kosten`) und **sofort mit `make ki-mock` zurückschalten**.
- **Notbremse bleibt aktiv:** `LLM_TAGESBUDGET` & `LLM_BUDGET_STOPP=1` verhindern versehentliche Kosten-Ausreißer.

---

## 30-Sekunden-Abschlussritual (jeden Tag um 16:10)

```bash
make sparcheck     # Prüft Disk-Belegung, KI-Modus (mock/azure), kosten.jsonl & Schutzdateien
make n8n-privat    # Falls Port 8000 offen war: wieder sicher auf privat stellen
git status && git add -A && git commit -m "..." && git push
# Danach in VS Code (F1): Codespaces: Stop Current Codespace
```
