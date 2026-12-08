"""Tag 07: FlowDesk MCP-Server (Model Context Protocol, JSON-RPC 2.0 über stdio).

Ein standardisierter Werkzeug-Server für drei Clients:
1. deinen eigenen FlowDesk-Agenten,
2. deinen Coding-Assistenten im Codespace (.vscode/mcp.json / Codex),
3. den MCP Inspector oder dein lokales Agenten-Harness.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from typing import Any

from . import db, llm, rag, triage

PROTOCOL_VERSION = "2025-03-26"

MCP_TOOLS: list[dict[str, Any]] = [
    {
        "name": "vertrag_abfragen",
        "description": "Liest SLA-Klasse, Status, Anlagentyp und Ablaufdatum eines Nordwerk-Vertrags (nur Lesen).",
        "inputSchema": {
            "type": "object",
            "properties": {"nummer": {"type": "string", "description": "Vertragsnummer, z. B. VTR-2026-041"}},
            "required": ["nummer"],
        },
    },
    {
        "name": "wissen_suchen",
        "description": "Durchsucht die interne Nordwerk-Wissensbasis nach Störungscodes, SLAs, Wartung und Sicherheitsregeln.",
        "inputSchema": {
            "type": "object",
            "properties": {"frage": {"type": "string", "description": "Suchfrage oder Fehlercode (z. B. WP-E04)"}},
            "required": ["frage"],
        },
    },
    {
        "name": "ersatzgeraete_suchen",
        "description": "Sucht Ersatzteile nach Bezeichnung, Kategorie oder Artikelnummer inkl. Preis und Bestand.",
        "inputSchema": {
            "type": "object",
            "properties": {"suchbegriff": {"type": "string", "description": "z. B. Sensor, RFID, Waermepumpe"}},
            "required": ["suchbegriff"],
        },
    },
]


def anfrage_verarbeiten(conn: sqlite3.Connection, req: dict[str, Any]) -> dict[str, Any]:
    """Verarbeitet eine einzelne MCP JSON-RPC-2.0-Anfrage deterministisch und testbar."""
    req_id = req.get("id")
    method = req.get("method", "")
    params = req.get("params") or {}

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "flowdesk-mcp", "version": "1.0.0"},
            },
        }

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": MCP_TOOLS}}

    if method == "tools/call":
        name = str(params.get("name", ""))
        args = params.get("arguments") or {}
        if name == "vertrag_abfragen":
            data: dict[str, Any] = triage.vertrag_abfragen(conn, str(args.get("nummer", "")))
        elif name == "wissen_suchen":
            frage = str(args.get("frage", ""))
            try:
                data = {"treffer": rag.wissen_suchen(conn, frage, top_k=3)}
            except llm.LLMAufrufFehler:
                data = {
                    "treffer": rag.wissen_suchen_schluesselwort(frage, top_k=3),
                    "modus": "schluesselwort_fallback",
                    "hinweis": "Embedding-Dienst nicht erreichbar – Schlüsselwort-Suche über data/wissen/*.md genutzt.",
                }
        elif name == "ersatzgeraete_suchen":
            data = triage.ersatzgeraete_suchen(conn, str(args.get("suchbegriff", "")))
        else:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32602, "message": f"Unbekanntes MCP-Werkzeug: {name}"},
            }
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False)}],
                "isError": False,
            },
        }

    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Unbekannte Methode: {method}"},
    }


def stdio_schleife(conn: sqlite3.Connection) -> None:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except Exception:
            continue
        if "id" not in req:
            continue  # Notification ohne Antwort (z. B. notifications/initialized)
        resp = anfrage_verarbeiten(conn, req)
        sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="FlowDesk MCP-Server (Model Context Protocol)")
    parser.add_argument("--liste", action="store_true", help="Alle angebotenen MCP-Werkzeuge anzeigen")
    args = parser.parse_args()
    if args.liste:
        print(json.dumps({"server": "flowdesk-mcp", "tools": MCP_TOOLS}, indent=2, ensure_ascii=False))
        sys.exit(0)
    c = db.verbinden()
    try:
        stdio_schleife(c)
    finally:
        c.close()
