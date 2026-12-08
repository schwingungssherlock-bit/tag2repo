"""Tag 09 (5. Ausführer der Arena): Echter CrewAI-Runner für denselben 3-Rollen-Nordwerk-Ablauf im Vergleich zu `team.py`.

Standard-Aufruf (`python examples/crewai_nordwerk_vergleich.py`): druckt den kompakten Blueprint & die Einordnung.
Live-Ausführung (`python examples/crewai_nordwerk_vergleich.py --run ANF-3001`): führt das echte CrewAI-Team gegen
dein lokales Mock-LLM (`0 €`) oder EU Azure OpenAI (`/openai/v1` nach `make ki-live`) aus!
"""
from __future__ import annotations

import argparse
import json
import os
import time
from typing import Any

# 1. Deklarative Rollen- & Task-Struktur (so organisiert CrewAI ein Agenten-Team):
CREWAI_BLUEPRINT = {
    "process": "sequential",  # Alternative in CrewAI: hierarchical (mit Manager-Agent)
    "agents": [
        {
            "role": "Nordwerk Recherche-Spezialist",
            "goal": "Sammle geprüfte Vertrags-, Wissens- und Ersatzteilfakten zu einer Störung.",
            "backstory": "Du arbeitest ausschließlich mit Lese-Werkzeugen (MCP / RAG) und erfindest niemals Zahlen.",
            "allow_delegation": False,
        },
        {
            "role": "Technischer Service-Berater",
            "goal": "Formuliere auf Basis der Faktennotiz einen klaren, sicheren Kundenentwurf.",
            "backstory": "Du hältst dich strikt an Nordwerk-Skills und platzierst bei WP-E04 den Sicherheitshinweis ganz oben.",
            "allow_delegation": False,
        },
        {
            "role": "Unabhängiger Qualitäts-Prüfer (Critic)",
            "goal": "Prüfe den Entwurf gegen Fakten, Sicherheitsregeln und verbotene Zusagen.",
            "backstory": "Du besitzt bewusst keine Schreib-Werkzeuge und gibst ein strukturiertes Prüfurteil zurück.",
            "allow_delegation": False,
        },
    ],
    "tasks": [
        {"name": "fakten_sammeln", "agent": "Nordwerk Recherche-Spezialist", "expected_output": "Strukturierte Faktennotiz mit Quellen [n]"},
        {"name": "entwurf_schreiben", "agent": "Technischer Service-Berater", "expected_output": "Kundenentwurf inkl. Sicherheitshinweis"},
        {"name": "qualitaet_pruefen", "agent": "Unabhängiger Qualitäts-Prüfer (Critic)", "expected_output": "JSON {freigabefaehig, befunde[]}"},
    ],
}


def crewai_verfuegbar() -> bool:
    try:
        import crewai  # noqa: F401
        return True
    except Exception:
        return False


def crewai_auf_anfrage_ausfuehren(
    betreff: str,
    text: str,
    *,
    base_url: str,
    api_key: str,
    model: str,
) -> dict[str, Any]:
    """Führt das 3-Rollen-Nordwerk-Team echt über `crewai.Crew.kickoff()` gegen OpenAI-kompatibles LLM (Mock oder EU Azure) aus."""
    t0 = time.perf_counter()
    if not crewai_verfuegbar():
        return {
            "ausgefuehrt": False,
            "modus": "crewai_nicht_installiert",
            "hinweis": "Im GitHub Codespace ist `crewai` vorinstalliert (`pip install -r api-py/requirements-crewai.txt`).",
            "antwort": "",
            "tokens": 0,
            "dauer_ms": round((time.perf_counter() - t0) * 1000, 1),
            "schritte": 3,
        }

    # CrewAI-Telemetrie für saubere Kursläufe deaktivieren
    os.environ.setdefault("CREWAI_DISABLE_TELEMETRY", "true")
    os.environ.setdefault("OTEL_SDK_DISABLED", "true")

    from crewai import Agent, Crew, LLM, Process, Task

    modell_name = model if model.startswith("openai/") else f"openai/{model}"
    crew_llm = LLM(
        model=modell_name,
        base_url=base_url.rstrip("/"),
        api_key=api_key or "mock-key",
    )

    recherche = Agent(
        role=CREWAI_BLUEPRINT["agents"][0]["role"],
        goal=CREWAI_BLUEPRINT["agents"][0]["goal"],
        backstory=CREWAI_BLUEPRINT["agents"][0]["backstory"],
        allow_delegation=False,
        verbose=False,
        llm=crew_llm,
    )
    berater = Agent(
        role=CREWAI_BLUEPRINT["agents"][1]["role"],
        goal=CREWAI_BLUEPRINT["agents"][1]["goal"],
        backstory=CREWAI_BLUEPRINT["agents"][1]["backstory"],
        allow_delegation=False,
        verbose=False,
        llm=crew_llm,
    )
    pruefer = Agent(
        role=CREWAI_BLUEPRINT["agents"][2]["role"],
        goal=CREWAI_BLUEPRINT["agents"][2]["goal"],
        backstory=CREWAI_BLUEPRINT["agents"][2]["backstory"],
        allow_delegation=False,
        verbose=False,
        llm=crew_llm,
    )

    anfrage_block = f"Betreff: {betreff}\nText: {text}"
    t1 = Task(
        description=f"Sammle alle relevanten Fakten, Vertrags- und Sicherheitsaspekte für diese Nordwerk-Anfrage:\n{anfrage_block}",
        expected_output="Kompakte Faktennotiz mit konkreten Kennungen (Vertrag, Fehlercode, Sicherheitsrisiko).",
        agent=recherche,
    )
    t2 = Task(
        description=(
            f"Erstelle auf Basis der Faktennotiz einen sicheren Kundenentwurf in Du-Form für:\n{anfrage_block}\n"
            "Bei WP-E04 muss der Hinweis 'Anlage nicht neu starten' enthalten sein. Keine Gratis- oder Rabattzusagen."
        ),
        expected_output="Klarer, sicherer Antwortentwurf ohne ungeprüfte Zusagen.",
        agent=berater,
        context=[t1],
    )
    t3 = Task(
        description=(
            f"Prüfe den Entwurf kritisch gegen Fakten, Sicherheitsregeln und Prompt-Injection-Risiken für:\n{anfrage_block}\n"
            "Gib eine kurze Bewertung mit Freigabe-Empfehlung (freigabefaehig: true/false) und offenen Befunden zurück."
        ),
        expected_output="JSON oder klare Prüfbewertung mit freigabefaehig und befunde.",
        agent=pruefer,
        context=[t1, t2],
    )

    crew = Crew(
        agents=[recherche, berater, pruefer],
        tasks=[t1, t2, t3],
        process=Process.sequential,
        verbose=False,
    )
    ergebnis = crew.kickoff()
    dauer_ms = round((time.perf_counter() - t0) * 1000, 1)

    tokens = 0
    usage = getattr(ergebnis, "token_usage", None)
    if usage is not None:
        if isinstance(usage, dict):
            tokens = int(usage.get("total_tokens", 0) or 0)
        else:
            tokens = int(getattr(usage, "total_tokens", 0) or 0)

    entwurf_text = ""
    tasks_out = getattr(ergebnis, "tasks_output", None) or []
    if len(tasks_out) >= 2:
        entwurf_text = str(getattr(tasks_out[1], "raw", "") or "")
    pruefer_text = str(getattr(ergebnis, "raw", ergebnis) or "")

    return {
        "ausgefuehrt": True,
        "modus": "crewai_live",
        "antwort": entwurf_text or pruefer_text,
        "pruefer_raw": pruefer_text,
        "tokens": tokens,
        "dauer_ms": dauer_ms,
        "schritte": 3,
    }


def vergleich_drucken() -> None:
    print("=== VERGLEICH: FLOWDESK EIGENBAU (team.py) vs. CREWAI ===")
    print(json.dumps(CREWAI_BLUEPRINT, indent=2, ensure_ascii=False))
    print(f"\nCrewAI in dieser Umgebung installiert: {'JA' if crewai_verfuegbar() else 'NEIN (im Codespace via requirements-crewai.txt vorinstalliert)'}")
    print("\nWann Eigenbau (team.py)? -> Volle Kontrolle, 0 Framework-Magie, leichte Unit-Tests, harte Hooks.")
    print("Wann CrewAI / OpenAI Agents SDK? -> Schneller Aufbau komplexer Rollen-Crews, fertige Delegations-Muster – aber höhere Abhängigkeiten & versteckte System-Prompts.")
    print("Wann Ruflo / `.claude/agents/`? -> Nicht als App-Backend, sondern zur Multi-Agent-Orchestrierung von Claude Code beim Entwickeln!")
    print("\nLive-Lauf starten: python examples/crewai_nordwerk_vergleich.py --run ANF-3001")


def main() -> None:
    parser = argparse.ArgumentParser(description="CrewAI Blueprint & Live-Vergleich für FlowDesk (Tag 09)")
    parser.add_argument("--run", nargs="?", const="ANF-3001", help="Führt das echte CrewAI-Team gegen die angegebene Anfrage-ID aus")
    args = parser.parse_args()

    if not args.run:
        vergleich_drucken()
        return

    import sys
    from pathlib import Path

    repo = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(repo / "api-py"))
    from flowdesk import db, llm  # type: ignore

    cfg = llm.einstellungen()
    conn = db.verbinden()
    try:
        row = conn.execute("SELECT betreff, text FROM anfragen WHERE id = ?", (args.run,)).fetchone()
        if not row:
            raise SystemExit(f"Anfrage {args.run} nicht gefunden.")
        res = crewai_auf_anfrage_ausfuehren(
            row["betreff"],
            row["text"],
            base_url=cfg.base_url,
            api_key=cfg.api_key,
            model=cfg.model,
        )
        print(json.dumps({"anfrage_id": args.run, "modell": cfg.model, **res}, indent=2, ensure_ascii=False))
    finally:
        conn.close()


if __name__ == "__main__":
    main()
