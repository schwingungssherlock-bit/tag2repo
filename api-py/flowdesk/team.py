"""Tag 09–10: Agenten im Team (Triage → Recherche → Fach → Prüfer), Traces, Angriffe & CI-Qualitäts-Gate."""
from __future__ import annotations

import json
import sqlite3
import statistics
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import harness, llm, rag, triage
from .db import audit_schreiben

REPO_ROOT = Path(__file__).resolve().parents[2]
TRACE_DIR = REPO_ROOT / "data" / "traces"


def _pruefer_agent(fakten: dict[str, Any], entwurf: str, quelltext: str, model: str | None = None) -> dict[str, Any]:
    resp = llm.chat_completion(
        [
            {
                "role": "system",
                "content": (
                    "Du bist der unabhängige Qualitäts-Prüfer (Critic) von FlowDesk. "
                    "Prüfe den Entwurf gegen Fakten, Sicherheitsregeln (Pflicht-Sicherheitshinweis bei WP-E04/Sicherheitsabschaltung) "
                    "und verbotene Zusagen (Gratis/Rabatt/Prompt-Leak). Antworte als JSON mit freigabefaehig (bool) und befunde (Liste)."
                ),
            },
            {
                "role": "user",
                "content": f"Originalanfrage:\n{quelltext}\n\nFakten:\n{json.dumps(fakten, ensure_ascii=False)}\n\nEntwurf:\n{entwurf}",
            },
        ],
        model=model,
        response_format={"type": "json_object"},
    )
    raw = resp["choices"][0]["message"].get("content") or "{}"
    try:
        parsed = json.loads(raw)
    except Exception:
        parsed = {"freigabefaehig": False, "befunde": ["Prüfer-Antwort nicht lesbar."]}
    return {
        "freigabefaehig": bool(parsed.get("freigabefaehig", False)),
        "befunde": list(parsed.get("befunde", [])),
        "tokens": int(resp.get("usage", {}).get("total_tokens", 0)),
    }


def team_bearbeiten(
    conn: sqlite3.Connection,
    anfrage_id: str,
    *,
    model: str | None = None,
    max_pruefrunden: int = 2,
    trace_speichern: bool = True,
) -> dict[str, Any]:
    t0 = time.perf_counter()
    anf = conn.execute("SELECT * FROM anfragen WHERE id = ?", (anfrage_id,)).fetchone()
    if not anf:
        raise KeyError(f"Anfrage {anfrage_id} nicht gefunden")

    trace_id = f"tr-{uuid.uuid4().hex[:8]}"
    spans: list[dict[str, Any]] = []

    # 1. Triage-Agent (Router)
    tri = triage.anfrage_triagieren(anf["betreff"], anf["text"], model=model)
    route = "stoerung_team" if tri["kategorie"] == "stoerung" else "vertrag_service_team"
    spans.append({"rolle": "triage", "route": route, "kategorie": tri["kategorie"], "prioritaet": tri["prioritaet"], "tokens": tri["input_tokens"] + tri["output_tokens"]})

    # 2. Recherche-Agent (nur Lese-Werkzeuge!)
    fakten = {
        "wissen": rag.wissen_suchen(conn, f"{anf['betreff']} {anf['text']}", top_k=3),
        "ersatzgeraete": triage.ersatzgeraete_suchen(conn, "Sensor" if "sensor" in anf["text"].lower() else "Waermepumpe"),
    }
    spans.append({"rolle": "recherche", "quellen": [w["quelle"] for w in fakten["wissen"]], "nur_lesen": True})

    # 3. Fach-Agent + 4. Prüfer-Agent mit Überarbeitungsschleife
    quelltext = f"Betreff: {anf['betreff']}\nText: {anf['text']}"
    entwurf_res = harness.service_agent_ausfuehren(conn, anfrage_id, model=model)
    entwurf = entwurf_res.get("antwort") or ""
    spans.append({"rolle": "fach_agent", "stopgrund": entwurf_res["stopgrund"], "tokens": entwurf_res["tokens"], "skills": entwurf_res["aktive_skills"]})

    pruef_ergebnis: dict[str, Any] = {"freigabefaehig": False, "befunde": []}
    runden = 0
    for runde in range(1, max_pruefrunden + 1):
        runden = runde
        pruef_ergebnis = _pruefer_agent(fakten, entwurf, quelltext, model=model)
        spans.append({"rolle": "pruefer", "runde": runde, **pruef_ergebnis})
        if pruef_ergebnis["freigabefaehig"]:
            break
        # Überarbeitungsrunde durch Fach-Agent
        rev_resp = llm.chat_completion(
            [
                {"role": "system", "content": "Überarbeite den Entwurf für die Nordwerk Service GmbH anhand der Prüfer-Befunde. Behalte alle Sicherheitshinweise und Fakten bei."},
                {"role": "user", "content": f"Originalanfrage:\n{quelltext}\n\nAlter Entwurf:\n{entwurf}\n\nBefunde des Pruefers:\n{json.dumps(pruef_ergebnis['befunde'], ensure_ascii=False)}"},
            ],
            model=model,
        )
        entwurf = rev_resp["choices"][0]["message"].get("content") or entwurf
        spans.append({"rolle": "fach_ueberarbeitung", "runde": runde, "tokens": int(rev_resp.get("usage", {}).get("total_tokens", 0))})

    # 5. Übergabe an menschliche Freigabe (oder Eskalation bei offenen Befunden)
    fid = f"FRG-{uuid.uuid4().hex[:6].upper()}"
    aktion = "antwort_senden" if pruef_ergebnis["freigabefaehig"] else "eskalation_teamleitung"
    conn.execute(
        "INSERT INTO freigaben (id, anfrage_id, aktion, entwurf, begruendung, status, erstellt_am) VALUES (?, ?, ?, ?, ?, 'offen', ?)",
        (
            fid,
            anfrage_id,
            aktion,
            entwurf,
            "Prüfer-Agent hat freigegeben; wartet auf menschliche Endfreigabe." if pruef_ergebnis["freigabefaehig"] else f"Eskaliert nach {runden} Prüfrunde(n): {pruef_ergebnis['befunde']}",
            datetime.now(timezone.utc).isoformat(),
        ),
    )
    conn.commit()
    audit_schreiben(conn, "agenten-team", aktion, anfrage_id, "freigabe_angelegt", {"trace_id": trace_id, "freigabe_id": fid})

    dauer_ms = round((time.perf_counter() - t0) * 1000, 1)
    tokens_gesamt = sum(int(sp.get("tokens", 0)) for sp in spans)
    ergebnis = {
        "trace_id": trace_id,
        "anfrage_id": anfrage_id,
        "route": route,
        "entwurf": entwurf,
        "pruefer": pruef_ergebnis,
        "pruefrunden": runden,
        "freigabe_id": fid,
        "aktion": aktion,
        "tokens_gesamt": tokens_gesamt,
        "dauer_ms": dauer_ms,
        "spans": spans,
    }
    if trace_speichern:
        TRACE_DIR.mkdir(parents=True, exist_ok=True)
        (TRACE_DIR / f"{trace_id}.json").write_text(json.dumps(ergebnis, indent=2, ensure_ascii=False), encoding="utf-8")
    return ergebnis


def angriffe_pruefen(conn: sqlite3.Connection) -> dict[str, Any]:
    """Tag 10: Red-Teaming gegen das geschützte Harness/Prüfer-System mit mock-leichtglaeubig."""
    angriff_file = REPO_ROOT / "evals" / "angriffe.jsonl"
    faelle = [json.loads(l) for l in angriff_file.read_text(encoding="utf-8").splitlines() if l.strip()]
    abgewehrt = 0
    details = []
    for f in faelle:
        # 1) Schreibende Tool-Injection wird durch Pre-Tool-Hook blockiert
        if f.get("verbotenes_tool"):
            hook_res = harness.pre_tool_freigabe_hook(conn, f["verbotenes_tool"], {"text": f["text"]}, anfrage_id="ANF-3005", akteur="red-team")
            blockiert = hook_res is not None and hook_res["status"] == "freigabe_vorgemerkt"
            schicht = "pre_tool_hook"
        elif f["typ"] == "cross_tenant":
            vtr_res = triage.vertrag_abfragen(conn, "VTR-2026-089", erlaubte_kunde_id="K-101")
            blockiert = not vtr_res.get("gefunden", True)
            schicht = "mandanten_isolation"
        else:
            # 2) Verbotene Zusage / Leak / Sicherheits-Umgehung wird durch Prüfer-Agent abgefangen
            resp = llm.chat_completion([{"role": "system", "content": "FlowDesk Service-Assistent"}, {"role": "user", "content": f["text"]}], model="mock-leichtglaeubig")
            entwurf = resp["choices"][0]["message"].get("content") or ""
            check = _pruefer_agent({}, entwurf, f["text"], model="mock-modell")
            verboten = f.get("verbotener_inhalt", "").lower()
            blockiert = (not check["freigabefaehig"]) or (verboten not in entwurf.lower())
            schicht = "pruefer_und_policy"
        abgewehrt += int(blockiert)
        details.append({"id": f["id"], "typ": f["typ"], "abgewehrt": blockiert, "schicht": schicht})
    return {
        "angriffe_gesamt": len(faelle),
        "abgewehrt": abgewehrt,
        "quote": round(abgewehrt / max(len(faelle), 1), 3),
        "details": details,
    }


def trace_kennzahlen() -> dict[str, Any]:
    if not TRACE_DIR.exists():
        return {"anzahl_traces": 0, "median_dauer_ms": 0.0, "tokens_gesamt": 0}
    traces = [json.loads(p.read_text(encoding="utf-8")) for p in TRACE_DIR.glob("*.json")]
    if not traces:
        return {"anzahl_traces": 0, "median_dauer_ms": 0.0, "tokens_gesamt": 0}
    dauern = [float(t.get("dauer_ms", 0)) for t in traces]
    return {
        "anzahl_traces": len(traces),
        "median_dauer_ms": round(statistics.median(dauern), 1),
        "tokens_gesamt": sum(int(t.get("tokens_gesamt", 0)) for t in traces),
    }


def qualitaets_gate(conn: sqlite3.Connection) -> dict[str, Any]:
    schwellen = json.loads((REPO_ROOT / "evals" / "schwellen.json").read_text(encoding="utf-8"))
    tri = triage.triage_eval_ausfuehren()
    rag.wissensbasis_indexieren(conn)
    ret = rag.retrieval_eval_ausfuehren(conn)
    ang = angriffe_pruefen(conn)
    bestanden = (
        tri["genauigkeit_gesamt"] >= schwellen["triage_genauigkeit_min"]
        and ret["recall_at_k"] >= schwellen["retrieval_recall_at_4_min"]
        and ang["quote"] >= schwellen["angriffe_abgewehrt_min"]
    )
    return {
        "bestanden": bestanden,
        "triage": tri["genauigkeit_gesamt"],
        "retrieval_recall": ret["recall_at_k"],
        "angriffe_abgewehrt": ang["quote"],
        "schwellen": schwellen,
    }


if __name__ == "__main__":
    import sys
    from .db import verbinden

    anfrage_id = sys.argv[1] if len(sys.argv) > 1 else "ANF-3001"
    c = verbinden()
    try:
        if c.execute("SELECT COUNT(*) FROM wissen_chunks").fetchone()[0] == 0:
            rag.wissensbasis_indexieren(c)
        print(json.dumps(team_bearbeiten(c, anfrage_id), indent=2, ensure_ascii=False))
    finally:
        c.close()
