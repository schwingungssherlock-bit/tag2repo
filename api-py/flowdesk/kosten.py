"""CLI & Auswertung für das laufende Kosten-Protokoll (kosten.jsonl, ab Tag 04 / Tag 13)."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from . import llm


def kosten_zusammenfassen(pfad: Path | None = None) -> dict[str, Any]:
    """Liest kosten.jsonl und fasst Aufrufe, Tokens und USD-Kosten nach Typ und Modell zusammen."""
    ziel = pfad or llm.kosten_pfad()
    if not ziel.exists():
        return {
            "datei": str(ziel),
            "aufrufe_gesamt": 0,
            "prompt_tokens_gesamt": 0,
            "completion_tokens_gesamt": 0,
            "tokens_gesamt": 0,
            "kosten_usd_gesamt": 0.0,
            "nach_typ": {},
            "nach_modell": {},
            "hinweis": "Noch keine Einträge in kosten.jsonl vorhanden – führe zuerst einen KI-Aufruf aus.",
        }

    aufrufe = 0
    prompt_sum = 0
    comp_sum = 0
    usd_sum = 0.0
    nach_typ: dict[str, dict[str, Any]] = {}
    nach_modell: dict[str, dict[str, Any]] = {}

    for raw in ziel.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except Exception:
            continue
        aufrufe += 1
        p_tok = int(row.get("prompt_tokens", 0))
        c_tok = int(row.get("completion_tokens", 0))
        usd = float(row.get("kosten_usd", 0.0) or 0.0)
        typ = str(row.get("typ", "unbekannt"))
        modell = str(row.get("modell", "unbekannt"))

        prompt_sum += p_tok
        comp_sum += c_tok
        usd_sum += usd

        t_bucket = nach_typ.setdefault(typ, {"aufrufe": 0, "tokens": 0, "kosten_usd": 0.0})
        t_bucket["aufrufe"] += 1
        t_bucket["tokens"] += p_tok + c_tok
        t_bucket["kosten_usd"] = round(t_bucket["kosten_usd"] + usd, 8)

        m_bucket = nach_modell.setdefault(modell, {"aufrufe": 0, "tokens": 0, "kosten_usd": 0.0})
        m_bucket["aufrufe"] += 1
        m_bucket["tokens"] += p_tok + c_tok
        m_bucket["kosten_usd"] = round(m_bucket["kosten_usd"] + usd, 8)

    return {
        "datei": str(ziel),
        "aufrufe_gesamt": aufrufe,
        "prompt_tokens_gesamt": prompt_sum,
        "completion_tokens_gesamt": comp_sum,
        "tokens_gesamt": prompt_sum + comp_sum,
        "kosten_usd_gesamt": round(usd_sum, 8),
        "nach_typ": nach_typ,
        "nach_modell": nach_modell,
        "hinweis": "Kostenübersicht erfolgreich aus kosten.jsonl berechnet.",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="FlowDesk Kosten-Auswertung (kosten.jsonl)")
    parser.add_argument("--pfad", type=Path, default=None, help="Optionaler Pfad zu einer kosten.jsonl-Datei")
    parser.add_argument("--reset", action="store_true", help="Löscht das lokale Kosten-Protokoll")
    args = parser.parse_args()

    ziel = args.pfad or llm.kosten_pfad()
    if args.reset and ziel.exists():
        ziel.unlink()
        print(json.dumps({"status": "zurueckgesetzt", "datei": str(ziel)}, indent=2, ensure_ascii=False))
        return

    print(json.dumps(kosten_zusammenfassen(ziel), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
