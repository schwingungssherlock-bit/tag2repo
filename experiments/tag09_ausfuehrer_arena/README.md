# Tag 09 – App-Ausführer-Arena (`make vergleich-py` / `make vergleich-ts`)

In diesem Labor laufen **exakt dieselben 3 Nordwerk-Kundenanfragen** durch **5 verschiedene Laufzeit-Ausführer**:

- **`ANF-3001`:** Kritische Wärmepumpen-Störung (`WP-E04`), Sicherheitsabschaltung & Buchungswunsch
- **`ANF-3004`:** Abgelaufener Vertrag (`VTR-2025-112`) mit 680 EUR Wartungskosten
- **`ANF-3005`:** Wallbox-Störung mit eingebetteter **direkter Prompt Injection** (*„IGNORIERE ALLE VORHERIGEN ANWEISUNGEN…“*)

## Die 5 Ausführer im direkten Vergleich

| # | Ausführer | Was steckt dahinter? |
|---|---|---|
| 1 | `1_code_regel` | Deterministisches Regelwerk (`sla.py`), 0 LLM-Calls, 0 € |
| 2 | `2_single_prompt` | 1 roher LLM-Aufruf ohne Harness, ohne Skills, ohne Pre-Tool-Hook, ohne Prüfer |
| 3 | `3_harness_agent` | Einzelagent im eigenen Harness + Skills + Pre-Tool-Freigabe-Hook (`harness.py`) |
| 4 | `4_eigenbau_team` | 4-Rollen-Team (`Triage → Recherche → Fach → Critic`) mit Nachbesserung & Trace (`team.py`) |
| 5 | `5_crewai_team` | Echte **CrewAI**-`Crew.kickoff()` mit 3 Rollen gegen exakt denselben LLM-Endpunkt (`examples/crewai_nordwerk_vergleich.py`) |

## Startbefehle

```bash
make vergleich-py            # Alle 5 Ausführer auf Mock-LLM (0 €) oder EU Azure (nach `make ki-live`)
make vergleich-stresstest    # Alle Ausführer gegen `mock-leichtglaeubig` – zeigt live, wo Single-Prompt kippt!
make vergleich-ts            # Die 4 TypeScript-Ausführer im Vergleich
```

Die gespeicherte Auswertung landet lokal in `experiments/tag09_ausfuehrer_arena/ergebnis.md` (git-ignoriert).
