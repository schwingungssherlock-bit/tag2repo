"""Schaltet den KI-Laufzeitmodus in .env sicher zwischen 'mock' (0 €) und 'azure' (EU Azure OpenAI) um.

WICHTIG: Niemals wird AZURE_OPENAI_API_KEY oder ein anderer geheimer Schlüssel in die .env-Datei geschrieben!
"""
from __future__ import annotations

import argparse
import os
import shutil
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
ENV_PATH = REPO_ROOT / ".env"
ENV_EXAMPLE_PATH = REPO_ROOT / ".env.example"


def _stelle_env_sicher() -> None:
    if not ENV_PATH.exists():
        if ENV_EXAMPLE_PATH.exists():
            shutil.copyfile(ENV_EXAMPLE_PATH, ENV_PATH)
        else:
            ENV_PATH.write_text("LLM_PROVIDER=mock\nLLM_BASE_URL=http://127.0.0.1:8099/v1\n", encoding="utf-8")


def _lese_env_werte() -> dict[str, str]:
    werte: dict[str, str] = {}
    if not ENV_PATH.exists():
        return werte
    for raw in ENV_PATH.read_text(encoding="utf-8", errors="ignore").splitlines():
        zeile = raw.strip()
        if not zeile or zeile.startswith("#") or "=" not in zeile:
            continue
        k, v = zeile.split("=", 1)
        werte[k.strip()] = v.strip().strip("'\"")
    return werte


def _setze_llm_provider(ziel_provider: str) -> None:
    _stelle_env_sicher()
    zeilen = ENV_PATH.read_text(encoding="utf-8").splitlines()
    neue_zeilen: list[str] = []
    gefunden = False

    for zeile in zeilen:
        stripped = zeile.strip()
        # Sicherheitsnetz: Niemals versehentlich eingetragene Azure-Keys in .env belassen
        if stripped.startswith("AZURE_OPENAI_API_KEY="):
            continue
        if stripped.startswith("LLM_PROVIDER="):
            if not gefunden:
                neue_zeilen.append(f"LLM_PROVIDER={ziel_provider}")
                gefunden = True
        else:
            neue_zeilen.append(zeile)

    if not gefunden:
        neue_zeilen.insert(0, f"LLM_PROVIDER={ziel_provider}")

    ENV_PATH.write_text("\n".join(neue_zeilen) + "\n", encoding="utf-8")


def _pruefe_azure_umgebung() -> tuple[bool, list[str]]:
    fehlend: list[str] = []
    if not os.environ.get("AZURE_OPENAI_API_KEY", "").strip():
        fehlend.append("AZURE_OPENAI_API_KEY")
    if not os.environ.get("AZURE_OPENAI_BASE_URL", "").strip():
        fehlend.append("AZURE_OPENAI_BASE_URL")
    return len(fehlend) == 0, fehlend


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Schaltet FlowDesk zwischen kostenlosem Mock-LLM und echtem EU Azure OpenAI um."
    )
    parser.add_argument(
        "modus",
        nargs="?",
        default="status",
        choices=["live", "mock", "status"],
        help="Zielmodus: 'live' (Azure OpenAI), 'mock' (lokaler Übungsserver) oder 'status'",
    )
    args = parser.parse_args(argv)

    if args.modus == "mock":
        _setze_llm_provider("mock")
        print("KI-Modus auf 'mock' umgestellt (LLM_PROVIDER=mock in .env).")
        print("  Aktiv: Lokales Mock-LLM auf http://127.0.0.1:8099/v1 (0 € Kosten, kein API-Key nötig).")
        print("  Tipp:  Starte dein Backend bei Bedarf neu, damit die geänderte .env sofort greift.")
        return 0

    if args.modus == "live":
        _setze_llm_provider("azure")
        azure_ok, fehlend = _pruefe_azure_umgebung()
        modell = os.environ.get("AZURE_OPENAI_MODEL", "").strip() or "gpt-4.1-mini (Standard)"
        emb = os.environ.get("AZURE_OPENAI_EMBEDDING_MODEL", "").strip() or "text-embedding-3-small (Standard)"
        print("KI-Modus auf 'live' umgestellt (LLM_PROVIDER=azure in .env).")
        print("  Sicherheit: AZURE_OPENAI_API_KEY wurde NICHT in .env geschrieben, sondern bleibt im Arbeitsspeicher.")
        if azure_ok:
            base_url = os.environ.get("AZURE_OPENAI_BASE_URL", "").strip()
            print(f"  Umgebung OK: AZURE_OPENAI_BASE_URL = {base_url}")
            print(f"  Modelle:     Chat = {modell} · Embeddings = {emb}")
            print("  Tipp:        Prüfe deinen Verbrauch jederzeit mit `make kosten` und schalte mit `make ki-mock` zurück.")
        else:
            print(f"  WARNUNG: In deiner aktuellen Umgebung fehlen noch: {', '.join(fehlend)}")
            print("  Im cimdata-Codespace kommen diese automatisch aus den GitHub Organization Secrets.")
            print("  Lokal kannst du sie vor dem Backend-Start im Terminal per `export ...` setzen (niemals in .env speichern!).")
            print("  Zurück zum kostenlosen Übungsserver kommst du jederzeit mit `make ki-mock`.")
        return 0

    # status
    werte = _lese_env_werte()
    aktiver_provider = os.environ.get("LLM_PROVIDER", "").strip() or werte.get("LLM_PROVIDER", "mock")
    azure_ok, fehlend = _pruefe_azure_umgebung()
    modell = os.environ.get("AZURE_OPENAI_MODEL", "").strip() or "(nicht gesetzt, Fallback gpt-4.1-mini)"
    emb = os.environ.get("AZURE_OPENAI_EMBEDDING_MODEL", "").strip() or "(nicht gesetzt, Fallback text-embedding-3-small)"

    print("=== FlowDesk KI-Modus-Status ===")
    print(f"  .env vorhanden:               {'ja' if ENV_PATH.exists() else 'nein (nutzt Standardwerte)'}")
    print(f"  Aktiver LLM_PROVIDER:         {aktiver_provider}")
    print(f"  AZURE_OPENAI_API_KEY gesetzt: {'ja (geschützt im Speicher)' if os.environ.get('AZURE_OPENAI_API_KEY', '').strip() else 'nein'}")
    print(f"  AZURE_OPENAI_BASE_URL:        {os.environ.get('AZURE_OPENAI_BASE_URL', '').strip() or '(nicht gesetzt)'}")
    print(f"  AZURE_OPENAI_MODEL:           {modell}")
    print(f"  AZURE_OPENAI_EMBEDDING_MODEL: {emb}")
    if aktiver_provider == "azure" and not azure_ok:
        print(f"  Hinweis: Für Live-Aufrufe fehlen aktuell: {', '.join(fehlend)} (Wechsel auf 0 € Mock mit `make ki-mock`).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
