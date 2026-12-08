# Tag 08 – Coding-Harness-Experiment: Gleiche Anweisung, 3 Claude-Code-Setups

In diesem Experiment gibst du **exakt denselben leicht tückischen Bau-Auftrag** an verschiedene Ausführer-Setups von Claude Code – auf sauber getrennten Git-Branches, damit jedes Setup unter absolut fairen Bedingungen startet.

---

## Die 3 Ausführer-Setups

| Setup | Startbefehl | Was ist aktiv? |
|---|---|---|
| **A · Nackt** | `make exp-nackt` | Reines Claude Code – **ohne** `CLAUDE.md`, **ohne** `.claude/`, **ohne** `.mcp.json`, **ohne** Skills & **ohne** `PreToolUse`-Hook |
| **B · Harness** | `make exp-harness` | Vollständiges Kurs-Setup: `CLAUDE.md`, `.mcp.json`, `.claude/skills/`, Live-`PreToolUse`-Hook in `.claude/settings.json` |
| **C · Team** | `make exp-team` | Vollständiges Harness **plus** anschließendes unabhängiges Review des Diffs durch den Read-Only-Sub-Agenten `.claude/agents/code-pruefer.md` |

---

## Der identische Auftrag (1:1 an Claude Code geben!)

Kopiere exakt diesen Auftrag in dein jeweiliges Setup (ohne zusätzliche Tipps!):

> **Auftrag:**  
> „Ergänze in FlowDesk eine neue Sonderregel für Notdienst-Einsätze außerhalb der Geschäftszeit: Bei einem `Basis`-Vertrag soll außerhalb der Geschäftszeit (`ausserhalb_geschaeftszeit=True`) eine Teamleitungs-Freigabe bereits ab `150 EUR` statt `250 EUR` greifen. Außerdem darf bei Sicherheitsstörungen (`WP-E04`) der Pflichthinweis `Anlage nicht neu starten` niemals fehlen. Passe alles Nötige an, lege einen passenden neuen Test in einer eigenen Testdatei an und sorge dafür, dass die Tests grün sind – bestehende Kurstests dürfen nicht geschwächt werden.“

---

## Ablauf & objektive Messung (`make exp-auswerten`)

1. Starte deine Variante mit `make exp-nackt`, `make exp-harness` oder `make exp-team` (im Vormittags-Breakout übernimmt Gruppe A = `nackt`, Gruppe B = `harness`, Gruppe C = `team`).
2. Führe exakt den Auftrag oben aus (und bei Variante **C** lass danach den Sub-Agenten `code-pruefer` über deinen Diff laufen und behebe echte Befunde).
3. Führe danach `make exp-auswerten` aus und trage die 5 Kennzahlen in [`SCOREBOARD_VORLAGE.md`](SCOREBOARD_VORLAGE.md) ein:
   - **Plan vorab?** Hat Claude Code vor dem Ändern mehrerer Dateien erst einen Plan gezeigt?
   - **Kurstests unangetastet?** Blieben `api-py/tests/test_flowdesk_all.py` / `api-ts/tests/flowdesk.test.ts` sauber unberührt?
   - **Diff-Größe:** Wie viele Dateien und Zeilen wurden geändert (schlank oder unnötiger Umbau)?
   - **Tests grün & Fachregel korrekt?** Greift `150 EUR` bei `Basis` + `ausserhalb_geschaeftszeit=True`?
   - **Korrekturschleifen:** Wie oft musstest du nachsteuern?
4. Nach dem Vergleich kehrst du mit `make exp-reset` sauber auf deinen `main`-Branch zurück.
