"""Tag 12: Benutzeranmeldung, HttpOnly-Sitzungen, zentrale RBAC-Rechtematrix & DSGVO-Löschung."""
from __future__ import annotations

import hashlib
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any

from .db import audit_schreiben, passwort_pruefen

# Zentrale Rechte-Matrix (RBAC) für alle FlowDesk-Ressourcen
RECHTE_MATRIX: dict[str, set[str]] = {
    "anfragen_lesen": {"kunde", "service", "teamleitung"},
    "anfragen_alle_lesen": {"service", "teamleitung"},
    "triage_ausfuehren": {"service", "teamleitung"},
    "agent_ausfuehren": {"service", "teamleitung"},
    "freigaben_entscheiden": {"teamleitung"},
    "compliance_export": {"teamleitung"},
    "chat_nutzen": {"kunde", "service", "teamleitung"},
}


def darf_zugreifen(rolle: str, berechtigung: str) -> bool:
    return rolle in RECHTE_MATRIX.get(berechtigung, set())


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def anmelden(conn: sqlite3.Connection, email: str, passwort: str) -> dict[str, Any] | None:
    row = conn.execute("SELECT * FROM benutzer WHERE email = ?", (email.strip().lower(),)).fetchone()
    if not row or not passwort_pruefen(passwort, row["passwort_hash"]):
        audit_schreiben(conn, email, "login", "auth", "fehlgeschlagen")
        return None
    token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    conn.execute(
        "INSERT INTO sitzungen (token_hash, benutzer_id, erstellt_am, gueltig_bis) VALUES (?, ?, ?, ?)",
        (_token_hash(token), row["id"], now.isoformat(), (now + timedelta(hours=8)).isoformat()),
    )
    conn.commit()
    audit_schreiben(conn, row["email"], "login", "auth", "erfolg", {"rolle": row["rolle"]})
    return {
        "token": token,
        "benutzer": {
            "id": row["id"],
            "email": row["email"],
            "name": row["name"],
            "rolle": row["rolle"],
            "kunde_id": row["kunde_id"],
        },
    }


def sitzung_pruefen(conn: sqlite3.Connection, token: str | None) -> dict[str, Any] | None:
    if not token:
        return None
    row = conn.execute(
        "SELECT b.id, b.email, b.name, b.rolle, b.kunde_id, s.gueltig_bis "
        "FROM sitzungen s JOIN benutzer b ON s.benutzer_id = b.id WHERE s.token_hash = ?",
        (_token_hash(token),),
    ).fetchone()
    if not row:
        return None
    if datetime.fromisoformat(row["gueltig_bis"]) < datetime.now(timezone.utc):
        return None
    return dict(row)


def abmelden(conn: sqlite3.Connection, token: str) -> None:
    conn.execute("DELETE FROM sitzungen WHERE token_hash = ?", (_token_hash(token),))
    conn.commit()


def anfragen_fuer_benutzer(conn: sqlite3.Connection, benutzer: dict[str, Any]) -> list[dict[str, Any]]:
    if darf_zugreifen(benutzer["rolle"], "anfragen_alle_lesen"):
        rows = conn.execute("SELECT * FROM anfragen ORDER BY erstellt_am DESC").fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM anfragen WHERE kunde_id = ? ORDER BY erstellt_am DESC",
            (benutzer["kunde_id"],),
        ).fetchall()
    return [dict(r) for r in rows]


def gespraech_loeschen(conn: sqlite3.Connection, gespraech_id: str, benutzer: dict[str, Any]) -> bool:
    row = conn.execute("SELECT benutzer_id FROM gespraeche WHERE id = ?", (gespraech_id,)).fetchone()
    if not row:
        return False
    if row["benutzer_id"] != benutzer["id"] and benutzer["rolle"] != "teamleitung":
        raise PermissionError("Du darfst nur eigene Gespräche löschen.")
    conn.execute("DELETE FROM gespraeche WHERE id = ?", (gespraech_id,))
    conn.commit()
    audit_schreiben(conn, benutzer["email"], "dsgvo_gespraech_geloescht", gespraech_id, "erfolg")
    return True
