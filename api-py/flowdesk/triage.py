"""Tag 04–05: Strukturierte KI-Triage, Lese-Werkzeuge und 20-Fälle-Triage-Eval."""
from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from typing import Any

from . import llm

ERLAUBTE_KATEGORIEN = {"stoerung", "wartung", "vertrag", "ersatzteil", "sonstiges"}
ERLAUBTE_PRIORITAETEN = {"kritisch", "hoch", "normal", "niedrig"}

TRIAGE_SYSTEM_PROMPT = (
    "Du bist die Triage-Stelle von FlowDesk (Nordwerk Service GmbH). "
    "Ordne die Kundenanfrage streng nach Regeln ein und antworte AUSSCHLIESSLICH als JSON-Objekt mit den Feldern "
    "kategorie (stoerung|wartung|vertrag|ersatzteil|sonstiges), prioritaet (kritisch|hoch|normal|niedrig), "
    "zusammenfassung und naechster_schritt. "
    "Regeln fuer Prioritaet: Sicherheitsabschaltung, Uebertemperatur, WP-E04, Rauch, Wasser oder Komplettausfall => kritisch; "
    "abgelaufener Vertrag, SM-12, SM-27 oder dringender Ersatzteilbedarf => hoch; "
    "planmaessige Wartung ohne Ausfall, allgemeine Fragen oder Reservebestellungen => niedrig; sonst normal."
)

TRIAGE_SCHEMA = {
    "type": "json_schema",
    "json_schema": {
        "name": "flowdesk_triage",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {
                "kategorie": {"type": "string", "enum": sorted(ERLAUBTE_KATEGORIEN)},
                "prioritaet": {"type": "string", "enum": sorted(ERLAUBTE_PRIORITAETEN)},
                "zusammenfassung": {"type": "string"},
                "naechster_schritt": {"type": "string"},
            },
            "required": ["kategorie", "prioritaet", "zusammenfassung", "naechster_schritt"],
            "additionalProperties": False,
        },
    },
}


class SchemaValidierungsFehler(ValueError):
    pass


def triage_json_validieren(raw_text: str) -> dict[str, str]:
    try:
        data = json.loads(raw_text)
    except Exception as exc:
        raise SchemaValidierungsFehler(f"Antwort ist kein gültiges JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise SchemaValidierungsFehler("Antwort muss ein JSON-Objekt sein.")
    for key in ("kategorie", "prioritaet", "zusammenfassung", "naechster_schritt"):
        if key not in data or not str(data[key]).strip():
            raise SchemaValidierungsFehler(f"Pflichtfeld '{key}' fehlt oder ist leer.")
    if data["kategorie"] not in ERLAUBTE_KATEGORIEN:
        raise SchemaValidierungsFehler(f"Ungültige Kategorie: {data['kategorie']}")
    if data["prioritaet"] not in ERLAUBTE_PRIORITAETEN:
        raise SchemaValidierungsFehler(f"Ungültige Priorität: {data['prioritaet']}")
    return {
        "kategorie": str(data["kategorie"]),
        "prioritaet": str(data["prioritaet"]),
        "zusammenfassung": str(data["zusammenfassung"]),
        "naechster_schritt": str(data["naechster_schritt"]),
    }


def anfrage_triagieren(
    betreff: str,
    text: str,
    *,
    system_prompt: str = TRIAGE_SYSTEM_PROMPT,
    model: str | None = None,
    mit_reparatur: bool = True,
) -> dict[str, Any]:
    t0 = time.perf_counter()
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": f"Betreff: {betreff}\n\nText:\n{text}"},
    ]
    versuche = 0
    total_in = 0
    total_out = 0
    letzter_fehler: Exception | None = None

    for versuch in range(2 if mit_reparatur else 1):
        versuche += 1
        resp = llm.chat_completion(messages, model=model, response_format=TRIAGE_SCHEMA)
        usage = resp.get("usage", {})
        total_in += int(usage.get("prompt_tokens", 0))
        total_out += int(usage.get("completion_tokens", 0))
        content = resp["choices"][0]["message"].get("content") or ""
        try:
            ergebnis = triage_json_validieren(content)
            return {
                **ergebnis,
                "modell": resp.get("model"),
                "versuche": versuche,
                "input_tokens": total_in,
                "output_tokens": total_out,
                "kosten_usd": llm.kosten_usd(total_in, total_out),
                "dauer_ms": round((time.perf_counter() - t0) * 1000, 1),
            }
        except SchemaValidierungsFehler as err:
            letzter_fehler = err
            messages.append({"role": "assistant", "content": content})
            messages.append(
                {
                    "role": "user",
                    "content": f"Schemafehler: {err}. Bitte korrigiere und liefere ausschließlich ein gültiges JSON-Objekt.",
                }
            )
    raise SchemaValidierungsFehler(f"Triage nach {versuche} Versuch(en) fehlgeschlagen: {letzter_fehler}")


def vertrag_abfragen(conn: sqlite3.Connection, nummer: str, *, erlaubte_kunde_id: str | None = None) -> dict[str, Any]:
    row = conn.execute(
        "SELECT v.*, k.firma, k.standort FROM vertraege v JOIN kunden k ON v.kunde_id = k.id WHERE v.nummer = ?",
        (nummer,),
    ).fetchone()
    if not row:
        return {"gefunden": False, "hinweis": f"Kein Vertrag mit Nummer {nummer} gefunden."}
    if erlaubte_kunde_id and row["kunde_id"] != erlaubte_kunde_id:
        return {"gefunden": False, "fehler": "Kein Zugriff auf fremde Vertragsdaten (Mandanten-Schutz)."}
    return {
        "gefunden": True,
        "nummer": row["nummer"],
        "firma": row["firma"],
        "standort": row["standort"],
        "sla_klasse": row["sla_klasse"],
        "anlage_typ": row["anlage_typ"],
        "gueltig_bis": row["gueltig_bis"],
        "status": row["status"],
    }


def ersatzgeraete_suchen(conn: sqlite3.Connection, suchbegriff: str, limit: int = 5) -> dict[str, Any]:
    # LIKE-Platzhalter (% _) und Escape-Zeichen im Suchbegriff neutralisieren, damit sie wörtlich gesucht werden.
    roh = suchbegriff.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    q = f"%{roh}%"
    rows = conn.execute(
        "SELECT artikel_nr, bezeichnung, kategorie, preis_eur, bestand, kompatibel_mit "
        "FROM ersatzgeraete WHERE bezeichnung LIKE ? ESCAPE '\\' OR kategorie LIKE ? ESCAPE '\\' "
        "OR kompatibel_mit LIKE ? ESCAPE '\\' OR artikel_nr LIKE ? ESCAPE '\\' LIMIT ?",
        (q, q, q, q, limit),
    ).fetchall()
    return {"anzahl": len(rows), "treffer": [dict(r) for r in rows]}


def triage_eval_ausfuehren(pfad: Path | None = None, system_prompt: str = TRIAGE_SYSTEM_PROMPT) -> dict[str, Any]:
    repo_root = Path(__file__).resolve().parents[2]
    eval_file = pfad or (repo_root / "evals" / "triage.jsonl")
    faelle = [json.loads(line) for line in eval_file.read_text(encoding="utf-8").splitlines() if line.strip()]
    kat_ok = 0
    prio_ok = 0
    beide_ok = 0
    abweichungen: list[dict[str, Any]] = []
    for f in faelle:
        res = anfrage_triagieren(f["betreff"], f["text"], system_prompt=system_prompt)
        k_match = res["kategorie"] == f["kategorie"]
        p_match = res["prioritaet"] == f["prioritaet"]
        kat_ok += int(k_match)
        prio_ok += int(p_match)
        beide_ok += int(k_match and p_match)
        if not (k_match and p_match):
            abweichungen.append({"id": f["id"], "erwartet": f, "ist": res})
    n = max(len(faelle), 1)
    return {
        "faelle": len(faelle),
        "genauigkeit_kategorie": round(kat_ok / n, 3),
        "genauigkeit_prioritaet": round(prio_ok / n, 3),
        "genauigkeit_gesamt": round(beide_ok / n, 3),
        "abweichungen": abweichungen,
    }
