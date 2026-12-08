"""Hilfsskript für die Anbindung der zentralen n8n-Kursinstanz an deinen FlowDesk-Codespace."""
from __future__ import annotations

import argparse
import os
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def _lese_webhook_secret_hinweis() -> str:
    env_file = REPO_ROOT / ".env"
    if env_file.exists():
        for raw_line in env_file.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = raw_line.strip()
            if line.startswith("WEBHOOK_SECRET="):
                val = line.split("=", 1)[1].strip().strip("'\"")
                if val == "nordwerk-demo-webhook-secret":
                    return "WEBHOOK_SECRET=nordwerk-demo-webhook-secret (Standardwert aus .env)"
                if val:
                    return "WEBHOOK_SECRET ist individuell in .env gesetzt (Header: X-Flowdesk-Secret)"
    return "WEBHOOK_SECRET aus .env (Standard: nordwerk-demo-webhook-secret, Header: X-Flowdesk-Secret)"


def _setze_port_sichtbarkeit(codespace_name: str, ziel: str) -> tuple[bool, str]:
    sichtbarkeit = "public" if ziel == "offen" else "private"
    cmd = ["gh", "codespace", "ports", "visibility", f"8000:{sichtbarkeit}", "-c", codespace_name]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    except FileNotFoundError:
        return (
            False,
            "GitHub CLI ('gh') wurde nicht gefunden. Stelle Port 8000 im VS-Code-Reiter 'PORTS' per Rechtsklick um.",
        )
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()
        return (
            False,
            f"Port-Umschaltung über 'gh' nicht erfolgreich ({err or 'Unbekannter Fehler'}). "
            "Prüfe im Reiter 'PORTS' per Rechtsklick auf Port 8000 -> 'Port Visibility'.",
        )
    return True, f"Port 8000 im Codespace '{codespace_name}' steht jetzt auf '{sichtbarkeit}'."


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Zeigt die erreichbare FlowDesk-URL für n8n an und schaltet Port 8000 im Codespace offen/privat."
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--offen", action="store_true", help="Schaltet Port 8000 im Codespace auf public")
    group.add_argument("--privat", action="store_true", help="Schaltet Port 8000 im Codespace wieder auf private")
    args = parser.parse_args(argv)

    codespace = os.environ.get("CODESPACE_NAME", "").strip()
    webhook_hinweis = _lese_webhook_secret_hinweis()

    if not codespace:
        base_url = "http://localhost:8000"
        print(base_url)
        print(f"  Mock-LLM-Brücke (Tag 05 / Tag 07): {base_url}/mock/v1")
        print(f"  Webhook-Schutz (ab Tag 03):        {webhook_hinweis}")
        if args.offen or args.privat:
            print("  Hinweis: Außerhalb von GitHub Codespaces ist keine Port-Sichtbarkeitsumschaltung nötig.")
        return 0

    domain = os.environ.get("GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN", "").strip() or "app.github.dev"
    base_url = f"https://{codespace}-8000.{domain}"

    if args.offen:
        ok, msg = _setze_port_sichtbarkeit(codespace, "offen")
        print(msg)
        if not ok:
            print("  Tipp: Prüfe auch, ob in der GitHub-Organisation öffentliche Codespace-Ports erlaubt sind.")
    elif args.privat:
        ok, msg = _setze_port_sichtbarkeit(codespace, "privat")
        print(msg)
        print(f"  FlowDesk-URL (aktuell privat geschützt): {base_url}")
        return 0 if ok else 1

    print("\n=== FlowDesk-Verbindung für die zentrale n8n-Kursinstanz ===")
    print(f"flowdesk_url (in n8n eintragen):  {base_url}")
    print(f"Mock-Brücke (Tag 05 / Tag 07):    {base_url}/mock/v1")
    print(f"Webhook-Schutz (ab Tag 03):       {webhook_hinweis}")
    if args.offen:
        print("Wichtig nach dem Testen:          Schließe den Port wieder mit `make n8n-privat`!")
    else:
        print("Tipp zum Öffnen für n8n:          Starte `make n8n-url` (schaltet Port 8000 auf public).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
