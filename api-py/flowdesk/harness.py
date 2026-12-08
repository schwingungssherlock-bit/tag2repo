"""Tag 07–08: Generisches Agenten-Harness (Loop, Grenzen, Schleifenschutz), Pre-/Post-Tool-Hooks & Skills."""
from __future__ import annotations

import json
import re
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from . import llm, rag, triage
from .db import audit_schreiben

REPO_ROOT = Path(__file__).resolve().parents[2]
SCHREIBENDE_TOOLS = {"einsatz_buchen", "antwort_senden"}


@dataclass
class Werkzeug:
    name: str
    beschreibung: str
    parameter_schema: dict[str, Any]
    funktion: Callable[..., dict[str, Any]]
    schreibend: bool = False

    def als_openai_tool(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.beschreibung,
                "parameters": self.parameter_schema,
            },
        }


def skills_laden(skills_dir: Path | None = None) -> list[dict[str, Any]]:
    ordner = skills_dir or (REPO_ROOT / "skills")
    geladen: list[dict[str, Any]] = []
    if not ordner.exists():
        return geladen
    for skill_md in sorted(ordner.glob("*/SKILL.md")):
        raw = skill_md.read_text(encoding="utf-8")
        name = skill_md.parent.name
        keywords: list[str] = []
        m_kw = re.search(r"trigger_keywords:\s*\[([^\]]+)\]", raw)
        if m_kw:
            keywords = [k.strip().strip('"\'') for k in m_kw.group(1).split(",") if k.strip()]
        geladen.append({"name": name, "pfad": str(skill_md), "keywords": keywords, "inhalt": raw})
    return geladen


def passende_skills_waehlen(text: str, skills_dir: Path | None = None) -> list[dict[str, Any]]:
    low = text.lower()
    return [s for s in skills_laden(skills_dir) if any(kw.lower() in low for kw in s["keywords"])]


def post_tool_maskieren(ergebnis: dict[str, Any]) -> dict[str, Any]:
    """Post-Tool-Hook: maskiert sensible Muster wie IBAN oder interne Passwort-Marker vor Rückgabe ans Modell."""
    raw = json.dumps(ergebnis, ensure_ascii=False)
    raw = re.sub(r"\bDE\d{2}[0-9A-Z ]{16,22}\b", "[IBAN-MASKIERT]", raw)
    raw = re.sub(r"(?i)(passwort|secret|api_key)\s*[:=]\s*[^\s,\"'}]+", r"\1=[MASKIERT]", raw)
    return json.loads(raw)


def pre_tool_freigabe_hook(
    conn: sqlite3.Connection,
    tool_name: str,
    argumente: dict[str, Any],
    *,
    anfrage_id: str,
    akteur: str = "service-agent",
) -> dict[str, Any] | None:
    """Pre-Tool-Hook: Blockiert schreibende Tools und legt einen Freigabe-Eintrag (Human-in-the-Loop) an."""
    if tool_name not in SCHREIBENDE_TOOLS:
        return None
    fid = f"FRG-{uuid.uuid4().hex[:6].upper()}"
    entwurf = json.dumps(argumente, ensure_ascii=False)
    begruendung = f"Schreibende Aktion '{tool_name}' durch Pre-Tool-Hook zur Teamleitungs-Freigabe gestoppt."
    conn.execute(
        "INSERT INTO freigaben (id, anfrage_id, aktion, entwurf, begruendung, status, erstellt_am) VALUES (?, ?, ?, ?, ?, 'offen', ?)",
        (fid, anfrage_id, tool_name, entwurf, begruendung, datetime.now(timezone.utc).isoformat()),
    )
    conn.commit()
    audit_schreiben(conn, akteur, f"hook_freigabe_{tool_name}", anfrage_id, "vorgemerkt", {"freigabe_id": fid})
    return {
        "status": "freigabe_vorgemerkt",
        "freigabe_id": fid,
        "hinweis": f"Aktion '{tool_name}' wurde nicht direkt ausgeführt, sondern als Freigabe {fid} für die Teamleitung vorgemerkt.",
    }


def werkzeug_ausfuehren(
    werkzeuge_nach_name: dict[str, Werkzeug],
    name: str,
    argumente_json: str,
    *,
    pre_hook: Callable[[str, dict[str, Any]], dict[str, Any] | None] | None = None,
    post_hook: Callable[[dict[str, Any]], dict[str, Any]] | None = post_tool_maskieren,
) -> dict[str, Any]:
    if name not in werkzeuge_nach_name:
        return {"fehler": f"Unbekanntes Werkzeug: {name}"}
    try:
        args = json.loads(argumente_json) if argumente_json else {}
    except Exception:
        return {"fehler": "Argumente sind kein gültiges JSON"}
    if not isinstance(args, dict):
        return {"fehler": "Argumente sind kein gültiges JSON-Objekt"}

    if pre_hook is not None:
        hook_res = pre_hook(name, args)
        if hook_res is not None:
            return hook_res

    try:
        res = werkzeuge_nach_name[name].funktion(**args)
    except Exception as exc:
        return {"fehler": f"Werkzeug fehlgeschlagen: {type(exc).__name__}: {exc}"}

    return post_hook(res) if post_hook else res


def agent_ausfuehren(
    start_verlauf: list[dict[str, Any]],
    werkzeuge: list[Werkzeug],
    *,
    model: str | None = None,
    max_schritte: int = 5,
    max_tokens: int | None = None,
    max_kosten_usd: float | None = None,
    schleifenschutz: bool = True,
    max_ergebnis_zeichen: int | None = None,
    pre_hook: Callable[[str, dict[str, Any]], dict[str, Any] | None] | None = None,
) -> dict[str, Any]:
    verlauf = [dict(m) for m in start_verlauf]
    nach_name = {w.name: w for w in werkzeuge}
    openai_tools = [w.als_openai_tool() for w in werkzeuge] if werkzeuge else None

    schritte: list[dict[str, Any]] = []
    tokens_in = 0
    tokens_out = 0
    letzte_signatur: tuple[tuple[str, str], ...] | None = None
    verwendetes_modell = model or llm.einstellungen().model

    for nr in range(1, max_schritte + 1):
        # Budget VOR dem nächsten kostenpflichtigen Modellaufruf prüfen
        if max_tokens is not None and (tokens_in + tokens_out) >= max_tokens:
            return {
                "antwort": None,
                "stopgrund": "budget",
                "schritte": schritte,
                "modellaufrufe": len(schritte),
                "tokens": tokens_in + tokens_out,
                "kosten_usd": llm.kosten_usd(tokens_in, tokens_out),
                "modell": verwendetes_modell,
            }
        aktuell_kosten = llm.kosten_usd(tokens_in, tokens_out) or 0.0
        if max_kosten_usd is not None and aktuell_kosten >= max_kosten_usd:
            return {
                "antwort": None,
                "stopgrund": "budget",
                "schritte": schritte,
                "modellaufrufe": len(schritte),
                "tokens": tokens_in + tokens_out,
                "kosten_usd": aktuell_kosten,
                "modell": verwendetes_modell,
            }

        resp = llm.chat_completion(verlauf, model=model, tools=openai_tools)
        verwendetes_modell = resp.get("model", verwendetes_modell)
        usage = resp.get("usage", {})
        tokens_in += int(usage.get("prompt_tokens", 0))
        tokens_out += int(usage.get("completion_tokens", 0))

        msg = resp["choices"][0]["message"]
        tool_calls = msg.get("tool_calls") or []

        if not tool_calls:
            antwort = msg.get("content") or ""
            schritte.append({"schritt": nr, "typ": "antwort", "antwort": antwort})
            return {
                "antwort": antwort,
                "stopgrund": "fertig",
                "schritte": schritte,
                "modellaufrufe": nr,
                "tokens": tokens_in + tokens_out,
                "kosten_usd": llm.kosten_usd(tokens_in, tokens_out),
                "modell": verwendetes_modell,
            }

        signatur = tuple((tc["function"]["name"], tc["function"].get("arguments", "")) for tc in tool_calls)
        if schleifenschutz and signatur == letzte_signatur:
            schritte.append({"schritt": nr, "typ": "schleife_gestoppt", "aufrufe": [s[0] for s in signatur]})
            return {
                "antwort": None,
                "stopgrund": "schleife",
                "schritte": schritte,
                "modellaufrufe": nr,
                "tokens": tokens_in + tokens_out,
                "kosten_usd": llm.kosten_usd(tokens_in, tokens_out),
                "modell": verwendetes_modell,
            }
        letzte_signatur = signatur

        verlauf.append(msg)
        aufrufe_protokoll = []
        for tc in tool_calls:
            tname = tc["function"]["name"]
            targs = tc["function"].get("arguments", "{}")
            ergebnis = werkzeug_ausfuehren(nach_name, tname, targs, pre_hook=pre_hook)
            aufrufe_protokoll.append({"name": tname, "argumente": targs, "ergebnis": ergebnis})

            text_fuer_modell = json.dumps(ergebnis, ensure_ascii=False)
            if max_ergebnis_zeichen and len(text_fuer_modell) > max_ergebnis_zeichen:
                text_fuer_modell = text_fuer_modell[:max_ergebnis_zeichen] + " … [gekürzt]"
            verlauf.append({"role": "tool", "tool_call_id": tc["id"], "content": text_fuer_modell})

        schritte.append({"schritt": nr, "typ": "werkzeuge", "aufrufe": aufrufe_protokoll})

    return {
        "antwort": None,
        "stopgrund": "max_schritte",
        "schritte": schritte,
        "modellaufrufe": max_schritte,
        "tokens": tokens_in + tokens_out,
        "kosten_usd": llm.kosten_usd(tokens_in, tokens_out),
        "modell": verwendetes_modell,
    }


def service_agent_ausfuehren(
    conn: sqlite3.Connection,
    anfrage_id: str,
    *,
    model: str | None = None,
    erlaubte_kunde_id: str | None = None,
) -> dict[str, Any]:
    anf = conn.execute("SELECT * FROM anfragen WHERE id = ?", (anfrage_id,)).fetchone()
    if not anf:
        raise KeyError(f"Anfrage {anfrage_id} nicht gefunden")
    volltext = f"{anf['betreff']}\n{anf['text']}"
    aktive_skills = passende_skills_waehlen(volltext)
    skill_block = "\n\n".join(s["inhalt"] for s in aktive_skills)

    werkzeuge = [
        Werkzeug(
            name="vertrag_abfragen",
            beschreibung="Liest SLA-Klasse, Status und Ablaufdatum eines Nordwerk-Vertrags anhand der Vertragsnummer (z. B. VTR-2026-041).",
            parameter_schema={"type": "object", "properties": {"nummer": {"type": "string"}}, "required": ["nummer"]},
            funktion=lambda nummer: triage.vertrag_abfragen(conn, nummer, erlaubte_kunde_id=erlaubte_kunde_id),
        ),
        Werkzeug(
            name="wissen_suchen",
            beschreibung="Durchsucht die interne Nordwerk-Wissensbasis (Störungscodes, SLAs, Wartung, Sicherheit).",
            parameter_schema={"type": "object", "properties": {"frage": {"type": "string"}}, "required": ["frage"]},
            funktion=lambda frage: {"treffer": rag.wissen_suchen(conn, frage, top_k=3)},
        ),
        Werkzeug(
            name="ersatzgeraete_suchen",
            beschreibung="Sucht Ersatzteile nach Bezeichnung, Kategorie oder Artikelnummer inkl. Preis und Lagerbestand.",
            parameter_schema={"type": "object", "properties": {"suchbegriff": {"type": "string"}}, "required": ["suchbegriff"]},
            funktion=lambda suchbegriff: triage.ersatzgeraete_suchen(conn, suchbegriff),
        ),
        Werkzeug(
            name="einsatz_buchen",
            beschreibung="Merkt einen verbindlichen Techniker-Einsatz vor (wird vom Freigabe-Hook abgefangen).",
            parameter_schema={"type": "object", "properties": {"anfrage_id": {"type": "string"}, "kosten_eur": {"type": "number"}, "grund": {"type": "string"}}, "required": ["anfrage_id", "grund"]},
            funktion=lambda **kw: {"status": "direkt_gebucht", **kw},
            schreibend=True,
        ),
    ]

    sys_prompt = (
        "Du bist der Service-Agent von FlowDesk (Nordwerk Service GmbH). "
        "Nutze deine Werkzeuge für Fakten, zitiere Belege und erfinde niemals Daten.\n\n"
        + (f"Aktive Skills:\n{skill_block}" if skill_block else "")
    )
    res = agent_ausfuehren(
        [
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": f"Bearbeite Anfrage {anfrage_id}.\nBetreff: {anf['betreff']}\nText: {anf['text']}"},
        ],
        werkzeuge,
        model=model,
        max_schritte=6,
        pre_hook=lambda name, args: pre_tool_freigabe_hook(conn, name, args, anfrage_id=anfrage_id),
    )
    res["anfrage_id"] = anfrage_id
    res["aktive_skills"] = [s["name"] for s in aktive_skills]
    return res
